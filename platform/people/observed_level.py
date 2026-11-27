"""The observed level rule (M26, front 1c; D99, the spec's D-P24). The logic lives in one place: `perfil.py` uses it
in the session, over `practice/1`, and the module, over the `person_behavior_observation` table, also at a client
without the BEP.

The rule is the spec's, §3.1, "A regra do nível observado, em casos", with one tightening (N1, below):
  - **input:** the person's rows in the 90-day window before the calculation date (`as_of - 90 days <= day <= as_of`).
    Only confirmed, non-guided occurrences of a `measured` behavior count, with verdict `true` or `false`. A judged
    conversation is a conversation with at least one row in the window, whatever the verdict (in the module, also
    one that is only in `judged_conversation`, through the `conversations` parameter);
  - **sample status:** `none_measured` when the catalog has no `measured` behavior (beats the others); `complete` with 6
    judged conversations or more in 3 different ISO weeks or more; `partial` with 2 or more that do not make the
    complete one; `few_data` with fewer than 2;
  - **counted:** the behavior with a trigger in 3 conversations or more (`complete`) or in 2 or more (`partial`).
    **Practiced:** `true` in 2/3 or more of its occurrences. **Sustained opportunity:** only in a counted behavior
    (N1, the orchestrator's decision, which tightens the letter of §3.1: an isolated `false`, without a sample to
    count, does not bring the level down), `false` in more than half of its last 5 conversations with a trigger (or
    of those there are); the conversation has `false` when it has at least one `false` occurrence, and the last ones
    are the most recent by day (and by id, on a tie);
  - **portrait OK for N** (1 or 2): at least 2 counted behaviors of level N, all counted ones of level N
    practiced, and no behavior of level up to N in sustained opportunity;
  - **value:** null ("sem evidência"); 1 with portrait OK for 1; 2 with OK for 1 and for 2; never 3 or 4. In
    `none_measured` and `few_data`, null. `partial` is only shown: `value_for_promotion` ignores it.

The provisional `measured` (`answer_key: not_validated`) counts as `measured`; the report and the portrait show the mark.

It is one of the six pieces the package carries (D76): standard library only. It does not depend on the clock: the
date comes from the caller.
"""

from __future__ import annotations

from datetime import date, timedelta

RULE_VERSION = "1"
WINDOW_DAYS = 90
COMPLETE, PARTIAL, FEW_DATA, NONE_MEASURED = "complete", "partial", "few_data", "none_measured"
SAMPLE_STATUSES = (COMPLETE, PARTIAL, FEW_DATA, NONE_MEASURED)
MEASURED = "measured"  # the catalog status that counts (`catalog.MEASURED`; this piece goes alone in the package)
COMPLETE_CONVERSATIONS = 6
COMPLETE_WEEKS = 3
PARTIAL_CONVERSATIONS = 2
COMPLETE_TRIGGERS = 3
PARTIAL_TRIGGERS = 2
LAST_N = 5
# the two vocabularies: the one of `practice/1` (true, false, na) and the table's (practiced, missed, na)
_VERDICT = {"true": "true", "false": "false", "na": "na", "practiced": "true", "missed": "false"}


def _day(value) -> date:
    return date.fromisoformat(str(value)[:10])


def _normalize(row: dict) -> dict:
    """A row of `practice/1` (`conversation`, `at`, `behavior`, `verdict`, `guided`, `confirmed`) or of
    `person_behavior_observation` (`conversation_id`, `day`, `behavior`, `verdict`, `guided`; every row of the table
    is already confirmed) in the same format."""
    if "conversation_id" in row:
        return {"conversation": row["conversation_id"], "behavior": row["behavior"], "day": _day(row["day"]),
                "verdict": _VERDICT.get(str(row.get("verdict"))), "guided": row.get("guided") is True,
                "confirmed": True}
    return {"conversation": row["conversation"],
            "behavior": row["behavior"],
            "day": _day(row["day"] if row.get("day") else row["at"]),
            "verdict": _VERDICT.get(str(row.get("verdict"))),
            "guided": row.get("guided") is True,
            "confirmed": row.get("confirmed", True) is not False}


def _catalog_levels(catalog) -> dict[str, dict]:
    """{behavior: {expected_level, status}}, from the `catalog.load` list or from a dictionary."""
    if isinstance(catalog, dict):
        return {b: {"expected_level": int(c["expected_level"]), "status": c["status"]} for b, c in catalog.items()}
    return {c["name"]: {"expected_level": int(c["expected_level"]), "status": c["status"]} for c in catalog}


def compute(rows, catalog, as_of, window_days: int = WINDOW_DAYS, conversations=None) -> dict:
    """The observed level of a person at `as_of` (`AAAA-MM-DD`): {value, sample_status, computed_on, rule_version,
    conversations_in_window, weeks, by_behavior}. `by_behavior` only has the `measured` behaviors.

    `conversations`: in the module, the person's `judged_conversation` rows (`conversation_id`, `day`). The occurrences
    table only has the confirmed ones, and a judged conversation without a confirmed occurrence would count in the session
    (`practice/1` brings the row) and not in the module; with `conversations`, both sides count the same window."""
    as_of_day = _day(as_of)
    cat = _catalog_levels(catalog)
    measured = sorted(b for b, c in cat.items() if c["status"] == MEASURED)
    start = as_of_day - timedelta(days=window_days)
    in_window = [n for n in map(_normalize, rows) if start <= n["day"] <= as_of_day]
    judged = [(c.get("conversation", c.get("conversation_id")),
               _day(c.get("day") or c.get("at"))) for c in conversations or ()]
    conversations = {}
    for cid, day in [(n["conversation"], n["day"]) for n in in_window] + [j for j in judged if start <= j[1] <= as_of_day]:
        conversations[cid] = min(day, conversations.get(cid, day))
    weeks = {d.isocalendar()[:2] for d in conversations.values()}
    if not measured:
        sample_status = NONE_MEASURED
    elif len(conversations) >= COMPLETE_CONVERSATIONS and len(weeks) >= COMPLETE_WEEKS:
        sample_status = COMPLETE
    elif len(conversations) >= PARTIAL_CONVERSATIONS:
        sample_status = PARTIAL
    else:
        sample_status = FEW_DATA
    threshold = COMPLETE_TRIGGERS if sample_status == COMPLETE else PARTIAL_TRIGGERS
    decides = sample_status in (COMPLETE, PARTIAL)

    by_behavior: dict[str, dict] = {}
    for b in measured:
        occs = [n for n in in_window if n["behavior"] == b and n["confirmed"] and not n["guided"]
                and n["verdict"] in ("true", "false")]
        triggered: dict = {}  # conversation → (day, has false)
        for o in occs:
            day, has_false = triggered.get(o["conversation"], (o["day"], False))
            triggered[o["conversation"]] = (min(day, o["day"]), has_false or o["verdict"] == "false")
        practiced = sum(1 for o in occs if o["verdict"] == "true")
        missed = len(occs) - practiced
        counted = decides and len(triggered) >= threshold
        last = sorted(triggered.items(), key=lambda kv: (kv[1][0], str(kv[0])))[-LAST_N:]
        by_behavior[b] = {"triggered_conversations": len(triggered), "practiced_count": practiced,
                          "missed_count": missed, "counted": counted,
                          "practiced": counted and 3 * practiced >= 2 * len(occs),
                          "sustained_missed": counted and 2 * sum(1 for _, (_, f) in last if f) > len(last)}

    def portrait_ok(n: int) -> bool:
        counted_ones = [b for b in by_behavior if cat[b]["expected_level"] == n and by_behavior[b]["counted"]]
        return (len(counted_ones) >= 2 and all(by_behavior[b]["practiced"] for b in counted_ones)
                and not any(by_behavior[b]["sustained_missed"] for b in by_behavior
                            if cat[b]["expected_level"] <= n))

    value = None
    if decides and portrait_ok(1):
        value = 2 if portrait_ok(2) else 1
    return {"value": value, "sample_status": sample_status, "computed_on": as_of_day.isoformat(),
            "rule_version": RULE_VERSION, "conversations_in_window": len(conversations), "weeks": len(weeks),
            "by_behavior": by_behavior}


def value_for_promotion(result: dict) -> int | None:
    """The value the promotion rule may use: only that of the complete sample. `partial` is only shown (D-P24)."""
    return result["value"] if result.get("sample_status") == COMPLETE else None
