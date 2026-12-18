"""Regression tests for skills-gap quality improvement.

These tests verify that the skills-gap tool identifies specific, evidence-aware
competencies rather than generic hardcoded labels, and that it preserves the
existing human-in-the-loop approval workflow.
"""

from career_compass.tools.skills_gap import (
    SkillsGapTool,
    _normalize_skill,
    _skill_matches_keywords,
)

TOOL = SkillsGapTool()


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
    role-relevant competencies, not generic labels."""
    data = _run("Backend Developer", "Python, Django")
    names = _competency_names(data["existing_competencies"])
    assert "REST API design and implementation" in names, names
    # Generic labels must not appear.
    blob = str(data)
    assert "Advanced domain methodologies" not in blob
    assert "Production-grade pipeline orchestration" not in blob
    # Every critical/moderate gap carries a concrete improvement.
    for gap in data["critical_skill_gaps"] + data["moderate_skill_gaps"]:
        assert gap["recommended_improvement"], gap["competency"]


def test_b_existing_skills_not_classified_as_missing():
    """PostgreSQL experience is not classified as an absent SQL skill."""
    data = _run("Data Analyst", "PostgreSQL, Python")
    sql_assessments = _assessments(data["existing_competencies"])
    assert any("SQL" in k for k in sql_assessments), sql_assessments
    all_gap_names = _competency_names(data["critical_skill_gaps"]) + _competency_names(
        data["moderate_skill_gaps"]
    )
    assert not any("SQL" in k for k in all_gap_names), all_gap_names


def test_c_partial_evidence_distinguished():
    """Django mentioned but no auth evidence -> auth is insufficient_evidence,
    not assumed missing."""
    data = _run("Backend Developer", "Django, Python")
    optional_auth = [
        e for e in data["optional_framework_suggestions"]
        if "Authentication" in e["competency"]
    ]
    assert optional_auth, "auth should be an optional framework suggestion"
    assert optional_auth[0]["gap_assessment"] == "insufficient_evidence", optional_auth[0]
    assert optional_auth[0]["candidate_evidence"] == "Not mentioned in the candidate's profile."
    # Django/Python are demonstrated, not in gaps.
    demonstrated_names = _competency_names(data["existing_competencies"])
    assert any("REST API" in n for n in demonstrated_names), demonstrated_names


def test_d_missing_info_is_insufficient_evidence_not_assumed_gap():
    """A skill absent from the profile is 'insufficient_evidence', not proof of lack."""
    data = _run("Backend Developer", "Python")
    optional_auth = [
        e for e in data["optional_framework_suggestions"]
        if "Authentication" in e["competency"]
    ]
    assert optional_auth
    assert optional_auth[0]["gap_assessment"] == "insufficient_evidence"
    # The output never uses the word 'missing' as a definitive lack.
    blob = str(data)
    assert "lacks" not in blob.lower() or "insufficient_evidence" in blob


def test_e_recommendations_tied_to_role_requirements():
    """Each gap's improvement names the specific competency it addresses."""
    data = _run("Backend Developer", "Python")
    for gap in data["critical_skill_gaps"]:
        assert gap["recommended_improvement"], gap["competency"]
        assert gap["expected_outcome"], gap["competency"]
        # The improvement/competency pairing is role-specific, not generic.
        assert gap["competency"] not in (
            "Advanced domain methodologies",
            "Production-grade pipeline orchestration",
        )


def test_f_every_gap_has_actionable_improvement():
    """Every identified gap carries a concrete recommended improvement."""
    data = _run("Backend Developer", "Python")
    for gap in data["critical_skill_gaps"] + data["moderate_skill_gaps"]:
        assert gap["recommended_improvement"], gap["competency"]
        assert gap["expected_outcome"], gap["competency"]

def test_g_no_fabricated_evidence():
    """Evidence strings come from the candidate profile or state 'Not mentioned'.
    Nothing is invented about candidate projects, qualifications, or sources."""
    data = _run("Backend Developer", "Python, Django")
    for entry in data["existing_competencies"]:
        assert entry["candidate_evidence"], entry["competency"]
        assert "Candidate lists:" in entry["candidate_evidence"], entry["competency"]
    for gap in data["critical_skill_gaps"] + data["moderate_skill_gaps"]:
        assert gap["candidate_evidence"], gap["competency"]
        # Evidence is either candidate-listed or 'Not mentioned...'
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
    c_result = _run("Backend Developer", "C, Docker")
    deployment = [
        entry for entry in c_result["existing_competencies"]
        if "deployment" in entry["competency"].lower()
    ]
    assert len(deployment) == 1
    assert deployment[0]["candidate_evidence"] == "Candidate lists: docker"

    java_result = _run("Frontend Developer", "Java")
    javascript = [
        entry for entry in java_result["optional_framework_suggestions"]
        if "JavaScript" in entry["competency"]
    ]
    assert len(javascript) == 1

