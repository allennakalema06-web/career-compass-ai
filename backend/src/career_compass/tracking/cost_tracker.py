"""Token usage and cost tracking.

Estimates token counts with tiktoken and logs usage to SQLite.
Costs are stored as micros (integer) to avoid floating-point rounding.
"""

import tiktoken
from sqlalchemy.orm import Session

from career_compass.db.models import TokenUsageLog

# OpenAI gpt-4o-mini pricing (per 1M tokens), usd
_MODEL_PRICING = {
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
    "gpt-4o": {"input": 2.50, "output": 10.00},
}


def _encoding_for(model: str):
    try:
        return tiktoken.encoding_for_model(model)
    except KeyError:
        return tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str, model: str = "gpt-4o-mini") -> int:
    enc = _encoding_for(model)
    return len(enc.encode(text or ""))


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    pricing = _MODEL_PRICING.get(model, _MODEL_PRICING["gpt-4o-mini"])
    cost = (
        input_tokens * pricing["input"] / 1_000_000
        + output_tokens * pricing["output"] / 1_000_000
    )
    return round(cost, 6)


def log_token_usage(
    db: Session,
    conversation_id: str | None,
    model: str,
    input_tokens: int,
    output_tokens: int,
    operation_tag: str,
) -> None:
    total = input_tokens + output_tokens
    cost_usd = estimate_cost_usd(model, input_tokens, output_tokens)
    db.add(
        TokenUsageLog(
            conversation_id=conversation_id,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total,
            estimated_cost_usd=round(cost_usd * 1_000_000),  # micros
            operation_tag=operation_tag,
        )
    )
    db.commit()
