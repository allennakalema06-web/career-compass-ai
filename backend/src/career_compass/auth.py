"""Cookie-based authentication, password hashing, and CSRF protection."""

import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from career_compass.config import settings
from career_compass.db.models import User, UserSession
from career_compass.db.session import get_db
from career_compass.rate_limits import client_ip, enforce_auth_rate_limit

router = APIRouter(prefix="/api/auth", tags=["authentication"])
SESSION_COOKIE = "careercompass_session"
CSRF_COOKIE = "careercompass_csrf"
SESSION_HOURS = 12

def _password_hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    salt_text = base64.urlsafe_b64encode(salt).decode("ascii")
    digest_text = base64.urlsafe_b64encode(derived).decode("ascii")
    return f"scrypt$16384$8$1${salt_text}${digest_text}"


def _verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, n, r, p, salt_text, digest_text = encoded.split("$", 5)
        if algorithm != "scrypt":
            return False
        salt = base64.urlsafe_b64decode(salt_text.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_text.encode("ascii"))
        actual = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=int(n), r=int(r), p=int(p), dklen=len(expected)
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, UnicodeError):
        return False


_DUMMY_PASSWORD_HASH = _password_hash(secrets.token_urlsafe(32))


class RegistrationCredentials(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(..., min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(..., min_length=12, max_length=128)


class LoginCredentials(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(..., min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(..., min_length=1, max_length=128)


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _secure_cookie() -> bool:
    return settings.app_env.lower() not in {"dev", "development", "test"}


def _set_csrf_cookie(response: Response, value: str) -> None:
    response.set_cookie(
        CSRF_COOKIE,
        value,
        max_age=SESSION_HOURS * 60 * 60,
        secure=_secure_cookie(),
        httponly=False,
        samesite="strict",
        path="/",
    )


def _set_session_cookies(response: Response, session_token: str, csrf_token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        session_token,
        max_age=SESSION_HOURS * 60 * 60,
        secure=_secure_cookie(),
        httponly=True,
        samesite="strict",
        path="/",
    )
    _set_csrf_cookie(response, csrf_token)


def _clear_session_cookies(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", secure=_secure_cookie(), httponly=True, samesite="strict")
    response.delete_cookie(CSRF_COOKIE, path="/", secure=_secure_cookie(), httponly=False, samesite="strict")


def _check_csrf(request: Request) -> str:
    cookie_token = request.cookies.get(CSRF_COOKIE, "")
    header_token = request.headers.get("X-CSRF-Token", "")
    if not cookie_token or not header_token or not hmac.compare_digest(cookie_token, header_token):
        raise HTTPException(status_code=403, detail="Invalid CSRF token.")
    return cookie_token


def _load_session(db: Session, raw_token: str) -> UserSession | None:
    if not raw_token:
        return None
    session = db.get(UserSession, _digest(raw_token))
    if session is None:
        return None
    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= datetime.now(UTC):
        return None
    return session


def get_current_user(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> User:
    session = _load_session(db, request.cookies.get(SESSION_COOKIE, ""))
    if session is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    user = db.get(User, session.user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return user


def require_authenticated_csrf(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    csrf_token = _check_csrf(request)
    session = _load_session(db, request.cookies.get(SESSION_COOKIE, ""))
    if (
        session is None
        or session.user_id != user.id
        or not hmac.compare_digest(session.csrf_token_hash, _digest(csrf_token))
    ):
        raise HTTPException(status_code=403, detail="Invalid CSRF token.")
    return user


def _issue_session(db: Session, user: User, response: Response) -> dict[str, object]:
    session_token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    db.add(
        UserSession(
            token_hash=_digest(session_token),
            user_id=user.id,
            csrf_token_hash=_digest(csrf_token),
            expires_at=datetime.now(UTC) + timedelta(hours=SESSION_HOURS),
        )
    )
    db.commit()
    _set_session_cookies(response, session_token, csrf_token)
    return {"user": {"username": user.username}, "csrf_token": csrf_token}


@router.get("/csrf")
def csrf_token(request: Request, response: Response, db: Annotated[Session, Depends(get_db)]):
    """Issue a CSRF token; authenticated sessions get a newly bound token."""
    token = secrets.token_urlsafe(32)
    session = _load_session(db, request.cookies.get(SESSION_COOKIE, ""))
    if session is not None:
        session.csrf_token_hash = _digest(token)
        db.commit()
    _set_csrf_cookie(response, token)
    return {"csrf_token": token}


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(
    credentials: RegistrationCredentials,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
):
    enforce_auth_rate_limit(
        request,
        "auth-register-ip",
        client_ip(request),
        settings.registration_ip_requests_per_window,
    )
    _check_csrf(request)
    username = credentials.username.lower()
    user = User(username=username, password_hash=_password_hash(credentials.password))
    db.add(user)
    try:
        db.commit()
        db.refresh(user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Unable to create account.") from None
    return _issue_session(db, user, response)


@router.post("/login")
def login(
    credentials: LoginCredentials,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
):
    enforce_auth_rate_limit(
        request,
        "auth-login-ip",
        client_ip(request),
        settings.login_ip_requests_per_window,
    )
    enforce_auth_rate_limit(
        request,
        "auth-login-username",
        credentials.username.lower(),
        settings.login_username_requests_per_window,
    )
    _check_csrf(request)
    user = db.query(User).filter(User.username == credentials.username.lower()).first()
    password_hash = user.password_hash if user else _DUMMY_PASSWORD_HASH
    password_valid = _verify_password(credentials.password, password_hash)
    if user is None or not password_valid:
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    return _issue_session(db, user, response)


@router.get("/me")
def current_user(user: Annotated[User, Depends(get_current_user)]):
    return {"username": user.username}


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    user: Annotated[User, Depends(require_authenticated_csrf)],
    db: Annotated[Session, Depends(get_db)],
):
    session = _load_session(db, request.cookies.get(SESSION_COOKIE, ""))
    if session is not None and session.user_id == user.id:
        db.delete(session)
        db.commit()
    _clear_session_cookies(response)
    return {"status": "logged_out"}
