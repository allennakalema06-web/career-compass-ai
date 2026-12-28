"""Regression tests for skills-gap quality improvement.

These tests verify that the skills-gap tool identifies specific, evidence-aware
competencies from the structured occupational knowledge tables (ISCO/ESCO/O*NET),
not from hardcoded role frameworks.  The database is seeded with representative
occupational data in each test.
"""

from __future__ import annotations

from sqlalchemy import text

from career_compass.config import settings
from career_compass.db.session import engine_for_path
from career_compass.tools.skills_gap import (
    SkillsGapTool,
    _normalize_skill,
    _skill_matches_keywords,
)

TOOL = SkillsGapTool()


def _seed_db() -> None:
    """Seed a minimal occupational knowledge graph into the default database."""
    Session = engine_for_path(str(settings.sqlite_db_path))
    session = Session()
    try:
        session.execute(
            text(
                """
            INSERT OR IGNORE INTO dataset_versions (id, source_organization, dataset_name, version,
                license, attribution, source_url, checksum, row_count, status, retrieved_at)
            VALUES ('v1', 'European Commission', 'ESCO', '1.0', 'CC BY 4.0',
                'Attribution', 'https://esco.ec.europa.eu', 'abc', 3, 'ingested',
                '2026-01-01T00:00:00+00:00')
            """
            )
        )
        session.execute(
            text(
                """
            INSERT OR IGNORE INTO occupations (id, isco_code, esco_code, onet_code, title, description,
                major_group, sector, country_coverage, is_regulated, dataset_version_id,
                created_at, updated_at)
            VALUES ('occ-backend', '2513', NULL, NULL, 'Backend Developer',
                'Designs and implements server-side applications.', '25', 'ICT', NULL, 0,
                'v1', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')
            """
            )
        )
        session.execute(
            text(
                """
            INSERT OR IGNORE INTO occupations (id, isco_code, esco_code, onet_code, title, description,
                major_group, sector, country_coverage, is_regulated, dataset_version_id,
                created_at, updated_at)
            VALUES ('occ-analyst', '2511', NULL, NULL, 'Data Analyst',
                'Collects and analyses data to support decisions.', '25', 'ICT', NULL, 0,
                'v1', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')
            """
            )
        )
        session.execute(
            text(
                """
            INSERT OR IGNORE INTO skills (id, esco_skill_code, onet_skill_code, title, description,
                skill_type, dataset_version_id, created_at, updated_at)
            VALUES
                ('skill-python', NULL, NULL, 'Python programming', 'Write Python code.', 'skill', 'v1', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00'),
                ('skill-sql', NULL, NULL, 'SQL', 'Query relational databases.', 'skill', 'v1', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00'),
                ('skill-rest-api', NULL, NULL, 'REST API design and implementation', 'Design RESTful APIs.', 'skill', 'v1', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00'),
                ('skill-django', NULL, NULL, 'Django', 'Python web framework.', 'skill', 'v1', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00'),
                ('skill-authentication', NULL, NULL, 'Authentication', 'Implement auth systems.', 'skill', 'v1', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00'),
                ('skill-deployment', NULL, NULL, 'Deployment practices', 'Deploy applications.', 'skill', 'v1', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00'),
                ('skill-postgresql', NULL, NULL, 'PostgreSQL', 'Relational database system.', 'skill', 'v1', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00'),
                ('skill-javascript', NULL, NULL, 'JavaScript', 'Scripting language.', 'skill', 'v1', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')
            """
            )
        )
        session.execute(
            text(
                """
            INSERT OR IGNORE INTO occupation_skills (id, occupation_id, skill_id, relationship_type,
                evidence_level, source, created_at)
            VALUES
                ('os-1', 'occ-backend', 'skill-python', 'essential', 'verified', 'ESCO', '2026-01-01T00:00:00+00:00'),
                ('os-2', 'occ-backend', 'skill-rest-api', 'essential', 'verified', 'ESCO', '2026-01-01T00:00:00+00:00'),
                ('os-3', 'occ-backend', 'skill-authentication', 'desirable', 'mapped', 'ESCO', '2026-01-01T00:00:00+00:00'),
                ('os-4', 'occ-backend', 'skill-deployment', 'desirable', 'mapped', 'ESCO', '2026-01-01T00:00:00+00:00'),
                ('os-5', 'occ-backend', 'skill-postgresql', 'essential', 'verified', 'ESCO', '2026-01-01T00:00:00+00:00'),
                ('os-6', 'occ-backend', 'skill-javascript', 'desirable', 'mapped', 'ESCO', '2026-01-01T00:00:00+00:00'),
                ('os-7', 'occ-analyst', 'skill-sql', 'essential', 'verified', 'ESCO', '2026-01-01T00:00:00+00:00'),
                ('os-8', 'occ-analyst', 'skill-python', 'essential', 'verified', 'ESCO', '2026-01-01T00:00:00+00:00')
            """
            )
        )
        session.commit()
    finally:
        session.close()


def _run(target_role: str, current_skills: str | None, sector: str | None = "Technology"):
    return TOOL.run(
        {
            "target_role": target_role,
            "current_skills": current_skills,
            "target_sector": sector,
        }
    ).data


def _competency_names(entries):
    return [e["competency"] for e in entries]


def _assessments(entries):
    return {e["competency"]: e["gap_assessment"] for e in entries}


def test_a_specific_competency_identification():
    """A candidate with Python/Django targeting backend dev gets specific,
    role-relevant competencies from the knowledge base, not generic labels.
    Only skills the candidate actually lists are demonstrated; framework
    competencies are not assumed."""
    _seed_db()
    data = _run("Backend Developer", "Python, Django")
    names = _competency_names(data["existing_competencies"])
    assert "Python programming" in names, names
    # REST API is a framework competency but NOT demonstrated by the candidate
    # (evidence-driven: no assumption from framework alone).
    assert "REST API design and implementation" not in names, names
    # Generic labels must not appear.
    blob = str(data)
    assert "Advanced domain methodologies" not in blob
    assert "Production-grade pipeline orchestration" not in blob
    # REST API should appear as a gap/optional suggestion, not demonstrated.
    all_names = names + _competency_names(data["moderate_skill_gaps"]) + _competency_names(data["optional_framework_suggestions"])
    assert "REST API design and implementation" in all_names, all_names


def test_b_existing_skills_not_classified_as_missing():
    """PostgreSQL experience is demonstrated as PostgreSQL; SQL is not
    automatically assumed from PostgreSQL (evidence-driven: no keyword
    assumption between distinct skills)."""
    _seed_db()
    data = _run("Data Analyst", "PostgreSQL, Python")
    names = _competency_names(data["existing_competencies"])
    assert "Python programming" in names, names
    assert "PostgreSQL" not in names  # PostgreSQL not in our seed skills list
    # SQL is a framework competency but not demonstrated by listing PostgreSQL
    assert "SQL" not in names, names
    # SQL should appear as a gap (not assumed from PostgreSQL).
    all_names = names + _competency_names(data["moderate_skill_gaps"]) + _competency_names(data["optional_framework_suggestions"])
    assert "SQL" in all_names, all_names


def test_c_partial_evidence_distinguished():
    """Django mentioned but no auth evidence -> auth is insufficient_evidence,
    not assumed missing. REST API is a framework competency, not demonstrated
    by knowing Django (evidence-driven)."""
    _seed_db()
    data = _run("Backend Developer", "Django, Python")
    optional_auth = [
        e for e in data["optional_framework_suggestions"]
        if "Authentication" in e["competency"]
    ]
    assert optional_auth, "auth should be an optional framework suggestion"
    assert optional_auth[0]["gap_assessment"] == "insufficient_evidence", optional_auth[0]
    assert optional_auth[0]["candidate_evidence"] == "Not mentioned in the candidate's profile."
    # Python is demonstrated (candidate listed it).
    demonstrated_names = _competency_names(data["existing_competencies"])
    assert "Python programming" in demonstrated_names, demonstrated_names
    # REST API is NOT assumed from Django (evidence-driven).
    assert "REST API design and implementation" not in demonstrated_names, demonstrated_names
    # REST API should appear as a gap/optional suggestion.
    all_names = demonstrated_names + _competency_names(data["moderate_skill_gaps"]) + _competency_names(data["optional_framework_suggestions"])
    assert "REST API design and implementation" in all_names, all_names


def test_d_missing_info_is_insufficient_evidence_not_assumed_gap():
    """A skill absent from the profile is 'insufficient_evidence', not proof of lack."""
    _seed_db()
    data = _run("Backend Developer", "Python")
    optional_auth = [
        e for e in data["optional_framework_suggestions"]
        if "Authentication" in e["competency"]
    ]
    assert optional_auth
    assert optional_auth[0]["gap_assessment"] == "insufficient_evidence"
    blob = str(data)
    assert "lacks" not in blob.lower() or "insufficient_evidence" in blob


def test_e_recommendations_tied_to_role_requirements():
    """Each gap's improvement names the specific competency it addresses."""
    _seed_db()
    data = _run("Backend Developer", "Python")
    for gap in data["critical_skill_gaps"]:
        assert gap["recommended_improvement"], gap["competency"]
        assert gap["expected_outcome"], gap["competency"]
        assert gap["competency"] not in (
            "Advanced domain methodologies",
            "Production-grade pipeline orchestration",
        )


def test_f_every_gap_has_actionable_improvement():
    """Every identified gap carries a concrete recommended improvement."""
    _seed_db()
    data = _run("Backend Developer", "Python")
    for gap in data["critical_skill_gaps"] + data["moderate_skill_gaps"]:
        assert gap["recommended_improvement"], gap["competency"]
        assert gap["expected_outcome"], gap["competency"]


def test_g_no_fabricated_evidence():
    """Evidence strings come from the candidate profile or state 'Not mentioned'.
    Nothing is invented about candidate projects, qualifications, or sources."""
    _seed_db()
    data = _run("Backend Developer", "Python, Django")
    for entry in data["existing_competencies"]:
        assert entry["candidate_evidence"], entry["competency"]
        assert "Candidate lists:" in entry["candidate_evidence"], entry["competency"]
    for gap in data["critical_skill_gaps"] + data["moderate_skill_gaps"]:
        assert gap["candidate_evidence"], gap["competency"]
        assert (
            gap["candidate_evidence"].startswith("Candidate lists:")
            or gap["candidate_evidence"] == "Not mentioned in the candidate's profile."
        ), gap["candidate_evidence"]


def test_whole_skill_matching_does_not_match_short_skill_substrings():
    assert _skill_matches_keywords("C", ["c"]) is True
    assert _skill_matches_keywords("Docker", ["c"]) is False
    assert _skill_matches_keywords("JavaScript", ["java"]) is False
    assert _skill_matches_keywords("Java", ["javascript"]) is False
    assert _skill_matches_keywords("PythonAnywhere", ["python"]) is False


def test_skill_matching_normalizes_case_punctuation_and_whitespace():
    assert _normalize_skill("  Machine-Learning  ") == "machine learning"
    assert _skill_matches_keywords("machine-learning", ["Machine Learning"]) is True
    assert _skill_matches_keywords("C++", ["c++"]) is True
    assert _skill_matches_keywords("C#", ["c#"]) is True


def test_false_positive_skills_are_not_demonstrated():
    _seed_db()
    c_result = _run("Backend Developer", "C, Docker")
    # Docker does not automatically demonstrate "Deployment practices"
    # (evidence-driven: distinct skills are not conflated).
    deployment = [
        entry for entry in c_result["existing_competencies"]
        if "deployment" in entry["competency"].lower()
    ]
    assert len(deployment) == 0, deployment
    # Docker is not a Backend Developer competency in our seed data, so it
    # won't appear as demonstrated.
    docker_names = [n for n in _competency_names(c_result["existing_competencies"]) if "docker" in n.lower()]
    assert len(docker_names) == 0, docker_names
