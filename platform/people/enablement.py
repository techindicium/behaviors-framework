"""The effect of an enablement action: did the team's practice change more than the company's?

The enablement team keeps a small file of the actions it took (`enablement-actions/1`; the path is the
Installation's `enablement_actions`). Each action names a team, a behavior or a dimension, the day it was done and a
short description. No person goes in it. The load reads the file whole: one entry out of format, a team not in the
roster, an item not in the catalog, or a day after the load's `as_of`, and the whole file is refused with a fixed
message (`ActionsRefused`); the load goes on without it and the table comes out empty.

The comparison, with no clock (everything from `as_of`):
- **before:** the calendar month before the action's month. The action's own month mixes days before and after it;
  the month before is entirely before it;
- **after:** the calendar month that holds the day `wait_days` after the action (`action_wait_days`, 30 by default),
  and never the action's own month. Until that month has ended on `as_of`, the action is `waiting`;
- in each of the two months, the practice frequency of the team and of the company (`practice_frequency`: the
  conversations where the practice showed up over the conversations judged, the company tables' main measure; the
  per-situation `practice_rate` sits near 100% for most behaviors, because a miss needs a visible contrary act, so a
  change would rarely show in it), as the company tables compute it (`aggregates.compute` with the calendar month as
  the window): the same groups, the same `k` and the same suppression, complementary included;
- **effect** = the team's change minus the company's change, in percentage points.

Calendar months, not windows ending on the action day: the enablement team writes the dates, and windows it could
move day by day would let two actions a day apart isolate one day of one team.

The status: `waiting` (the after month has not ended), `too_little_to_conclude` (any of the four frequencies is
missing: suppressed, for fewer than `k` people, a complementary cell, a behavior in calibration or a team below `k` that
joined `other_teams`; or with no conversation judged in the month), or `measured`. A month with conversations judged
but none with the situation has a frequency of 0, and counts. Only `measured` has numbers; the other
two have none, so a hidden cell never comes back through the effect. Every number comes from the code. The effect is a
comparison, not a proof that the action caused the change.

The table carries frequencies only, never a count or a people band: with no denominator, no subtraction across actions,
across teams or against the 90-day company table gives back a hidden count. Keep it that way.

Standard library only. Does not depend on the clock.
"""

from __future__ import annotations

import calendar
import json
import re
from datetime import date, timedelta
from pathlib import Path

import aggregates
import contract

SCHEMA = "enablement-actions/1"
DEFAULT_WAIT_DAYS = 30
WAITING, TOO_LITTLE, MEASURED = "waiting", "too_little_to_conclude", "measured"
STATUSES = (WAITING, TOO_LITTLE, MEASURED)
MAX_DESCRIPTION = 200
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_KEYS = {"team", "date", "description"}

REFUSED = "enablement actions file refused ({reason}): the load ignored it; fix the file and run again"
UNREADABLE = "enablement actions file refused (not readable as JSON): the load ignored it; fix the file and run again"


class ActionsRefused(ValueError):
    """The actions file cannot be used. The message is fixed: the entry number and the rule, never a value."""


def check_wait_days(days) -> int:
    if isinstance(days, bool) or not isinstance(days, int) or days < 1:
        raise ValueError("action_wait_days: an integer from 1 up")
    return days


def check_path(path) -> None:
    if path is not None and not (isinstance(path, str) and path.strip()):
        raise ValueError("enablement_actions: the path of the actions file, or null")


def _no_repeats(pairs):
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("repeated key")
    return dict(pairs)


def read(path) -> object:
    """The file's JSON (UTF-8, with or without the mark; a repeated key is invalid). Otherwise, `ActionsRefused`."""
    try:
        return json.loads(Path(path).read_bytes().decode("utf-8-sig"), object_pairs_hook=_no_repeats)
    except (OSError, ValueError, UnicodeDecodeError):
        raise ActionsRefused(UNREADABLE) from None


def _refuse(reason: str):
    raise ActionsRefused(REFUSED.format(reason=reason))


def check(data, teams, catalog: list[dict], as_of: str) -> list[dict]:
    """The checked actions, `[{team, item_type, item, date, description}]` in key order. The whole file or nothing."""
    if not isinstance(data, dict) or set(data) != {"schema", "actions"} or data["schema"] != SCHEMA:
        _refuse(f"needs {{schema: {SCHEMA}, actions: [...]}}")
    if not isinstance(data["actions"], list):
        _refuse("actions is not a list")
    behaviors = {c["name"] for c in catalog}
    limit = date.fromisoformat(as_of)
    out, seen = [], set()
    for n, a in enumerate(data["actions"], 1):
        if not isinstance(a, dict):
            _refuse(f"entry {n}: not an object")
        items = [k for k in ("behavior", "dimension") if k in a]
        if len(items) != 1 or set(a) != _KEYS | set(items):
            _refuse(f"entry {n}: needs team, date, description and one of behavior or dimension")
        item_type = items[0]
        if not isinstance(a[item_type], str):
            _refuse(f"entry {n}: {item_type} is not a text")
        if not isinstance(a["team"], str) or a["team"] not in teams:
            _refuse(f"entry {n}: team not in the roster")
        if item_type == "behavior" and a["behavior"] not in behaviors:
            _refuse(f"entry {n}: behavior not in the catalog")
        if item_type == "dimension" and a["dimension"] not in contract.DIMENSIONS:
            _refuse(f"entry {n}: unknown dimension")
        try:
            if not isinstance(a["date"], str) or not _DAY.fullmatch(a["date"]):
                raise ValueError
            day = date.fromisoformat(a["date"])
        except ValueError:
            _refuse(f"entry {n}: date is not YYYY-MM-DD")
        if day > limit:
            _refuse(f"entry {n}: date after the load's as_of")
        d = a["description"]
        if not isinstance(d, str) or not d.strip() or len(d) > MAX_DESCRIPTION or "@" in d:
            _refuse(f"entry {n}: description is 1 to {MAX_DESCRIPTION} characters, without an e-mail")
        key = (a["team"], item_type, a[item_type], a["date"])
        if key in seen:
            _refuse(f"entry {n}: the same action twice")
        seen.add(key)
        out.append({"team": a["team"], "item_type": item_type, "item": a[item_type], "date": a["date"],
                    "description": d.strip()})
    return sorted(out, key=lambda x: (x["team"], x["item_type"], x["item"], x["date"]))


def _month_after(d: date) -> date:
    """The first day of the month after that of `d`."""
    return (d.replace(day=1) + timedelta(days=32)).replace(day=1)


def months(action_day: date, wait_days: int) -> tuple[date, date]:
    """(the before month, the after month), each as its last day."""
    first = action_day.replace(day=1)
    before = first - timedelta(days=1)
    target = max(action_day + timedelta(days=wait_days), _month_after(action_day))
    after = target.replace(day=calendar.monthrange(target.year, target.month)[1])
    return before, after


def _month_frequencies(individual, catalog, end: date, k: int) -> dict:
    """{(group_code, item_type, item): practice_frequency or None} of the calendar month that ends on `end`, from the
    company computation (its groups and its suppression, complementary included). A suppressed cell is None."""
    rows = aggregates.compute(individual, catalog, end.isoformat(), "", window_days=end.day - 1,
                              k=k)["company_behavior_practice"]
    return {(r["group_code"], r["item_type"], r["item"]): None if r["suppressed"] else r["practice_frequency"]
            for r in rows}


def rows(actions: list[dict], individual: dict, catalog: list[dict], as_of: str, wait_days: int, k: int,
         written_at: str) -> list[dict]:
    """The `enablement_action_effect` rows, one per action."""
    limit = date.fromisoformat(as_of)
    cache: dict = {}

    def frequencies(end: date) -> dict:
        if end not in cache:
            cache[end] = _month_frequencies(individual, catalog, end, k)
        return cache[end]

    out = []
    for a in actions:
        before, after = months(date.fromisoformat(a["date"]), wait_days)
        row = {"group_code": a["team"], "item_type": a["item_type"], "item": a["item"], "action_date": a["date"],
               "description": a["description"], "month_before": before.isoformat(),
               "month_after": after.isoformat(), "team_frequency_before": None, "team_frequency_after": None,
               "company_frequency_before": None, "company_frequency_after": None, "team_change": None,
               "company_change": None, "effect": None, "status": WAITING, "written_at": written_at}
        if after <= limit:
            four = [frequencies(m).get((g, a["item_type"], a["item"]))
                    for m in (before, after) for g in (a["team"], aggregates.COMPANY)]
            if any(v is None for v in four):
                row["status"] = TOO_LITTLE
            else:
                tb, cb, ta, ca = four
                row.update(team_frequency_before=tb, team_frequency_after=ta, company_frequency_before=cb,
                           company_frequency_after=ca, team_change=ta - tb, company_change=ca - cb, effect=(ta - tb) - (ca - cb),
                           status=MEASURED)
        out.append(row)
    return out
