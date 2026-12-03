"""The company aggregates (M26, front 3c; `painel-empresa.md` §2 and §6.1): the tables the panel reads, without a
person, **with the groups already merged and the cells suppressed** (suppression happens on write, never on screen).

In goes what the individual tables have (`person`, `judged_conversation`, `person_behavior_observation`), as lists
of dictionaries, and the catalog (`catalog.load`). Out comes `{company_behavior_practice, company_coverage}`, in the
columns of `people_tables.TABLES`. The job writes them, for every month that has a judged conversation.

The rules:
- **the window:** `window_days` (the Installation's `aggregate_window_days`, 90 by default) ending on `month`, the last
  day of the month (`end - window_days <= day <= end`);
- **the fold, per conversation and behavior:** a conversation's occurrences of one behavior become one verdict: with
  some `missed`, `missed`; otherwise, with some `practiced`, `practiced`; otherwise `na`, in the first category that
  applies, in this order: no situation (`no_trigger`, `out_of_scope`), not judgeable (`not_judgeable`, `gap`), judge
  unsure (`disagreement`). So `practiced + missed + the three na = conversations_judged`. In a behavior item each
  folded verdict is one conversation; in a dimension item, one conversation × behavior pair of its `measured`
  behaviors (with none, the cell comes out `calibrating`);
- **the per-conversation rates:** `practice_rate` = practiced / (practiced + missed); `situation_rate` = with the
  situation (practiced + missed) / judged; `practice_frequency` = practiced / judged (how often the practice shows
  up; `practice_rate` sits near 100% because a `missed` needs a visible contrary act);
- **the per-person rate:** a person is eligible with the item's situation in 3 or more conversations and practices
  with `practiced` in 2/3 or more of them; `people_practice_rate` = practicing / eligible. In a dimension, a
  conversation counts once: `missed` when some behavior of the dimension was missed in it, otherwise `practiced`;
- **the groups (R1, R2):** a team appears on its own with `k` or more people (from `person`, which only has those in
  the roster); the smaller ones and people without a team go to `other_teams`; if it ends up with 1 to `k - 1`, the
  smallest visible team joins it (on a tie, the first by name), until it reaches `k` or no visible team is left;
- **the row (R3):** with fewer than `k` people observed in the item, `suppressed` (`fewer_than_k_people`), with no
  number; a behavior in calibration, `suppressed` (`calibrating`), with no number. With fewer than `k` eligible, the
  per-person columns are null and `people_rate_suppressed` is true;
- **complementary suppression (S1 of 7a):** the company is the sum of the groups, so a team's hidden cell would come
  out by difference. In each practice item (the row, and apart the per-person columns) and in coverage, if a team is
  hidden, the smallest visible ones go along (`complementary`) until the hidden ones add up to `k` people and are at
  least two; with no visible one, the company's goes; if only the company's is hidden, the smallest team goes along.
  The per-conversation counts of a dimension are also the sum of those of its measured behaviors, so in each group
  the same rule runs between a dimension and its behaviors (with `k` distinct people among the hidden ones), and
  both rules repeat until no new cell is hidden;
- **the published reason (S1-d):** `fewer_than_k_people` and `complementary` are internal; in the table, both come out
  as `protection`, so the reason does not give the cell a ceiling. Calibration keeps its own reason;
- **the people counts (R5)** are text: `<k`, `k-9`, `10-19`, or the number from 20 on. The rates are integers, in
  percentage points (the neutral types have no decimal; panel §8, item 7);
- **coverage (V1):** `people_in_roster` only in the `company` slice; conversations become ratios (judged and
  unreliable over received).

`k` is `K` (3) by default; an Installation may raise it (`min_group_size`), never lower it.

Standard library only. Does not depend on the clock: `month` and `written_at` come from the caller.

The column names are in English, and so are the values (`company`, `other_teams`, the reasons).
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

import contract
from people_tables import TABLES

K = 3
MIN_TRIGGERS = 3
WINDOW_DAYS = 90
TREND_MONTHS = 3
MEASURED = "measured"  # the catalog status that counts (`catalog.MEASURED`)
COMPANY = "company"
OTHER_TEAMS = "other_teams"
TEAM = "team"
GROUP_TYPES = (COMPANY, TEAM)
BEHAVIOR, DIMENSION = "behavior", "dimension"
ITEM_TYPES = (BEHAVIOR, DIMENSION)
# S1-d of 7a: the published reason is a single one for the two protecting suppressions. Publishing `fewer_than_k_people`
# gave the cell a ceiling, and two such cells, in a sum with a small remainder, came out exact. The internal ones stay
# in here only.
SUPPRESSION_REASONS = ("protection", "calibrating")
FEWER_THAN_K, COMPLEMENTARY = "fewer_than_k_people", "complementary"
INTERNAL_REASONS = (FEWER_THAN_K, COMPLEMENTARY)
PROTECTION, CALIBRATING = SUPPRESSION_REASONS
MIXED = "mixed"  # the window has conversations judged with more than one catalog version: not comparable with another
# the folded verdict of a conversation × behavior pair, and the `na` categories in priority order
PRACTICED, MISSED = "practiced", "missed"
NA_NO_SITUATION, NA_NOT_JUDGEABLE, NA_JUDGE_UNSURE = "na_no_situation", "na_not_judgeable", "na_judge_unsure"
NA_CATEGORIES = (NA_NO_SITUATION, NA_NOT_JUDGEABLE, NA_JUDGE_UNSURE)
NA_CATEGORY = {"no_trigger": NA_NO_SITUATION, "out_of_scope": NA_NO_SITUATION, "not_judgeable": NA_NOT_JUDGEABLE,
               "gap": NA_NOT_JUDGEABLE, "disagreement": NA_JUDGE_UNSURE}
# the numbers of a practice row, null when the row is suppressed
COUNT_COLUMNS = ("conversations_judged", "conversations_with_situation", "conversations_practiced",
                 "conversations_missed", "practice_rate", "situation_rate", "practice_frequency") + NA_CATEGORIES
PEOPLE_COLUMNS = ("eligible_people", "practicing_people", "people_practice_rate")
_MONTH = re.compile(r"(\d{4})-(\d{2})(?:-(\d{2}))?")


def check_k(k) -> int:
    """The minimum group: an integer, `K` or more (an Installation may raise it, never lower it)."""
    if isinstance(k, bool) or not isinstance(k, int) or k < K:
        raise ValueError(f"min_group_size: an integer from {K} up")
    return k


def check_window(days) -> int:
    """The aggregate window in days: an integer from 1 up."""
    if isinstance(days, bool) or not isinstance(days, int) or days < 1:
        raise ValueError("aggregate_window_days: an integer from 1 up")
    return days


def month_end(month) -> date:
    """The last day of the month of `YYYY-MM` or of `YYYY-MM-DD` (which must be the last day). Otherwise,
    ValueError."""
    m = _MONTH.fullmatch(str(month))
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise ValueError("the month must be YYYY-MM or the last day of the month")
    a, mo = int(m.group(1)), int(m.group(2))
    end = date(a, mo, calendar.monthrange(a, mo)[1])
    if m.group(3) and int(m.group(3)) != end.day:
        raise ValueError("the month must be YYYY-MM or the last day of the month")
    return end


def months_before(end: date, n: int) -> date:
    """The last day of the month `n` months before that of `end`."""
    total = end.year * 12 + end.month - 1 - n
    a, m = divmod(total, 12)
    return date(a, m + 1, calendar.monthrange(a, m + 1)[1])


def months_with_conversations(conversations) -> list[str]:
    """The last day (`YYYY-MM-DD`) of each month that has a judged conversation, in order, without repeats."""
    return sorted({month_end(str(c["day"])[:7]).isoformat() for c in conversations if c.get("day")})


def band(n: int, k: int = K) -> str:
    """R5: the people count as text; below 20, only the band (`<k`, `k-9`, `10-19`)."""
    if n < k:
        return f"<{k}"
    if n >= 20:
        return str(n)
    return f"{max(k, 10)}-19" if n >= 10 else f"{k}-9"


def points(num: int, den: int) -> int | None:
    """The ratio in whole percentage points, rounded half up; null without a denominator."""
    return (200 * num + den) // (2 * den) if den else None


def _day(v) -> date:
    return date.fromisoformat(str(v)[:10])


def groups(people: list[dict], k: int = K) -> dict[str, str]:
    """{person_id: group} by rules R1 and R2. The group is the `team_id` of the visible team, or `other_teams`."""
    by_team: dict = {}
    for p in people:
        by_team.setdefault(p.get("team_id"), []).append(p["person_id"])
    visible = {t: ids for t, ids in by_team.items() if t not in (None, OTHER_TEAMS) and len(ids) >= k}
    others = [i for t, ids in by_team.items() if t not in visible for i in ids]
    while 0 < len(others) < k and visible:
        smallest = min(visible, key=lambda t: (len(visible[t]), t))
        others += visible.pop(smallest)
    g = {i: t for t, ids in visible.items() for i in ids}
    g.update({i: OTHER_TEAMS for i in others})
    return g


def _group_order(names) -> list[str]:
    """The teams in alphabetical order, with `other_teams` at the end (never a ranking)."""
    return sorted(n for n in set(names) if n != OTHER_TEAMS) + ([OTHER_TEAMS] if OTHER_TEAMS in names else [])


def _group_slices(g: dict[str, str]) -> list[tuple[str, str, list[str]]]:
    """[(slice, group, people)]: the whole company and each group of the `team` slice."""
    out = [(COMPANY, COMPANY, sorted(g))]
    for name in _group_order(g.values()):
        out.append((TEAM, name, sorted(p for p, x in g.items() if x == name)))
    return out


def _in_window(day, start: date, end: date) -> bool:
    return start <= _day(day) <= end


def window_version(conversations, catalog, start: date, end: date) -> str | None:
    """The window's label: the catalog version its conversations were judged with, or `mixed` when there is more than
    one (audit 0.12.2, pessoas-7). With no judged conversation in the window, today's catalog version."""
    seen = {c["catalog_version"] for c in conversations
              if c.get("catalog_version") and _in_window(c["day"], start, end)}
    if len(seen) > 1:
        return MIXED
    return seen.pop() if seen else (catalog[0]["catalog_version"] if catalog else None)


def _complement(teams: list[dict], company: dict | None, weight, hidden, hide, minimum: int = K,
                  partner=lambda l: True, order=lambda l: l["group_code"], people=None) -> None:
    """S1 of 7a in 3c: complementary suppression within an item. The `company` slice is the sum of the groups, so a
    group's hidden cell would come out by difference. If there is a hidden cell among the teams, the visible ones with
    the smallest `weight` are hidden too (on a tie, the first by group name) until the hidden ones add up to `minimum`
    or more and are at least two; with no visible one to hide along, the `company` one is hidden.
    `weight(l)` is the count of people behind the cell; `hidden(l)` says whether it is hidden; `hide(l)` hides it
    with the reason `complementary`; `partner(l)` says whether the visible one can be hidden along. `order(l)` breaks
    ties (the group name; another table without a person that reuses the rule passes its own key).

    The hidden set must have `minimum` **distinct** people. Here, the groups of a slice are disjoint (each person is in
    only one group), and the sum of the weights already counts distinct people. Whoever reuses the rule with cells that
    share people (the forms and months of the new behaviors) passes `people(l)`, the set of the cell's people, and the
    count becomes that of the union."""
    hidden_cells = [l for l in teams if hidden(l)]
    if not hidden_cells:
        return
    visible = sorted((l for l in teams if not hidden(l) and partner(l)), key=lambda l: (weight(l), order(l)))

    def too_few() -> bool:
        if people is None:
            return sum(weight(l) for l in hidden_cells) < minimum
        return len(set().union(*(people(l) for l in hidden_cells))) < minimum

    while too_few() or len(hidden_cells) < 2:
        if not visible:
            if company is not None and not hidden(company):
                hide(company)
            return
        l = visible.pop(0)
        hide(l)
        hidden_cells.append(l)


def fold(verdicts) -> str:
    """The folded verdict of one conversation × behavior pair, from its occurrences `[(verdict, na_reason)]`: `missed`
    beats `practiced`, which beats `na`; among the `na`, no situation beats not judgeable, which beats judge unsure. An
    `na` without a known reason counts as not judgeable."""
    verdicts = list(verdicts)
    if any(v == MISSED for v, _ in verdicts):
        return MISSED
    if any(v == PRACTICED for v, _ in verdicts):
        return PRACTICED
    categories = {NA_CATEGORY.get(r, NA_NOT_JUDGEABLE) for _, r in verdicts}
    return next(c for c in NA_CATEGORIES if c in categories)


def _folded(observations, start, end) -> dict:
    """{(person, behavior): {conversation: folded verdict}} of the occurrences in the window."""
    pairs: dict = {}
    for o in observations:
        if _in_window(o["day"], start, end):
            pairs.setdefault((o["person_id"], o["behavior"], o["conversation_id"]), []).append(
                (o["verdict"], o.get("na_reason")))
    out: dict = {}
    for (p, b, conversation), verdicts in sorted(pairs.items()):
        out.setdefault((p, b), {})[conversation] = fold(verdicts)
    return out


def _with_situation(by_behavior) -> list[str]:
    """One verdict per conversation with the item's situation, from `[{conversation: folded verdict}]` of the item's
    behaviors: `missed` when some behavior was missed in it, otherwise `practiced`. In a dimension, a conversation with
    the situation of several of its behaviors counts once."""
    out: dict = {}
    for verdicts in by_behavior:
        for conversation, v in verdicts.items():
            if v in (PRACTICED, MISSED):
                out[conversation] = MISSED if MISSED in (v, out.get(conversation)) else PRACTICED
    return [out[c] for c in sorted(out)]


def _protect_line(details: list[dict], total: dict | None, weight, hidden, hide, k: int, people=None) -> None:
    """A line of cells whose `total` is the sum of the `details` (the company and its groups; a dimension and its
    behaviors in one group). No hidden cell may come out by difference: `_complement` when a detail is hidden; when
    only the total is, the smallest visible detail goes along, or the total would be their sum."""
    if total is not None and hidden(total) and not any(hidden(l) for l in details):
        visible = sorted(details, key=lambda l: (weight(l), l["group_code"], l["item"]))
        if visible:
            hide(visible[0])
        return
    _complement(details, total, weight, hidden, hide, minimum=k, people=people,
                order=lambda l: (l["group_code"], l["item"]))


def _practice(slices, observations, catalog, start, end, base, k) -> list[dict]:
    folded = _folded(observations, start, end)
    items = [(BEHAVIOR, c["name"], [c["name"]] if c["status"] == MEASURED else [], c["status"]) for c in catalog]
    for d in contract.DIMENSIONS:
        measured = [c["name"] for c in catalog if c["dimension"] == d and c["status"] == MEASURED]
        items.append((DIMENSION, d, measured, MEASURED if measured else CALIBRATING))
    rows = []
    for group_type, group, people in slices:
        for item_type, item, measured, status in items:
            row = {**base, "group_type": group_type, "group_code": group, "item_type": item_type, "item": item,
                     "measurement_status": status, "people_observed": None,
                     **{c: None for c in COUNT_COLUMNS + PEOPLE_COLUMNS}, "people_rate_suppressed": True,
                     "suppressed": True, "suppression_reason": None, "_weight": 0, "_eligible": 0,
                     "_people": set()}
            if not measured:
                row["suppression_reason"] = CALIBRATING
                rows.append(row)
                continue
            counts = dict.fromkeys((PRACTICED, MISSED) + NA_CATEGORIES, 0)
            observed = eligible = practicing = 0
            for p in people:
                by_behavior = [folded.get((p, b), {}) for b in measured]
                verdicts = [v for of_behavior in by_behavior for v in of_behavior.values()]
                if not verdicts:
                    continue
                observed += 1
                row["_people"].add(p)
                for v in verdicts:
                    counts[v] += 1
                with_situation = _with_situation(by_behavior)
                if len(with_situation) >= MIN_TRIGGERS:
                    eligible += 1
                    practicing += 3 * with_situation.count(PRACTICED) >= 2 * len(with_situation)
            row.update(_weight=observed, _eligible=eligible)
            if observed < k:
                row["suppression_reason"] = FEWER_THAN_K
                rows.append(row)
                continue
            judged = sum(counts.values())
            situation = counts[PRACTICED] + counts[MISSED]
            row.update(suppressed=False, people_observed=band(observed, k), conversations_judged=judged,
                       conversations_with_situation=situation, conversations_practiced=counts[PRACTICED],
                       conversations_missed=counts[MISSED], practice_rate=points(counts[PRACTICED], situation),
                       situation_rate=points(situation, judged),
                       practice_frequency=points(counts[PRACTICED], judged), **{c: counts[c] for c in NA_CATEGORIES})
            if eligible >= k:
                row.update(people_rate_suppressed=False, eligible_people=band(eligible, k),
                           practicing_people=band(practicing, k), people_practice_rate=points(practicing, eligible))
            rows.append(row)

    def hide_row(l: dict) -> None:
        l.update(suppressed=True, suppression_reason=COMPLEMENTARY, people_observed=None,
                 **{c: None for c in COUNT_COLUMNS + PEOPLE_COLUMNS}, people_rate_suppressed=True)

    def hide_people(l: dict) -> None:
        l.update(people_rate_suppressed=True, **{c: None for c in PEOPLE_COLUMNS})

    # the counts add up two ways: the company is the sum of its groups, and in each group a dimension is the sum of its
    # measured behaviors. Each line is protected, and again, until no new cell is hidden (hiding in one line can leave
    # a single hidden cell in the other)
    cell = {(l["group_code"], l["item_type"], l["item"]): l for l in rows}
    measured_items = [(item_type, item, measured) for item_type, item, measured, _ in items if measured]
    while True:
        before = sum(l["suppressed"] for l in rows) + sum(l["people_rate_suppressed"] for l in rows)
        for item_type, item, _ in measured_items:
            of_item = [l for l in rows if (l["item_type"], l["item"]) == (item_type, item)]
            teams = [l for l in of_item if l["group_type"] != COMPANY]
            company = next((l for l in of_item if l["group_type"] == COMPANY), None)
            _protect_line(teams, company, lambda l: l["_weight"], lambda l: l["suppressed"], hide_row, k)
            # the per-person columns: the company's eligible are the sum of the teams' too
            _protect_line(teams, company, lambda l: l["_eligible"], lambda l: l["people_rate_suppressed"],
                          hide_people, k)
        for _, group, _ in slices:
            for item_type, item, measured in measured_items:
                if item_type != DIMENSION:
                    continue
                # the same person can be in several behaviors: the hidden ones need k distinct people. A behavior
                # nobody in the group was observed in adds nothing to the dimension and has no one to protect
                _protect_line([cell[(group, BEHAVIOR, b)] for b in measured if cell[(group, BEHAVIOR, b)]["_weight"]],
                              cell[(group, DIMENSION, item)],
                              lambda l: l["_weight"], lambda l: l["suppressed"], hide_row, k,
                              people=lambda l: l["_people"])
        if sum(l["suppressed"] for l in rows) + sum(l["people_rate_suppressed"] for l in rows) == before:
            return rows


def _coverage(slices, conversations, start, end, base, k) -> list[dict]:
    rows = []
    for group_type, group, people in slices:
        of_group = set(people)
        cs = [c for c in conversations if c["person_id"] in of_group and _in_window(c["day"], start, end)]
        row = {**base, "group_type": group_type, "group_code": group, "people_in_roster": None,
                 "people_observed": None, "judged_coverage": None, "unreliable": None, "sources": None,
                 "suppressed": len(people) < k, "_weight": len(people)}
        if not row["suppressed"]:
            row.update(
                people_in_roster=band(len(people), k) if group_type == COMPANY else None,
                people_observed=band(len({c["person_id"] for c in cs}), k),
                _observed=len({c["person_id"] for c in cs}),
                judged_coverage=points(sum(1 for c in cs if c["status"] == "judged"), len(cs)),
                unreliable=points(sum(1 for c in cs if c["status"] == "unreliable"), len(cs)),
                sources=",".join(sorted({c["source_type"] for c in cs if c.get("source_type")})))
        rows.append(row)

    def hide(l: dict) -> None:
        l.update(suppressed=True, people_in_roster=None, people_observed=None, judged_coverage=None,
                 unreliable=None, sources=None)

    _complement([l for l in rows if l["group_type"] != COMPANY],
                  next((l for l in rows if l["group_type"] == COMPANY), None),
                  lambda l: l["_weight"], lambda l: l["suppressed"], hide, minimum=k)

    # phase 7: the metrics that come from conversations (the ratios and the sources) belong to those
    # who conversed; k applies to the observed people, not to those in the roster. With fewer than `k` observed, the
    # row stays (the roster and the band of the observed), but the metrics come out with no value, with the
    # complementary suppression among groups by the observed
    for l in rows:
        l["_metrics_hidden"] = l["suppressed"] or l.get("_observed", 0) < k

    def without_metrics(l: dict) -> None:
        l.update(_metrics_hidden=True, judged_coverage=None, unreliable=None, sources=None)

    for l in rows:
        if l["_metrics_hidden"]:
            without_metrics(l)
    _complement([l for l in rows if l["group_type"] != COMPANY],
                  next((l for l in rows if l["group_type"] == COMPANY), None),
                  lambda l: l.get("_observed", 0), lambda l: l["_metrics_hidden"], without_metrics, minimum=k)
    return rows


def compute(individual: dict[str, list[dict]], catalog: list[dict], month, written_at: str,
             internal_reasons: bool = False, window_days: int = WINDOW_DAYS, k: int = K) -> dict[str, list[dict]]:
    """The company tables at `month`. `individual` has `person`, `judged_conversation` and
    `person_behavior_observation`. `window_days` is the Installation's `aggregate_window_days`; `k`, its
    `min_group_size` (`K` or more). The suppression reason comes out as `protection` (S1-d); `internal_reasons` only
    serves the tests, to see which rule hid the cell, and the job never passes it."""
    k = check_k(k)
    end = month_end(month)
    start = end - timedelta(days=check_window(window_days))
    # R2 of 7a (3b), no consent since 2026-11-25: counts those in `person`; whoever asked for deletion no longer has a
    # row there (deletion removes the person from all individual tables), and occurrences and conversations without a
    # person are left out
    people = list(individual.get("person", []))
    g = groups(people, k)
    observations = [o for o in individual.get("person_behavior_observation", []) if o["person_id"] in g]
    conversations = [c for c in individual.get("judged_conversation", []) if c["person_id"] in g]
    slices = _group_slices(g)
    version = window_version(conversations, catalog, start, end)
    base = {"month": end.isoformat(), "written_at": written_at}
    tables = {
        "company_behavior_practice": _practice(slices, observations, catalog, start, end,
                                              {**base, "window_start": start.isoformat(), "catalog_version": version},
                                              k),
        "company_coverage": _coverage(slices, conversations, start, end,
                                       {**base, "window_start": start.isoformat()}, k),
    }
    if not internal_reasons:
        for rows in tables.values():
            for l in rows:
                if l.get("suppression_reason") in INTERNAL_REASONS:
                    l["suppression_reason"] = PROTECTION
    # each row in the table's columns, in the same order
    return {name: [{c: l[c] for c, _ in TABLES[name][0]} for l in rows] for name, rows in tables.items()}
