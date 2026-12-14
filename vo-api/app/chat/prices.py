"""What a model call costs, in millionths of a US dollar ("micros": whole numbers, so sums are exact on SQLite and Postgres alike).

Source of the prices: the Anthropic model table in the claude-api skill, cached 2026-11-03 (USD per million tokens, first-party API).
Cache writes are priced at 1.25 x input (the 5-minute cache). The chat sends no cache_control today, so its cache counts stay at zero.
A model that is not in the table is priced as the dearest one, so the spend cap can over-count but never under-count.
Thinking tokens are billed as output tokens and already sit inside `output_tokens`.
"""

import math
from dataclasses import dataclass
from decimal import Decimal

PRICES_AS_OF = "2026-11-03"
USAGE_KEYS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


@dataclass(frozen=True)
class Price:
    input: Decimal
    output: Decimal
    cache_write: Decimal
    cache_read: Decimal


def _p(inp: str, out: str, read: str) -> Price:
    i = Decimal(inp)
    return Price(i, Decimal(out), i * Decimal("1.25"), Decimal(read))


PRICES: dict[str, Price] = {
    "claude-sonnet-5-5": _p("2", "10", "0.10"),
    "claude-opus-5-5": _p("4", "20", "0.20"),
    # Haiku 5.5: the table gives no cache-read price; the input price is used, which over-counts (safe for a cap). Prompts over 100K tokens cost more; the chat never sends one that long.
    "claude-haiku-5-5": _p("0.10", "0.50", "0.10"),
    "claude-fable-5-2": _p("8", "40", "0.20"),
}
DEAREST = max(PRICES.values(), key=lambda p: (p.output, p.input))


def price_of(model: str) -> Price:
    return PRICES.get(model, DEAREST)


def cost_micros(model: str, usage: dict[str, int]) -> int:
    """Tokens x USD per million tokens = micro-dollars. Rounded up, so a cap is never passed by rounding."""
    p = price_of(model)
    exact = (Decimal(usage.get("input_tokens", 0)) * p.input + Decimal(usage.get("output_tokens", 0)) * p.output
             + Decimal(usage.get("cache_creation_input_tokens", 0)) * p.cache_write + Decimal(usage.get("cache_read_input_tokens", 0)) * p.cache_read)
    return math.ceil(exact)


def usd(micros: int) -> float:
    return round(micros / 1_000_000, 6)


# The client's money is the Saudi riyal, and the riyal is pegged to the US dollar at 3.75 (Saudi Central Bank, fixed since 1986). Anthropic bills
# in dollars, so the ledger keeps exact micro-dollars; the caps are set in riyals and every screen shows riyals, converted at this rate (asked by
# Ilham 2026-12-14: no dollars on screen).
SAR_PER_USD = Decimal("3.75")


def sar(micros: int) -> float:
    """Micro-dollars as riyals (six decimals; the screen rounds)."""
    return float(round(Decimal(micros) * SAR_PER_USD / 1_000_000, 6))


def sar_to_micros(amount_sar: float) -> int:
    """A cap in riyals as micro-dollars, rounded down, so rounding never raises a cap."""
    return max(0, math.floor(Decimal(str(amount_sar)) * 1_000_000 / SAR_PER_USD))
