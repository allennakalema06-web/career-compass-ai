"""Tests for the occupational grounding tool.

Uses fixture databases (no network, no external datasets).  Verifies:

* Empty tables return evidence_available=False with an honest note.
* Populated tables return grounded, source-attributed facts.
* Occupation classification, skills, demand and no-evidence paths.

The tool opens its own :func:`career_compass.tools.grounding_tool.SessionLocal`,
so tests monkeypatch it to point at the seeded temporary database.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from career_compass.db.session import engine_for_path
from career_compass.tools import grounding_tool
from career_compass.tools.grounding_tool import GroundingTool

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def db_session(tmp_path):
    db_path = tmp_path / "grounding-test.sqlite3"
    Session = engine_for_path(str(db_path))  # creates all tables
    sess = Session()
    _seed_empty(sess)
    yield sess


def _bind_session(sess) -> None:
    grounding_tool.SessionLocal = lambda: sess


def _seed_empty(sess) -> None:
    """Ensure tables exist but contain no occupational data."""
    sess.execute(
        text(
            """
            INSERT OR IGNORE INTO dataset_versions
                (id, source_organization, dataset_name, version, license,
                 attribution, source_url, checksum, row_count, status, retrieved_at)
            VALUES
                ('v1', 'Test Org', 'Test Dataset', '1.0', 'CC BY 4.0',
                 'Attribution', 'https://example.org', 'abc', 0, 'ingested',
                 '2026-01-01T00:00:00+00:00')
            """
        )
    )
    sess.commit()


def _seed_populated(sess) -> None:
    """Insert a small representative occupation + skill + demand fixture."""
    _seed_empty(sess)
    sess.execute(
        text(
            """
            INSERT INTO occupations
                (id, isco_code, esco_code, onet_code, title, description,
                 major_group, sector, country_coverage, is_regulated,
                 dataset_version_id, created_at, updated_at)
            VALUES
                ('occ-1', '2513', NULL, NULL,
                 'Software and applications developers',
                 'Design, develop and test software systems.',
                 '25', 'ICT', NULL, 0, 'v1', '2026-01-01T00:00:00+00:00',
                 '2026-01-01T00:00:00+00:00')
            """
        )
    )
    sess.execute(
        text(
            """
            INSERT INTO skills
                (id, esco_skill_code, onet_skill_code, title, description,
                 skill_type, dataset_version_id, created_at, updated_at)
            VALUES
                ('skill-1', NULL, NULL, 'Python programming', 'Write Python code.',
                 'skill', 'v1', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')
            """
        )
    )
    sess.execute(
        text(
            """
            INSERT INTO occupation_skills
                (id, occupation_id, skill_id, relationship_type, evidence_level,
                 source, created_at)
            VALUES
                ('os-1', 'occ-1', 'skill-1', 'essential', 'mapped', 'ESCO',
                 '2026-01-01T00:00:00+00:00')
            """
        )
    )
    sess.execute(
        text(
            """
            INSERT INTO labour_market_indicators
                (id, country_code, indicator_name, value, year, source,
                 dataset_version_id, created_at)
            VALUES
                ('lmi-1', 'DEU', 'employment_rate', 76.5, 2023, 'ILOSTAT',
                 'v1', '2026-01-01T00:00:00+00:00')
            """
        )
    )
    sess.commit()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_empty_tables_return_no_evidence(db_session):
    _bind_session(db_session)
    tool = GroundingTool()
    result = tool.run({"occupation_code": "2513"})
    assert result["success"] is True
    data = result["data"]
    assert data["evidence_available"] is False
    assert data["facts"] == []
    assert data["note"] is not None
    assert "No grounded occupational evidence" in data["note"]


def test_unknown_occupation_returns_no_evidence(db_session):
    _bind_session(db_session)
    tool = GroundingTool()
    result = tool.run({"occupation_code": "9999"})
    assert result["data"]["evidence_available"] is False


def test_populated_occupation_returns_grounded_facts(db_session):
    _bind_session(db_session)
    _seed_populated(db_session)
    tool = GroundingTool()
    result = tool.run({"occupation_code": "2513"})
    assert result["success"] is True
    data = result["data"]
    assert data["evidence_available"] is True
    assert len(data["facts"]) >= 1
    # Classification fact present.
    cats = {f["category"] for f in data["facts"]}
    assert "occupation" in cats
    # Every fact cites a source and has required fields.
    for fact in data["facts"]:
        assert fact["category"]
        assert fact["fact"]
        assert fact["evidence_type"]
        assert fact["source"]
        assert "code" in fact


def test_populated_skills_and_demand(db_session):
    _bind_session(db_session)
    _seed_populated(db_session)
    tool = GroundingTool()
    result = tool.run({"occupation_code": "2513", "country": "DEU"})
    assert result["data"]["evidence_available"] is True
    cats = {f["category"] for f in result["data"]["facts"]}
    assert "skills" in cats
    assert "demand" in cats
    demand_facts = [f for f in result["data"]["facts"] if f["category"] == "demand"]
    assert any("employment_rate" in f["fact"] for f in demand_facts)


def test_demand_requires_country(db_session):
    _bind_session(db_session)
    _seed_populated(db_session)
    tool = GroundingTool()
    # Demand facts should not be emitted without a country, but occupation fact
    # still comes through.
    result = tool.run({"occupation_code": "2513"})
    assert result["data"]["evidence_available"] is True
    cats = {f["category"] for f in result["data"]["facts"]}
    assert "demand" not in cats
    assert "occupation" in cats


def test_unknown_input_is_rejected(db_session):
    _bind_session(db_session)
    tool = GroundingTool()
    result = tool.run({})
    assert result["success"] is False
    assert "error" in result


def test_fact_fields_are_source_attributed(db_session):
    _bind_session(db_session)
    _seed_populated(db_session)
    tool = GroundingTool()
    result = tool.run({"occupation_code": "2513", "country": "DEU"})
    for fact in result["data"]["facts"]:
        assert fact["source"], f"Fact missing source: {fact}"
        assert fact["evidence_type"], f"Fact missing evidence_type: {fact}"
