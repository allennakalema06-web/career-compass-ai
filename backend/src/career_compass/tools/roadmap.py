"""Personalised Learning Roadmap tool.

Generates a milestone-based learning plan from validated job-analysis and
skills-gap evidence. Caller-supplied role information and gaps are never used
as evidence when a roadmap is requested.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from career_compass.tools.base import CareerTool, ToolResult
from career_compass.tools.job_analysis import JobAnalysisOutput
from career_compass.tools.provenance import consume_roadmap_provenance
from career_compass.tools.skills_gap import SkillsGapOutput, canonical_skill


class RoadmapInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    target_role: str = Field(..., min_length=1, max_length=256)
    target_sector: str | None = Field(None, max_length=128)
    weekly_hours: int = Field(default=10, ge=1, le=40)
    duration_weeks: int = Field(default=12, ge=1, le=52)

    # Learning preferences (all optional, used to personalise the plan)
    experience_level: str | None = Field(
        None, max_length=64, description="complete_beginner | foundational | intermediate | working"
    )
    learning_preferences: list[str] | None = Field(
        None, max_length=8, description="Preferred learning modalities"
    )
    resource_preference: str | None = Field(
        None, max_length=64, description="free_only | free_and_paid | paid_ok | university | no_preference"
    )
    learning_approach: str | None = Field(
        None, max_length=64, description="concepts_first | projects_first | structured | balanced"
    )
    career_objective: str | None = Field(
        None, max_length=64, description="job_ready | career_transition | improve_skills | specific_job | portfolio | explore"
    )
    existing_skills: str | None = Field(None, max_length=1024)
    difficult_areas: str | None = Field(None, max_length=1024)
    target_company: str | None = Field(None, max_length=256)
    additional_context: str | None = Field(None, max_length=2048)
    identified_gaps: list[str] | None = Field(None, max_length=100)
    job_requirements: list[str] | None = Field(None, max_length=100)
    provenance_token: str | None = Field(None, min_length=32, max_length=64)


class RoadmapPhase(BaseModel):
    phase_number: int
    phase_title: str
    duration_weeks: int
    focus_area: str
    skills_to_develop: list[str]
    learning_sequence: list[str]
    practical_projects: list[str]
    portfolio_deliverable: str
    milestone_check: str
    learning_objectives: list[str] = Field(default_factory=list)
    reasoning: str = ""


class RoadmapOutput(BaseModel):
    roadmap_title: str
    target_role: str
    sector: str
    weekly_commitment_hours: int
    total_estimated_weeks: int
    phases: list[RoadmapPhase]
    roadmap_status: Literal["completed", "insufficient_evidence"] = "completed"
    insufficient_evidence: bool = False
    missing_information: list[str] = Field(default_factory=list)
    evidence_basis: list[str] = Field(default_factory=list)


def _unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        cleaned = value.strip()
        key = canonical_skill(cleaned)
        if cleaned and key and key not in seen:
            seen.add(key)
            result.append(cleaned)
    return result


def _phase_count(gap_count: int, weeks: int) -> int:
    if gap_count <= 3:
        target = 2
    elif gap_count <= 8:
        target = 3
    else:
        target = 4
    return max(2, min(target, weeks))


def _preference_sentence(parsed: RoadmapInput) -> str:
    parts: list[str] = []
    if parsed.learning_preferences:
        parts.append("Use " + ", ".join(parsed.learning_preferences))
    if parsed.resource_preference:
        parts.append("use " + parsed.resource_preference.replace("_", " "))
    if parsed.learning_approach:
        parts.append("follow a " + parsed.learning_approach.replace("_", " ") + " approach")
    return "; ".join(parts)


class RoadmapTool(CareerTool):
    name: str = "generate_learning_roadmap"
    description: str = (
        "Generates a structured, milestone-based learning roadmap from validated "
        "job-analysis and skills-gap evidence, tailored to the candidate."
    )
    args_schema: type[BaseModel] = RoadmapInput

    def run(
        self,
        arguments: dict[str, Any],
        conversation_id: str | None = None,
        server_context: dict[str, str] | None = None,
    ) -> ToolResult:
        try:
            parsed = RoadmapInput(**arguments)
        except Exception:  # noqa: BLE001
            return ToolResult(tool_name=self.name, success=False, error="Invalid roadmap request.")

        # These are display defaults only. The real role and gaps come from
        # provenance-backed evidence below.
        role = parsed.target_role
        sector = parsed.target_sector or "Not specified"
        hours = parsed.weekly_hours
        weeks = parsed.duration_weeks
        context = server_context or {}
        provenance = consume_roadmap_provenance(
            parsed.provenance_token,
            str(context.get("user_id") or ""),
            str(context.get("conversation_id") or conversation_id or ""),
            str(context.get("workflow_id") or ""),
            str(context.get("execution_id") or ""),
        )
        if provenance is None:
            insufficient = RoadmapOutput(
                roadmap_title=f"{role} Roadmap — insufficient evidence",
                target_role=role,
                sector=sector,
                weekly_commitment_hours=hours,
                total_estimated_weeks=weeks,
                phases=[],
                roadmap_status="insufficient_evidence",
                insufficient_evidence=True,
                missing_information=[
                    "Complete job analysis before requesting a roadmap.",
                    "Complete the validated skills-gap step before requesting a roadmap.",
                ],
            )
            return ToolResult(
                tool_name=self.name,
                success=False,
                error="A roadmap needs validated job-analysis and skills-gap evidence. "
                      "Complete the earlier steps first.",
                data=insufficient.model_dump(),
            )

        try:
            job_analysis_data, skills_gap_data = provenance
            validated_job = JobAnalysisOutput.model_validate(job_analysis_data)
            validated_gap = SkillsGapOutput.model_validate(skills_gap_data)
        except Exception:  # noqa: BLE001
            return ToolResult(
                tool_name=self.name,
                success=False,
                error="The validated upstream evidence is invalid or incomplete. Restart the workflow.",
            )

        role = validated_job.job_title.strip() or role
        sector = validated_job.sector.strip() or sector
        demonstrated: set[str] = set()
        evidence_by_gap: dict[str, str] = {}
        supported_gaps: list[str] = []
        missing_information: list[str] = []

        all_entries = (
            list(validated_gap.existing_competencies)
            + list(validated_gap.critical_skill_gaps)
            + list(validated_gap.moderate_skill_gaps)
        )
        for entry in all_entries:
            name = entry.competency.strip()
            key = canonical_skill(name)
            if not name or not key:
                continue
            if entry.gap_assessment == "demonstrated":
                demonstrated.add(key)
                continue
            # Only gaps that survived upstream validation (critical/moderate)
            # become learning targets. Optional framework suggestions are not
            # treated as deficiencies.
            evidence_by_gap[key] = entry.candidate_evidence
            supported_gaps.append(name)
            if entry.gap_assessment == "insufficient_evidence":
                missing_information.append(
                    f"Clarify or provide candidate evidence for: {name}"
                )

        requirements: list[str] = []
        for value in (
            validated_job.essential_requirements
            + validated_job.required_skills
            + validated_job.technical_skills
        ):
            requirements.append(str(value))
        optional_requirements = [
            str(value)
            for value in validated_job.desirable_requirements + validated_job.preferred_skills
        ]

        evidence_keys: set[str] = set()
        gaps: list[str] = []
        for name in supported_gaps + requirements:
            key = canonical_skill(name)
            if key in demonstrated or key in evidence_keys:
                continue
            gaps.append(name)
            evidence_keys.add(key)
        gaps = _unique(gaps)[:12]

        if not gaps:
            missing = _unique(missing_information) or [
                "Validated role-specific learning gaps",
                "Candidate-specific identified gaps",
            ]
            insufficient = RoadmapOutput(
                roadmap_title=f"{role} Roadmap — insufficient evidence",
                target_role=role,
                sector=sector,
                weekly_commitment_hours=hours,
                total_estimated_weeks=weeks,
                phases=[],
                roadmap_status="insufficient_evidence",
                insufficient_evidence=True,
                missing_information=missing[:20],
            )
            return ToolResult(
                tool_name=self.name,
                success=False,
                error="I cannot build a personalised roadmap yet because the validated "
                      "skills-gap evidence does not identify any supported learning gaps.",
                data=insufficient.model_dump(),
            )

        count = _phase_count(len(gaps), weeks)
        base_weeks = max(1, weeks // count)
        slices = [gaps[i::count] for i in range(count)]
        preference_sentence = _preference_sentence(parsed)
        objective = parsed.career_objective.replace("_", " ") if parsed.career_objective else "role readiness"
        target_note = f" for {parsed.target_company}" if parsed.target_company else ""

        phases: list[RoadmapPhase] = []
        for index, phase_gaps in enumerate(slices, start=1):
            focus_gaps = phase_gaps or gaps[-1:]
            evidence_lines = [
                f"{name}: {evidence_by_gap.get(canonical_skill(name), 'Validated job requirement')}"
                for name in focus_gaps
            ]
            sequence = []
            if preference_sentence:
                sequence.append(preference_sentence + ".")
            if index == 1:
                sequence.append(
                    "Build on previously demonstrated evidence without repeating it as a gap: "
                    + ", ".join(focus_gaps)
                    + "."
                )
            else:
                sequence.append(f"Work through: {', '.join(focus_gaps)}.")
            sequence.append(
                f"Complete one measurable task for each focus area and record the artefact: "
                f"{', '.join(focus_gaps)}."
            )
            if parsed.difficult_areas:
                sequence.append(f"Spend extra practice time on: {parsed.difficult_areas}.")

            projects = [
                f"Create a small {role} artefact that demonstrates {name}{target_note}"
                for name in focus_gaps
            ]
            if optional_requirements and index == count:
                projects.append(
                    "Optional stretch: prepare evidence for "
                    + ", ".join(optional_requirements[:3])
                )

            phase_weeks = base_weeks if index < count else max(1, weeks - base_weeks * (count - 1))
            phases.append(
                RoadmapPhase(
                    phase_number=index,
                    phase_title=f"{objective.title()} phase {index}: {', '.join(focus_gaps)}",
                    duration_weeks=phase_weeks,
                    focus_area=f"Evidence-backed progress on {', '.join(focus_gaps)}",
                    skills_to_develop=[name[:160] for name in focus_gaps],
                    learning_sequence=sequence,
                    practical_projects=projects,
                    portfolio_deliverable=(
                        f"A documented {role} artefact mapped to: {', '.join(focus_gaps)}"
                    ),
                    milestone_check=(
                        "Demonstrate a working artefact and explain how it covers: "
                        + ", ".join(focus_gaps)
                    ),
                    learning_objectives=[
                        f"Show observable evidence for {name}" for name in focus_gaps
                    ],
                    reasoning=(
                        "Derived from validated skills-gap and job-analysis evidence. "
                        + " ".join(evidence_lines)
                    ),
                )
            )

        evidence_basis = _unique(
            [f"Validated role: {role}"]
            + [f"Learning target: {name}" for name in gaps]
        )
        if missing_information:
            evidence_basis.append("Information still to clarify: " + "; ".join(
                _unique(missing_information)[:5]
            ))
        if parsed.additional_context:
            evidence_basis.append("Candidate context: " + parsed.additional_context[:240])

        data = RoadmapOutput(
            roadmap_title=f"{role} {objective.title()} Roadmap",
            target_role=role,
            sector=sector,
            weekly_commitment_hours=hours,
            total_estimated_weeks=weeks,
            phases=phases,
            evidence_basis=evidence_basis[:20],
        )
        return ToolResult(tool_name=self.name, success=True, data=data.model_dump())
