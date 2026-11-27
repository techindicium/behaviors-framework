"""D122 and the 2026-11-25 merge: the `new_behavior_variation`, the description and the count of each variation of a new
behavior, per month and in the window, with suppression on write, and the closed months frozen. Made-up data only; no
network and no clock. The algebra reads the rows in the internal names (`discovery.from_table`).

What is proven, with k = 3 and k = 5:
- **no combination recovers the hidden cell:** with the published rows and what `new_behavior` already publishes (the
  new behavior's total and the good and risky occurrences, which sum the variations of each side), no hidden cell
  becomes determined, except the one `new_behavior` alone already determined. The calculation is exact linear algebra
  (fractions): cell x is determined when its vector is in the span of the known equations. It holds in the adverse
  cases by hand (a single hidden variation, two, a single hidden month, the critical variation) and in cases drawn with
  a fixed seed;
- the hidden group (below 3 people, the alert) has no row, and the critical variation does not appear;
- erasing on request removes the variation from the count, on republication;
- the configuration's `k` only hardens, and the table has no person, area, team or `ref`."""

from __future__ import annotations

import hashlib
import json
import random
import shutil
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE
sys.path.insert(0, str(PEOPLE))

import discovery as d  # noqa: E402
import people_tables as tp  # noqa: E402
from adapters import sqlite  # noqa: E402

AS_OF = "2026-10-20T03:00:00Z"
MONTHS = ("2026-07-01", "2026-08-01", "2026-09-01", "2026-10-01")
KS = (3, 5)


def hex_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def person(n: int) -> str:
    return hex_digest(f"pessoa-ficticia-d122-{n}")


class Destination:
    """An in-memory destination, with only what discovery uses."""

    def __init__(self, people=()):
        self.occ, self.published = {}, None
        self.people = [{"person_id": p, "team_id": None} for p in people]

    def write_discovery_observations(self, rows):
        for l in rows:
            self.occ[(l["variation_id"], l["conversation_id"])] = dict(l)

    def discovery_observations(self):
        return [self.occ[k] for k in sorted(self.occ)]

    def publish_discovery(self, data):
        self.published = json.loads(json.dumps(data))

    def individual_tables(self):
        return {"person": self.people}

    def discovery_for_enablement(self):
        return json.loads(json.dumps(self.published or {"new_behavior": [], "new_behavior_variation": []}))


SALT = b"sal-de-teste-d122"
BEHAVIOR = "person-protects-sensitive-data"


def candidate(n: int, label: str, side: str, risk: str, month: str, who: int, reason: str) -> dict:
    """A conversation's candidate, as `close_debate` delivers it (the paraphrase, the side, the risk), without real
    text."""
    return {"candidate_id": "c-" + hex_digest(f"cand-{n}")[:16], "conversation_id": hex_digest(f"conversa-{n}"),
            "person_id": person(who), "day": month[:8] + "12", "reason": reason, "event_refs": ["E0001"],
            "name": f"forma-{label}", "intent": f"Uma forma inventada {label}.", "side": side,
            "risk_type": risk, "trigger": "g", "action": "a", "situation": "s", "mode": "F. Proof: p."}


class Scenario:
    """A group (`new` or `already_in_catalog`) with the variations and the occurrences of each, built through the
    **real path** (phase 7): each conversation becomes a candidate and goes through `apply_classification`, with the
    answer the classifier would give. In the new group, the first conversation of the first variation is `new` (the
    original); the first of each other variation is `variation_of` the group; in the catalog, the first of each
    variation is `already_in_catalog`. The following ones of each variation are `duplicate_of` the variation the first
    fell into, and add up there. `variations` is a list of (label, side, risk, [(month, person, reason)]); `ids` maps
    the label to the id the code gave the variation."""

    def __init__(self, group_label: str, variations, in_catalog: bool = False):
        self.state, self.dest = d.new_state(), Destination()
        self.ids, self.gid = {}, None
        self.side, self.truth = {}, {}  # variation -> side; (variation, slice, month) -> sampled conversations
        self.critical = set()  # the catalog's critical variations, which leave every count of the group
        self.who = {}  # (variation, slice, month) -> the sampled people
        n = 0
        for i, (label, side, risk, occs) in enumerate(variations):
            for month, who, reason in occs:
                n += 1
                cand = candidate(n, label, side, risk, month, who, reason)
                if label in self.ids:
                    answer = {"class": "duplicate_of", "target": self.ids[label]}
                elif in_catalog:
                    answer = {"class": "already_in_catalog", "target": BEHAVIOR}
                elif self.gid is None:
                    answer = {"class": "new", "target": None}
                else:
                    answer = {"class": "variation_of", "target": self.gid}
                row = d.apply_classification(self.state, cand, {**answer, "reason": "O mesmo ato."}, SALT, AS_OF)
                fid = self.ids.setdefault(label, row["variation_id"])
                assert row["variation_id"] == fid, "the duplicate has to add up in the variation it duplicates"
                self.gid = self.gid or row["new_behavior_id"]
                self.side[fid] = side
                if in_catalog and d.RISK_LEVEL[risk] == "critical":
                    self.critical.add(fid)
                self.dest.write_discovery_observations([row])
                if reason == "sample":
                    for key in ((fid, "window", None), (fid, "month", month)):
                        self.truth[key] = self.truth.get(key, 0) + 1
                        self.who.setdefault(key, set()).add(who)
                for key in ((fid, "window", None), (fid, "month", month)):
                    self.truth.setdefault(key, 0)

    def publish(self, k: int, today: str | None = None, freeze_days: int | None = None) -> dict:
        people_team = {person(i): None for i in range(300)}  # the made-up roster (the alert sample counts by it)
        return d.publish(self.dest, self.state, people_team, {"k_variations": k}, salt=SALT, today=today,
                         freeze_days=freeze_days)

    def table(self) -> list[dict]:
        """The `new_behavior_variation` rows as the table has them (in English)."""
        return self.dest.published["new_behavior_variation"]

    def rows(self) -> list[dict]:
        """The same rows in the internal names (`from_table`), for the algebra."""
        return [d.from_table(l, d.VARIATION_COLUMNS) for l in self.table()]

    def group(self) -> dict | None:
        return next((d.from_table(c, d.NEW_BEHAVIOR_COLUMNS) for c in self.dest.published["new_behavior"]
                     if c["new_behavior_id"] == self.gid), None)


# ------------------------------------------------------------------------------------------------ the exact algebra

def _rank(rows: list[list[Fraction]]) -> int:
    m = [list(l) for l in rows]
    rank, columns = 0, len(m[0]) if m else 0
    for c in range(columns):
        piv = next((i for i in range(rank, len(m)) if m[i][c] != 0), None)
        if piv is None:
            continue
        m[rank], m[piv] = m[piv], m[rank]
        for i in range(len(m)):
            if i != rank and m[i][c] != 0:
                f = m[i][c] / m[rank][c]
                m[i] = [a - f * b for a, b in zip(m[i], m[rank])]
        rank += 1
    return rank


def determined(variables: list, equations: list[dict]) -> set:
    """The variables whose value the equations (each one, {variable: coefficient}) fix."""
    idx = {v: i for i, v in enumerate(variables)}
    base = [[Fraction(e.get(v, 0)) for v in variables] for e in equations]
    p = _rank(base) if base else 0
    out = set()
    for v in variables:
        unit = [Fraction(0)] * len(variables)
        unit[idx[v]] = Fraction(1)
        if _rank(base + [unit]) == p:
            out.add(v)
    return out


def reopened(c: Scenario, k: int | None = None) -> tuple[set, set]:
    """(the hidden cells that the published rows fix beyond what the group total alone already fixed, the hidden ones).
    The attacker knows everything published and the side of each variation. The unknowns are each variation's window
    and each month that has a row: the month without a row (the variation with a hidden window has none) enters nobody's
    count. The catalog's critical variation left every count of the group (phase 7): it does not enter.

    Phase 7 (the leak before D122): the group's good and bad occurrences enter as equations only when published, and
    what they fix counts as reopened. The only exception is the group total (`sampled_occurrences`), which D108
    publishes by the group's k: with a single variation, its window is the total. With `k`, only a cell that protects
    someone counts as reopened: 1 to k-1 sampled people (the one hidden only to make a pair, with k people or more, and
    the one of nobody, with zero, point to no person)."""
    pub = {(l["variation_id"], l["slice"], None if l["slice"] == "window" else l["month"]): l for l in c.rows()}
    variables = sorted((x for x in c.truth if x[0] not in c.critical and (x[1] == "window" or x in pub)),
                       key=lambda x: (x[0], x[1], x[2] or ""))
    hidden = {v for v in variables if v not in pub or pub[v]["suppressed"]}
    windows = [v for v in variables if v[1] == "window"]
    g = c.group()
    total, of_group = [], []
    if g is not None and g["sampled_occurrences"] is not None:
        total.append({v: 1 for v in windows})  # no conversation with two variations: the sum is the group
        for side, column in (("good", "good_occurrences"), ("risky", "risky_occurrences")):
            if g[column] is not None:
                of_group.append({v: 1 for v in windows if c.side[v[0]] == side})
    before = determined(variables, total)
    rows = total + of_group
    for v in windows:  # the months of each published variation sum to its window (all have a row when it has a number)
        if v in pub and any(m[0] == v[0] and m[1] == "month" for m in variables):
            if pub[v]["suppressed"]:
                raise AssertionError(f"variation {v[0]} has a hidden window and a row per month")
            eq = {m: 1 for m in variables if m[0] == v[0] and m[1] == "month"}
            eq[v] = -1
            rows.append(eq)
    rows += [{v: 1} for v in variables if v not in hidden]
    after = determined(variables, rows)
    reop = {v for v in hidden & after if v not in before}
    if k is not None:
        reop = {v for v in reop if 0 < len(c.who.get(v, ())) < k}
    return reop, hidden


# ------------------------------------------------------------------------------------------------ the adverse cases

G = "g-" + "1" * 16


def v(n: int) -> str:
    return "v-" + f"{n:016x}"


def people(month: str, *who, reason: str = "sample") -> list[tuple]:
    return [(month, q, reason) for q in who]


CASES = {
    # the original and three variations on the same side; variation 1 has 1 person (hidden alone)
    "one_hidden_variation": [(G, "good", "none", people(MONTHS[0], 1, 2, 3, 4, 5, 6) + people(MONTHS[1], 7, 8)),
                             (v(1), "good", "none", people(MONTHS[1], 9)),
                             (v(2), "good", "none", people(MONTHS[2], 10, 11, 12, 13)),
                             (v(3), "good", "none", people(MONTHS[2], 14, 15, 16, 17, 18, 19, 20))],
    # two hidden, one on each side
    "two_hidden_variations": [(G, "good", "none", people(MONTHS[0], *range(1, 9))),
                              (v(1), "good", "none", people(MONTHS[1], 9, 10)),
                              (v(2), "risky", "none", people(MONTHS[1], 11)),
                              (v(3), "risky", "none", people(MONTHS[2], *range(12, 18))),
                              (v(4), "good", "none", people(MONTHS[3], *range(18, 24)))],
    # all visible in the total, and a single month with 1 person
    "one_hidden_month": [(G, "good", "none", people(MONTHS[0], *range(1, 7)) + people(MONTHS[1], 7)
                          + people(MONTHS[2], *range(8, 14))),
                         (v(1), "good", "none", people(MONTHS[3], *range(14, 20)))],
    # the hidden month of a variation with only two months: the other goes along, and the window stays
    "one_hidden_month_of_two": [(G, "good", "none", people(MONTHS[0], *range(1, 9)) + people(MONTHS[1], 9)),
                                (v(1), "risky", "none", people(MONTHS[2], *range(10, 16)))],
    # the signal and the closing count in the people, not in the sample
    "origins": [(G, "good", "none", people(MONTHS[0], 1, 2) + people(MONTHS[0], 3, 4, reason="signal")),
                (v(1), "good", "none", people(MONTHS[1], 5, 6, 7) + people(MONTHS[1], 8, reason="closing")),
                (v(2), "risky", "none", people(MONTHS[2], 9, 10, 11, 12, 13))],
}


class NothingReopens(unittest.TestCase):
    def check(self, c: Scenario, k: int, name: str) -> set:
        c.publish(k)
        reop, hidden = reopened(c, k)
        self.assertEqual(reop, set(), f"{name}, k={k}: the sum reopens {sorted(reop)}")
        # what is visible is the truth
        for l in c.rows():
            key = (l["variation_id"], l["slice"], None if l["slice"] == "window" else l["month"])
            if not l["suppressed"]:
                self.assertEqual(l["sampled_occurrences"], c.truth[key], (name, k, key))
                self.assertIsNotNone(l["distinct_people"])
            else:
                self.assertEqual((l["sampled_occurrences"], l["pct_of_new_behavior"], l["distinct_people"],
                                  l["suppression_reason"]), (None, None, None, "protection"), (name, k, key))
        return hidden

    def test_the_adverse_cases_with_k_3_and_k_5(self):
        for name, variations in CASES.items():
            for k in KS:
                with self.subTest(name, k=k):
                    hidden = self.check(Scenario(G, variations), k, name)
                    if name != "origins" or k == 5:
                        self.assertTrue(hidden, "the case has to hide something")

    def test_one_hidden_variation_takes_the_smallest_visible_along(self):
        c = Scenario(G, CASES["one_hidden_variation"])
        c.publish(3)
        windows = {l["variation_id"]: l for l in c.rows() if l["slice"] == "window"}
        i = c.ids
        self.assertTrue(windows[i[v(1)]]["suppressed"])
        # the smallest visible one (by people) is v(2), with 4; the original (8) and v(3) (7) stay
        self.assertTrue(windows[i[v(2)]]["suppressed"])
        self.assertFalse(windows[i[G]]["suppressed"])
        self.assertFalse(windows[i[v(3)]]["suppressed"])
        self.assertEqual((windows[i[G]]["pct_of_new_behavior"], windows[i[v(3)]]["pct_of_new_behavior"]), (40, 35))  # 8 and 7 of 20
        # the internal reason says which is which; the published one, never
        occ = [d.from_table(o, d.OBSERVATION_COLUMNS) for o in c.dest.discovery_observations()]
        cands = [d.from_table(x, d.NEW_BEHAVIOR_COLUMNS) for x in c.dest.published["new_behavior"]]
        rows = d.count_variations(c.state, occ, cands, d.recount(c.state, occ, {}, d.RISK_LEVEL), {}, 3,
                                  internal_reasons=True)
        reasons = {l["variation_id"]: l["suppression_reason"] for l in rows if l["slice"] == "window"}
        self.assertEqual((reasons[i[v(1)]], reasons[i[v(2)]]), ("fewer_than_k_people", "complementary"))

    def test_the_hidden_month_does_not_come_back_through_the_window(self):
        c = Scenario(G, CASES["one_hidden_month_of_two"])
        c.publish(3)
        orig = {(l["slice"], l["month"]): l for l in c.rows() if l["variation_id"] == c.ids[G]}
        self.assertFalse(orig[("window", MONTHS[2])]["suppressed"])  # the window carries the group's last month
        self.assertTrue(orig[("month", MONTHS[1])]["suppressed"])
        self.assertTrue(orig[("month", MONTHS[0])]["suppressed"])  # the only partner goes along

    def test_with_k_5_the_group_of_3_to_4_people_vanishes_entirely(self):
        variations = [(G, "good", "none", people(MONTHS[0], 1, 2)), (v(1), "good", "none",
                                                                     people(MONTHS[1], 3, 4))]
        c = Scenario(G, variations)
        c.publish(3)
        self.assertTrue(all(l["suppressed"] for l in c.rows()))  # 2 people per variation, below 3
        c.publish(5)
        self.assertTrue(c.rows() and all(l["suppressed"] for l in c.rows()))

    def test_drawn_cases(self):
        """Groups drawn with a fixed seed: 1 to 5 variations, both sides, 1 to 4 months and 1 to 9 people per
        variation and month. No combination reopens, with k = 3 and k = 5."""
        rng, with_hidden = random.Random(122), 0
        for case in range(60):
            variations, who = [], 0
            for i in range(rng.randint(1, 5)):
                occs = []
                for month in rng.sample(MONTHS, rng.randint(1, 4)):
                    for _ in range(rng.randint(1, 9)):
                        who += 1
                        pid = who if rng.random() < 0.8 else rng.randint(1, who)  # sometimes, the same person
                        occs.append((month, pid, "sample" if rng.random() < 0.85 else "signal"))
                variations.append((G if i == 0 else v(i), rng.choice(("good", "risky")), "none", occs))
            for k in KS:
                with self.subTest(case=case, k=k):
                    c = Scenario(G, variations)
                    with_hidden += bool(self.check(c, k, f"drawn {case}") and c.rows())
        self.assertGreaterEqual(with_hidden, 40)  # the draws really exercise the suppression

    def test_the_guard_catches_the_sum_without_complementary_suppression(self):
        """Without the complementary suppression, the same calculation reopens the hidden variation and the hidden
        month: the test is not empty."""
        with mock.patch.object(d.aggregates, "_complement", lambda *a, **kw: None):
            for name, label, slice_, month in (("one_hidden_variation", v(1), "window", None),
                                               ("one_hidden_month", G, "month", MONTHS[1])):
                with self.subTest(name):
                    c = Scenario(G, CASES[name])
                    c.publish(3)
                    self.assertIn((c.ids[label], slice_, month), reopened(c, 3)[0])

    def test_the_hidden_months_have_k_distinct_people(self):
        """Phase 7: the complementary suppression counts distinct people, not the sum. A variation with two months of 3
        people and three months of person 1 alone (2, 3 and 1 conversations): summing 1+1+1 stopped the complementary
        one, and the window minus the visible months gave person 1's 6 conversations. Now a month of 3 people goes
        along."""
        months = ("2026-06-01", "2026-07-01", "2026-08-01", "2026-09-01", "2026-10-01")
        occs = (people(months[0], 1, 2, 3) + people(months[1], 1, 2, 4) + people(months[2], 1, 1)
                + people(months[3], 1, 1, 1) + people(months[4], 1))
        c = Scenario(G, [(G, "good", "none", occs)])
        who = {}
        for o in c.dest.discovery_observations():
            who.setdefault(o["day"][:8] + "01", set()).add(o["person_id"])
        for k in KS:
            with self.subTest(k=k):
                c.publish(k)
                window = next(l for l in c.rows() if l["slice"] == "window")
                if window["suppressed"]:
                    continue
                hidden = [l["month"] for l in c.rows() if l["slice"] == "month" and l["suppressed"]]
                self.assertTrue(hidden)
                self.assertGreaterEqual(len(set().union(*(who[m] for m in hidden))), k, hidden)
        c.publish(3)
        visible = {l["month"] for l in c.rows() if l["slice"] == "month" and not l["suppressed"]}
        self.assertEqual(len(visible), 1)  # one of the two 3-person months went along with person 1's

    def test_the_variation_sampled_from_one_person_only_has_no_number(self):
        """Phase 7 (D116's N1 the other way around): the variation with 3 people, but sampled from only one (the
        others through the signal and the closing), does not publish the sample count, which would be that person's."""
        variations = [(G, "good", "none", people(MONTHS[0], *range(1, 8))),
                      (v(1), "good", "none", [(MONTHS[1], 20, "sample")] * 4 + people(MONTHS[1], 21, reason="signal")
                       + people(MONTHS[1], 22, reason="closing"))]
        c = Scenario(G, variations)
        c.publish(3)
        windows = {l["variation_id"]: l for l in c.rows() if l["slice"] == "window"}
        self.assertTrue(windows[c.ids[v(1)]]["suppressed"])
        self.assertIsNone(windows[c.ids[v(1)]]["sampled_occurrences"])


class Universe(unittest.TestCase):
    def test_the_hidden_group_has_no_row(self):
        variations = [(G, "good", "none", people(MONTHS[0], 1, 2) + people(MONTHS[1], 1, 2))]
        c = Scenario(G, variations)
        c.publish(3)
        self.assertEqual(c.dest.published["new_behavior"], [])
        self.assertEqual(c.rows(), [])

    def test_the_promoted_below_3_shows_in_the_group_and_not_in_the_variations(self):
        c = Scenario(G, [(G, "good", "none", people(MONTHS[0], 1, 2))])
        c.state["new_behaviors"][c.gid]["status"] = "promoted"
        c.publish(3)
        self.assertEqual(c.group()["published_as"], "visible")
        self.assertEqual(c.rows(), [])

    def test_the_alert_has_no_row(self):
        c = Scenario(G, [(G, "risky", "credential", people(MONTHS[0], 1))])
        c.state["alerts"]["people_since"] = [person(i) for i in range(5)]
        c.publish(3)
        self.assertEqual(c.group()["published_as"], "alert")
        self.assertEqual(c.rows(), [])

    def test_the_catalog_critical_variation_never_enters_and_does_not_come_back_through_the_sum(self):
        """`already_in_catalog` with two variations and a critical one (which only comes out as an alert): the critical
        one has no row and, since phase 7, leaves every count of the group, held or released (the occurrences, the
        sides and the people)."""
        variations = [(v(1), "good", "none", people(MONTHS[0], *range(1, 8))),
                      (v(2), "good", "none", people(MONTHS[1], *range(8, 12))),
                      (v(3), "good", "credential", people(MONTHS[2], 20, 21))]
        for released in (False, True):
            for k in KS:
                with self.subTest(released=released, k=k):
                    c = Scenario(G, variations, in_catalog=True)
                    if released:
                        c.state["alerts"]["people_since"] = [person(i) for i in range(5)]
                    c.publish(k)
                    self.assertEqual(c.group()["published_as"], "catalog_variation")
                    self.assertEqual(c.group()["sampled_occurrences"], 11)
                    self.assertEqual(c.group()["good_occurrences"], 11)
                    self.assertEqual(c.group()["last_month"], MONTHS[1])
                    self.assertEqual(c.group()["critical_variations"], int(released))
                    self.assertNotIn(c.ids[v(3)], json.dumps(c.rows()))
                    self.assertEqual({l["relation"] for l in c.table()}, {"catalog"})
                    reop, _ = reopened(c, k)
                    self.assertEqual(reop, set())
                    windows = {l["variation_id"]: l["suppressed"] for l in c.rows() if l["slice"] == "window"}
                    # k=3: both pass k; k=5: v(2) (4 people) goes, and v(1) goes along
                    self.assertEqual(windows, {c.ids[v(1)]: k == 5, c.ids[v(2)]: k == 5})

    def test_the_held_critical_variation_does_not_show_through_the_side_sum(self):
        """Proof 2 of the phase 7 critique: `already_in_catalog` with 6 good conversations and a critical, bad
        variation of one person, with the alert held. Before, `risky_occurrences` came out 1, the sample 7 and
        `last_month` was hers: whoever read it deduced a bad, held variation."""
        variations = [(v(1), "good", "none", people(MONTHS[0], *range(1, 7))),
                      (v(2), "risky", "credential", people(MONTHS[2], 30))]
        c = Scenario(G, variations, in_catalog=True)
        summary = c.publish(3)
        self.assertEqual(summary["alerts_held"], 1)
        g = c.group()
        self.assertEqual((g["sampled_occurrences"], g["good_occurrences"], g["risky_occurrences"],
                          g["critical_variations"], g["last_month"], g["distinct_people"]),
                         (6, 6, 0, 0, MONTHS[0], "5-9"))
        self.assertEqual({x["side"] for x in c.table()}, {"good"})

    def test_the_side_of_few_people_has_no_number(self):
        """The leak before D122 (phase 7): the bad variation of one person, the only one on its side, had its count
        published in `risky_occurrences`. Now the side with fewer than k sampled people has no number, and the other
        along with it (the sample total would give the difference). With both sides strong, both come out."""
        weak = [(G, "good", "none", people(MONTHS[0], *range(1, 8))),
                (v(1), "risky", "none", [(MONTHS[1], 20, "sample")] * 3)]
        c = Scenario(G, weak)
        c.publish(3)
        g = c.group()
        self.assertEqual((g["sampled_occurrences"], g["good_occurrences"], g["risky_occurrences"]),
                         (10, None, None))
        self.assertEqual(reopened(c, 3)[0], set())
        strong = weak[:1] + [(v(1), "risky", "none", people(MONTHS[1], 20, 21, 22))]
        c = Scenario(G, strong)
        c.publish(3)
        self.assertEqual((c.group()["good_occurrences"], c.group()["risky_occurrences"]), (7, 3))


class RealPath(unittest.TestCase):
    """Finding 1 of the phase 7 critique: on the real path, each duplicate got its own variation, and the variation
    table came out all hidden. Here identical conversations add up in one variation, through `apply_classification`."""

    def test_twelve_identical_conversations_add_up_in_one_variation_with_a_number(self):
        variations = [(G, "good", "none", people(MONTHS[0], *range(1, 7)) + people(MONTHS[1], *range(7, 13))),
                      (v(1), "risky", "none", people(MONTHS[2], *range(13, 19)))]
        for k in KS:
            with self.subTest(k=k):
                c = Scenario(G, variations)
                c.publish(k)
                self.assertEqual(len(c.state["variations"]), 1)  # only the variation; the duplicates are not one
                self.assertEqual(len({l["variation_id"] for l in c.table() if l["relation"] != "original"}), 1)
                windows = {l["variation_id"]: l for l in c.rows() if l["slice"] == "window"}
                self.assertEqual((windows[c.ids[G]]["sampled_occurrences"], windows[c.ids[G]]["distinct_people"]),
                                 (12, "10-19"))
                self.assertEqual(windows[c.ids[v(1)]]["sampled_occurrences"], 6)
                months = {l["month"]: l["sampled_occurrences"] for l in c.rows()
                          if l["slice"] == "month" and l["variation_id"] == c.ids[G]}
                self.assertEqual(months, {MONTHS[0]: 6, MONTHS[1]: 6})
                self.assertEqual(reopened(c, k)[0], set())

    def test_a_duplicate_with_another_side_or_risk_becomes_a_new_variation(self):
        state = d.new_state()
        one = d.apply_classification(state, candidate(1, "a", "good", "none", MONTHS[0], 1, "sample"),
                                     {"class": "new", "target": None, "reason": "Novo."}, SALT, AS_OF)
        gid = one["new_behavior_id"]
        same = d.apply_classification(state, candidate(2, "a", "good", "none", MONTHS[0], 2, "sample"),
                                      {"class": "duplicate_of", "target": gid, "reason": "O mesmo ato."}, SALT, AS_OF)
        self.assertEqual(same["variation_id"], gid)
        for n, (side, risk) in enumerate((("risky", "none"), ("good", "credential")), 3):
            other = d.apply_classification(state, candidate(n, "a", side, risk, MONTHS[0], n, "sample"),
                                           {"class": "duplicate_of", "target": gid, "reason": "O mesmo ato."}, SALT, AS_OF)
            self.assertNotEqual(other["variation_id"], gid)
            self.assertEqual(state["variations"][other["variation_id"]]["relation"], "duplicate")
        # a variation's duplicate adds up in the variation, and a variation of a variation goes to its group
        var = d.apply_classification(state, candidate(5, "b", "good", "none", MONTHS[1], 5, "sample"),
                                     {"class": "variation_of", "target": gid, "reason": "Outra forma."}, SALT, AS_OF)
        dup = d.apply_classification(state, candidate(6, "b", "good", "none", MONTHS[1], 6, "sample"),
                                     {"class": "duplicate_of", "target": var["variation_id"], "reason": "O mesmo."},
                                     SALT, AS_OF)
        self.assertEqual((dup["variation_id"], dup["new_behavior_id"]), (var["variation_id"], gid))
        new = d.apply_classification(state, candidate(7, "c", "good", "none", MONTHS[1], 7, "sample"),
                                     {"class": "variation_of", "target": var["variation_id"], "reason": "Outra."},
                                     SALT, AS_OF)
        self.assertEqual(new["new_behavior_id"], gid)
        self.assertNotIn(new["variation_id"], (gid, var["variation_id"]))

    def test_the_classifier_sees_the_variations_and_the_catalog_duplicate_adds_up(self):
        """The request brings the variations already known (those of the similar groups and those of the catalog),
        and the answer that gives the `variation_id` passes the checker; the duplicate of a catalog variation adds up
        in it and counts as catalog."""
        state = d.new_state()
        first = d.apply_classification(
            state, candidate(1, "x", "good", "none", MONTHS[0], 1, "sample"),
            {"class": "already_in_catalog", "target": BEHAVIOR, "reason": "É do behavior."}, SALT, AS_OF)
        fid = first["variation_id"]
        cand = candidate(2, "x", "good", "none", MONTHS[0], 2, "sample")
        variations = d.similar_variations(cand, state, d.similar(cand, state))
        self.assertEqual([(f["variation_id"], f["behavior"]) for f in variations], [(fid, BEHAVIOR)])
        request = d.classifier_request(cand, [], d.similar(cand, state), variations=variations)
        self.assertIn("## The known variations", request)
        answer = {"class": "duplicate_of", "target": fid, "reason": "O mesmo ato da forma."}
        self.assertEqual(d.classifier_errors(json.dumps(answer), [fid], ()), [])
        self.assertEqual(d._final_class(state, answer), "already_in_catalog")
        second = d.apply_classification(state, cand, answer, SALT, AS_OF)
        self.assertEqual((second["variation_id"], second["new_behavior_id"]), (fid, first["new_behavior_id"]))
        self.assertEqual(len(state["variations"]), 1)


class Erase(unittest.TestCase):
    def test_erase_removes_the_variation_from_the_count_at_the_next_publication(self):
        """The publication after the erase recounts without the person. Phase 7: the job does not republish just for
        the erase (the difference would show the requester's variation); the count changes at the next consolidation,
        along with what it brings."""
        restricted = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, restricted, ignore_errors=True)
        variations = [(G, "good", "none", people(MONTHS[0], *range(1, 7))),
                      (v(1), "good", "none", people(MONTHS[1], 7, 8, 9, 10)),
                      (v(2), "good", "none", people(MONTHS[2], 11, 12, 13, 14, 15))]
        c = Scenario(G, variations)
        G_, v1, v2 = c.ids[G], c.ids[v(1)], c.ids[v(2)]
        c.dest.people = [{"person_id": person(i), "team_id": None} for i in range(1, 16)]
        d.write_state(d.state_file(restricted), c.state)
        d.republish(restricted, c.dest, {"k_variations": 3}, salt=b"s")
        before = {l["variation_id"]: l["sampled_occurrences"] for l in c.rows() if l["slice"] == "window"}
        self.assertEqual(before, {G_: 6, v1: 4, v2: 5})
        # person 7 asks to be erased: their occurrence goes (the `ERASABLE`), and the republication recounts
        c.dest.occ = {k: o for k, o in c.dest.occ.items() if o["person_id"] != person(7)}
        c.dest.people = [p for p in c.dest.people if p["person_id"] != person(7)]
        d.republish(restricted, c.dest, {"k_variations": 3}, salt=b"s")
        after = {l["variation_id"]: l["sampled_occurrences"] for l in c.rows() if l["slice"] == "window"}
        self.assertEqual(after, {G_: 6, v1: 3, v2: 5})
        self.assertEqual(c.group()["sampled_occurrences"], 14)
        # two more: v(1) is left with 1 person, without a number, and the smallest visible one goes along
        c.dest.occ = {k: o for k, o in c.dest.occ.items() if o["person_id"] not in (person(8), person(9))}
        d.republish(restricted, c.dest, {"k_variations": 3}, salt=b"s")
        after = {l["variation_id"]: l["sampled_occurrences"] for l in c.rows() if l["slice"] == "window"}
        self.assertEqual(after, {G_: 6, v1: None, v2: None})
        # the last one: the variation without an occurrence leaves the table (with the description)
        c.dest.occ = {k: o for k, o in c.dest.occ.items() if o["person_id"] != person(10)}
        d.republish(restricted, c.dest, {"k_variations": 3}, salt=b"s")
        self.assertNotIn(v1, json.dumps(c.dest.published))
        self.assertEqual({l["variation_id"] for l in c.rows()}, {G_, v2})


class Merge(unittest.TestCase):
    """The 2026-11-25 merge (the product owner's decision): the variation and its count in a single table,
    `new_behavior_variation`, in English. The description only goes where the count already went; the suppression stays
    the same."""

    def test_each_row_carries_the_description_and_the_english_labels(self):
        c = Scenario(G, CASES["two_hidden_variations"])
        c.publish(3)
        tab = c.table()
        self.assertTrue(tab)
        self.assertEqual({l["slice"] for l in tab}, {"month", "window"})
        self.assertEqual({l["side"] for l in tab}, {"good", "risky"})
        self.assertEqual({l["relation"] for l in tab}, {"original", "variation"})
        for l in tab:
            fid = l["variation_id"]
            label = next(r for r, i in c.ids.items() if i == fid)
            self.assertEqual((l["title"], l["description"]), (f"forma-{label}", f"Uma forma inventada {label}."))
            self.assertEqual(l["risk_type"], "none")
        self.assertEqual({l["suppression_reason"] for l in tab if l["suppressed"]}, {"protection"})
        self.assertEqual({c["published_as"] for c in c.dest.published["new_behavior"]}, {"visible"})
        self.assertEqual({c["status"] for c in c.dest.published["new_behavior"]}, {"new"})

    def test_the_hidden_window_keeps_the_description_without_number_or_month(self):
        c = Scenario(G, CASES["one_hidden_variation"])
        c.publish(3)
        v1 = c.ids[v(1)]
        its = [l for l in c.table() if l["variation_id"] == v1]
        self.assertEqual([l["slice"] for l in its], ["window"])  # no open month row
        window = its[0]
        self.assertTrue(window["suppressed"])
        self.assertEqual((window["title"], window["side"], window["relation"]), (f"forma-{v(1)}", "good", "variation"))
        self.assertEqual((window["sampled_occurrences"], window["pct_of_new_behavior"], window["distinct_people"]),
                         (None, None, None))

    def test_the_first_month_vanishes_in_the_original_and_below_k(self):
        c = Scenario(G, CASES["one_hidden_variation"])
        c.publish(3)
        first = {l["variation_id"]: l["first_month"] for l in c.table()}
        self.assertIsNone(first[c.ids[G]])  # the new behavior's is in new_behavior
        self.assertIsNone(first[c.ids[v(1)]])  # 1 person
        self.assertEqual(first[c.ids[v(2)]], MONTHS[2])  # 4 people

    def test_no_description_where_there_was_no_row(self):
        """What has no row today (the catalog's critical variation, the held new behavior, below K, or in alert) does
        not appear through the merge: neither the id nor the title nor the description."""
        critical = [(v(1), "good", "none", people(MONTHS[0], *range(1, 8))),
                    (v(3), "risky", "credential", people(MONTHS[2], 20, 21, 22))]
        held = [(G, "good", "none", people(MONTHS[0], 1, 2)),
                (v(1), "good", "none", people(MONTHS[1], 1))]
        alert = [(G, "risky", "credential", people(MONTHS[0], 1)),
                 (v(1), "risky", "credential", people(MONTHS[1], 2))]
        for name, variations, in_catalog, hidden in (("critical", critical, True, (v(3),)),
                                                     ("held", held, False, (G, v(1))),
                                                     ("alert", alert, False, (v(1),))):
            for released in (False, True):
                with self.subTest(name, released=released):
                    c = Scenario(G, variations, in_catalog=in_catalog)
                    if released:
                        c.state["alerts"]["people_since"] = [person(i) for i in range(5)]
                    c.publish(3)
                    text = json.dumps(c.table(), ensure_ascii=False)
                    for label in hidden:
                        self.assertNotIn(c.ids[label], text)
                        self.assertNotIn(f"Uma forma inventada {label}.", text)
                    if name != "critical":
                        self.assertEqual(c.table(), [])


class Frozen(unittest.TestCase):
    """The 2026-11-25 merge: the month row of a month closed more than `month_freeze_days` days ago is not recomputed
    (the `job.months_to_publish` rule); the open month changes with new data."""

    TODAY, DAYS = "2026-10-20", 7  # July, August and September closed more than 7 days ago; October open

    def scenario(self) -> Scenario:
        return Scenario(G, [(G, "good", "none", people(MONTHS[0], *range(1, 7)) + people(MONTHS[3], *range(7, 13))),
                            (v(1), "good", "none", people(MONTHS[1], *range(13, 19)))])

    def one_more(self, c: Scenario, n: int, who: int, month: str) -> None:
        cand = candidate(n, G, "good", "none", month, who, "sample")
        row = d.apply_classification(c.state, cand, {"class": "duplicate_of", "target": c.ids[G],
                                                     "reason": "O mesmo ato."}, SALT, AS_OF)
        c.dest.write_discovery_observations([row])

    def months(self, c: Scenario) -> dict:
        return {(l["variation_id"], l["month"]): l for l in c.table() if l["slice"] == "month"}

    def test_erase_does_not_change_the_frozen_month_and_the_open_one_changes(self):
        c = self.scenario()
        c.publish(3)  # the first publication, without freezing: writes the months
        before = self.months(c)
        july, october = (c.ids[G], MONTHS[0]), (c.ids[G], MONTHS[3])
        self.assertEqual((before[july]["sampled_occurrences"], before[october]["sampled_occurrences"]), (6, 6))
        # people 1 and 2 ask to be erased (July's occurrences vanish); a new conversation arrives in October
        c.dest.occ = {k: o for k, o in c.dest.occ.items() if o["person_id"] not in (person(1), person(2))}
        self.one_more(c, 900, 40, MONTHS[3])
        summary = c.publish(3, today=self.TODAY, freeze_days=self.DAYS)
        after = self.months(c)
        self.assertEqual(after[july], before[july])  # frozen: the written count stays
        self.assertEqual(after[(c.ids[v(1)], MONTHS[1])], before[(c.ids[v(1)], MONTHS[1])])
        self.assertEqual(after[october]["sampled_occurrences"], 7)  # open: changes with the new data
        self.assertEqual(summary["variations_frozen"], 2)
        # without freezing, the same erase would change July (the test is not empty)
        c.publish(3)
        self.assertEqual(self.months(c)[july]["sampled_occurrences"], 4)

    def test_a_closed_month_never_published_comes_out_computed(self):
        """Like the never published month of `job.months_to_publish`: without an earlier version, the cell comes out
        computed (otherwise the table's first publication would hide every window with a closed month)."""
        c = self.scenario()
        summary = c.publish(3, today=self.TODAY, freeze_days=self.DAYS)
        self.assertEqual({m for _, m in self.months(c)}, {MONTHS[0], MONTHS[1], MONTHS[3]})
        self.assertFalse(any(l["suppressed"] for l in c.table()))
        self.assertEqual(summary["variations_frozen"], 0)

    def test_the_rule_is_the_job_s(self):
        self.assertFalse(d.frozen_since("2026-10-07", 7)("2026-09-01"))  # from the month end (09/30): 7 days, not yet
        self.assertTrue(d.frozen_since("2026-10-08", 7)("2026-09-01"))  # 8 days: frozen
        self.assertFalse(d.frozen_since("2026-10-08", 7)("2026-10-01"))  # the day's month never
        self.assertFalse(d.frozen_since(None, 7)("2026-01-01"))
        self.assertFalse(d.frozen_since("2026-10-09", None)("2026-01-01"))


class Shape(unittest.TestCase):
    def test_k_only_hardens(self):
        self.assertEqual(d.k_variations(None), 3)
        self.assertEqual(d.k_variations({"k_variations": 5}), 5)
        for bad in (2, 0, True, "3", 3.0, None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                d.k_variations({"k_variations": bad})

    def test_the_columns_are_the_table_s_and_none_is_a_person_s(self):
        self.assertEqual(tp.TABLES["new_behavior_variation"][0], d.VARIATION_COLUMNS)
        self.assertEqual(tp.TABLES["new_behavior_variation"][1], ("new_behavior_id", "variation_id", "slice", "month"))
        self.assertEqual(tp.TABLES["new_behavior"][0], d.NEW_BEHAVIOR_COLUMNS)
        self.assertEqual(tp.TABLES["new_behavior_observation"][0], d.OBSERVATION_COLUMNS)
        self.assertIn("new_behavior_variation", tp.DISCOVERY)
        self.assertNotIn("new_behavior_variation", tp.ERASABLE + tp.QUERY_TABLES + tp.COMPANY)
        names = {c for c, _ in d.VARIATION_COLUMNS}
        for forbidden in ("person_id", "conversation_id", "team_id", "team_id_at_time", "event_ref", "event_refs",
                          "day", "area", "evidence", "rationale"):
            self.assertNotIn(forbidden, names)

    def test_the_total_row_is_told_apart_by_the_slice_and_the_key_does_not_repeat(self):
        c = Scenario(G, CASES["one_hidden_month"])
        c.publish(3)
        keys = [(l["new_behavior_id"], l["variation_id"], l["slice"], l["month"]) for l in c.rows()]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual({l["slice"] for l in c.rows()}, set(d.VARIATION_SLICES))
        windows = [l for l in c.rows() if l["slice"] == "window"]
        self.assertEqual({l["month"] for l in windows}, {c.group()["last_month"]})
        self.assertTrue(all(l["pct_of_new_behavior"] is None for l in c.rows() if l["slice"] == "month"))
        self.assertTrue(all(l["month"] is not None for l in c.rows()))

    def test_the_sqlite_stand_in_writes_and_reads_the_table(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        dest = sqlite.Adapter({"file": str(tmp / "d122.db"), "free_text": "no"})
        dest.prepare()
        c = Scenario(G, CASES["two_hidden_variations"])
        dest.write_discovery_observations(c.dest.discovery_observations())
        d.publish(dest, c.state, {}, {"k_variations": 3})
        read = dest.discovery_for_enablement()["new_behavior_variation"]
        c.publish(3)
        normal = lambda ls: sorted(json.dumps({k: (bool(x) if k == "suppressed" else x) for k, x in l.items()},  # noqa: E731
                                              sort_keys=True) for l in ls)
        self.assertEqual(normal(read), normal(c.table()))
        self.assertTrue(any(l["suppressed"] for l in read))


if __name__ == "__main__":
    unittest.main()
