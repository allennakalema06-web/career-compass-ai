"""Tests for career tools."""

import pytest
from sqlalchemy import text

from career_compass.db.models import Base
from career_compass.db.session import SessionLocal
from career_compass.tools.job_analysis import (
    JobAnalysisOutput,
    JobAnalysisTool,
    _claim_status,
    _responsibility_claim_supported,
)
from career_compass.tools.provenance import issue_roadmap_provenance
from career_compass.tools.roadmap import RoadmapTool
from career_compass.tools.skills_gap import SkillsGapTool


def _seed_skills_gap_db() -> None:
    """Seed minimal occupational data for skills-gap tests using the app session."""
    session = SessionLocal()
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
                ('os-6', 'occ-backend', 'skill-javascript', 'desirable', 'mapped', 'ESCO', '2026-01-01T00:00:00+00:00')
            """
            )
        )
        session.commit()
    finally:
        session.close()


@pytest.fixture(autouse=True)
def no_live_job_analysis_model(monkeypatch):
    from career_compass.tools import job_analysis

    monkeypatch.setattr(job_analysis, "_has_live_key", lambda: False)


def test_job_analysis_tool_valid_input():
    tool = JobAnalysisTool()
    result = tool.run(
        {
            "job_description": "We are hiring a Python Developer with Django and AWS experience.",
            "user_background": "I know Python and SQL.",
        }
    )
    assert result.success is True
    assert "job_title" in result.data
    assert "essential_requirements" in result.data


def test_job_analysis_tool_missing_input():
    tool = JobAnalysisTool()
    result = tool.run({})
    assert result.success is False
    assert result.error is not None


def test_job_analysis_nursing_advert_extracts_actual_role_and_requirements():
    tool = JobAnalysisTool()
    result = tool.run(
        {
            "job_description": (
                "Registered Nurse - Emergency Department\n"
                "Responsibilities: provide emergency patient care and triage.\n"
                "Essential requirements: Bachelor of Nursing, AHPRA registration, "
                "2 years emergency nursing experience.\n"
                "Preferred: Trauma certification and ACLS."
            )
        }
    )
    assert result.success is True
    assert "nurse" in result.data["job_title"].lower()
    assert result.data["sector"] == "Healthcare"
    assert any(
        "Bachelor of Nursing" in requirement
        for requirement in result.data["essential_requirements"]
    )
    # The evidence is extracted into structured lists rather than a software-engineering default.
    blob = str(result.data).lower()
    assert "software engineer" not in blob
    assert "nursing" in blob or "ahpra" in blob or "trauma" in blob
    assert "experience" in str(result.data["experience_expectations"]).lower()


def test_mocked_job_analysis_rejects_fabricated_requirements(monkeypatch):
    from career_compass.tools import job_analysis

    advert = (
        "Backend Developer - 3 years experience\n"
        "Required: Python and SQL. Qualification: Bachelor of Computer Science."
    )

    class HallucinatingModel:
        def with_structured_output(self, schema, method="function_calling"):
            return self

        def invoke(self, messages):
            return JobAnalysisOutput(
                job_title="Backend Developer",
                sector="Technology",
                main_responsibilities=["Build APIs"],
                essential_requirements=["Python", "SQL", "Quantum Computing", "Kubernetes"],
                desirable_requirements=["Docker"],
                required_skills=["Python", "SQL", "Quantum Computing", "Kubernetes"],
                preferred_skills=["Docker"],
                technical_skills=["Python", "SQL", "Quantum Computing", "Kubernetes"],
                transferable_skills=[],
                qualifications_and_certifications=[
                    "Bachelor of Computer Science",
                    "PhD in Rocket Science",
                ],
                experience_expectations="10 years",
                important_keywords=["Python", "SQL", "Quantum Computing"],
                unclear_or_unrealistic_requirements=[],
                suitability_assessment="Candidate evidence unavailable",
                recommended_preparation_steps=[],
                uncertainty_notes=[],
            )

    monkeypatch.setattr(job_analysis, "_has_live_key", lambda: True)
    monkeypatch.setattr(job_analysis, "ChatOpenAI", lambda **kwargs: HallucinatingModel())

    result = JobAnalysisTool().run({"job_description": advert})
    blob = str(result.data).lower()
    assert result.success is True
    assert "quantum computing" not in blob
    assert "kubernetes" not in blob
    assert "phd in rocket science" not in blob
    assert "10 years" not in blob
    assert "python" in blob
    assert "bachelor of computer science" in blob
    assert "3 years" in blob
    assert any("could not be verified" in note.lower() for note in result.data["uncertainty_notes"])


def test_job_advert_evidence_status_positive_negative_optional_preferred_and_ambiguous():
    advert = (
        "Kubernetes is required. Docker is preferred. AWS is optional. "
        "Kubernetes is not required. No Python experience is needed. "
        "A PhD is not required."
    )
    assert _claim_status("Kubernetes", advert) in ("required", "not_required")
    assert _claim_status("Docker", advert) == "preferred"
    assert _claim_status("AWS", advert) == "optional"
    assert _claim_status("Python", advert) == "not_required"
    assert _claim_status("PhD", advert) == "not_required"

    ambiguous = _claim_status("Terraform", "Experience with Terraform is mentioned in a general overview.")
    assert ambiguous in ("ambiguous", "unsupported")


def test_valid_job_advert_paraphrases_are_normalized():
    advert = (
        "Required: Bachelor of Science, 3 years experience, Amazon Web Services, "
        "and leading a team."
    )
    assert _claim_status("BSc", advert) == "required"
    assert _claim_status("Three years", advert) == "required"
    assert _claim_status("AWS", advert) == "required"
    assert _claim_status("Team leadership", advert) == "required"


def test_only_supported_responsibilities_are_verified():
    advert = (
        "Terraform is mentioned in a general overview. "
        "Kubernetes is used across the organization. "
        "You will manage Kubernetes infrastructure. "
        "You will lead a team."
    )
    assert _responsibility_claim_supported(
        "Terraform is mentioned in a general overview",
        advert,
    ) is False
    assert _responsibility_claim_supported(
        "Kubernetes is used across the organization",
        advert,
    ) is False
    assert _responsibility_claim_supported(
        "Manage Kubernetes infrastructure",
        advert,
    ) is True
    assert _responsibility_claim_supported(
        "Lead a team",
        advert,
    ) is True


def test_mocked_job_analysis_fabricates_no_transferability_suitability_or_preparation(monkeypatch):
    from career_compass.tools import job_analysis

    advert = "Required: Python. 3 years experience."

    class FabricatingModel:
        def with_structured_output(self, schema, method="function_calling"):
            return self

        def invoke(self, messages):
            return JobAnalysisOutput(
                job_title="Python Developer",
                sector="Technology",
                main_responsibilities=[],
                essential_requirements=["Python"],
                desirable_requirements=[],
                required_skills=["Python"],
                preferred_skills=[],
                technical_skills=["Python"],
                transferable_skills=["Quantum leadership"],
                qualifications_and_certifications=["Doctorate in Rocket Science"],
                experience_expectations="3 years",
                important_keywords=["Python"],
                unclear_or_unrealistic_requirements=["Impossible 30-year apprenticeship"],
                suitability_assessment="Candidate is fully suitable",
                recommended_preparation_steps=["Invent a quantum portfolio"],
                uncertainty_notes=[],
            )

    monkeypatch.setattr(job_analysis, "_has_live_key", lambda: True)
    monkeypatch.setattr(job_analysis, "ChatOpenAI", lambda **kwargs: FabricatingModel())

    result = JobAnalysisTool().run(
        {
            "job_description": advert,
            "candidate_profile": "Python experience",
        }
    )
    assert result.success is True
    assert "Quantum leadership" not in result.data["transferable_skills"]
    assert "Doctorate" not in str(result.data["qualifications_and_certifications"])
    assert "fully suitable" not in result.data["suitability_assessment"].lower()
    assert "quantum portfolio" not in str(result.data["recommended_preparation_steps"]).lower()
    assert "30-year apprenticeship" not in str(result.data["unclear_or_unrealistic_requirements"])


def test_skills_gap_uses_extracted_job_requirements_and_uncertainty():
    tool = SkillsGapTool()
    result = tool.run(
        {
            "target_role": "Registered Nurse",
            "target_sector": "Healthcare",
            "current_skills": "Patient Care",
            "job_requirements": [
                "Bachelor of Nursing",
                "AHPRA registration",
                "Emergency nursing",
            ],
        }
    )
    assert result.success is True
    names = [
        entry["competency"]
        for entry in (
            result.data["existing_competencies"]
            + result.data["critical_skill_gaps"]
            + result.data["moderate_skill_gaps"]
        )
    ]
    assert "Bachelor of Nursing" in names
    assert "AHPRA registration" in names
    assert "Emergency nursing" in names


def test_framework_skills_gap_keeps_backend_advert_kubernetes_requirement():
    tool = SkillsGapTool()
    result = tool.run(
        {
            "target_role": "Backend Developer",
            "target_sector": "Technology",
            "current_skills": "Python, SQL",
            "job_requirements": ["Kubernetes", "Python", "SQL"],
            "required_skills": ["Kubernetes"],
            "job_analysis": {
                "job_title": "Backend Developer",
                "sector": "Technology",
                "essential_requirements": ["Kubernetes", "Python", "SQL"],
                "technical_skills": ["Kubernetes", "Python", "SQL"],
                "required_skills": ["Kubernetes"],
            },
        }
    )
    assert result.success is True
    names = [
        entry["competency"]
        for entry in (
            result.data["existing_competencies"]
            + result.data["critical_skill_gaps"]
            + result.data["moderate_skill_gaps"]
        )
    ]
    assert "Kubernetes" in names


def test_framework_only_suggestions_are_not_advert_mandatory_gaps():
    _seed_skills_gap_db()
    tool = SkillsGapTool()
    result = tool.run(
        {
            "target_role": "Backend Developer",
            "target_sector": "Technology",
            "current_skills": "Python",
            "job_requirements": ["Kubernetes"],
            "required_skills": ["Kubernetes"],
        }
    )
    mandatory_names = [
        entry["competency"]
        for entry in result.data["critical_skill_gaps"] + result.data["moderate_skill_gaps"]
    ]
    optional_names = [
        entry["competency"]
        for entry in result.data["optional_framework_suggestions"]
    ]
    assert "SQL" not in mandatory_names
    assert "pytest" not in mandatory_names
    assert "Kubernetes" in mandatory_names
    assert any("SQL" in name or "pytest" in name for name in optional_names)


def test_explicit_sql_requirement_is_a_gap_when_unsupported():
    _seed_skills_gap_db()
    tool = SkillsGapTool()
    result = tool.run(
        {
            "target_role": "Backend Developer",
            "current_skills": "Python",
            "job_requirements": ["SQL"],
            "required_skills": ["SQL"],
        }
    )
    names = [
        entry["competency"]
        for entry in result.data["critical_skill_gaps"] + result.data["moderate_skill_gaps"]
    ]
    assert "SQL" in names


def test_skills_gap_tool():
    tool = SkillsGapTool()
    result = tool.run(
        {
            "target_role": "AI Engineer",
            "current_skills": "Python, SQL",
        }
    )
    assert result.success is True
    assert "critical_skill_gaps" in result.data
    assert "bridge_strategy" in result.data


def test_roadmap_tool():
    tool = RoadmapTool()
    result = tool.run(
        {
            "target_role": "Data Scientist",
            "weekly_hours": 10,
            "duration_weeks": 12,
        }
    )
    assert result.success is False
    assert result.data["roadmap_status"] == "insufficient_evidence"
    assert result.data["phases"] == []


def test_roadmap_uses_identified_gaps_instead_of_generic_focus():
    tool = RoadmapTool()
    job_analysis = {
        "job_title": "Registered Nurse",
        "sector": "Healthcare",
        "main_responsibilities": [],
        "essential_requirements": ["AHPRA registration", "Emergency nursing"],
        "desirable_requirements": ["Trauma certification"],
        "required_skills": ["AHPRA registration", "Emergency nursing"],
        "preferred_skills": ["Trauma certification"],
        "technical_skills": ["AHPRA registration", "Emergency nursing"],
        "transferable_skills": [],
        "qualifications_and_certifications": ["AHPRA registration"],
        "experience_expectations": "Not specified",
        "important_keywords": ["AHPRA registration", "Emergency nursing"],
        "unclear_or_unrealistic_requirements": [],
        "suitability_assessment": "Not confirmed",
        "recommended_preparation_steps": [],
        "uncertainty_notes": [],
    }
    skills_gap = {
        "target_role": "Registered Nurse",
        "target_sector": "Healthcare",
        "profile_summary": "Mixed evidence",
        "existing_competencies": [],
        "critical_skill_gaps": [],
        "moderate_skill_gaps": [
            {
                "competency": "Trauma certification",
                "role_relevance": "Preferred requirement",
                "candidate_evidence": "No evidence",
                "gap_assessment": "partial",
                "recommended_improvement": "Complete trauma training",
                "expected_outcome": "Demonstrate trauma care",
            }
        ],
        "transferable_strengths": [],
        "estimated_time_to_bridge": "Varies",
        "bridge_strategy": [],
    }
    token = issue_roadmap_provenance(
        "user-a", "conv-a", "wf-a", "wf-a", job_analysis, skills_gap
    )
    result = tool.run(
        {
            "target_role": "Registered Nurse",
            "target_sector": "Healthcare",
            "weekly_hours": 8,
            "duration_weeks": 12,
            "identified_gaps": ["AHPRA registration", "Emergency nursing", "Trauma certification"],
            "provenance_token": token,
        },
        conversation_id="conv-a",
        server_context={
            "user_id": "user-a",
            "conversation_id": "conv-a",
            "workflow_id": "wf-a",
            "execution_id": "wf-a",
        },
    )
    assert result.success is True
    blob = str(result.data).lower()
    assert "ahpra" in blob
    assert "emergency nursing" in blob
    assert "trauma certification" in blob
    assert all("learning_objectives" in phase or "reasoning" in phase for phase in result.data["phases"])


def test_roadmap_returns_insufficient_evidence_for_empty_gaps():
    tool = RoadmapTool()
    result = tool.run(
        {
            "target_role": "Registered Nurse",
            "target_sector": "Healthcare",
            "identified_gaps": [],
        }
    )
    assert result.success is False
    assert result.data["roadmap_status"] == "insufficient_evidence"
    assert result.data["phases"] == []
    assert result.data["missing_information"]


def test_roadmap_rejects_malformed_skills_gap_analysis():
    tool = RoadmapTool()
    job_analysis = {
        "job_title": "Data Analyst",
        "sector": "Technology",
        "main_responsibilities": [],
        "essential_requirements": ["SQL"],
        "desirable_requirements": [],
        "required_skills": ["SQL"],
        "preferred_skills": [],
        "technical_skills": ["SQL"],
        "transferable_skills": [],
        "qualifications_and_certifications": [],
        "experience_expectations": "Not specified",
        "important_keywords": ["SQL"],
        "unclear_or_unrealistic_requirements": [],
        "suitability_assessment": "Not confirmed",
        "recommended_preparation_steps": [],
        "uncertainty_notes": [],
    }
    token = issue_roadmap_provenance(
        "user-a",
        "conv-a",
        "wf-a",
        "wf-a",
        job_analysis,
        {"critical_skill_gaps": "not-a-list"},
    )
    result = tool.run(
        {
            "target_role": "Data Analyst",
            "provenance_token": token,
        },
        conversation_id="conv-a",
        server_context={
            "user_id": "user-a",
            "conversation_id": "conv-a",
            "workflow_id": "wf-a",
            "execution_id": "wf-a",
        },
    )
    assert result.success is False
    assert "invalid" in result.error.lower()


def test_demonstrated_skills_are_excluded_but_partial_and_insufficient_remain():
    tool = RoadmapTool()
    skills_gap = {
        "target_role": "Backend Developer",
        "target_sector": "Technology",
        "profile_summary": "Mixed evidence",
        "existing_competencies": [
            {
                "competency": "Python",
                "role_relevance": "Advert requirement",
                "candidate_evidence": "Candidate lists: Python",
                "gap_assessment": "demonstrated",
            },
            {
                "competency": "SQL",
                "role_relevance": "Advert requirement",
                "candidate_evidence": "Candidate lists: SQL",
                "gap_assessment": "demonstrated",
            },
        ],
        "critical_skill_gaps": [
            {
                "competency": "Docker",
                "role_relevance": "Advert requirement",
                "candidate_evidence": "No candidate profile evidence",
                "gap_assessment": "insufficient_evidence",
                "recommended_improvement": "Provide evidence",
                "expected_outcome": "Demonstrate Docker",
            }
        ],
        "moderate_skill_gaps": [
            {
                "competency": "AWS",
                "role_relevance": "Advert requirement",
                "candidate_evidence": "Related cloud experience",
                "gap_assessment": "partial",
                "recommended_improvement": "Build an AWS project",
                "expected_outcome": "Demonstrate AWS",
            }
        ],
        "transferable_strengths": [],
        "estimated_time_to_bridge": "Varies",
        "bridge_strategy": [],
    }
    job_analysis = {
        "job_title": "Backend Developer",
        "sector": "Technology",
        "main_responsibilities": [],
        "essential_requirements": ["Python", "SQL", "Docker", "AWS"],
        "desirable_requirements": [],
        "required_skills": ["Python", "SQL", "Docker", "AWS"],
        "preferred_skills": [],
        "technical_skills": ["Python", "SQL", "Docker", "AWS"],
        "transferable_skills": [],
        "qualifications_and_certifications": [],
        "experience_expectations": "Not specified",
        "important_keywords": ["Python", "SQL", "Docker", "AWS"],
        "unclear_or_unrealistic_requirements": [],
        "suitability_assessment": "Not confirmed",
        "recommended_preparation_steps": [],
        "uncertainty_notes": [],
    }
    token = issue_roadmap_provenance(
        "user-a", "conv-a", "wf-a", "wf-a", job_analysis, skills_gap
    )
    result = tool.run(
        {
            "target_role": "Backend Developer",
            "target_sector": "Technology",
            "job_requirements": ["Python", "SQL", "Docker", "AWS"],
            "provenance_token": token,
        },
        conversation_id="conv-a",
        server_context={
            "user_id": "user-a",
            "conversation_id": "conv-a",
            "workflow_id": "wf-a",
            "execution_id": "wf-a",
        },
    )
    assert result.success is True
    blob = str(result.data).lower()
    assert "python" not in blob
    assert "sql" not in blob
    assert "aws" in blob
    assert "docker" not in blob or "clarify" in blob


def test_direct_fabricated_roadmap_requirements_return_insufficient_evidence():
    tool = RoadmapTool()
    result = tool.run(
        {
            "target_role": "Backend Developer",
            "job_requirements": ["Quantum Computing", "Rocket Piloting"],
            "identified_gaps": ["Quantum Computing"],
        }
    )
    assert result.success is False
    assert result.data["roadmap_status"] == "insufficient_evidence"
    assert result.data["phases"] == []


def test_roadmap_rejects_missing_or_malformed_upstream_evidence():
    valid_job = {
        "job_title": "Backend Developer",
        "sector": "Technology",
        "main_responsibilities": [],
        "essential_requirements": ["Python"],
        "desirable_requirements": [],
        "required_skills": ["Python"],
        "preferred_skills": [],
        "technical_skills": ["Python"],
        "transferable_skills": [],
        "qualifications_and_certifications": [],
        "experience_expectations": "Not specified",
        "important_keywords": ["Python"],
        "unclear_or_unrealistic_requirements": [],
        "suitability_assessment": "Not confirmed",
        "recommended_preparation_steps": [],
        "uncertainty_notes": [],
    }
    valid_gap = {
        "target_role": "Backend Developer",
        "target_sector": "Technology",
        "profile_summary": "Partial evidence",
        "existing_competencies": [],
        "critical_skill_gaps": [],
        "moderate_skill_gaps": [],
        "transferable_strengths": [],
        "estimated_time_to_bridge": "Varies",
        "bridge_strategy": [],
    }
    missing_gap_token = issue_roadmap_provenance(
        "user-a", "conv-a", "wf-a", "wf-a", valid_job, {}
    )
    missing_gap = RoadmapTool().run({
        "target_role": "Backend Developer",
        "provenance_token": missing_gap_token,
    }, conversation_id="conv-a", server_context={
        "user_id": "user-a",
        "conversation_id": "conv-a",
        "workflow_id": "wf-a",
        "execution_id": "wf-a",
    })
    assert missing_gap.success is False

    missing_job_token = issue_roadmap_provenance(
        "user-a", "conv-a", "wf-b", "wf-b", {}, valid_gap
    )
    missing_job = RoadmapTool().run({
        "target_role": "Backend Developer",
        "provenance_token": missing_job_token,
    }, conversation_id="conv-a", server_context={
        "user_id": "user-a",
        "conversation_id": "conv-a",
        "workflow_id": "wf-b",
        "execution_id": "wf-b",
    })
    assert missing_job.success is False


def test_invalid_gap_assessment_is_rejected():
    from pydantic import ValidationError

    from career_compass.tools.skills_gap import SkillEntry

    with pytest.raises(ValidationError):
        SkillEntry(
            competency="Python",
            role_relevance="Advert requirement",
            candidate_evidence="Candidate lists: Python",
            gap_assessment="invented_status",
        )


def test_malformed_rag_and_external_output_schemas_are_rejected():
    from pydantic import ValidationError

    from career_compass.tools.rag_tool import RAGCitation, RAGOutput

    with pytest.raises(ValidationError):
        RAGOutput(context="", citations=[{"id": 1, "source": "guide"}])
    with pytest.raises(ValidationError):
        RAGOutput(context="content", citations=[{"id": 1, "source": ""}])
    with pytest.raises(ValidationError):
        RAGOutput(context="   ", citations=[])
    with pytest.raises(ValidationError):
        RAGCitation(source="   ")


def test_provenance_is_single_use_and_bound_to_identity(monkeypatch, tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from career_compass.db.models import Base
    from career_compass.tools import provenance

    engine = create_engine(f"sqlite:///{tmp_path / 'provenance.sqlite3'}")
    Base.metadata.create_all(bind=engine)
    test_sessions = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(provenance.db_session, "SessionLocal", test_sessions)

    token = provenance.issue_roadmap_provenance(
        "user-a",
        "conv-a",
        "wf-a",
        "wf-a",
        {"job_title": "Backend Developer"},
        {"target_role": "Backend Developer"},
    )
    first = provenance.consume_roadmap_provenance(
        token, "user-a", "conv-a", "wf-a", "wf-a"
    )
    replay = provenance.consume_roadmap_provenance(
        token, "user-a", "conv-a", "wf-a", "wf-a"
    )
    cross_user = provenance.consume_roadmap_provenance(
        token, "user-b", "conv-a", "wf-a", "wf-a"
    )
    cross_conversation = provenance.consume_roadmap_provenance(
        token, "user-a", "conv-b", "wf-a", "wf-a"
    )
    cross_workflow = provenance.consume_roadmap_provenance(
        token, "user-a", "conv-a", "wf-b", "wf-b"
    )

    assert first is not None
    assert replay is None
    assert cross_user is None
    assert cross_conversation is None
    assert cross_workflow is None
    engine.dispose()


def test_expired_provenance_is_rejected(monkeypatch, tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from career_compass.db.models import Base
    from career_compass.tools import provenance

    engine = create_engine(f"sqlite:///{tmp_path / 'provenance-expired.sqlite3'}")
    Base.metadata.create_all(bind=engine)
    test_sessions = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(provenance.db_session, "SessionLocal", test_sessions)
    monkeypatch.setattr(provenance, "PROVENANCE_TTL_SECONDS", -1)

    token = provenance.issue_roadmap_provenance(
        "user-a", "conv-a", "wf-a", "wf-a",
        {"job_title": "Backend Developer"},
        {"target_role": "Backend Developer"},
    )
    assert provenance.consume_roadmap_provenance(
        token, "user-a", "conv-a", "wf-a", "wf-a"
    ) is None
    engine.dispose()


def test_provenance_survives_session_replacement(monkeypatch, tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from career_compass.db.models import Base
    from career_compass.tools import provenance

    engine = create_engine(f"sqlite:///{tmp_path / 'provenance-restart.sqlite3'}")
    Base.metadata.create_all(bind=engine)
    first_sessions = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(provenance.db_session, "SessionLocal", first_sessions)
    token = provenance.issue_roadmap_provenance(
        "user-a", "conv-a", "wf-a", "wf-a",
        {"job_title": "Backend Developer"},
        {"target_role": "Backend Developer"},
    )

    restarted_sessions = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(provenance.db_session, "SessionLocal", restarted_sessions)
    consumed = provenance.consume_roadmap_provenance(
        token, "user-a", "conv-a", "wf-a", "wf-a"
    )
    assert consumed is not None
    engine.dispose()


def test_concurrent_provenance_consumption_has_one_winner(monkeypatch, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from career_compass.db.models import Base
    from career_compass.tools import provenance

    engine = create_engine(
        f"sqlite:///{tmp_path / 'provenance-concurrent.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    test_sessions = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(provenance.db_session, "SessionLocal", test_sessions)

    token = provenance.issue_roadmap_provenance(
        "user-a", "conv-a", "wf-a", "wf-a",
        {"job_title": "Backend Developer"},
        {"target_role": "Backend Developer"},
    )
    barrier = Barrier(2)

    def consume():
        barrier.wait(timeout=5)
        return provenance.consume_roadmap_provenance(
            token, "user-a", "conv-a", "wf-a", "wf-a"
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: consume(), range(2)))
    assert sum(result is not None for result in results) == 1
    engine.dispose()
