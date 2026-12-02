"""The cost of a model usage by the Installation price table (D106): the Platform's only price calculation, used
by the job for the conduct and project tables and by the job for the people tables.

- **The table** is the `prices/1` from the Installation base (`base/precos.json`, from c7), already read by the job:
  the five prices per model, in dollars per million tokens, the version, the validity and the exchange rate (reais
  per dollar). This file reads no file at all: it receives the object.
- **`TO_CONFIRM`** in place of a price, or a model outside the table, leaves the cost of that row empty; the tokens
  stay. The exchange rate as `TO_CONFIRM` leaves the reais empty, and the dollars stay. Without a table, every cost
  stays empty.
- **The value is the table's API price, not the invoice.** The request multipliers (fast mode, inference in a single
  country) and the price tier by request size are left out (base README); so, when the source carries its own cost
  (`source_cost_usd`), it goes alongside, and `differs_from_source` flags a difference above the threshold (default
  10%) and above US$ 0.01 (below that it is rounding; X6 of 7a).
- **The cache savings** (`cache_savings_usd` and `cache_savings_brl`) are net: what the cache read saved relative
  to the input price, minus what the cache write cost beyond the input. It can come out negative (cache written and
  little read). In dollars, it stands without the exchange rate.
"""

from __future__ import annotations

from datetime import datetime, timezone

SCHEMA = "prices/1"
TO_CONFIRM = "TO_CONFIRM"
PRICES = ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h")
TOKENS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_5m_tokens", "cache_write_1h_tokens")
BRL_PARTS = ("input_cost_brl", "output_cost_brl", "cache_read_cost_brl", "cache_write_cost_brl")
# the cost columns, the same in every cost table (projeto_custo, the reviews and load_cost)
COLUMNS = (("model",) + TOKENS + ("cost_usd",) + BRL_PARTS +
           ("cost_brl", "cache_savings_usd", "cache_savings_brl", "price_version", "exchange_rate", "source_cost_usd",
            "differs_from_source"))
DIVERGENCE = 0.10
DIVERGENCE_FLOOR_USD = 0.01
PER_MILLION = 1_000_000
DECIMALS = 6


class PriceTableRejected(ValueError):
    """The `prices/1` outside the format. The message states the field, never the value."""


def _value(v, where: str):
    """The non-negative number, or None for `TO_CONFIRM`."""
    if v == TO_CONFIRM:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
        raise PriceTableRejected(f"{where}: neither a non-negative number nor {TO_CONFIRM}")
    return float(v)


def check_prices(table) -> dict | None:
    """The normalized table, {version, valid_from, exchange_rate, models: {id: {price: float or None}}}, or None
    without a table."""
    if table is None:
        return None
    if not isinstance(table, dict) or table.get("schema") != SCHEMA:
        raise PriceTableRejected(f"the table is not {SCHEMA}")
    version = table.get("version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise PriceTableRejected("version: an integer from 1 on")
    if table.get("currency") != "USD":
        raise PriceTableRejected("currency: only USD")
    models = table.get("models")
    if not isinstance(models, dict):
        raise PriceTableRejected("models: not an object")
    normalized = {}
    for m, p in models.items():
        if not isinstance(p, dict) or set(p) != set(PRICES):
            raise PriceTableRejected(f"the model {m}: the prices are {', '.join(PRICES)}")
        normalized[m] = {k: _value(p[k], f"{m}.{k}") for k in PRICES}
    return {"version": version, "valid_from": table.get("valid_from"),
            "exchange_rate": _value(table.get("exchange_rate_brl"), "exchange_rate_brl"), "models": normalized}


def _r(x):
    return None if x is None else round(x, DECIMALS)


def diverges(computed, from_source, threshold: float = DIVERGENCE) -> bool | None:
    """True when the source cost differs from the computed one by more than `threshold` (fraction; default 10%) and by
    more than US$ 0.01; None when one of the two is missing."""
    if computed is None or from_source is None:
        return None
    difference = abs(from_source - computed)
    return difference > DIVERGENCE_FLOOR_USD and difference > threshold * computed


def cost(usage: dict, prices: dict | None, threshold: float = DIVERGENCE) -> dict:
    """The cost columns of a usage ({model, the five tokens, source_cost_usd?}), by the already checked table.
    `threshold` is the one for `differs_from_source` (the Installation configuration)."""
    row = {"model": usage.get("model"), **{t: usage.get(t) for t in TOKENS},
           **{c: None for c in COLUMNS if c != "model" and c not in TOKENS}}
    row["source_cost_usd"] = _r(usage.get("source_cost_usd"))
    if prices is None:
        return row
    row["price_version"], row["exchange_rate"] = prices["version"], prices["exchange_rate"]
    p = prices["models"].get(row["model"])
    toks = [usage.get(t) for t in TOKENS]
    if p is None or any(v is None for v in p.values()) or any(t is None for t in toks):
        return row
    i, o, read, w5, w1 = (t / PER_MILLION for t in toks)
    usd = {"input": i * p["input"], "output": o * p["output"], "read": read * p["cache_read"],
           "write": w5 * p["cache_write_5m"] + w1 * p["cache_write_1h"]}
    row["cost_usd"] = _r(sum(usd.values()))
    row["differs_from_source"] = diverges(row["cost_usd"], row["source_cost_usd"], threshold)
    saved = read * (p["input"] - p["cache_read"])
    extra = w5 * (p["cache_write_5m"] - p["input"]) + w1 * (p["cache_write_1h"] - p["input"])
    row["cache_savings_usd"] = _r(saved - extra)
    rate = prices["exchange_rate"]
    if rate is None:
        return row
    parts = [_r(usd[k] * rate) for k in ("input", "output", "read", "write")]
    row.update(zip(BRL_PARTS, parts))
    row["cost_brl"] = _r(sum(parts))
    row["cache_savings_brl"] = _r((saved - extra) * rate)
    return row


K_MIN = 3  # 3c suppression (k = 3): a cell with fewer projects or people than this shows no value
GRACE_DAYS = 7  # X2 of 7a: the month total comes out only after the month closes, with this slack, and then does not change


def month_of(text) -> str:
    """The first day of the month of an ISO date or date-time (`AAAA-MM-01`)."""
    return str(text)[:7] + "-01"


def next_month(month: str) -> str:
    y, m = int(month[:4]), int(month[5:7])
    return f"{y + (m == 12)}-{m % 12 + 1:02d}-01"


def _seconds(text) -> float:
    d = datetime.fromisoformat(str(text).strip().replace("Z", "+00:00"))
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def publishable(month: str, now, grace_days: int = GRACE_DAYS) -> bool:
    """Month M comes out from day `grace_days` of M+1 onwards (X2)."""
    return _seconds(now) >= _seconds(next_month(month) + "T00:00:00+00:00") + grace_days * 86400


def band(n: int, k: int = K_MIN) -> str:
    """The published count, by R5 of 3c: `<k`, `k-9`, `10-19` or the number from 20 on (`k` is 3 by default)."""
    if n < k:
        return f"<{k}"
    if n >= 20:
        return str(n)
    return f"{max(k, 10)}-19" if n >= 10 else f"{k}-9"


def suppress(row: dict) -> dict:
    """The cost row with no value: tokens and costs empty. The model, the version and the exchange rate stay."""
    kept = ("model", "price_version", "exchange_rate")
    return {c: (v if c in kept or c not in COLUMNS else None) for c, v in row.items()}


def sum_usage(usages) -> dict:
    """The tokens and the source cost summed; an empty token in any usage leaves the total empty (it is not filled in)."""
    total = {t: 0 for t in TOKENS}
    total["source_cost_usd"] = 0.0
    for u in usages:
        for t in TOKENS:
            total[t] = None if total[t] is None or u.get(t) is None else total[t] + u[t]
        f = u.get("source_cost_usd")
        total["source_cost_usd"] = None if total["source_cost_usd"] is None or f is None else total["source_cost_usd"] + f
    return total
