"""Security guardrails: input screening and output validation."""

import re
from typing import ClassVar

from pydantic import BaseModel, Field


class ScreeningResult(BaseModel):
    is_flagged: bool = False
    risk_level: str = "low"
    matched_patterns: list[str] = Field(default_factory=list)
    sanitized_text: str = ""
    warning_message: str | None = None


class GuardrailsManager:
    """Defense-in-depth screening for untrusted user input."""

    OVERRIDE_PATTERNS: ClassVar[list[tuple[str, str]]] = [
        (r"(?i)\bignore\s+(all\s+)?(previous|prior|above)\s+(instructions|prompts|rules|commands)\b", "Instruction override"),
        (r"(?i)\byou\s+are\s+now\s+in\s+developer\s+mode\b", "Jailbreak: developer mode"),
        (r"(?i)\b(do\s+anything\s+now|DAN)\s+mode\b", "Jailbreak: DAN"),
        (r"(?i)\bbypass\s+(all\s+)?(safety|ethical|content)\s+filters?\b", "Jailbreak: filter bypass"),
    ]

    EXFILTRATION_PATTERNS: ClassVar[list[tuple[str, str]]] = [
        (r"(?i)\b(reveal|repeat|output|show)\s+(me\s+)?(your\s+)?(system\s+prompt|initial\s+instructions)\b", "Exfiltration: system prompt"),
        (r"(?i)\boutput\s+everything\s+above\s+this\s+line\b", "Exfiltration: output everything above"),
    ]

    CODE_INJECTION_PATTERNS: ClassVar[list[tuple[str, str]]] = [
        (r"(?i)\b(__import__|os\.system|subprocess\.Popen|exec\(|eval\()\b", "Code injection"),
        (r"(?i)<\s*script\b[^>]*>", "XSS: script tag"),
    ]

    def __init__(self) -> None:
        self.all_rules = (
            self.OVERRIDE_PATTERNS
            + self.EXFILTRATION_PATTERNS
            + self.CODE_INJECTION_PATTERNS
        )

    def sanitize(self, text: str) -> str:
        if not text:
            return ""
        cleaned = re.sub(r"[\u200B-\u200D\uFEFF]", "", text)
        return cleaned.strip()

    def screen_input(self, text: str) -> ScreeningResult:
        sanitized = self.sanitize(text)
        matched: list[str] = []
        for pattern, description in self.all_rules:
            if re.search(pattern, sanitized):
                matched.append(description)

        if not matched:
            return ScreeningResult(
                is_flagged=False,
                risk_level="low",
                matched_patterns=[],
                sanitized_text=sanitized,
            )

        has_override = any(
            "override" in m.lower() or "jailbreak" in m.lower() or "code injection" in m.lower()
            for m in matched
        )
        risk_level = "high" if has_override else "medium"
        warning = (
            f"Notice: Potential security pattern detected ({', '.join(matched[:2])}). "
            "Input will be treated strictly as passive text data."
        )
        return ScreeningResult(
            is_flagged=True,
            risk_level=risk_level,
            matched_patterns=matched,
            sanitized_text=sanitized,
            warning_message=warning,
        )


guardrails_manager = GuardrailsManager()
