"""Tests for token usage and cost tracking."""

from career_compass.tracking.cost_tracker import (
    count_tokens,
    estimate_cost_usd,
)


def test_count_tokens():
    n = count_tokens("Hello world", model="gpt-4o-mini")
    assert isinstance(n, int)
    assert n > 0


def test_count_tokens_empty():
    assert count_tokens("", model="gpt-4o-mini") == 0


def test_estimate_cost_usd():
    cost = estimate_cost_usd("gpt-4o-mini", 1000, 500)
    assert isinstance(cost, float)
    assert cost >= 0
    # gpt-4o-mini: 0.15/1M input + 0.60/1M output
    expected = 1000 * 0.15 / 1_000_000 + 500 * 0.60 / 1_000_000
    assert abs(cost - round(expected, 6)) < 1e-9
