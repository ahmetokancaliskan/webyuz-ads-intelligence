"""AI cost accounting in USD micros (1 USD = 1,000,000 micros).

Prices are list prices per million tokens; per token that is the same number in
micro-dollars (e.g. $4 / 1M tokens = 4 micro-USD per token). Source: Anthropic
model and pricing table (platform.claude.com/docs/en/about-claude/pricing),
as of 2026-11. Update together with DECISIONS.md ADR-020 when prices change.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Price:
    input_micros_per_token: int
    output_micros_per_token: int


DEFAULT_MODEL = "claude-opus-5-5"

PRICES: dict[str, Price] = {
    "claude-opus-5-5": Price(4, 20),
    # Possible server-side refusal fallback target (priced so a fallback is not undercounted).
    "claude-opus-5": Price(5, 25),
    "claude-opus-4-8": Price(5, 25),
}

# Conservative token estimate before the call: 1 token per 3 characters of
# JSON/Turkish text over-estimates the real count, which is what a budget needs.
CHARS_PER_TOKEN = 3


def price_for(model: str) -> Price:
    return PRICES.get(model, PRICES[DEFAULT_MODEL])


def estimate_input_tokens(*texts: str) -> int:
    return sum(len(t) for t in texts) // CHARS_PER_TOKEN + 1


# Prompt cache multipliers on the input price, in percent: a 5-minute cache write
# costs 1.25x, a cache read 0.1x (same pricing source).
CACHE_WRITE_PCT = 125
CACHE_READ_PCT = 10


def cost_micros(
    model: str,
    input_tokens: int,
    output_tokens: int,
    *,
    cache_write_tokens: int = 0,
    cache_read_tokens: int = 0,
) -> int:
    """Cost of one call, rounded up to a whole micro-dollar."""
    p = price_for(model)
    hundredths = (
        input_tokens * p.input_micros_per_token * 100
        + cache_write_tokens * p.input_micros_per_token * CACHE_WRITE_PCT
        + cache_read_tokens * p.input_micros_per_token * CACHE_READ_PCT
        + output_tokens * p.output_micros_per_token * 100
    )
    return -(-hundredths // 100)


def worst_case_micros(model: str, input_tokens: int, max_output_tokens: int) -> int:
    """Upper bound for one call: the whole output budget used (thinking included).
    Uses the highest listed price, since a refusal fallback may serve the call."""
    worst = max(
        PRICES.values(), key=lambda p: (p.output_micros_per_token, p.input_micros_per_token)
    )
    base = price_for(model)
    p = Price(
        max(base.input_micros_per_token, worst.input_micros_per_token),
        max(base.output_micros_per_token, worst.output_micros_per_token),
    )
    # Every input token priced as a cache write (the most expensive input case).
    input_cost = -(-input_tokens * p.input_micros_per_token * CACHE_WRITE_PCT // 100)
    return input_cost + max_output_tokens * p.output_micros_per_token
