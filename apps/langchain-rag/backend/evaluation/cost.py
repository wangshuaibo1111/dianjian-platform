"""Token cost estimates.

Prices change frequently. Update these two constants to the current
DashScope price list before publishing numbers; keep the date in the
evaluation report.
"""
from __future__ import annotations

# RMB per 1K tokens. The defaults are placeholders (0) so the report
# never presents an invented cost figure.
PRICE_INPUT_PER_1K = 0.0
PRICE_OUTPUT_PER_1K = 0.0


def prices_configured() -> bool:
    """True when a real price table has been filled in."""
    return PRICE_INPUT_PER_1K > 0 or PRICE_OUTPUT_PER_1K > 0


def estimate_cost(token_usage: dict | None) -> float:
    """Estimate cost in RMB from a normalized usage dict."""
    if not token_usage:
        return 0.0
    input_tokens = token_usage.get("input") or 0
    output_tokens = token_usage.get("output") or 0
    cost = (
        input_tokens / 1000 * PRICE_INPUT_PER_1K
        + output_tokens / 1000 * PRICE_OUTPUT_PER_1K
    )
    return round(cost, 6)
