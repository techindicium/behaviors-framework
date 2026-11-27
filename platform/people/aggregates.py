"""The company aggregates (M26, front 3c; `painel-empresa.md` §2 and §6.1): the four tables the panel reads, without
a person, **with the groups already merged and the cells suppressed** (suppression happens on write, never on screen).

In goes what the individual tables have (`person`, `judged_conversation`, `person_behavior_observation`), as lists
of dictionaries, and the catalog (`catalog.load`). Out comes `{company_behavior_practice, company_level,
company_coverage, company_training_focus}`, in the columns of `people_tables.TABLES`. The job writes them (3b wires
it).

The rules (the numbers are starting points, TO_CONFIRM, panel §8):
- **the window:** 90 days ending on `month`, the last day of the month (`fim - 90 dias <= day <= fim`, like the level);
- **the main measure, per person** (§2.1): the triggers are the confirmed, non-guided occurrences, `practiced`
  or `missed`; a person is eligible with 3 or more triggers and practices with `practiced` in 2/3 or more of them. In
  the dimension, only its `measured` behaviors are summed; with none, the cell comes out `calibrating`;
- **the groups (R1, R2):** a team appears on its own with 5 or more people (from `person`, which only has those in the
  roster); the smaller ones and people without a team go to `other_teams`; if it ends up with 1 to 4, the smallest
  visible team joins it (on a tie, the first by name), until it exceeds 4 or no visible team is left;
- **the cell (R3):** with fewer than 5 eligible, `suppressed` (`fewer_than_k_people`), with no number; a behavior in
  calibration, `suppressed` (`calibrating`), with no number;
- **complementary suppression (S1 of 7a):** the company is the sum of the groups, so a team's hidden cell would come
  out by difference. In each practice item, in each level band, in the movement (with 10 reassessed) and in coverage,
  if a team is hidden, the smallest visible ones go along (`complementary`) until the hidden ones add up to 5 people
  and are at least two; with no visible one, the company's goes. Among the company's bands, the same applies (its
  total is in view). The exact columns (`capped_triggers`, `capped_practiced`, `guided`) disappear with the cell;
- **the published reason (S1-d):** `fewer_than_k_people` and `complementary` are internal; in the table, both come out
  as `protection`, so the reason does not give the cell a ceiling. Calibration keeps its own reason;
- **the per-conversation rate (R4):** each person's 10 most recent triggers in the item (by day, conversation,
  behavior and `n`); with fewer than 20 conversations among them, the two columns stay null;
- **the people counts (R5)** are text: `<5`, `5-9`, `10-19`, or the number from 20 on. The rates are integers, in
  percentage points (the neutral types have no decimal; panel §8, item 7);
- **the level (V4, R6, R7):** the bands `1`, `2_or_more` and `no_evidence`, by `observed_level.value_for_promotion`
  at `month` (only the `complete` sample gives a numeric band); a band with fewer than 5 people comes out suppressed;
  the movement counts who went from `1` to `2_or_more` since the `month` 3 months earlier, and stays null with fewer
  than 10 reassessed (with a numeric band on both dates);
- **coverage (V1):** `people_in_roster` only in the `company` slice; conversations become ratios (judged and
  unreliable over received), never a count, which is vanity (§5); the guided ones too, over the occurrences;
- **the fronts (V6):** from a configuration file (`frentes/1`), without a person. A field outside the list
  rejects the whole front.

Standard library only. Does not depend on the clock: `month` and `written_at` come from the caller.

The column names are in English (product decision, 2026-11-25), and so are the values (`company`, `other_teams`, the
bands, the reasons), since the translation.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

import contract
import observed_level
from people_tables import TABLES

K = 5
MIN_TRIGGERS = 3
CAP = 10
RATE_MIN_CONVERSATIONS = 20
MIN_REASSESSED = 10
WINDOW_DAYS = observed_level.WINDOW_DAYS
TREND_MONTHS = 3
COMPANY = "company"
OTHER_TEAMS = "other_teams"
TEAM = "team"
GROUP_TYPES = (COMPANY, TEAM)
BEHAVIOR, DIMENSION = "behavior", "dimension"
ITEM_TYPES = (BEHAVIOR, DIMENSION)
ONE, TWO_OR_MORE, NO_EVIDENCE = "1", "2_or_more", "no_evidence"
LEVEL_BANDS = (ONE, TWO_OR_MORE, NO_EVIDENCE)
# S1-d of 7a: the published reason is a single one for the two protecting suppressions. Publishing `fewer_than_k_people`
# gave the cell a ceiling of 4, and two such cells, in a sum with a remainder of 8, came out exact. The internal ones
# stay in here only.
SUPPRESSION_REASONS = ("protection", "calibrating")
FEWER_THAN_K, COMPLEMENTARY = "fewer_than_k_people", "complementary"
INTERNAL_REASONS = (FEWER_THAN_K, COMPLEMENTARY)
PROTECTION, CALIBRATING = SUPPRESSION_REASONS
MIXED = "mixed"  # the window has conversations judged with more than one catalog version: not comparable with another

FOCUS_SCHEMA = "frentes/1"
FOCUS_TYPES = ("workshop", "track", "champions", "challenge", "protected_time", "access")
FOCUS_TARGETS = (DIMENSION, BEHAVIOR, "none")
FOCUS_STATUSES = ("planned", "in_progress", "done", "cancelled")
FOCUS_FIELDS = ("frente_id", "tipo", "alvo_tipo", "alvo", "times", "inicio", "fim", "situacao")
_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_MONTH = re.compile(r"(\d{4})-(\d{2})(?:-(\d{2}))?")


def month_end(month) -> date:
    """The last day of the month of `AAAA-MM` or of `AAAA-MM-DD` (which must be the last day). Otherwise,
    ValueError."""
    m = _MONTH.fullmatch(str(month))
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise ValueError("mes_ref deve ser AAAA-MM ou o último dia do mês")
    a, mo = int(m.group(1)), int(m.group(2))
    end = date(a, mo, calendar.monthrange(a, mo)[1])
    if m.group(3) and int(m.group(3)) != end.day:
        raise ValueError("mes_ref deve ser AAAA-MM ou o último dia do mês")
    return end


def months_before(end: date, n: int) -> date:
    """The last day of the month `n` months before that of `fim`."""
    total = end.year * 12 + end.month - 1 - n
    a, m = divmod(total, 12)
    return date(a, m + 1, calendar.monthrange(a, m + 1)[1])


def band(n: int) -> str:
    """R5: the people count as text; below 20, only the band."""
    if n >= 20:
        return str(n)
    return "10-19" if n >= 10 else "5-9" if n >= K else "<5"


def points(num: int, den: int) -> int | None:
    """The ratio in whole percentage points, rounded half up; null without a denominator."""
    return (200 * num + den) // (2 * den) if den else None


def _day(v) -> date:
    return date.fromisoformat(str(v)[:10])


def groups(people: list[dict]) -> dict[str, str]:
    """{person_id: grupo} by rules R1 and R2. The group is the `team_id` of the visible team, or `other_teams`."""
    by_team: dict = {}
    for p in people:
        by_team.setdefault(p.get("team_id"), []).append(p["person_id"])
    visible = {t: ids for t, ids in by_team.items() if t not in (None, OTHER_TEAMS) and len(ids) >= K}
    others = [i for t, ids in by_team.items() if t not in visible for i in ids]
    while 0 < len(others) < K and visible:
        smallest = min(visible, key=lambda t: (len(visible[t]), t))
        others += visible.pop(smallest)
    g = {i: t for t, ids in visible.items() for i in ids}
    g.update({i: OTHER_TEAMS for i in others})
    return g


def _group_order(names) -> list[str]:
    """The teams in alphabetical order, with `other_teams` at the end (never a ranking)."""
    return sorted(n for n in set(names) if n != OTHER_TEAMS) + ([OTHER_TEAMS] if OTHER_TEAMS in names else [])


def _group_slices(g: dict[str, str]) -> list[tuple[str, str, list[str]]]:
    """[(recorte, grupo, pessoas)]: the whole company and each group of the `team` slice."""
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
    """S1 of 7a in 3c: complementary suppression within an item (or a band). The `company` slice is the sum of the
    groups, so a group's hidden cell would come out by difference. If there is a hidden cell among the teams, the
    visible ones with the smallest `weight` are hidden too (on a tie, the first by group name) until the hidden ones add
    up to `minimum` or more and are at least two; with no visible one to hide along, the `company` one is hidden.
    `weight(l)` is the count of people behind the cell; `hidden(l)` says whether it is hidden; `hide(l)` hides it
    with the reason `complementary`; `parceiro(l)` says whether the visible one can be hidden along (in the level, a
    band with zero people never is: it stays in view and protects nothing). `ordem(l)` breaks ties (the group name;
    another table without a person that reuses the rule passes its own key).

    Phase 7 fix: the hidden set must have `minimo` **distinct** people. Here, the groups of a slice are disjoint (each
    person is in only one group, and in only one band), and the sum of the weights already counts distinct people.
    Whoever reuses the rule with cells that share people (the forms and months of the shadow behaviors) passes
    `pessoas(l)`, the set of the cell's people, and the count becomes that of the union."""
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


def _practice(slices, observations, catalog, start, end, base) -> list[dict]:
    triggers: dict = {}  # (pessoa, behavior) → [(dia, conversa, behavior, n, praticou)]
    guided_counts: dict = {}  # (pessoa, behavior) → how many
    for o in observations:
        if not _in_window(o["day"], start, end):
            continue
        key = (o["person_id"], o["behavior"])
        if o.get("guided"):
            guided_counts[key] = guided_counts.get(key, 0) + 1
        elif o["verdict"] in ("practiced", "missed"):
            triggers.setdefault(key, []).append((str(o["day"])[:10], o["conversation_id"], o["behavior"], int(o["n"]),
                                              o["verdict"] == "practiced"))
    items = [(BEHAVIOR, c["name"], [c["name"]] if c["status"] == observed_level.MEASURED else [], c["status"],
              [c["name"]])
             for c in catalog]
    for d in contract.DIMENSIONS:
        of_dimension = [c["name"] for c in catalog if c["dimension"] == d]
        measured = [c["name"] for c in catalog if c["dimension"] == d and c["status"] == observed_level.MEASURED]
        items.append((DIMENSION, d, measured, observed_level.MEASURED if measured else CALIBRATING,
                      of_dimension))
    rows = []
    for group_type, group, people in slices:
        for item_type, item, measured, status, all_names in items:
            row = {**base, "group_type": group_type, "group_code": group, "item_type": item_type, "item": item,
                     "measurement_status": status, "eligible_people": None, "practicing_people": None,
                     "practice_rate": None, "capped_triggers": None, "capped_practiced": None, "guided": None,
                     "suppressed": True, "suppression_reason": None}
            if not measured:
                row["suppression_reason"] = CALIBRATING
                rows.append(row)
                continue
            eligible = practicing = gt = pt = 0
            conversations = set()
            for p in people:
                ls = sorted(x for b in measured for x in triggers.get((p, b), ()))
                if len(ls) >= MIN_TRIGGERS:
                    eligible += 1
                    practicing += 3 * sum(1 for x in ls if x[4]) >= 2 * len(ls)
                latest = ls[-CAP:]
                gt += len(latest)
                pt += sum(1 for x in latest if x[4])
                conversations.update(x[1] for x in latest)
            row["_peso"] = eligible
            if eligible < K:
                row["suppression_reason"] = FEWER_THAN_K
                rows.append(row)
                continue
            row.update(suppressed=False, eligible_people=band(eligible), practicing_people=band(practicing),
                         practice_rate=points(practicing, eligible),
                         guided=sum(guided_counts.get((p, b), 0) for p in people for b in all_names))
            if len(conversations) >= RATE_MIN_CONVERSATIONS:
                row.update(capped_triggers=gt, capped_practiced=pt)
            rows.append(row)

    def hide(l: dict) -> None:
        l.update(suppressed=True, suppression_reason=COMPLEMENTARY, eligible_people=None, practicing_people=None,
                 practice_rate=None, capped_triggers=None, capped_practiced=None, guided=None)

    for item_type, item, measured, _, _ in items:
        if not measured:
            continue
        of_item = [l for l in rows if (l["item_type"], l["item"]) == (item_type, item)]
        _complement([l for l in of_item if l["group_type"] != COMPANY],
                      next((l for l in of_item if l["group_type"] == COMPANY), None),
                      lambda l: l["_peso"], lambda l: l["suppressed"], hide)
    return rows


def _coverage(slices, conversations, observations, start, end, base) -> list[dict]:
    rows = []
    for group_type, group, people in slices:
        of_group = set(people)
        cs = [c for c in conversations if c["person_id"] in of_group and _in_window(c["day"], start, end)]
        row = {**base, "group_type": group_type, "group_code": group, "people_in_roster": None,
                 "people_observed": None, "judged_coverage": None, "unreliable": None, "sources": None,
                 "guided": None, "suppressed": len(people) < K, "_peso": len(people)}
        if not row["suppressed"]:
            obs = [o for o in observations if o["person_id"] in of_group and _in_window(o["day"], start, end)]
            row.update(
                people_in_roster=band(len(people)) if group_type == COMPANY else None,
                people_observed=band(len({c["person_id"] for c in cs})),
                _observadas=len({c["person_id"] for c in cs}),
                judged_coverage=points(sum(1 for c in cs if c["status"] == "judged"), len(cs)),
                unreliable=points(sum(1 for c in cs if c["status"] == "unreliable"), len(cs)),
                sources=",".join(sorted({c["source_type"] for c in cs if c.get("source_type")})),
                # the ratio, not the count (V-1 of 7a: the occurrence count is a scoreboard, and was an exact number)
                guided=points(sum(1 for o in obs if o.get("guided")), len(obs)))
        rows.append(row)

    def hide(l: dict) -> None:
        l.update(suppressed=True, people_in_roster=None, people_observed=None, judged_coverage=None,
                 unreliable=None, sources=None, guided=None)

    _complement([l for l in rows if l["group_type"] != COMPANY],
                  next((l for l in rows if l["group_type"] == COMPANY), None),
                  lambda l: l["_peso"], lambda l: l["suppressed"], hide)

    # phase 7: the metrics that come from conversations (the ratios, the sources and the guided ones) belong to those
    # who conversed; k applies to the observed people, not to those in the roster. With fewer than `K` observed, the
    # row stays (the roster and the band of the observed), but the metrics come out with no value, with the
    # complementary suppression among groups by the observed
    for l in rows:
        l["_metricas_ocultas"] = l["suppressed"] or l.get("_observadas", 0) < K

    def without_metrics(l: dict) -> None:
        l.update(_metricas_ocultas=True, judged_coverage=None, unreliable=None, sources=None, guided=None)

    for l in rows:
        if l["_metricas_ocultas"]:
            without_metrics(l)
    _complement([l for l in rows if l["group_type"] != COMPANY],
                  next((l for l in rows if l["group_type"] == COMPANY), None),
                  lambda l: l.get("_observadas", 0), lambda l: l["_metricas_ocultas"], without_metrics)
    return rows


def level_band(result: dict) -> str:
    v = observed_level.value_for_promotion(result)
    return NO_EVIDENCE if v is None else ONE if v == 1 else TWO_OR_MORE


def _bands(people, observations, conversations, catalog, as_of: date) -> dict[str, str]:
    by_o, by_c = {p: [] for p in people}, {p: [] for p in people}
    for o in observations:
        if o["person_id"] in by_o:
            by_o[o["person_id"]].append(o)
    for c in conversations:
        if c["person_id"] in by_c:
            by_c[c["person_id"]].append(c)
    return {p: level_band(observed_level.compute(by_o[p], catalog, as_of.isoformat(), conversations=by_c[p]))
            for p in people}


def _level(slices, observations, conversations, catalog, end, base) -> list[dict]:
    everyone = slices[0][2]
    now = _bands(everyone, observations, conversations, catalog, end)
    before = _bands(everyone, observations, conversations, catalog, months_before(end, TREND_MONTHS))
    # the movement belongs to the group (the same in the three bands): null with fewer than 10 reassessed, and with the
    # complementary suppression among groups, so a null group's movement does not come out by difference with the company
    movs = []
    for group_type, group, people in slices:
        reassessed = [p for p in people if now[p] != NO_EVIDENCE and before[p] != NO_EVIDENCE]
        moved_up = sum(1 for p in reassessed if before[p] == ONE and now[p] == TWO_OR_MORE)
        mov = {"group_type": group_type, "group_code": group, "_peso": len(reassessed), "reassessed_quarter": None,
               "moved_up_quarter": None}
        if len(reassessed) >= MIN_REASSESSED:
            mov.update(reassessed_quarter=band(len(reassessed)), moved_up_quarter=points(moved_up, len(reassessed)))
        movs.append(mov)
    _complement([m for m in movs if m["group_type"] != COMPANY], movs[0], lambda m: m["_peso"],
                  lambda m: m["moved_up_quarter"] is None,
                  lambda m: m.update(reassessed_quarter=None, moved_up_quarter=None),
                  minimum=MIN_REASSESSED)
    rows = []
    for (group_type, group, people), mov in zip(slices, movs):
        for f in LEVEL_BANDS:
            n = sum(1 for p in people if now[p] == f)
            # an empty band stays in view ("0"): "nobody is here" is a fact about the whole group, not a small group
            shows = n == 0 or n >= K
            rows.append({**base, "group_type": group_type, "group_code": group, "level_band": f,
                           "people": ("0" if n == 0 else band(n)) if shows else None,
                           "reassessed_quarter": mov["reassessed_quarter"],
                           "moved_up_quarter": mov["moved_up_quarter"], "suppressed": not shows,
                           "suppression_reason": None if shows else FEWER_THAN_K,
                           "rule_version": observed_level.RULE_VERSION, "_peso": n})

    def hide(l: dict) -> None:
        l.update(suppressed=True, suppression_reason=COMPLEMENTARY, people=None)

    def weight(l):
        return l["_peso"]

    def hidden(l):
        return l["suppressed"]

    def has_people(l):
        return l["_peso"] > 0

    # Suppression in both directions, repeated until nothing changes (S1-c of 7a, round 3): each step can open a path
    # in the other direction. Zero is never a partner: with it in view and the exact total, the other band would come
    # out by difference.
    # the column partner needs another band with people in its group: the only one with people equals the group total,
    # would come back through the row sum and would leave the column unprotected
    with_people_in_group: dict = {}
    for l in rows:
        if has_people(l):
            key = (l["group_type"], l["group_code"])
            with_people_in_group[key] = with_people_in_group.get(key, 0) + 1

    def column_partner(l) -> bool:
        return has_people(l) and with_people_in_group[(l["group_type"], l["group_code"])] >= 2

    def step() -> int:
        hidden_before = sum(1 for l in rows if hidden(l))
        for f in LEVEL_BANDS:
            # the column: in each band, among the groups, with the company as the total
            of_band = [l for l in rows if l["level_band"] == f]
            company_row = next((l for l in of_band if l["group_type"] == COMPANY), None)
            teams = [l for l in of_band if l["group_type"] != COMPANY]
            _complement(teams, company_row, weight, hidden, hide, partner=column_partner)
            # S1-b (round 2): the company's hidden band does not come back through the sum of the teams; with no hidden
            # team in it, its smallest visible team is hidden along (on a tie, the first by name)
            if company_row is not None and hidden(company_row) and not any(hidden(l) and has_people(l) for l in teams):
                visible = sorted((l for l in teams if column_partner(l)),
                                  key=lambda l: (weight(l), l["group_code"]))
                if visible:
                    hide(visible[0])
        for group_type, group, _ in slices:
            # the row: a group's bands add up to the group (the total comes out in `people_in_roster`, in the company,
            # and in `people_observed`, when everyone conversed)
            _complement([l for l in rows if (l["group_type"], l["group_code"]) == (group_type, group)], None, weight,
                          hidden, hide, partner=has_people)
        return sum(1 for l in rows if hidden(l)) - hidden_before

    while step():
        pass
    return rows


def wide_band(n: int) -> str:
    """S1-c (reinforcement): the total of a group with a hidden level band does not come out exact; from 20 on, the
    tens range."""
    if n < 20:
        return band(n)
    return f"{n // 10 * 10}-{n // 10 * 10 + 9}"


def _observed_as_band(coverage: list[dict], level: list[dict]) -> None:
    """The `people_observed` of a group with some hidden level band comes out in `wide_band`."""
    with_hidden = {(l["group_type"], l["group_code"]) for l in level if l["suppressed"]}
    for l in coverage:
        if (l["group_type"], l["group_code"]) in with_hidden and l["people_observed"] is not None:
            l["people_observed"] = wide_band(l["_observadas"])


def read_focus(config, catalog) -> tuple[list[dict], int]:
    """(valid fronts, how many rejected) from a `frentes/1`: {"esquema", "frentes": [{frente_id, tipo, alvo_tipo,
    alvo, times, inicio, fim, situacao}]}. A front with a field outside the list, or with a value outside the format,
    is dropped whole (without a person: neither participant nor facilitator)."""
    if not isinstance(config, dict) or config.get("esquema") != FOCUS_SCHEMA \
            or not isinstance(config.get("frentes"), list) or set(config) - {"esquema", "frentes"}:
        raise ValueError(f"as frentes devem ser um `{FOCUS_SCHEMA}`")
    names = {c["name"] for c in catalog}
    valid, rejected, seen_ids = [], 0, set()
    for f in config["frentes"]:
        if _focus_ok(f, names) and f["frente_id"] not in seen_ids:
            seen_ids.add(f["frente_id"])
            valid.append(f)
        else:
            rejected += 1
    return valid, rejected


def _focus_ok(f, names) -> bool:
    if not isinstance(f, dict) or set(f) != set(FOCUS_FIELDS):
        return False
    try:
        start, end = date.fromisoformat(f["inicio"]), date.fromisoformat(f["fim"])
    except (TypeError, ValueError):
        return False
    target_ok = {DIMENSION: f["alvo"] in contract.DIMENSIONS, BEHAVIOR: f["alvo"] in names,
               "none": f["alvo"] is None}.get(f["alvo_tipo"], False)
    teams = f["times"]
    return (isinstance(f["frente_id"], str) and bool(_ID.fullmatch(f["frente_id"])) and f["tipo"] in FOCUS_TYPES
            and target_ok and f["situacao"] in FOCUS_STATUSES and start <= end
            and isinstance(teams, list) and bool(teams) and len(set(map(str, teams))) == len(teams)
            and all(isinstance(t, str) and _ID.fullmatch(t) for t in teams))


def focus_rows(focus, origin, written_at) -> list[dict]:
    return [{"focus_id": f["frente_id"], "team_id": t, "focus_type": f["tipo"], "target_type": f["alvo_tipo"],
             "target": f["alvo"], "starts_on": f["inicio"], "ends_on": f["fim"], "status": f["situacao"],
             "origin": origin, "written_at": written_at}
            for f in sorted(focus, key=lambda f: f["frente_id"]) for t in sorted(f["times"])]


def compute(individual: dict[str, list[dict]], catalog: list[dict], month, written_at: str,
             focus: list[dict] = (), focus_origin: str | None = None,
             internal_reasons: bool = False) -> dict[str, list[dict]]:
    """The four company tables at `month`. `individual` has `person`, `judged_conversation` and
    `person_behavior_observation`; `frentes` come from `read_focus`. The suppression reason comes out as `protection`
    (S1-d); `motivos_internos` only serves the tests, to see which rule hid the cell, and the job never passes it."""
    end = month_end(month)
    start = end - timedelta(days=WINDOW_DAYS)
    # R2 of 7a (3b), no consent since 2026-11-25: counts those in `person`; whoever asked for deletion no longer has a
    # row there (deletion removes the person from all individual tables), and occurrences and conversations without a
    # person are left out
    people = list(individual.get("person", []))
    g = groups(people)
    observations = [o for o in individual.get("person_behavior_observation", []) if o["person_id"] in g]
    conversations = [c for c in individual.get("judged_conversation", []) if c["person_id"] in g]
    slices = _group_slices(g)
    version = window_version(conversations, catalog, start, end)
    base = {"month": end.isoformat(), "written_at": written_at}
    tables = {
        "company_behavior_practice": _practice(slices, observations, catalog, start, end,
                                              {**base, "window_start": start.isoformat(), "catalog_version": version}),
        "company_level": _level(slices, observations, conversations, catalog, end, base),
        "company_coverage": _coverage(slices, conversations, observations, start, end,
                                       {**base, "window_start": start.isoformat()}),
        "company_training_focus": focus_rows(focus, focus_origin, written_at),
    }
    _observed_as_band(tables["company_coverage"], tables["company_level"])
    if not internal_reasons:
        for rows in tables.values():
            for l in rows:
                if l.get("suppression_reason") in INTERNAL_REASONS:
                    l["suppression_reason"] = PROTECTION
    # each row in the table's columns, in the same order
    return {name: [{c: l[c] for c, _ in TABLES[name][0]} for l in rows] for name, rows in tables.items()}
