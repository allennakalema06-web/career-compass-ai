"""Database loaders for the occupational knowledge tables.

Loaders are keyed by source and use each table's natural unique constraint so
re-ingestion upserts rather than duplicating rows.  All operations are
cross-database compatible (SQLite and PostgreSQL).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from career_compass.db.models import (
    Base,
    LabourMarketIndicator,
    Occupation,
    OccupationCountryMapping,
    OccupationSkill,
    Qualification,
    Skill,
    SkillAlias,
)


def _upsert_by_fields(db: Session, model: type[Base], row: dict[str, Any],
                      natural_keys: tuple[str, ...]) -> None:
    """Insert or update ``row`` in ``model`` matched by ``natural_keys``."""
    match = {k: row[k] for k in natural_keys if k in row and row[k] is not None}
    if not match:
        return
    filters = [getattr(model, k) == v for k, v in match.items()]
    existing = db.query(model).filter(*filters).first()
    if existing:
        for k, v in row.items():
            if hasattr(existing, k) and v is not None:
                setattr(existing, k, v)
    else:
        db.add(model(**row))


def load_occupations(db: Session, rows: list[dict[str, Any]]) -> int:
    count = 0
    for row in rows:
        _upsert_by_fields(db, Occupation, row, ("isco_code", "esco_code", "onet_code"))
        count += 1
    db.commit()
    return count


def load_skills(db: Session, rows: list[dict[str, Any]]) -> int:
    count = 0
    for row in rows:
        _upsert_by_fields(db, Skill, row, ("esco_skill_code", "onet_skill_code"))
        count += 1
    db.commit()
    return count


def load_occupation_skills(db: Session, rows: list[dict[str, Any]]) -> int:
    count = 0
    for row in rows:
        _upsert_by_fields(
            db, OccupationSkill, row, ("occupation_id", "skill_id")
        )
        count += 1
    db.commit()
    return count


def load_skill_aliases(db: Session, rows: list[dict[str, Any]]) -> int:
    count = 0
    for row in rows:
        _upsert_by_fields(
            db, SkillAlias, row, ("skill_id", "alias", "locale")
        )
        count += 1
    db.commit()
    return count


def load_qualifications(db: Session, rows: list[dict[str, Any]]) -> int:
    count = 0
    for row in rows:
        _upsert_by_fields(db, Qualification, row, ("isced_code",))
        count += 1
    db.commit()
    return count


def load_labour_market_indicators(db: Session, rows: list[dict[str, Any]]) -> int:
    count = 0
    for row in rows:
        _upsert_by_fields(
            db,
            LabourMarketIndicator,
            row,
            ("country_code", "indicator_name", "year"),
        )
        count += 1
    db.commit()
    return count


def load_occupation_country_mappings(db: Session, rows: list[dict[str, Any]]) -> int:
    count = 0
    for row in rows:
        _upsert_by_fields(
            db, OccupationCountryMapping, row, ("occupation_id", "country_code")
        )
        count += 1
    db.commit()
    return count


# Source name -> loader function.  Each source may populate several tables.
SOURCE_LOADERS: dict[str, list[tuple[str, Callable[[Session, list[dict[str, Any]]], int]]]] = {
    "isco-08": [("occupations", load_occupations)],
    "esco": [
        ("skills", load_skills),
        ("occupation_skills", load_occupation_skills),
        ("skill_aliases", load_skill_aliases),
    ],
    "onet": [
        ("occupations", load_occupations),
        ("skills", load_skills),
        ("qualifications", load_qualifications),
    ],
    "isced": [("qualifications", load_qualifications)],
    "ilostat": [("labour_market_indicators", load_labour_market_indicators)],
    "worldbank-gjid": [("labour_market_indicators", load_labour_market_indicators)],
}

LOADER_BY_TABLE: dict[str, Callable[[Session, list[dict[str, Any]]], int]] = {
    "occupations": load_occupations,
    "skills": load_skills,
    "occupation_skills": load_occupation_skills,
    "skill_aliases": load_skill_aliases,
    "qualifications": load_qualifications,
    "labour_market_indicators": load_labour_market_indicators,
    "occupation_country_mappings": load_occupation_country_mappings,
}

__all__ = [
    "LOADER_BY_TABLE",
    "SOURCE_LOADERS",
    "load_labour_market_indicators",
    "load_occupation_country_mappings",
    "load_occupation_skills",
    "load_occupations",
    "load_qualifications",
    "load_skill_aliases",
    "load_skills",
]
