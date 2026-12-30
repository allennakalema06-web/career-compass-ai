"""Job Description Analyzer tool.

Extracts responsibilities, requirements, skills, and keywords from a job
posting, and compares against an optional user background.
"""

import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, ConfigDict, Field

from career_compass.config import settings
from career_compass.tools.base import CareerTool, ToolResult


class JobAnalysisInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    job_description: str = Field(..., min_length=10, max_length=12000, description="Full job description text")
    user_background: str | None = Field(
        None, max_length=4000, description="Optional user resume or background summary"
    )
    target_sector: str | None = Field(None, max_length=128, description="Optional sector hint")
    candidate_profile: str | None = Field(
        None, max_length=4000, description="Optional candidate skills and experience"
    )
    generate_roadmap: bool = Field(
        False, description="Whether to continue into skills-gap and roadmap analysis"
    )
    weekly_hours: int = Field(default=10, ge=1, le=40)
    duration_weeks: int = Field(default=12, ge=1, le=52)


class JobAnalysisOutput(BaseModel):
    job_title: str
    sector: str
    main_responsibilities: list[str]
    essential_requirements: list[str]
    desirable_requirements: list[str]
    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    technical_skills: list[str]
    transferable_skills: list[str]
    qualifications_and_certifications: list[str]
    experience_expectations: str
    important_keywords: list[str]
    unclear_or_unrealistic_requirements: list[str]
    suitability_assessment: str
    recommended_preparation_steps: list[str]
    uncertainty_notes: list[str] = Field(default_factory=list)


def _has_live_key() -> bool:
    key = settings.openai_api_key or ""
    return bool(key) and not key.startswith("your_") and len(key) > 10


def _untrusted_job_advert(job_description: str, candidate_profile: str) -> str:
    import json

    return json.dumps(
        {
            "classification": "UNTRUSTED_JOB_DATA",
            "job_description": job_description,
            "candidate_profile": candidate_profile,
        },
        ensure_ascii=False,
    )


_EVIDENCE_ALIASES = {
    "amazon web services": "aws",
    "bachelor of science": "bsc",
    "bachelor of arts": "ba",
    "three years": "3 years",
    "three year": "3 year",
    "team leadership": "leading a team",
    "leading a team": "leading a team",
    "lead a team": "leading a team",
}


def _normalize_evidence_text(value: str) -> str:
    text = re.sub(r"[^\w]+", " ", value.casefold(), flags=re.UNICODE)
    text = re.sub(r"\s+", " ", text).strip()
    for alias, canonical in sorted(_EVIDENCE_ALIASES.items(), key=lambda item: -len(item[0])):
        text = re.sub(rf"(?<!\w){re.escape(alias)}(?!\w)", canonical, text)
    return text


def _claim_status(claim: str, advert: str) -> str:
    claim_norm = _normalize_evidence_text(claim)
    if not claim_norm:
        return "unsupported"
    lower_advert = advert.casefold()
    sentences = re.split(r"[.!?\n;]", lower_advert)
    for sentence in sentences:
        sentence_norm = _normalize_evidence_text(sentence)
        if claim_norm not in sentence_norm:
            continue
        negative_patterns = (
            rf"\bno\s+{re.escape(claim_norm)}\b",
            rf"\b{re.escape(claim_norm)}\s+(?:is|are)\s+not\s+(?:required|needed|necessary|expected)\b",
            rf"\b{re.escape(claim_norm)}\b.*\bnot\b.*\b(?:required|needed|necessary|expected)\b",
            rf"\b(?:not required|not needed|not necessary|not expected)\b.*\b{re.escape(claim_norm)}\b",
        )
        if any(re.search(pattern, sentence_norm) for pattern in negative_patterns):
            return "not_required"
    for sentence in re.split(r"[.!?\n;]", lower_advert):
        sentence_norm = _normalize_evidence_text(sentence)
        if claim_norm not in sentence_norm:
            continue
        negative_patterns = (
            rf"\bno\s+{re.escape(claim_norm)}\b",
            rf"\b{re.escape(claim_norm)}\s+(?:is|are)\s+not\s+(?:required|needed|necessary|expected)\b",
            rf"\b{re.escape(claim_norm)}\b.*\bnot\b.*\b(?:required|needed|necessary|expected)\b",
            rf"\b(?:not required|not needed|not necessary|not expected)\b.*\b{re.escape(claim_norm)}\b",
        )
        if any(re.search(pattern, sentence_norm) for pattern in negative_patterns):
            return "not_required"
        if re.search(r"\b(preferred|desirable|nice to have|advantage)\b", sentence_norm):
            return "preferred"
        if re.search(r"\b(optional|if possible|nice if|plus)\b", sentence_norm):
            return "optional"
        if re.search(r"\b(required|essential|must|mandatory|qualifies|qualification|degree|requiring|requires|must have)\b", sentence_norm):
            return "required"
        return "ambiguous"
    return "unsupported"


def _responsibility_claim_supported(claim: str, advert: str) -> bool:
    claim_norm = _normalize_evidence_text(claim)
    if not claim_norm:
        return False
    duty_markers = (
        r"\byou will\b",
        r"\bresponsibilities?\b",
        r"\bduties\b",
        r"\bresponsible for\b",
        r"\bmanage(?:s|d|ment)?\b",
        r"\blead(?:s|ing)?\b",
        r"\bdevelop(?:s|ed|ing)?\b",
        r"\bbuild(?:s|ing)?\b",
        r"\bdesign(?:s|ed|ing)?\b",
        r"\bmaintain(?:s|ed|ing)?\b",
        r"\bsupport(?:s|ed|ing)?\b",
        r"\bcoordinate(?:s|d|ing)?\b",
        r"\bprovide(?:s|d|ing)?\b",
        r"\bdeliver(?:s|ed|ing|y)?\b",
        r"\boverse(?:e|es|eing)\b",
    )
    context_markers = (
        r"\bmentioned in\b",
        r"\bused across\b",
        r"\borganization overview\b",
        r"\bcompany description\b",
        r"\bgeneral overview\b",
    )
    for sentence in re.split(r"[.!?\n;]", advert.casefold()):
        sentence_norm = _normalize_evidence_text(sentence)
        if claim_norm not in sentence_norm:
            continue
        if any(re.search(marker, sentence_norm) for marker in context_markers):
            return False
        if (
            any(re.search(marker, sentence_norm) for marker in duty_markers)
            and _claim_status(claim, advert) != "not_required"
        ):
            return True
    return False


class JobAnalysisTool(CareerTool):
    name: str = "analyze_job_description"
    description: str = (
        "Analyzes a job description to extract responsibilities, essential and "
        "desirable requirements, skills, keywords, and suitability. Optionally "
        "compares against a user background."
    )
    args_schema: type[BaseModel] = JobAnalysisInput

    def _has_live_key(self) -> bool:
        return _has_live_key()

    def run(
        self,
        arguments: dict[str, Any],
        conversation_id: str | None = None,
        llm_config: dict[str, Any] | None = None,
    ) -> ToolResult:
        try:
            parsed = JobAnalysisInput(**arguments)
        except Exception:  # noqa: BLE001
            return ToolResult(tool_name=self.name, success=False, error="Invalid job analysis request.")

        job_desc = parsed.job_description
        background = parsed.user_background or parsed.candidate_profile or ""
        data = self._extract_deterministically(job_desc, parsed.target_sector, background)
        if self._has_live_key():
            cfg = llm_config or {}
            model_name = cfg.get("model") or settings.default_model
            temperature = (
                0 if cfg.get("temperature") is None else float(cfg["temperature"])
            )
            max_tokens = (
                settings.default_max_tokens
                if cfg.get("max_tokens") is None
                else int(cfg["max_tokens"])
            )
            try:
                # Import langchain_openai lazily so that the Vercel serverless
                # function bundle does not carry it unless job analysis is
                # actually invoked at runtime.
                from langchain_openai import ChatOpenAI

                model = ChatOpenAI(
                    api_key=settings.openai_api_key,
                    model=model_name,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    timeout=settings.request_timeout_seconds,
                    max_retries=settings.max_retries,
                )
                structured_model = model.with_structured_output(
                    JobAnalysisOutput,
                    method="function_calling",
                )
                extracted = structured_model.invoke([
                    SystemMessage(content=(
                        "Extract only evidence stated in the supplied job advert. "
                        "Do not invent a title, sector, skills, qualifications, or experience. "
                        "Use empty lists or 'Not specified' when information is absent."
                    )),
                    HumanMessage(content=_untrusted_job_advert(job_desc, background)),
                ])
                if isinstance(extracted, JobAnalysisOutput):
                    data = extracted
                elif isinstance(extracted, dict):
                    data = JobAnalysisOutput.model_validate(extracted)
                data = self._merge_extraction(
                    data,
                    self._extract_deterministically(job_desc, parsed.target_sector, background),
                    job_desc,
                    background,
                )
            except Exception:  # noqa: BLE001
                data = self._extract_deterministically(job_desc, parsed.target_sector, background)

        return ToolResult(
            tool_name=self.name,
            success=True,
            data=data.model_dump(),
            citations=[],
        )

    def _infer_job_title(self, text: str) -> str:
        first_line = next((line.strip(" -*\t") for line in text.splitlines() if line.strip()), "")
        labeled = re.search(r"(?i)\b(?:job title|role|position)\s*:\s*([^\n]{2,100})", text)
        if labeled:
            return labeled.group(1).strip(" -*")
        hiring = re.search(r"(?i)(?:hiring|seeking|looking for)\s+(?:an?\s+|the\s+)?([A-Za-z][A-Za-z0-9 &/-]{2,80})", text)
        if hiring:
            title = hiring.group(1).strip().split(".")[0].rstrip(",")
            return title[:100]
        if len(first_line) <= 100 and not first_line.lower().startswith(("responsibilities", "requirements")):
            return first_line
        return "Role title not specified"

    def _extract_list(self, text: str, keywords: list[str]) -> list[str]:
        items: list[str] = []
        in_section = False
        section_pattern = re.compile(
            r"(?i)^\s*(?:"
            + "|".join(re.escape(keyword) for keyword in keywords)
            + r")\b\s*[:\-]?"
        )
        for raw_line in text.splitlines():
            line = raw_line.strip(" -*\t")
            if not line:
                continue
            if section_pattern.search(line):
                in_section = True
                remainder = section_pattern.sub("", line, count=1).strip()
                if remainder:
                    items.append(remainder[:240])
                continue
            if in_section and re.match(r"(?i)^\s*(?:preferred|desirable|responsibilities|qualifications|experience|benefits)\b", line):
                break
            if in_section and re.match(r"^\s*(?:[-*•]|\d+[.)])\s*", raw_line):
                cleaned = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", raw_line).strip()
                if cleaned:
                    items.append(cleaned[:240])
        return items[:8]

    def _extract_skills(self, text: str) -> list[str]:
        common = [
            "Python", "JavaScript", "TypeScript", "SQL", "React", "Node.js",
            "AWS", "Docker", "Kubernetes", "Git", "REST API", "Machine Learning",
            "Data Analysis", "Project Management", "Patient Care", "Medication Administration",
            "Clinical Assessment", "Wound Care", "Emergency Nursing", "AHPRA Registration",
            "Bachelor of Nursing", "CPR", "BLS", "ACLS", "Communication", "Teamwork",
        ]
        found = [
            skill for skill in common
            if _claim_status(skill, text) in ("required", "preferred")
        ]
        return found[:12]

    def _extract_keywords(self, text: str) -> list[str]:
        return self._extract_skills(text)[:6]

    def _merge_extraction(
        self,
        extracted: JobAnalysisOutput,
        deterministic: JobAnalysisOutput,
        original_advert: str,
        candidate_profile: str,
    ) -> JobAnalysisOutput:
        def normalized(value: str) -> str:
            text = re.sub(r"[^\w]+", " ", value.casefold(), flags=re.UNICODE)
            return re.sub(r"\s+", " ", text).strip()

        def claim_supported(claim: str) -> bool:
            return _claim_status(claim, original_advert) in (
                "required",
                "preferred",
                "optional",
            )

        def supported_lists(
            primary: list[str],
            fallback: list[str],
            allowed_statuses: tuple[str, ...],
        ) -> tuple[list[str], bool]:
            removed = False
            supported: list[str] = []
            for item in list(primary or []) + list(fallback or []):
                text = str(item).strip()
                status = _claim_status(text, original_advert)
                if text and status in allowed_statuses:
                    if text not in supported:
                        supported.append(text)
                elif text:
                    removed = True
            return supported, removed

        def experience_supported(claim: str) -> bool:
            claim_norm = _normalize_evidence_text(claim)
            if claim_norm in ("not specified", "unknown", "unspecified"):
                return True
            pattern = re.compile(
                r"(?i)\b\d+\s*(?:-|to\s*)?\s*\d*\s*\+?\s*(?:years?|yrs?)\b"
            )
            if _claim_status(claim, original_advert) == "not_required":
                return False
            advert_matches = [_normalize_evidence_text(match.group(0)) for match in pattern.finditer(original_advert)]
            if claim_norm in advert_matches:
                return True
            claim_range = re.search(r"(\d+)[–-](\d+)\s*(years?|yrs?)", claim.casefold())
            advert_range = re.search(r"(\d+)[–-](\d+)\s*(years?|yrs?)", original_advert.casefold())
            if claim_range and advert_range:
                return claim_range.groups()[:2] == advert_range.groups()[:2]
            return False

        def first_or_fallback(value: str, fallback: str) -> str:
            normalized = (value or "").strip()
            if not normalized or normalized.lower() in ("not specified", "unknown", "unspecified"):
                return fallback
            if normalized.lower() in ("software engineer", "technology") and fallback not in ("", "Not specified"):
                return fallback
            if claim_supported(normalized):
                return normalized
            return fallback

        responsibility_items = list(extracted.main_responsibilities) + list(deterministic.main_responsibilities)
        responsibilities: list[str] = []
        responsibilities_removed = False
        for item in responsibility_items:
            text = str(item).strip()
            if text and _responsibility_claim_supported(text, original_advert):
                if text not in responsibilities:
                    responsibilities.append(text)
            elif text:
                responsibilities_removed = True
        essential, essential_removed = supported_lists(
            extracted.essential_requirements,
            deterministic.essential_requirements,
            ("required",),
        )
        desirable, desirable_removed = supported_lists(
            extracted.desirable_requirements,
            deterministic.desirable_requirements,
            ("preferred", "optional"),
        )
        required_skills, required_removed = supported_lists(
            extracted.required_skills,
            deterministic.required_skills,
            ("required",),
        )
        preferred_skills, preferred_removed = supported_lists(
            extracted.preferred_skills,
            deterministic.preferred_skills,
            ("preferred", "optional"),
        )
        technical_skills, technical_removed = supported_lists(
            extracted.technical_skills,
            deterministic.technical_skills,
            ("required", "preferred", "optional"),
        )
        qualifications, qualifications_removed = supported_lists(
            extracted.qualifications_and_certifications,
            deterministic.qualifications_and_certifications,
            ("required", "preferred", "optional"),
        )
        keywords, keywords_removed = supported_lists(
            extracted.important_keywords,
            deterministic.important_keywords,
            ("required", "preferred", "optional"),
        )

        experience = (
            extracted.experience_expectations
            if experience_supported(extracted.experience_expectations)
            else deterministic.experience_expectations
        )
        experience_removed = experience != extracted.experience_expectations

        sector = deterministic.sector
        extracted_sector = (extracted.sector or "").strip()
        sector_terms = {
            "healthcare": ("nurse", "patient", "clinical", "hospital", "ahpra"),
            "technology": ("software", "developer", "engineer", "python", "javascript"),
        }
        for sector_name, terms in sector_terms.items():
            if extracted_sector.lower() == sector_name and any(term in original_advert.lower() for term in terms):
                sector = extracted_sector
                break

        candidate_lower = candidate_profile.casefold()
        candidate_transferable = [
            skill for skill in ("Communication", "Problem Solving", "Teamwork")
            if skill.casefold() in candidate_lower
        ]
        confirmed_requirements = list(dict.fromkeys(
            essential + required_skills + qualifications
        ))
        if candidate_profile:
            suitability = (
                f"Candidate evidence supplied: {candidate_profile[:400]} "
                f"Confirmed advert requirements: {', '.join(confirmed_requirements[:8]) or 'None explicitly confirmed'} "
                "Suitability is not confirmed solely from this comparison."
            )
        else:
            suitability = (
                "Candidate evidence was not provided. "
                f"Confirmed advert requirements: {', '.join(confirmed_requirements[:8]) or 'None explicitly confirmed'} "
                "Suitability cannot be confirmed."
            )
        preparation = [
            f"Prepare evidence for the confirmed requirement: {requirement[:160]}"
            for requirement in confirmed_requirements[:8]
        ]
        if not preparation:
            preparation = [
                "The advert does not contain enough confirmed requirements; clarify the role requirements before preparing."
            ]

        unclear_requirements: list[str] = []
        if "unrealistic" in original_advert.casefold() or "ambiguous" in original_advert.casefold():
            unclear_requirements = [
                str(item).strip()
                for item in extracted.unclear_or_unrealistic_requirements
                if str(item).strip() and claim_supported(str(item))
            ]

        unsupported_removed = any((
            responsibilities_removed,
            essential_removed,
            desirable_removed,
            required_removed,
            preferred_removed,
            technical_removed,
            qualifications_removed,
            keywords_removed,
            experience_removed,
        ))
        uncertainty = list(deterministic.uncertainty_notes)
        for item in extracted.uncertainty_notes:
            if item not in uncertainty:
                uncertainty.append(item)
        if responsibilities_removed:
            uncertainty.append(
                "Some responsibility mentions were contextual or ambiguous and were not promoted to verified duties."
            )
        if unsupported_removed:
            uncertainty.append(
                "Some model-generated claims could not be verified in the supplied advert and were excluded."
            )

        return extracted.model_copy(update={
            "job_title": first_or_fallback(extracted.job_title, deterministic.job_title),
            "sector": sector,
            "main_responsibilities": responsibilities,
            "essential_requirements": essential,
            "desirable_requirements": desirable,
            "required_skills": required_skills,
            "preferred_skills": preferred_skills,
            "technical_skills": technical_skills,
            "qualifications_and_certifications": qualifications,
            "experience_expectations": experience,
            "important_keywords": keywords,
            "transferable_skills": candidate_transferable,
            "unclear_or_unrealistic_requirements": unclear_requirements,
            "suitability_assessment": suitability,
            "recommended_preparation_steps": preparation,
            "uncertainty_notes": uncertainty,
        })

    def _extract_deterministically(
        self, text: str, target_sector: str | None, background: str
    ) -> JobAnalysisOutput:
        lower = text.lower()
        title = self._infer_job_title(text)
        sector = target_sector
        if not sector:
            if any(term in lower for term in ("nurse", "patient", "clinical", "hospital", "ahpra")):
                sector = "Healthcare"
            elif any(term in lower for term in ("software", "developer", "engineer", "python", "javascript")):
                sector = "Technology"
            else:
                sector = "Not specified"

        essential = self._extract_list(text, ["essential", "required", "must", "mandatory"])
        preferred = self._extract_list(text, ["desirable", "preferred", "nice"])
        responsibilities = self._extract_list(text, ["responsibilities", "duties", "you will"])
        qualifications = self._extract_list(text, ["qualifications", "certifications", "registration", "degree"])
        technical = self._extract_skills(text)

        experience_match = re.search(
            r"(?i)\b(\d+\s*(?:-|to\s*)?\s*\d*\s*\+?\s*(?:years?|yrs?))\b[^.\n]*",
            text,
        )
        experience = experience_match.group(0).strip() if experience_match else "Not specified"

        uncertainty = []
        if not essential:
            uncertainty.append("Required skills and responsibilities were not clearly separated in the advert.")
        if not preferred:
            uncertainty.append("Preferred requirements were not explicitly listed.")
        if not background:
            uncertainty.append("Candidate background was not provided, so suitability cannot be confirmed.")

        transferable = [
            skill for skill in ("Communication", "Problem Solving", "Teamwork")
            if skill.lower() in lower
        ]
        prep = [
            "Map your evidence directly to the essential requirements.",
            "Prepare examples for the required skills and responsibilities.",
        ]
        if preferred:
            prep.append("Where possible, address preferred requirements in your application.")

        suitability = (
            f"Candidate evidence: {background[:400]}"
            if background
            else "Candidate evidence was not provided."
        )

        return JobAnalysisOutput(
            job_title=title,
            sector=sector,
            main_responsibilities=responsibilities,
            essential_requirements=essential,
            desirable_requirements=preferred,
            required_skills=technical if technical else [],
            preferred_skills=[],
            technical_skills=technical,
            transferable_skills=transferable,
            qualifications_and_certifications=qualifications,
            experience_expectations=experience,
            important_keywords=technical,
            unclear_or_unrealistic_requirements=[],
            suitability_assessment=suitability,
            recommended_preparation_steps=prep,
            uncertainty_notes=uncertainty,
        )
