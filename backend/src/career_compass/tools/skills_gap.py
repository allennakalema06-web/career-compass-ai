"""Skills Gap Analyzer tool.

Compares a candidate's demonstrated evidence against validated role
competencies and job requirements. Role frameworks and skill relationships are
loaded from the structured occupational knowledge tables (populated by the
ingestion pipeline from ISCO-08, ESCO, O*NET, ISCED) rather than hardcoded
static data. It never invents candidate strengths or framework requirements:
unsupported items are reported as insufficient evidence, while explicit job
requirements remain actionable gaps.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from career_compass.db.session import SessionLocal
from career_compass.tools.base import CareerTool, ToolResult

NOT_MENTIONED = "Not mentioned in the candidate's profile."


def _improvement(name: str) -> str:
    return f"Build documented, role-specific evidence for {name}."


def _outcome(name: str) -> str:
    return f"Demonstrate {name} with a concrete, reviewable example."


def canonical_skill(value: str) -> str:
    """Return a conservative canonical identity for alias deduplication.

    Normalises whitespace and case but does not map aliases - alias resolution
    is handled by the skill_aliases table at query time.
    """
    normalized = re.sub(r"[^a-z0-9+#/]+", " ", str(value).lower()).strip()
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized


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
        tokens.append(token)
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


def _role_competencies(
    db, target_role: str, sector: str | None
) -> list[dict[str, Any]]:
    """Look up role competencies from the structured knowledge tables.

    Queries occupations -> occupation_skills -> skills to find the competencies
    associated with a role.  Falls back to an empty list when no structured
    data is available for the role (evidence-driven: no hardcoded fallback).
    """
    # Try exact ISCO code match first, then title match.
    rows = db.execute(
        text(
            """
            SELECT s.title AS competency,
                   os.relationship_type AS requirement_level,
                   os.evidence_level,
                   dv.source_organization AS source,
                   dv.version AS dataset_version
            FROM occupations o
            JOIN occupation_skills os ON os.occupation_id = o.id
            JOIN skills s ON s.id = os.skill_id
            LEFT JOIN dataset_versions dv ON dv.id = o.dataset_version_id
            WHERE (o.isco_code = :code OR lower(o.title) = lower(:role))
              AND (o.country_coverage IS NULL OR o.country_coverage = 'global')
            ORDER BY os.relationship_type, s.title
            """
        ),
        {"code": target_role, "role": target_role},
    ).mappings().all()

    if rows:
        return [dict(r) for r in rows]

    # Fallback: try sector-based title match.
    if sector:
        rows = db.execute(
            text(
                """
                SELECT s.title AS competency,
                       os.relationship_type AS requirement_level,
                       os.evidence_level,
                       dv.source_organization AS source,
                       dv.version AS dataset_version
                FROM occupations o
                JOIN occupation_skills os ON os.occupation_id = o.id
                JOIN skills s ON s.id = os.skill_id
                LEFT JOIN dataset_versions dv ON dv.id = o.dataset_version_id
                WHERE lower(o.title) = lower(:role)
                  AND (o.sector = :sector OR o.sector IS NULL)
                  AND (o.country_coverage IS NULL OR o.country_coverage = 'global')
                ORDER BY os.relationship_type, s.title
                """
            ),
            {"role": target_role, "sector": sector},
        ).mappings().all()
        if rows:
            return [dict(r) for r in rows]

    return []


def _resolve_skill_aliases(db, skill_names: list[str]) -> dict[str, str]:
    """Resolve skill aliases from the skill_aliases table.

    Returns a mapping from alias -> canonical skill title.
    """
    if not skill_names:
        return {}
    rows = db.execute(
        text(
            """
            SELECT sa.alias, s.title AS canonical_title
            FROM skill_aliases sa
            JOIN skills s ON s.id = sa.skill_id
            WHERE lower(sa.alias) = ANY(:aliases)
            """
        ),
        {"aliases": [n.lower() for n in skill_names]},
    ).mappings().all()
    return {r["alias"]: r["canonical_title"] for r in rows}


def _assess_framework_competency(
    name: str, claim: str, keywords: str
) -> tuple[str, str]:
    """Classify evidence for one framework competency conservatively."""
    if canonical_skill(claim) == canonical_skill(name):
        return "demonstrated", f"Candidate lists: {claim.lower()}"
    if _has_keyword_evidence(claim, keywords):
        return "demonstrated", f"Candidate lists: {claim.lower()}"
    name_tokens = set(re.findall(r"[a-z0-9+#/]+", canonical_skill(name)))
    claim_tokens = set(re.findall(r"[a-z0-9+#/]+", canonical_skill(claim)))
    if claim_tokens & name_tokens:
        return "partial", f"Candidate lists: {claim.lower()}"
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


def _unique_strings(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


class SkillsGapTool(CareerTool):
    name: str = "analyze_skills_gap"
    description: str = (
        "Assesses demonstrated and missing skills against role competencies and "
        "validated job requirements, preserving the evidence for each finding. "
        "Role competencies come from the structured occupational knowledge "
        "tables (ISCO/ESCO/O*NET), not from hardcoded role frameworks."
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
        claims = _split_profile(parsed.current_skills)
        claims += _split_profile(parsed.candidate_profile)
        claims += _split_profile(parsed.candidate_experience)
        claim_keys = {canonical_skill(claim) for claim in claims}
        limitations: list[str] = []

        # Load role competencies from structured knowledge tables (evidence-driven).
        # If the occupational database is not yet populated (empty/missing tables),
        # treat it as "no framework available" rather than crashing.  We never
        # invent competencies or pretend to have authoritative occupational evidence.
        framework: list[dict[str, Any]] = []
        db_framework_error: str | None = None
        db = SessionLocal()
        try:
            framework = _role_competencies(db, role, parsed.target_sector)
        except Exception as exc:  # noqa: BLE001
            db_framework_error = str(exc)
        finally:
            db.close()
        if db_framework_error:
            limitations.append(
                "Occupational knowledge database is not available; role-specific "
                "competencies could not be loaded."
            )

        existing: list[SkillEntry] = []
        moderate: list[SkillEntry] = []
        optional: list[SkillEntry] = []
        advertised_gaps: list[SkillEntry] = []
        seen: set[str] = set()

        for item in framework:
            name = item["competency"]
            level = item.get("requirement_level") or "essential"
            keywords = item.get("competency") or name
            key = canonical_skill(name)
            if key in seen:
                continue
            seen.add(key)
            assessment, evidence = "insufficient_evidence", NOT_MENTIONED
            for claim in claims:
                claim_assessment, claim_evidence = _assess_framework_competency(
                    name, claim, keywords
                )
                if claim_assessment == "demonstrated":
                    assessment, evidence = claim_assessment, claim_evidence
                    break
                if claim_assessment == "partial" and assessment != "demonstrated":
                    assessment, evidence = claim_assessment, claim_evidence
            entry = _with_recommendation(
                SkillEntry(
                    competency=name,
                    requirement_level=level,
                    gap_assessment=assessment,
                    candidate_evidence=evidence,
                )
            )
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
            entry = _with_recommendation(
                SkillEntry(
                    competency=requirement,
                    requirement_level="essential",
                    gap_assessment=assessment,
                    candidate_evidence=evidence,
                )
            )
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
            optional.append(
                _with_recommendation(
                    SkillEntry(
                        competency=preference,
                        requirement_level="desirable",
                        gap_assessment="insufficient_evidence",
                        candidate_evidence=NOT_MENTIONED,
                    )
                )
            )

        if not framework and not requirements and not claims:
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
