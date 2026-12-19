"""Skills Gap Analyzer tool.

Compares a candidate's demonstrated evidence against validated role
competencies and job requirements. It never invents candidate strengths or
framework requirements: unsupported items are reported as insufficient evidence,
while explicit job requirements remain actionable gaps.
"""

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from career_compass.tools.base import CareerTool, ToolResult

ROLE_ALIASES: dict[str, str] = {
    "nurse": "Registered Nurse",
    "registered nurse": "Registered Nurse",
    "rn": "Registered Nurse",
    "staff nurse": "Registered Nurse",
    "nursing": "Registered Nurse",
    "teacher": "Teacher",
    "educator": "Teacher",
    "classroom teacher": "Teacher",
    "software engineer": "Software Engineer",
    "backend developer": "Backend Developer",
    "backend engineer": "Backend Developer",
    "back-end developer": "Backend Developer",
    "full stack developer": "Full Stack Developer",
    "full-stack developer": "Full Stack Developer",
    "frontend developer": "Frontend Developer",
    "front-end developer": "Frontend Developer",
    "data analyst": "Data Analyst",
    "data scientist": "Data Scientist",
    "product manager": "Product Manager",
}

# Only genuinely interchangeable terms are canonical aliases. Related but
# different competencies (e.g. PostgreSQL and SQL) stay distinct; keyword
# evidence may still connect them without claiming they are the same skill.
_SKILL_ALIASES: dict[str, str] = {
    "js": "javascript",
    "javascript es6": "javascript",
    "java script": "javascript",
    "ts": "typescript",
    "py": "python",
    "python3": "python",
    "postgres": "postgresql",
    "rest api": "rest apis",
    "restful api": "rest apis",
    "restful apis": "rest apis",
    "api development": "rest apis",
    "git version control": "git",
    "gcp": "google cloud platform",
    "google cloud": "google cloud platform",
    "amazon web services": "aws",
    "ml": "machine learning",
    "structured query language": "sql",
    "health assessment": "patient assessment",
    "rns": "registered nurse",
    "nursing documentation": "clinical documentation",
    "edtech tools": "educational technology",
    "react.js": "react",
    "reactjs": "react",
    "nodejs": "node.js",
    "docker containers": "docker",
    "containerization": "docker",
    "ci/cd pipelines": "ci/cd",
    "continuous integration": "ci/cd",
    "continuous delivery": "ci/cd",
    "aws lambda": "aws",
    "pandas library": "pandas",
    "numpy library": "numpy",
    "powerbi": "power bi",
    "ms excel": "microsoft excel",
    "excel": "microsoft excel",
    "stakeholder management": "stakeholder communication",
    "stakeholder engagement": "stakeholder communication",
    "requirements gathering": "requirements analysis",
    "requirements elicitation": "requirements analysis",
    "product roadmap": "product strategy",
    "roadmapping": "product strategy",
}

_MULTIWORD_SKILLS = (
    "registered nurse",
    "patient assessment",
    "patient care",
    "clinical documentation",
    "medication administration",
    "wound care",
    "vital signs",
    "infection control",
    "care planning",
    "emergency response",
    "nursing ethics",
    "classroom management",
    "lesson planning",
    "curriculum design",
    "educational technology",
    "differentiated instruction",
    "inclusive education",
    "parent communication",
    "rest apis",
    "api design",
    "unit testing",
    "integration testing",
    "code review",
    "system design",
    "software architecture",
    "version control",
    "google cloud platform",
    "machine learning",
    "data visualization",
    "statistical analysis",
    "data cleaning",
    "data modeling",
    "data pipelines",
    "predictive modeling",
    "product strategy",
    "product discovery",
    "requirements analysis",
    "stakeholder communication",
    "competitive analysis",
    "user research",
    "cross-functional collaboration",
    "project management",
    "risk management",
    "quality assurance",
    "technical writing",
    "problem solving",
    "analytical thinking",
    "critical thinking",
    "attention to detail",
    "time management",
)

NOT_MENTIONED = "Not mentioned in the candidate's profile."


def _improvement(name: str) -> str:
    return f"Build documented, role-specific evidence for {name}."


def _outcome(name: str) -> str:
    return f"Demonstrate {name} with a concrete, reviewable example."


_ROLE_FRAMEWORKS: dict[str, dict[str, Any]] = {
    "Registered Nurse": {
        "competencies": [
            ("Patient assessment", "essential", "patient|assessment|vital|clinical"),
            ("Medication administration", "essential", "medication|drug|pharmac|dose"),
            ("Clinical documentation", "essential", "documentation|chart|record|note"),
            ("Patient care", "essential", "patient|care|bedside|nursing"),
            ("Infection control", "essential", "infection|steril|hygiene|precautions"),
            ("Care planning", "essential", "care plan|plan of care|treatment plan"),
            ("Emergency response", "desirable", "emergency|critical|icu|resuscitat|rapid response"),
            ("Vital signs", "desirable", "vital|blood pressure|temperature|pulse"),
            ("Wound care", "desirable", "wound|dressing|ulcer"),
            ("Nursing ethics", "desirable", "ethic|confidential|consent|professionalism"),
        ]
    },
    "Teacher": {
        "competencies": [
            ("Lesson planning", "essential", "lesson|teach|instruct|curricul"),
            ("Classroom management", "essential", "classroom|discipline|behavior|student"),
            ("Curriculum design", "essential", "curricul|syllabus|course design"),
            ("Student assessment", "essential", "assess|grading|evaluat|test"),
            ("Educational technology", "essential", "edtech|educational technology|digital tool|lms"),
            ("Differentiated instruction", "desirable", "differentiat|individual|adapt|special need"),
            ("Inclusive education", "desirable", "inclus|equity|accessib|diverse"),
            ("Parent communication", "desirable", "parent|family|guardian|communication"),
        ]
    },
    "Software Engineer": {
        "competencies": [
            ("Programming", "essential", "program|python|javascript|typescript|java|golang|rust"),
            ("REST API design and implementation", "essential", "api|rest|graphql|endpoint|microservice|django|flask|fastapi"),
            ("Testing", "essential", "test|pytest|jest|unit test|integration test|tdd"),
            ("Git", "essential", "git|github|gitlab|version control"),
            ("Authentication", "desirable", "auth|oauth|jwt|login|security"),
            ("System design", "desirable", "system design|architect|scalab|distributed"),
            ("Cloud platforms", "desirable", "aws|azure|gcp|google cloud|cloud"),
            ("CI/CD", "desirable", "ci/cd|jenkins|github action|pipeline|deployment"),
            ("Deployment practices", "desirable", "docker|container|kubernetes|deploy"),
        ]
    },
    "Backend Developer": {
        "competencies": [
            ("Python", "essential", "python|py"),
            ("SQL", "essential", "sql|postgres|mysql|database|oracle"),
            ("REST API design and implementation", "essential", "api|rest|graphql|endpoint|microservice|django|flask|fastapi"),
            ("Testing", "essential", "test|pytest|unit test|integration test|tdd"),
            ("Git", "essential", "git|github|gitlab|version control"),
            ("Authentication", "desirable", "auth|oauth|jwt|login|security"),
            ("System design", "desirable", "system design|architect|scalab|distributed"),
            ("Cloud platforms", "desirable", "aws|azure|gcp|google cloud|cloud"),
            ("Docker", "desirable", "docker|container|kubernetes"),
            ("Deployment practices", "desirable", "docker|container|kubernetes|deploy"),
        ]
    },
    "Frontend Developer": {
        "competencies": [
            ("JavaScript", "desirable", "javascript|js|es6"),
            ("TypeScript", "desirable", "typescript|ts"),
            ("React", "essential", "react"),
            ("HTML/CSS", "essential", "html|css|tailwind|sass|bootstrap"),
            ("Testing", "desirable", "test|jest|vitest|playwright|unit test"),
            ("Accessibility", "desirable", "accessib|wcag|aria|inclusive"),
            ("REST API design and implementation", "desirable", "api|rest|graphql|endpoint|fetch"),
            ("Git", "desirable", "git|github|gitlab|version control"),
        ]
    },
    "Full Stack Developer": {
        "competencies": [
            ("JavaScript", "essential", "javascript|js"),
            ("TypeScript", "essential", "typescript|ts"),
            ("React", "essential", "react"),
            ("Python", "essential", "python|py"),
            ("SQL", "essential", "sql|postgres|mysql|database"),
            ("REST API design and implementation", "essential", "api|rest|graphql|endpoint"),
            ("Testing", "desirable", "test|pytest|jest|unit test"),
            ("Cloud platforms", "desirable", "aws|azure|gcp|google cloud|cloud"),
            ("Docker", "desirable", "docker|container|kubernetes"),
            ("Git", "essential", "git|github|gitlab|version control"),
        ]
    },
    "Data Analyst": {
        "competencies": [
            ("SQL", "essential", "sql|postgres|mysql|query|database"),
            ("Python", "essential", "python|py|pandas|numpy"),
            ("Data visualization", "essential", "visual|chart|dashboard|tableau|power bi|matplotlib"),
            ("Statistical analysis", "essential", "statistic|regression|hypothesis|analytics"),
            ("Microsoft Excel", "desirable", "excel|spreadsheet|pivot"),
            ("Data cleaning", "desirable", "clean|preprocess|etl|quality"),
            ("Business communication", "desirable", "stakeholder|present|report|communicat"),
        ]
    },
    "Data Scientist": {
        "competencies": [
            ("Python", "essential", "python|py|pandas|numpy"),
            ("Machine learning", "essential", "machine learning|ml|scikit|tensorflow|pytorch|model"),
            ("Statistical analysis", "essential", "statistic|regression|hypothesis|probability"),
            ("SQL", "essential", "sql|postgres|mysql|query"),
            ("Data visualization", "desirable", "visual|chart|dashboard|matplotlib|seaborn"),
            ("Predictive modeling", "desirable", "predict|forecast|model"),
            ("Data pipelines", "desirable", "pipeline|etl|airflow|spark"),
            ("Cloud platforms", "desirable", "aws|azure|gcp|google cloud|cloud"),
        ]
    },
    "Product Manager": {
        "competencies": [
            ("Product strategy", "essential", "strategy|vision|roadmap|goal|okrs"),
            ("Requirements analysis", "essential", "requirements|user stor|prd|spec|backlog"),
            ("Stakeholder communication", "essential", "stakeholder|communicat|align|cross-functional"),
            ("User research", "essential", "user research|customer interview|discovery|usability"),
            ("Data analysis", "desirable", "analytics|metric|data|experiment|a/b test"),
            ("Prioritization", "desirable", "prioriti|ranking|trade-off|impact"),
            ("Go-to-market", "desirable", "go-to-market|launch|gtm|release"),
            ("Agile delivery", "desirable", "agile|scrum|sprint|kanban"),
        ]
    },
}


class SkillEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")

    competency: str
    requirement_level: str = "essential"
    gap_assessment: Literal["demonstrated", "partial", "insufficient_evidence"]
    candidate_evidence: str
    recommended_improvement: str = ""
    expected_outcome: str = ""


class SkillsGapInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    target_role: str = Field(..., min_length=1, max_length=256)
    current_skills: str | None = Field(None, max_length=4000)
    target_sector: str | None = Field(None, max_length=128)
    candidate_profile: str | None = Field(None, max_length=4000)
    candidate_experience: str | None = Field(None, max_length=4000)
    experience_level: str | None = Field(None, max_length=64)
    job_requirements: list[str] | None = Field(None, max_length=100)
    essential_requirements: list[str] | None = Field(None, max_length=100)
    desirable_requirements: list[str] | None = Field(None, max_length=100)
    required_skills: list[str] | None = Field(None, max_length=100)
    technical_skills: list[str] | None = Field(None, max_length=100)
    preferred_skills: list[str] | None = Field(None, max_length=100)
    job_title: str | None = Field(None, max_length=256)
    job_analysis: dict[str, Any] | None = None


class SkillsGapOutput(BaseModel):
    target_role: str
    existing_competencies: list[SkillEntry] = Field(default_factory=list)
    critical_skill_gaps: list[SkillEntry] = Field(default_factory=list)
    moderate_skill_gaps: list[SkillEntry] = Field(default_factory=list)
    optional_framework_suggestions: list[SkillEntry] = Field(default_factory=list)
    transferable_strengths: list[str] = Field(default_factory=list)
    estimated_time_to_bridge: str = "Not estimated"
    bridge_strategy: list[str] = Field(default_factory=list)
    summary: str = ""
    evidence_limitations: list[str] = Field(default_factory=list)


def canonical_skill(value: str) -> str:
    """Return a conservative canonical identity for alias deduplication."""
    normalized = re.sub(r"[^a-z0-9+#/]+", " ", str(value).lower()).strip()
    normalized = re.sub(r"\s+", " ", normalized)
    return _SKILL_ALIASES.get(normalized, normalized)


def _normalize_skill(value: str) -> str:
    """Backward-compatible helper: conservative skill normalization."""
    return canonical_skill(value)


def _keyword_tokens(keywords: str | list[str] | tuple[str, ...]) -> list[str]:
    if isinstance(keywords, (list, tuple)):
        text = " ".join(str(item) for item in keywords)
    else:
        text = str(keywords)
    text = re.sub(r"[^a-z0-9+#/]+", " ", text.lower())
    tokens: list[str] = []
    for token in text.split():
        if token in {"and", "the", "for", "with", "or"}:
            continue
        tokens.extend(_SKILL_ALIASES.get(token, token).split())
    return tokens


def _skill_matches_keywords(skill: str, keywords: str | list[str] | tuple[str, ...]) -> bool:
    """Match whole terms or complete phrases, without substring false positives."""
    tokens = set(re.findall(r"[a-z0-9+#/]+", canonical_skill(skill)))
    if not tokens:
        return False
    keyword_tokens = _keyword_tokens(keywords)
    if not keyword_tokens:
        return False
    if len(keyword_tokens) == 1:
        return keyword_tokens[0] in tokens
    return all(token in tokens for token in keyword_tokens)


def _role_framework(target_role: str, sector: str | None) -> dict[str, Any]:
    role = target_role.strip()
    canonical_role = ROLE_ALIASES.get(role.lower())
    if canonical_role:
        return _ROLE_FRAMEWORKS[canonical_role]
    lower = role.lower()
    for name, framework in _ROLE_FRAMEWORKS.items():
        if lower == name.lower() or name.lower() in lower:
            return framework
    if sector and sector.lower().strip() in {"software", "technology", "it", "engineering"}:
        return _ROLE_FRAMEWORKS["Software Engineer"]
    if sector and sector.lower().strip() in {"healthcare", "health", "nursing"}:
        return _ROLE_FRAMEWORKS["Registered Nurse"]
    if sector and sector.lower().strip() in {"education", "teaching"}:
        return _ROLE_FRAMEWORKS["Teacher"]
    return {"competencies": []}


def _split_profile(text: str | None) -> list[str]:
    if not text:
        return []
    parts = re.split(r"[\n,;•]+| and ", text, flags=re.IGNORECASE)
    result: list[str] = []
    for part in parts:
        cleaned = re.sub(r"\s+", " ", part).strip(" -\t.")
        if cleaned and len(cleaned) <= 200:
            result.append(cleaned)
    return result


def _has_keyword_evidence(claim: str, keywords: str) -> bool:
    claim_tokens = set(re.findall(r"[a-z0-9+#/]+", canonical_skill(claim)))
    return bool(claim_tokens & set(_keyword_tokens(keywords)))


def _assess_framework_competency(name: str, claim: str, keywords: str) -> tuple[str, str]:
    """Classify evidence for one framework competency conservatively."""
    listed = f"Candidate lists: {claim.lower()}"
    if canonical_skill(claim) == canonical_skill(name):
        return "demonstrated", listed
    if _has_keyword_evidence(claim, keywords):
        return "demonstrated", listed
    name_tokens = set(re.findall(r"[a-z0-9+#/]+", canonical_skill(name)))
    claim_tokens = set(re.findall(r"[a-z0-9+#/]+", canonical_skill(claim)))
    if claim_tokens & name_tokens:
        return "partial", listed
    return "insufficient_evidence", NOT_MENTIONED


def _assess_advert_requirement(
    requirement: str, claims: list[str], claim_keys: set[str]
) -> tuple[str, str]:
    req_key = canonical_skill(requirement)
    if req_key in claim_keys:
        return "demonstrated", f"Candidate lists: {requirement.lower()}"
    for claim in claims:
        claim_key = canonical_skill(claim)
        if req_key and claim_key and (req_key in claim_key or claim_key in req_key):
            return "demonstrated", f"Candidate lists: {claim.lower()}"
        if _skill_matches_keywords(claim, requirement):
            return "partial", f"Candidate lists: {claim.lower()}"
    return "insufficient_evidence", NOT_MENTIONED


def _with_recommendation(entry: SkillEntry) -> SkillEntry:
    if entry.gap_assessment != "demonstrated":
        entry.recommended_improvement = _improvement(entry.competency)
        entry.expected_outcome = _outcome(entry.competency)
    return entry


class SkillsGapTool(CareerTool):
    name: str = "analyze_skills_gap"
    description: str = (
        "Assesses demonstrated and missing skills against role competencies and "
        "validated job requirements, preserving the evidence for each finding."
    )
    args_schema: type[BaseModel] = SkillsGapInput

    def run(
        self,
        arguments: dict[str, Any],
        conversation_id: str | None = None,
        **_kwargs: Any,
    ) -> ToolResult:
        try:
            parsed = SkillsGapInput(**arguments)
        except Exception:  # noqa: BLE001
            return ToolResult(tool_name=self.name, success=False, error="Invalid skills-gap request.")

        role = parsed.target_role.strip()
        framework = _role_framework(role, parsed.target_sector)
        claims = _split_profile(parsed.current_skills)
        claims += _split_profile(parsed.candidate_profile)
        claims += _split_profile(parsed.candidate_experience)
        claim_keys = {canonical_skill(claim) for claim in claims}
        limitations: list[str] = []

        existing: list[SkillEntry] = []
        moderate: list[SkillEntry] = []
        optional: list[SkillEntry] = []
        advertised_gaps: list[SkillEntry] = []
        seen: set[str] = set()

        for name, level, keywords in framework.get("competencies", []):
            key = canonical_skill(name)
            if key in seen:
                continue
            seen.add(key)
            assessment, evidence = "insufficient_evidence", NOT_MENTIONED
            for claim in claims:
                claim_assessment, claim_evidence = _assess_framework_competency(name, claim, keywords)
                if claim_assessment == "demonstrated":
                    assessment, evidence = claim_assessment, claim_evidence
                    break
                if claim_assessment == "partial" and assessment != "demonstrated":
                    assessment, evidence = claim_assessment, claim_evidence
            entry = _with_recommendation(SkillEntry(
                competency=name,
                requirement_level=level,
                gap_assessment=assessment,
                candidate_evidence=evidence,
            ))
            if assessment == "demonstrated":
                existing.append(entry)
            elif assessment == "partial" and level == "essential":
                moderate.append(entry)
            else:
                optional.append(entry)
                if assessment == "insufficient_evidence":
                    limitations.append(f"Not mentioned in candidate evidence: {name}")

        # An explicit experience level is context, never a fabricated skill.
        if parsed.experience_level and not claims:
            limitations.append(
                f"Experience level '{parsed.experience_level}' was supplied without specific skill evidence."
            )

        requirements: list[str] = []
        for field in (
            "job_requirements",
            "essential_requirements",
            "required_skills",
            "technical_skills",
        ):
            for value in getattr(parsed, field) or []:
                item = str(value).strip()
                if item and item not in requirements:
                    requirements.append(item)
        if parsed.job_analysis:
            for field in ("essential_requirements", "required_skills", "technical_skills"):
                values = parsed.job_analysis.get(field)
                if isinstance(values, list):
                    for value in values:
                        item = str(value).strip()
                        if item and item not in requirements:
                            requirements.append(item)

        preferences: list[str] = []
        for field in ("desirable_requirements", "preferred_skills"):
            for value in getattr(parsed, field) or []:
                item = str(value).strip()
                if item and item not in preferences:
                    preferences.append(item)
        if parsed.job_analysis:
            for field in ("desirable_requirements", "preferred_skills"):
                values = parsed.job_analysis.get(field)
                if isinstance(values, list):
                    for value in values:
                        item = str(value).strip()
                        if item and item not in preferences:
                            preferences.append(item)

        for requirement in requirements:
            assessment, evidence = _assess_advert_requirement(requirement, claims, claim_keys)
            entry = _with_recommendation(SkillEntry(
                competency=requirement,
                requirement_level="essential",
                gap_assessment=assessment,
                candidate_evidence=evidence,
            ))
            key = canonical_skill(requirement)
            if assessment == "demonstrated":
                if key not in {canonical_skill(item.competency) for item in existing}:
                    existing.append(entry)
            elif assessment == "partial":
                if key not in {canonical_skill(item.competency) for item in moderate}:
                    moderate.append(entry)
            else:
                if key not in {canonical_skill(item.competency) for item in advertised_gaps}:
                    advertised_gaps.append(entry)
                limitations.append(f"Not mentioned in candidate evidence: {requirement}")

        # Explicit advertised requirements are role evidence. Unsupported ones
        # are genuine gaps, not optional framework suggestions.
        demonstrated_keys = {canonical_skill(item.competency) for item in existing}
        moderate_keys = {canonical_skill(item.competency) for item in moderate}
        for entry in advertised_gaps:
            key = canonical_skill(entry.competency)
            if key in demonstrated_keys or key in moderate_keys:
                continue
            moderate.append(entry)
            moderate_keys.add(key)

        deduped_existing: list[SkillEntry] = []
        existing_keys: set[str] = set()
        for entry in existing:
            key = canonical_skill(entry.competency)
            if key and key not in existing_keys:
                existing_keys.add(key)
                deduped_existing.append(entry)
        existing = deduped_existing

        # Preferred requirements are kept as optional context, never promoted
        # to critical gaps without validated evidence of a deficiency.
        for preference in preferences:
            key = canonical_skill(preference)
            if key in existing_keys or key in moderate_keys:
                continue
            if any(canonical_skill(item.competency) == key for item in optional):
                continue
            optional.append(_with_recommendation(SkillEntry(
                competency=preference,
                requirement_level="desirable",
                gap_assessment="insufficient_evidence",
                candidate_evidence=NOT_MENTIONED,
            )))

        if not framework.get("competencies") and not requirements and not claims:
            limitations.append(
                "No validated role framework was available and no candidate skills were supplied."
            )

        strengths = [entry.competency for entry in existing[:5]]
        gaps = moderate[:]
        summary_parts: list[str] = []
        if strengths:
            summary_parts.append("Demonstrated evidence exists for: " + ", ".join(strengths) + ".")
        if gaps:
            summary_parts.append(
                "Development is needed for: "
                + ", ".join(item.competency for item in gaps[:5])
                + "."
            )
        if not summary_parts:
            summary_parts.append(
                "No role-specific validated framework was available; provide candidate "
                "evidence or a job description for a more specific assessment."
            )
        if limitations:
            summary_parts.append("Evidence limitations: " + "; ".join(limitations[:5]))

        data = SkillsGapOutput(
            target_role=role,
            existing_competencies=existing,
            critical_skill_gaps=[],
            moderate_skill_gaps=gaps,
            optional_framework_suggestions=optional,
            transferable_strengths=strengths,
            estimated_time_to_bridge=(
                "1-2 months for focused gaps"
                if len(gaps) <= 3
                else "2-4 months for multiple role-specific gaps"
                if len(gaps) <= 7
                else "4-6 months for several role-specific gaps"
            ),
            bridge_strategy=[item.recommended_improvement for item in gaps[:8]],
            summary=" ".join(summary_parts),
            evidence_limitations=_unique_strings(limitations)[:20],
        )
        return ToolResult(tool_name=self.name, success=True, data=data.model_dump())


def _unique_strings(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result
