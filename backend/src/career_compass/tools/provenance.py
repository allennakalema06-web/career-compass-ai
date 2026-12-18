"""Durable, atomic provenance for server-issued roadmap tool chains."""

import hashlib
import json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import career_compass.db.session as db_session
from career_compass.db.models import Base, RoadmapProvenanceRecord


PROVENANCE_TTL_SECONDS = 15 * 60


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_roadmap_provenance(
    user_id: str,
    conversation_id: str,
    workflow_id: str,
    execution_id: str,
    job_analysis: dict[str, Any],
    skills_gap: dict[str, Any],
) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    db = db_session.SessionLocal()
    try:
        Base.metadata.create_all(bind=db.get_bind())
        db.add(
            RoadmapProvenanceRecord(
                token_hash=_token_hash(token),
                user_id=user_id,
                conversation_id=conversation_id,
                workflow_id=workflow_id,
                execution_id=execution_id,
                job_analysis_json=json.dumps(job_analysis, ensure_ascii=False),
                skills_gap_json=json.dumps(skills_gap, ensure_ascii=False),
                expires_at=now + timedelta(seconds=PROVENANCE_TTL_SECONDS),
            )
        )
        db.query(RoadmapProvenanceRecord).filter(
            RoadmapProvenanceRecord.expires_at < now
        ).delete(synchronize_session=False)
        db.commit()
        return token
    finally:
        db.close()


def consume_roadmap_provenance(
    token: str | None,
    user_id: str,
    conversation_id: str,
    workflow_id: str,
    execution_id: str,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    if not token:
        return None
    now = datetime.now(UTC)
    db = db_session.SessionLocal()
    try:
        Base.metadata.create_all(bind=db.get_bind())
        row = db.query(RoadmapProvenanceRecord).filter(
            RoadmapProvenanceRecord.token_hash == _token_hash(token),
        ).first()
        if row is None:
            return None
        expires_at = row.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if (
            row.consumed_at is not None
            or expires_at <= now
            or row.user_id != user_id
            or row.conversation_id != conversation_id
            or row.workflow_id != workflow_id
            or row.execution_id != execution_id
        ):
            return None

        updated = db.query(RoadmapProvenanceRecord).filter(
            RoadmapProvenanceRecord.token_hash == row.token_hash,
            RoadmapProvenanceRecord.consumed_at.is_(None),
            RoadmapProvenanceRecord.expires_at > now,
            RoadmapProvenanceRecord.user_id == user_id,
            RoadmapProvenanceRecord.conversation_id == conversation_id,
            RoadmapProvenanceRecord.workflow_id == workflow_id,
            RoadmapProvenanceRecord.execution_id == execution_id,
        ).update(
            {RoadmapProvenanceRecord.consumed_at: now},
            synchronize_session=False,
        )
        if updated != 1:
            db.rollback()
            return None
        db.commit()
        return (
            json.loads(row.job_analysis_json),
            json.loads(row.skills_gap_json),
        )
    except (json.JSONDecodeError, TypeError, ValueError):
        db.rollback()
        return None
    finally:
        db.close()
