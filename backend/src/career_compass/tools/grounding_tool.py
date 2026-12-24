"""Occupational knowledge grounding tool.

Queries the structured occupational knowledge tables (populated by the
ingestion pipeline from ISCO-08, ESCO, O*NET, ISCED, ILOSTAT and World Bank)
and returns grounded, source-attributed facts.

Design principles for answer grounding:

* Distinguish occupational *classification* (ISCO/ESCO/O*NET codes and titles)
  from actual local labour-market *demand* (ILOSTAT/World Bank indicators).
* Distinguish *global* evidence from *country-specific* evidence.
* Distinguish *official qualifications* (ISCED) from *employer preferences*
  (ESCO essential/optional skills).
* Cite source names, dataset versions and relevant codes.
* Explain when evidence is missing or outdated; never fabricate salary,
  demand, qualification or employment claims.
* All citations reference real dataset_versions rows; nothing is invented.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from career_compass.db.session import SessionLocal


class GroundingInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    occupation_code: str | None = Field(
        None, max_length=16, description="ISCO-08 occupation code to ground"
    )
    country: str | None = Field(
        None, max_length=8, description="ISO-3166 alpha-3 country for local evidence"
    )
    skill: str | None = Field(
        None, max_length=128, description="Skill to look up occupation relationships for"
    )


class GroundingFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str = Field(
        ...,
        description="occupation | skills | qualifications | demand | no_evidence",
    )
    fact: str = Field(..., description="Grounded statement")
    evidence_type: str = Field(
        ...,
        description="classification | demand | qualification | employer_preference | global | country",
    )
    source: str = Field(..., description="Source organisation or dataset name")
    dataset_version: str | None = Field(None, description="Dataset version, if known")
    code: str | None = Field(None, description="Relevant occupation/skill/code")
    country: str | None = Field(None, description="Country the fact applies to, if any")


class GroundingOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    facts: list[GroundingFact]
    evidence_available: bool = Field(
        ..., description="Whether any grounded evidence was found"
    )
    note: str | None = Field(
        None,
        description="Plain-language explanation when evidence is missing or limited",
    )


def _row_to_dict(row) -> dict[str, Any]:
    return {column.name: getattr(row, column.name) for column in row.__table__.columns}


class GroundingTool:
    name: str = "ground_occupational_evidence"
    description: str = (
        "Looks up grounded occupational evidence from the structured knowledge "
        "tables: occupation classifications, skills relationships, qualifications "
        "and labour-market indicators. Use this when you need verifiable facts "
        "about an occupation rather than general guidance. Returns citations and "
        "honestly reports when evidence is missing."
    )
    args_schema: type[BaseModel] = GroundingInput

    def run(self, arguments: dict[str, Any], conversation_id: str | None = None):
        try:
            parsed = GroundingInput(**arguments)
        except Exception:  # noqa: BLE001
            return {
                "success": False,
                "error": "Invalid grounding request.",
            }

        db: Session = SessionLocal()
        try:
            if not parsed.occupation_code and not parsed.skill:
                return {
                    "success": False,
                    "error": "Provide an occupation_code or skill to ground.",
                }
            facts = self._ground(db, parsed)
        finally:
            db.close()

        evidence_available = len(facts) > 0
        note = None
        if not evidence_available:
            note = (
                "No grounded occupational evidence was found for this request. "
                "The knowledge base may not yet contain data for this occupation "
                "or country, or authoritative datasets may not have been ingested. "
                "Do not invent salary, demand, qualification or employment figures."
            )

        return {
            "success": True,
            "data": {
                "facts": [f.model_dump() for f in facts],
                "evidence_available": evidence_available,
                "note": note,
            },
        }

    def _ground(self, db: Session, parsed: GroundingInput) -> list[GroundingFact]:
        facts: list[GroundingFact] = []

        if parsed.occupation_code:
            facts.extend(self._ground_occupation(db, parsed.occupation_code, parsed.country))
            facts.extend(self._ground_skills_for_occupation(db, parsed.occupation_code))
            facts.extend(self._ground_demand(db, parsed.occupation_code, parsed.country))

        if parsed.skill and not parsed.occupation_code:
            facts.extend(self._ground_skill(db, parsed.skill))

        return facts

    # ------------------------------------------------------------------
    # Occupation classification
    # ------------------------------------------------------------------
    def _ground_occupation(
        self, db: Session, isco_code: str, country: str | None
    ) -> list[GroundingFact]:
        rows = db.execute(
            text(
                """
                SELECT o.*, dv.version AS dataset_version, dv.source_organization
                FROM occupations o
                LEFT JOIN dataset_versions dv ON dv.id = o.dataset_version_id
                WHERE o.isco_code = :code
                """
            ),
            {"code": isco_code},
        ).mappings().all()

        facts: list[GroundingFact] = []
        for row in rows:
            facts.append(
                GroundingFact(
                    category="occupation",
                    fact=(
                        f"{row['title']} (ISCO {row['isco_code']}) — "
                        f"{row['description'] or 'No description available.'}"
                    ),
                    evidence_type="classification",
                    source=row["source_organization"] or "occupations",
                    dataset_version=row["dataset_version"],
                    code=row["isco_code"],
                    country=country,
                )
            )
        return facts

    # ------------------------------------------------------------------
    # Skills / employer preferences
    # ------------------------------------------------------------------
    def _ground_skills_for_occupation(
        self, db: Session, isco_code: str
    ) -> list[GroundingFact]:
        rows = db.execute(
            text(
                """
                SELECT s.title AS skill_title, s.skill_type, os.relationship_type,
                       os.evidence_level, dv.source_organization, dv.version AS dataset_version
                FROM occupation_skills os
                JOIN skills s ON s.id = os.skill_id
                JOIN occupations o ON o.id = os.occupation_id
                LEFT JOIN dataset_versions dv ON dv.id = o.dataset_version_id
                WHERE o.isco_code = :code
                ORDER BY os.relationship_type, s.title
                """
            ),
            {"code": isco_code},
        ).mappings().all()

        facts: list[GroundingFact] = []
        for row in rows:
            facts.append(
                GroundingFact(
                    category="skills",
                    fact=(
                        f"{row['skill_title']} ({row['skill_type']}) — "
                        f"{row['relationship_type']} skill, evidence: {row['evidence_level']}"
                    ),
                    evidence_type="employer_preference",
                    source=row["source_organization"] or "occupation_skills",
                    dataset_version=row["dataset_version"],
                    code=row["skill_title"],
                )
            )
        return facts

    def _ground_skill(self, db: Session, skill: str) -> list[GroundingFact]:
        rows = db.execute(
            text(
                """
                SELECT s.title, s.skill_type, s.description, dv.source_organization, dv.version AS dataset_version
                FROM skills s
                LEFT JOIN dataset_versions dv ON dv.id = s.dataset_version_id
                WHERE lower(s.title) = lower(:skill)
                LIMIT 5
                """
            ),
            {"skill": skill},
        ).mappings().all()

        facts: list[GroundingFact] = []
        for row in rows:
            facts.append(
                GroundingFact(
                    category="skills",
                    fact=(
                        f"{row['title']} ({row['skill_type']}) — "
                        f"{row['description'] or 'No description available.'}"
                    ),
                    evidence_type="classification",
                    source=row["source_organization"] or "skills",
                    dataset_version=row["dataset_version"],
                    code=row["title"],
                )
            )
        return facts

    # ------------------------------------------------------------------
    # Labour-market demand
    # ------------------------------------------------------------------
    def _ground_demand(
        self, db: Session, isco_code: str, country: str | None
    ) -> list[GroundingFact]:
        if not country:
            # Country-specific demand cannot be reported without a country.
            return []
        rows = db.execute(
            text(
                """
                SELECT lmi.indicator_name, lmi.value, lmi.year, lmi.source,
                       dv.version AS dataset_version
                FROM labour_market_indicators lmi
                LEFT JOIN dataset_versions dv ON dv.id = lmi.dataset_version_id
                WHERE lmi.country_code = :country
                ORDER BY lmi.year DESC NULLS LAST
                LIMIT 8
                """
            ),
            {"country": country},
        ).mappings().all()

        facts: list[GroundingFact] = []
        for row in rows:
            facts.append(
                GroundingFact(
                    category="demand",
                    fact=(
                        f"{row['indicator_name']}: {row['value']} "
                        f"({row['year'] or 'year not recorded'})"
                    ),
                    evidence_type="demand",
                    source=row["source"] or "labour_market_indicators",
                    dataset_version=row["dataset_version"],
                    code=isco_code,
                    country=country,
                )
            )
        return facts
