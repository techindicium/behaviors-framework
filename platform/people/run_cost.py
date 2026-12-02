"""The cost of the people load (D106; X5 and Y1 of 7a): the rows of `load_cost`, without a person (D97).

The price calculation is the one in `monitoring/cost.py` (the only one in the Platform); here it is only
accumulated and suppressed.

- **Only the month's total, no row per run (Y1).** One row per run, next to the total, allowed subtraction: the total
  minus the published runs gave the usage of the withheld run, of one person on one day. The run is an operational
  detail; the job summary shows it to whoever operates, with counts only.
- **The accumulated total:** each run adds to the total of its month, in the restricted storage
  (`<restricted>/cost/<YYYY-MM>.json`, with the `person_id` only to count distinct people; deletion removes them). A run
  that falls in an already published month goes to the next one, with `late`. Without restricted storage, there is
  no total.
- **The published month:** comes out after the month closes, with the grace period (X2, default 7 days), and from then
  on does not change (the file keeps `published_at` and no `person_id`). One `count` row (the conversations that
  went to the judge and those left out by the cap and by the budget) and one per stage × model, from the summary of
  `model.judge_dossiers`. Without usage (model not turned on), the `no_usage` row, with `model = unknown`.
  **With fewer than `k` people in the month (the minimum group, 3 by default), everything comes out suppressed,
  including the count.**
- No row carries cost per conversation, per day, per dimension or per person.
- The table's columns are in English (product decision, 2026-11-25): the cost columns are those of
  `monitoring/cost.py`, with the same names; only the run's counts are renamed here (`COUNT_COLUMNS`).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_PLATFORM = Path(__file__).resolve().parents[1]
if str(_PLATFORM) not in sys.path:
    sys.path.insert(0, str(_PLATFORM))

from monitoring import cost as pricing  # noqa: E402
import restricted_layout as layout  # noqa: E402

MODEL, NO_USAGE, COUNT = "model", "no_usage", "count"
UNKNOWN, NONE = "unknown", "none"
STAGE_COLLECTION, STAGE_JUDGE = "collection", "judge"
COUNTS = ("conversations", "over_cap", "over_budget")
DIR = layout.COST


# the run's counts → the `load_cost` column (the cost columns of `monitoring/cost.py` already have the table's names)
COUNT_COLUMNS = {"conversations": "conversations", "over_cap": "excluded_by_cap",
                    "over_budget": "excluded_by_budget"}
# the model usage keys (`model.TOKENS`), in the order of `monitoring/cost.TOKENS`
_MODEL_TOKENS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_5m_tokens",
                     "cache_write_1h_tokens")


def _empty() -> dict:
    return {c: None for c in pricing.COLUMNS}


def _row(loaded_at, month, stage, usage_origin, people, late, counts, usage) -> dict:
    return {"loaded_at": loaded_at, "month": month, "stage": stage, "usage_origin": usage_origin, "people": people,
            "late": late, **{COUNT_COLUMNS[c]: (counts or {}).get(c) for c in COUNTS},
            **{c: v for c, v in usage.items() if c in pricing.COLUMNS}}


def _usages(model_usage) -> list[dict]:
    """[{stage, model, the five tokens}] from the judge's summary (the stage is `judge` when absent; the dimension is
    not kept)."""
    return [{"stage": u.get("stage", STAGE_JUDGE), "model": u["model"],
             **{t: u.get(m, 0) for t, m in zip(pricing.TOKENS, _MODEL_TOKENS)}} for u in (model_usage or [])]


# ------------------------------------------------------------------------------------------- the month's total

def _file(restricted: Path, month: str) -> Path:
    return restricted / DIR / f"{month[:7]}.json"


def _read(p: Path) -> dict | None:
    return json.loads(p.read_bytes().decode("utf-8")) if p.is_file() else None


def _write(p: Path, data: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8") + b"\n")


def accumulate(restricted: Path, loaded_at: str, person_ids, counts: dict, model_usage) -> str:
    """Adds the run to the total of its month, or to the first following month not yet published. Returns the month."""
    month = pricing.month_of(loaded_at)
    while (_read(_file(restricted, month)) or {}).get("published_at"):
        month = pricing.next_month(month)
    p = _file(restricted, month)
    a = _read(p) or {"month": month, "published_at": None, "people": [], "late": False, "runs": 0,
                    "counts": {c: 0 for c in COUNTS}, "usage": {}}
    a["people"] = sorted(set(a["people"]) | set(person_ids))
    a["late"] = a["late"] or month != pricing.month_of(loaded_at)
    a["runs"] += 1
    for c in COUNTS:
        a["counts"][c] += int(counts.get(c) or 0)
    for u in _usages(model_usage):
        key = f"{u['stage']}|{u['model']}"
        total = a["usage"].setdefault(key, {t: 0 for t in pricing.TOKENS})
        for t in pricing.TOKENS:
            total[t] += u[t]
    _write(p, a)
    return month


def publish(restricted: Path, loaded_at: str, prices, grace_days: int = pricing.GRACE_DAYS,
             threshold: float = pricing.DIVERGENCE, k: int = pricing.K_MIN) -> list[dict]:
    """The rows of the months that close now. Marks each one as published and removes its `person_id`. `k` is the
    minimum group (`K_MIN` or more)."""
    k = max(k, pricing.K_MIN)
    rows = []
    for p in sorted((restricted / DIR).glob("*.json")) if (restricted / DIR).is_dir() else ():
        a = _read(p)
        if a.get("published_at") or not pricing.publishable(a["month"], loaded_at, grace_days):
            continue
        n = len(a["people"])
        suppressed = n < k
        band = pricing.band(n, k)
        base = (loaded_at, a["month"])
        counts = {c: (None if suppressed else v) for c, v in a["counts"].items()}
        rows.append(_row(*base, STAGE_COLLECTION, COUNT, band, a["late"], counts,
                             {**_empty(), "model": NONE}))
        if not a["usage"]:
            rows.append(_row(*base, STAGE_JUDGE, NO_USAGE, band, a["late"], None,
                                 {**_empty(), "model": UNKNOWN}))
        for key, tokens in sorted(a["usage"].items()):
            stage, model = key.split("|", 1)
            usage = pricing.cost({"model": model, **tokens}, prices, threshold)
            rows.append(_row(*base, stage, MODEL, band, a["late"], None,
                                 pricing.suppress(usage) if suppressed else usage))
        _write(p, {**a, "people": [], "people_band": band, "published_at": loaded_at})
    return rows


def remove_people(restricted: Path, person_ids) -> int:
    """Deletion: removes the `person_id` from the totals still open. Returns in how many months someone was removed."""
    removed, n = set(person_ids), 0
    for p in sorted((restricted / DIR).glob("*.json")) if (restricted / DIR).is_dir() else ():
        a = _read(p)
        if removed & set(a.get("people", [])):
            _write(p, {**a, "people": sorted(set(a["people"]) - removed)})
            n += 1
    return n
