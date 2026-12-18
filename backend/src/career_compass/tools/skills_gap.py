"""Skills Gap Analysis tool.

Compares a user's current competencies against a target role and identifies
specific, evidence-aware skill gaps with actionable recommendations.

The tool never invents candidate capabilities. Every reported competency is
classified as:

* ``demonstrated``  - the candidate's profile mentions the skill or a close
  variant, so we treat it as shown.
* ``partial``       - the candidate has related experience but not the full
  competency.
* ``insufficient_evidence`` - the profile does not mention the area at all.
  This is never treated as proof that the candidate lacks the skill.

Gaps are drawn only from competencies the target role actually requires, so
recommendations stay role-relevant rather than a generic list of popular
technologies.
"""

import re
import unicodedata
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from career_compass.tools.base import CareerTool, ToolResult


class SkillEntry(BaseModel):
    """A single competency assessment for a candidate against a target role."""

    competency: str = Field(..., description="Specific skill or competency name")
    role_relevance: str = Field(..., description="Why this competency matters for the target role")
    candidate_evidence: str = Field(..., description="What supports the candidate's current ability")
    gap_assessment: Literal["demonstrated", "partial", "insufficient_evidence"] = Field(
        ...,
        description="demonstrated | partial | insufficient_evidence",
    )
    recommended_improvement: str | None = Field(
        None, description="Practical activity to develop the competency"
    )
    expected_outcome: str | None = Field(
        None, description="What the candidate can demonstrate after learning"
    )


class SkillsGapInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    target_role: str = Field(..., min_length=1, max_length=256, description="Target role to assess against")
    target_sector: str | None = Field(None, max_length=128, description="Optional sector hint")
    current_skills: str | None = Field(None, max_length=4000, description="Comma-separated current skills")
    candidate_experience: str | None = Field(None, max_length=4000)
    job_requirements: list[str] | None = Field(None, max_length=100)
    required_skills: list[str] | None = Field(None, max_length=100)
    preferred_skills: list[str] | None = Field(None, max_length=100)
    job_analysis: dict[str, Any] | None = None


class SkillsGapOutput(BaseModel):
    target_role: str
    target_sector: str
    profile_summary: str
    existing_competencies: list[SkillEntry]
    critical_skill_gaps: list[SkillEntry]
    moderate_skill_gaps: list[SkillEntry]
    transferable_strengths: list[str]
    estimated_time_to_bridge: str
    bridge_strategy: list[str]
    optional_framework_suggestions: list[SkillEntry] = Field(default_factory=list)


# Role -> required competencies. Each entry names a concrete competency the role
# needs, why it matters, the keywords used to detect candidate evidence, and a
# recommended improvement for candidates who have not demonstrated it.
_ROLE_COMPETENCIES: dict[str, list[dict[str, str]]] = {
    "backend developer": [
        {
            "competency": "REST API design and implementation",
            "role_relevance": "Backend roles center on building APIs that clients and frontend teams consume.",
            "keywords": ["rest", "restful", "api", "endpoint", "django rest", "flask rest", "fastapi", "api design"],
            "improvement": "Build a Django or FastAPI REST API with several endpoints, request validation, and documented responses.",
            "outcome": "Design, implement, and document REST endpoints that a client can call successfully.",
        },
        {
            "competency": "Database schema design and SQL",
            "role_relevance": "Persistent data storage and querying are core to most backend services.",
            "keywords": ["sql", "postgresql", "mysql", "sqlite", "database", "relational", "schema"],
            "improvement": "Design normalized database tables and write SQL queries with joins, aggregations, and indexes.",
            "outcome": "Model data relationships and query a relational database effectively.",
        },
        {
            "competency": "Automated testing with pytest",
            "role_relevance": "Test coverage prevents regressions and is expected in professional Python backends.",
            "keywords": ["pytest", "testing", "unit test", "unittest", "automated test", "test coverage"],
            "improvement": "Add pytest unit and integration tests for an existing API.",
            "outcome": "Write and run automated tests that verify API behavior and catch regressions.",
        },
        {
            "competency": "Authentication and authorization",
            "role_relevance": "Protecting endpoints and managing user identity is essential for secure backends.",
            "keywords": ["auth", "oauth", "jwt", "login", "authentication", "authorization", "permissions"],
            "improvement": "Add token-based authentication and role-based access control to an API.",
            "outcome": "Secure API endpoints so only authorized users can access or modify data.",
        },
        {
            "competency": "Error handling and API validation",
            "role_relevance": "Robust APIs return clear errors and validate incoming requests.",
            "keywords": ["error handling", "exception", "validation", "pydantic", "logging", "monitoring", "debugging"],
            "improvement": "Implement structured error handling and input validation across API endpoints.",
            "outcome": "Return consistent error responses and reject invalid input with clear messages.",
        },
        {
            "competency": "Application deployment and environment configuration",
            "role_relevance": "Backend code must run reliably beyond a developer's laptop.",
            "keywords": ["docker", "container", "deploy", "aws", "azure", "gcp", "cloud", "ci/cd", "environment"],
            "improvement": "Containerize an app with Docker and deploy it to a cloud platform or CI/CD pipeline.",
            "outcome": "Run the application in a container and deploy it to a hosted environment.",
        },
        {
            "competency": "Git collaboration and pull-request workflows",
            "role_relevance": "Team backend development relies on version control and code review.",
            "keywords": ["git", "github", "gitlab", "version control", "pull request", "code review"],
            "improvement": "Work on a feature branch, open a pull request, and incorporate review feedback.",
            "outcome": "Collaborate on shared code using branches, commits, and pull requests.",
        },
    ],
    "data analyst": [
        {
            "competency": "SQL and relational database querying",
            "role_relevance": "Analysts spend most of their time extracting and shaping data with SQL.",
            "keywords": ["sql", "postgresql", "mysql", "sqlite", "database", "relational", "query"],
            "improvement": "Write SQL queries with joins, aggregations, and window functions against a real dataset.",
            "outcome": "Extract, filter, and summarize data from relational databases.",
        },
        {
            "competency": "Data cleaning and preparation",
            "role_relevance": "Raw data is rarely analysis-ready; cleaning is a core analyst skill.",
            "keywords": ["pandas", "data cleaning", "data preparation", "etl", "data wrangling", "missing values"],
            "improvement": "Clean a messy dataset: handle missing values, fix types, and reshape for analysis.",
            "outcome": "Prepare analysis-ready datasets from inconsistent sources.",
        },
        {
            "competency": "Data visualization and communication",
            "role_relevance": "Analysts must translate findings into clear visuals for stakeholders.",
            "keywords": ["tableau", "power bi", "matplotlib", "seaborn", "visualization", "chart", "dashboard"],
            "improvement": "Build a dashboard or chart series that communicates a clear insight from data.",
            "outcome": "Create visualizations that support a business decision.",
        },
    ],
    "frontend developer": [
        {
            "competency": "Modern JavaScript/TypeScript",
            "role_relevance": "Frontend development is built on the JavaScript ecosystem.",
            "keywords": ["javascript", "typescript", "es6", "es2020", "node", "npm"],
            "improvement": "Build interactive UI components with modern JavaScript or TypeScript.",
            "outcome": "Write maintainable client-side code using modern language features.",
        },
        {
            "competency": "React component development",
            "role_relevance": "Component-based UI libraries are the dominant frontend paradigm.",
            "keywords": ["react", "vue", "angular", "frontend", "ui component", "jsx"],
            "improvement": "Create reusable React components with props, state, and event handling.",
            "outcome": "Build and compose reusable UI components.",
        },
    ],
}


def _normalize_role(role: str) -> str:
    return role.strip().lower()


def _competencies_for_role(role: str) -> list[dict[str, str]]:
    key = _normalize_role(role)
    for known, competencies in _ROLE_COMPETENCIES.items():
        if key == known or known in key or key in known:
            return competencies
    return []


def _normalize_skills(raw: str | None) -> list[str]:
    if not raw:
        return []
    normalized = []
    for skill in raw.replace(";", ",").split(","):
        skill = skill.strip()
        if skill:
            normalized.append(_normalize_skill(skill))
    return normalized


def _normalize_skill(skill: str) -> str:
    """Normalize case, Unicode, punctuation, and whitespace for exact matching."""
    text = unicodedata.normalize("NFKC", skill).casefold().strip()
    text = text.replace("&", " and ")
    text = text.replace("c++", "c plus plus")
    text = text.replace("c#", "c sharp")
    text = text.replace(".net", "dot net")
    text = re.sub(r"[-_/]+", " ", text)
    text = re.sub(r"[^\w+\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _skill_matches_keywords(skill: str, keywords: list[str]) -> bool:
    candidate = _normalize_skill(skill)
    if not candidate:
        return False
    explicit_aliases = {
        "django": {"django rest"},
        "flask": {"flask rest"},
    }
    return any(
        candidate == _normalize_skill(keyword)
        or _normalize_skill(keyword) in explicit_aliases.get(candidate, set())
        for keyword in keywords
    )


def _partial_match(competency: str, candidate_skills: list[str]) -> str | None:
    """Return a candidate skill thematically related to the competency, if any."""
    normalized_competency = _normalize_skill(competency)
    for skill in candidate_skills:
        normalized_skill = _normalize_skill(skill)
        if not normalized_skill or len(normalized_skill) < 3:
            continue
        pattern = rf"(?<!\w){re.escape(normalized_skill)}(?!\w)"
        if re.search(pattern, normalized_competency):
            return skill
    return None


def _assess_competency(entry: dict[str, str], candidate_skills: list[str]) -> SkillEntry:
    competency = entry["competency"]
    keywords = entry["keywords"]

    matched_skills = [s for s in candidate_skills if _skill_matches_keywords(s, keywords)]

    if matched_skills:
        assessment = "demonstrated"
        evidence = f"Candidate lists: {', '.join(sorted(set(matched_skills)))}"
        improvement = None
        outcome = None
    else:
        related = _partial_match(competency, candidate_skills)
        if related:
            assessment = "partial"
            evidence = f"Candidate lists related skill: {related}"
            improvement = entry["improvement"]
            outcome = entry["outcome"]
        else:
            assessment = "insufficient_evidence"
            evidence = "Not mentioned in the candidate's profile."
            improvement = entry["improvement"]
            outcome = entry["outcome"]

    return SkillEntry(
        competency=competency,
        role_relevance=entry["role_relevance"],
        candidate_evidence=evidence,
        gap_assessment=assessment,
        recommended_improvement=improvement,
        expected_outcome=outcome,
    )


def _assess_advert_requirement(
    requirement: str,
    candidate_skills: list[str],
    *,
    preferred: bool = False,
) -> SkillEntry:
    normalized_requirement = _normalize_skill(requirement)
    matched = [
        skill for skill in candidate_skills
        if skill == normalized_requirement
    ]
    if matched:
        return SkillEntry(
            competency=requirement[:180],
            role_relevance=(
                "Explicitly listed as a preferred requirement."
                if preferred
                else "Explicitly listed as a required skill in the supplied job advert."
            ),
            candidate_evidence=f"Candidate lists: {', '.join(sorted(set(matched)))}",
            gap_assessment="demonstrated",
        )
    if candidate_skills:
        return SkillEntry(
            competency=requirement[:180],
            role_relevance=(
                "Explicitly listed as a preferred requirement."
                if preferred
                else "Explicitly listed as a required skill in the supplied job advert."
            ),
            candidate_evidence="Candidate profile does not contain direct evidence of this requirement.",
            gap_assessment="insufficient_evidence",
            recommended_improvement=f"Gather evidence or develop: {requirement[:160]}",
            expected_outcome=f"Demonstrate the required competency: {requirement[:160]}",
        )
    return SkillEntry(
        competency=requirement[:180],
        role_relevance=(
            "Explicitly listed as a preferred requirement."
            if preferred
            else "Explicitly listed as a required skill in the supplied job advert."
        ),
        candidate_evidence="No candidate profile or skills were provided.",
        gap_assessment="insufficient_evidence",
        recommended_improvement=f"Provide evidence or assess: {requirement[:160]}",
        expected_outcome=f"Demonstrate the requirement: {requirement[:160]}",
    )


class SkillsGapTool(CareerTool):
    name: str = "analyze_skills_gap"
    description: str = (
        "Assesses the gap between a user's current skills and a target role, "
        "returning specific, evidence-aware competency gaps and a bridge strategy."
    )
    args_schema: type[BaseModel] = SkillsGapInput

    def run(self, arguments: dict[str, Any], conversation_id: str | None = None) -> ToolResult:
        try:
            parsed = SkillsGapInput(**arguments)
        except Exception:  # noqa: BLE001
            return ToolResult(tool_name=self.name, success=False, error="Invalid skills gap request.")

        candidate_skills = _normalize_skills(parsed.current_skills)
        if parsed.candidate_experience:
            candidate_skills.extend(
                _normalize_skills(parsed.candidate_experience.replace("\n", ","))
            )
        candidate_skills = list(dict.fromkeys(candidate_skills))
        role = parsed.target_role.strip()
        sector = parsed.target_sector or "Technology"

        competencies = _competencies_for_role(role)
        if parsed.job_analysis:
            job_analysis = parsed.job_analysis
            role = str(job_analysis.get("job_title") or role).strip()
            sector = str(job_analysis.get("sector") or sector).strip()

        existing: list[SkillEntry] = []
        critical: list[SkillEntry] = []
        moderate: list[SkillEntry] = []
        optional_suggestions: list[SkillEntry] = []

        if competencies:
            for entry in competencies:
                assessed = _assess_competency(entry, candidate_skills)
                if assessed.gap_assessment == "demonstrated":
                    existing.append(assessed)
                elif assessed.gap_assessment == "partial":
                    optional_suggestions.append(assessed)
                else:
                    optional_suggestions.append(assessed)
        advert_requirements: list[str] = []
        if parsed.job_requirements:
            advert_requirements.extend(parsed.job_requirements)
        if parsed.required_skills:
            advert_requirements.extend(parsed.required_skills)
        if parsed.job_analysis:
            advert_requirements.extend(parsed.job_analysis.get("essential_requirements") or [])
            advert_requirements.extend(parsed.job_analysis.get("technical_skills") or [])
            advert_requirements.extend(parsed.job_analysis.get("required_skills") or [])

        preferred_requirements: list[str] = []
        if parsed.preferred_skills:
            preferred_requirements.extend(parsed.preferred_skills)
        if parsed.job_analysis:
            preferred_requirements.extend(parsed.job_analysis.get("desirable_requirements") or [])
            preferred_requirements.extend(parsed.job_analysis.get("preferred_skills") or [])

        framework_competencies = {
            _normalize_skill(item.competency)
            for item in existing + critical + moderate + optional_suggestions
        }
        for requirement in advert_requirements:
            requirement = str(requirement).strip()
            if not requirement:
                continue
            normalized = _normalize_skill(requirement)
            if not normalized or normalized in framework_competencies:
                continue
            framework_competencies.add(normalized)
            assessed = _assess_advert_requirement(requirement, candidate_skills)
            if assessed.gap_assessment == "demonstrated":
                existing.append(assessed)
            else:
                moderate.append(assessed)

        for requirement in preferred_requirements:
            requirement = str(requirement).strip()
            if not requirement:
                continue
            normalized = _normalize_skill(requirement)
            if not normalized or normalized in framework_competencies:
                continue
            framework_competencies.add(normalized)
            assessed = _assess_advert_requirement(requirement, candidate_skills, preferred=True)
            if assessed.gap_assessment == "demonstrated":
                existing.append(assessed)
            else:
                moderate.append(assessed)

        demonstrated = len(existing)
        total = demonstrated + len(critical) + len(moderate)
        if competencies:
            profile_summary = (
                f"The candidate demonstrates {demonstrated} of {total} framework and "
                f"advert-specific competencies for {role}; {len(critical)} areas lack "
                f"direct evidence and {len(moderate)} areas require verification or improvement."
            )
        elif advert_requirements or preferred_requirements:
            profile_summary = (
                f"The candidate profile has direct evidence for {demonstrated} of "
                f"{total} extracted requirements for {role}; "
                f"{len(critical)} lack any candidate evidence and {len(moderate)} "
                "require verification or improvement."
            )
        else:
            profile_summary = (
                f"No role-specific competency framework or extractable job requirements "
                f"are available for '{role}'. Skill gaps remain insufficient evidence "
                "rather than assumed deficiencies."
            )

        transferable_strengths = [s.title() for s in candidate_skills[:5]] or [
            "Analytical thinking",
            "Problem solving",
        ]

        data = SkillsGapOutput(
            target_role=role,
            target_sector=sector,
            profile_summary=profile_summary,
            existing_competencies=existing,
            critical_skill_gaps=critical,
            moderate_skill_gaps=moderate,
            transferable_strengths=transferable_strengths,
            estimated_time_to_bridge=(
                "3-5 months with 10-12 hours/week"
                if critical
                else "1-2 months to consolidate existing strengths"
            ),
            bridge_strategy=[
                "Build an end-to-end portfolio project in the target domain",
                "Complete targeted courses for each identified gap",
                "Contribute to open-source or freelance work to gain applied experience",
            ],
            optional_framework_suggestions=optional_suggestions,
        )
        return ToolResult(tool_name=self.name, success=True, data=data.model_dump())
