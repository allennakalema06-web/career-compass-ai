"""SQLite-backed request throttles and per-user daily generation quotas."""

import hashlib
import threading
import time
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, Request
from sqlalchemy import case, or_
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError

from career_compass.config import settings
from career_compass.db.models import DailyUserUsage, RateLimitBucket

RATE_LIMIT_DETAIL = "Too many requests. Please try again later."
QUOTA_DETAIL = "Your daily AI usage limit has been reached. Please try again tomorrow."
_PURGE_LOCK = threading.Lock()
_LAST_PURGE = 0.0


def client_ip(request: Request) -> str:
    # Do not trust X-Forwarded-For here. Configure Uvicorn's trusted proxy
    # handling when deploying behind a proxy.
    return request.client.host if request.client else "unknown"


def _hashed_key(scope: str, subject: str) -> str:
    return hashlib.sha256(f"{scope}\0{subject}".encode()).hexdigest()


def enforce_rate_limit(
    request: Request,
    scope: str,
    subject: str,
    limit: int,
    window_seconds: int,
) -> None:
    if limit < 1 or window_seconds < 1:
        raise RuntimeError("Rate limit configuration values must be positive.")
    now = int(time.time())
    window_id = now // window_seconds
    retry_after = max(1, window_seconds - now % window_seconds)
    key = _hashed_key(scope, subject)
    table = RateLimitBucket.__table__
    same_window = table.c.window_id == window_id
    stmt = sqlite_insert(table).values(
        bucket_key=key,
        window_id=window_id,
        request_count=1,
        last_seen_epoch=now,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=[table.c.bucket_key],
        set_={
            "window_id": case((same_window, table.c.window_id), else_=window_id),
            "request_count": case(
                (same_window, table.c.request_count + 1),
                else_=1,
            ),
            "last_seen_epoch": now,
        },
        where=or_(~same_window, table.c.request_count < limit),
    ).returning(table.c.request_count)

    try:
        with request.app.state.database_engine.begin() as connection:
            accepted = connection.execute(stmt).scalar_one_or_none()
    except OperationalError as exc:
        raise HTTPException(
            status_code=503,
            detail="Request protection is temporarily unavailable.",
        ) from exc
    if accepted is None:
        raise HTTPException(
            status_code=429,
            detail=RATE_LIMIT_DETAIL,
            headers={"Retry-After": str(retry_after)},
        )
    _purge_old_usage(request.app.state.database_engine)


def enforce_auth_rate_limit(request: Request, scope: str, subject: str, limit: int) -> None:
    enforce_rate_limit(
        request,
        scope,
        subject,
        limit,
        settings.auth_rate_limit_window_seconds,
    )


def reserve_daily_usage(
    request: Request,
    user_id: str,
    estimated_tokens: int,
) -> None:
    """Atomically reserve one generation against a user's UTC daily budget.

    Reservations are not refunded on model errors because timed-out provider
    requests can still have incurred cost.
    """
    estimated_tokens = max(estimated_tokens, 1)
    if (
        settings.daily_user_request_limit < 1
        or estimated_tokens > settings.daily_user_token_limit
        or settings.daily_user_token_limit < 1
    ):
        raise HTTPException(status_code=429, detail=QUOTA_DETAIL, headers={"Retry-After": "86400"})
    usage_date = datetime.now(UTC).date()
    table = DailyUserUsage.__table__
    stmt = sqlite_insert(table).values(
        user_id=user_id,
        usage_date=usage_date,
        request_count=1,
        estimated_tokens=estimated_tokens,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=[table.c.user_id, table.c.usage_date],
        set_={
            "request_count": table.c.request_count + 1,
            "estimated_tokens": table.c.estimated_tokens + estimated_tokens,
        },
        where=(
            (table.c.request_count < settings.daily_user_request_limit)
            & (table.c.estimated_tokens + estimated_tokens <= settings.daily_user_token_limit)
        ),
    ).returning(table.c.request_count)

    try:
        with request.app.state.database_engine.begin() as connection:
            accepted = connection.execute(stmt).scalar_one_or_none()
    except OperationalError as exc:
        raise HTTPException(
            status_code=503,
            detail="Usage protection is temporarily unavailable.",
        ) from exc
    if accepted is None:
        raise HTTPException(
            status_code=429,
            detail=QUOTA_DETAIL,
            headers={"Retry-After": "86400"},
        )


def _purge_old_usage(engine: Engine) -> None:
    global _LAST_PURGE
    monotonic_now = time.monotonic()
    if monotonic_now - _LAST_PURGE < 3600:
        return
    with _PURGE_LOCK:
        monotonic_now = time.monotonic()
        if monotonic_now - _LAST_PURGE < 3600:
            return
        cutoff_epoch = int(time.time()) - 86400
        cutoff_date = datetime.now(UTC).date() - timedelta(days=7)
        try:
            with engine.begin() as connection:
                connection.execute(
                    RateLimitBucket.__table__.delete().where(
                        RateLimitBucket.last_seen_epoch < cutoff_epoch
                    )
                )
                connection.execute(
                    DailyUserUsage.__table__.delete().where(
                        DailyUserUsage.usage_date < cutoff_date
                    )
                )
        except OperationalError:
            _LAST_PURGE = monotonic_now
            return
        _LAST_PURGE = monotonic_now


def estimate_generation_tokens(
    message: str,
    workflow_args_json: str,
    recent_history: list[dict[str, str]],
    model_calls: int,
    max_tokens: int | None = None,
) -> int:
    input_chars = len(message) + len(workflow_args_json)
    input_chars += sum(len(item.get("content", "")) for item in recent_history[-6:])
    # Character based estimates deliberately over-allocate budget. This is a
    # quota reservation, not a billing measurement; actual token usage remains
    # available through the existing usage logs.
    resolved_max_tokens = settings.default_max_tokens if max_tokens is None else max_tokens
    per_attempt = (2 * (input_chars + 7_000)) + resolved_max_tokens * model_calls
    return max(1, per_attempt * (settings.max_retries + 1))
