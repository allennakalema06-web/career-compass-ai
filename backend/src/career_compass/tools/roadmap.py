"""Personalised Learning Roadmap tool.

Generates a milestone-based learning plan tailored to weekly study hours.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from career_compass.tools.base import CareerTool, ToolResult
from career_compass.tools.job_analysis import JobAnalysisOutput
from career_compass.tools.provenance import consume_roadmap_provenance
from career_compass.tools.skills_gap import SkillsGapOutput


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


class RoadmapTool(CareerTool):
    name: str = "generate_learning_roadmap"
    description: str = (
        "Generates a structured, milestone-based learning roadmap for a target "
        "role, tailored to weekly available study hours."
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

        role = parsed.target_role
        sector = parsed.target_sector or "Not specified"
        hours = parsed.weekly_hours
        weeks = parsed.duration_weeks
        gaps = list(parsed.identified_gaps or [])
        missing_information: list[str] = []
        demonstrated: set[str] = set()
        insufficient_names: set[str] = set()
        context = server_context or {}
        execution_id = str(context.get("execution_id") or "")
        user_id = str(context.get("user_id") or "")
        workflow_id = str(context.get("workflow_id") or "")
        conversation_id = str(context.get("conversation_id") or conversation_id or "")
        provenance = consume_roadmap_provenance(
            parsed.provenance_token,
            user_id,
            conversation_id,
            workflow_id,
            execution_id,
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
                    "Validated job-analysis evidence",
                    "Candidate-specific validated skills-gap evidence",
                ],
            )
            return ToolResult(tool_name=self.name, success=True, data=insufficient.model_dump())

        try:
            job_analysis_data, skills_gap_data = provenance
            validated_job = JobAnalysisOutput.model_validate(job_analysis_data)
            validated_gap = SkillsGapOutput.model_validate(skills_gap_data)
        except Exception as exc:  # noqa: BLE001
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Invalid or incomplete upstream evidence: {str(exc)[:200]}",
            )

        demonstrated = {
            entry.competency.strip().lower()
            for entry in validated_gap.existing_competencies
            if entry.gap_assessment == "demonstrated"
        }
        for entry in validated_gap.existing_competencies:
            evidence = entry.candidate_evidence
            if evidence.startswith("Candidate lists:"):
                demonstrated.update(
                    item.strip().lower()
                    for item in evidence.removeprefix("Candidate lists:").split(",")
                    if item.strip()
                )
        for entry in (
            list(validated_gap.existing_competencies)
            + list(validated_gap.critical_skill_gaps)
            + list(validated_gap.moderate_skill_gaps)
        ):
            assessment = entry.gap_assessment
            competency = entry.competency.strip()
            if assessment == "demonstrated":
                continue
            if assessment == "partial":
                if competency:
                    gaps.append(competency)
                continue
            if assessment == "insufficient_evidence":
                missing_information.append(
                    f"Clarify or provide candidate evidence for: {competency}"
                )
                insufficient_names.add(competency.strip().lower())
                gaps = [
                    gap for gap in gaps
                    if gap.strip().lower() != competency.strip().lower()
                ]
        for gap_index, gap in reversed(list(enumerate(gaps))):
            if gap.strip().lower() in demonstrated:
                gaps.pop(gap_index)
        for requirement in (
            list(validated_job.essential_requirements)
            + list(validated_job.required_skills)
            + list(validated_job.technical_skills)
        ):
            normalized_requirement = str(requirement).strip()
            if (
                normalized_requirement
                and normalized_requirement.lower() not in demonstrated
                and normalized_requirement.lower() not in insufficient_names
            ):
                gaps.append(normalized_requirement)
        gaps = list(dict.fromkeys(gap.strip() for gap in gaps if gap and gap.strip()))[:12]
        if not gaps:
            missing = missing_information or [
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
                missing_information=missing,
            )
            return ToolResult(tool_name=self.name, success=True, data=insufficient.model_dump())

        phase_len = max(1, weeks // 3)
        foundation = gaps[:4]
        application = gaps[4:8]
        portfolio = gaps[8:] or gaps[-2:]

        def names(items: list[str]) -> list[str]:
            return [item[:160] for item in items] or ["Role-specific fundamentals"]

        foundation_names = names(foundation)
        application_names = names(application)
        portfolio_names = names(portfolio)
        phases = [
            RoadmapPhase(
                phase_number=1,
                phase_title=f"Evidence and foundations for {role}",
                duration_weeks=phase_len,
                focus_area="Close the highest-priority evidence gaps",
                skills_to_develop=foundation_names,
                learning_sequence=[
                    f"Study and take notes on: {', '.join(foundation_names)}",
                    "Complete one focused exercise for each identified gap",
                    "Document evidence of progress with examples",
                ],
                practical_projects=[f"Foundation exercise: demonstrate {item}" for item in foundation_names],
                portfolio_deliverable="Documented evidence notes and small exercises",
                milestone_check="Explain and demonstrate each foundation gap",
                learning_objectives=[f"Build direct evidence for {item}" for item in foundation_names],
                reasoning="These activities address the first extracted gaps before broader application.",
            ),
            RoadmapPhase(
                phase_number=2,
                phase_title=f"Applied {role} practice",
                duration_weeks=phase_len,
                focus_area="Translate learning into role-relevant work",
                skills_to_develop=application_names,
                learning_sequence=[
                    f"Practice: {', '.join(application_names)}",
                    "Build a scenario that uses several requirements together",
                    "Review the result against the job description",
                ],
                practical_projects=[f"Applied scenario addressing {item}" for item in application_names],
                portfolio_deliverable="Role-relevant project repository or reflective case study",
                milestone_check="Complete a supervised or self-reviewed role scenario",
                learning_objectives=[f"Apply {item} in an observable task" for item in application_names],
                reasoning="Application activities connect the extracted job requirements to concrete evidence.",
            ),
            RoadmapPhase(
                phase_number=3,
                phase_title=f"{role} job-readiness portfolio",
                duration_weeks=max(1, weeks - 2 * phase_len),
                focus_area="Consolidate evidence and prepare for selection",
                skills_to_develop=portfolio_names,
                learning_sequence=[
                    f"Complete a capstone covering: {', '.join(portfolio_names)}",
                    "Prepare evidence-based answers for likely interview questions",
                    "Audit the portfolio against the original requirements",
                ],
                practical_projects=[f"Capstone deliverable covering {item}" for item in portfolio_names],
                portfolio_deliverable="Published, requirement-mapped capstone portfolio",
                milestone_check="Demonstrate each priority gap and map evidence to the job",
                learning_objectives=[f"Demonstrate readiness for {item}" for item in portfolio_names],
                reasoning="The capstone and interview evidence are tied to the remaining identified gaps.",
            ),
        ]

        data = RoadmapOutput(
            roadmap_title=f"{role} Progression Roadmap",
            target_role=role,
            sector=sector,
            weekly_commitment_hours=hours,
            total_estimated_weeks=weeks,
            phases=phases,
        )
        return ToolResult(tool_name=self.name, success=True, data=data.model_dump())
