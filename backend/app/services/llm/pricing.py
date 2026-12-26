"""Published list prices, used only for labelled estimates.

Read from the official Google and xAI pricing pages on 2026-12-19 and OpenAI's
on 2026-12-26 (standard tier, text, prompts under 200k tokens). Estimates ignore free-tier allowances
and cache discounts, so the real bill can be lower. A model missing from this
table yields no estimate rather than a guess.
"""

from datetime import date
from decimal import Decimal

# model -> [(effective from, USD per 1M input, USD per 1M output)], oldest first
PRICES: dict[str, list[tuple[date, str, str]]] = {
    "gemini-3.5-flash-lite": [(date.min, "0.30", "2.50")],
    "gemini-3.6-flash": [(date.min, "0.75", "3.75"), (date(2027, 1, 1), "1.50", "7.50")],
    "gemini-3.8-flash": [(date.min, "0.75", "3.75"), (date(2027, 1, 1), "1.50", "7.50")],
    "gpt-6-luna": [(date.min, "0.10", "0.50")],
    "gpt-6.1-terra": [(date.min, "1.00", "5.00")],
    "gpt-6.2-sol": [(date.min, "2.00", "10.00")],
    "gpt-6.3-astra": [(date.min, "8.00", "40.00")],
    "grok-4.3": [(date.min, "1.25", "2.50")],
    "grok-4.5": [(date.min, "2.00", "6.00")],
    "grok-4.6": [(date.min, "2.00", "6.00")],
    "grok-4.7": [(date.min, "2.00", "6.00")],
}


def estimate_cost(
    model: str, input_tokens: int | None, output_tokens: int | None, on: date | None = None
) -> Decimal | None:
    if input_tokens is None or output_tokens is None or model not in PRICES:
        return None
    on = on or date.today()
    _, price_in, price_out = [p for p in PRICES[model] if p[0] <= on][-1]
    total = Decimal(price_in) * input_tokens + Decimal(price_out) * output_tokens
    return total / Decimal(1_000_000)
