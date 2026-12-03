"""M26, front 3c: the privacy guard of the company aggregates (`aggregates.py`; dashboard section 2.4). No cell with a
number has fewer than k observed people (3 by default; an Installation may raise it, never lower it); the per-person
columns need k eligible people; `other_teams` closes the sum; the counts go in bands; `people_in_roster` only for the
company; no company table has `person_id` or a 64-hex value; the behavior in calibration has no number; the fold per
conversation × behavior; the per-person rate (whoever talks a lot does not change it). Everything on made-up data; no
network and no clock."""

from __future__ import annotations

import copy
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE
sys.path.insert(0, str(PEOPLE))

import aggregates  # noqa: E402
import catalog  # noqa: E402
import contract  # noqa: E402
import job  # noqa: E402
import people_tables as tp  # noqa: E402
from adapters import sqlite  # noqa: E402
from sources import synthetic  # noqa: E402

NOW = "2026-12-01T06:00:00Z"
MONTH = "2026-11"
SALT = b"sal-de-teste-da-supressao"
HEX64 = re.compile(r"[0-9a-f]{64}")
B = "person-checks-before-using"


def all_measured(cat=None) -> list[dict]:
    """The real catalog with every behavior `measured` (today's is all in calibration)."""
    cat = copy.deepcopy(cat or catalog.load())
    for c in cat:
        c["status"] = "measured"
    return cat


CAT = catalog.load()
CAT_MEASURED = all_measured(CAT)


def compute(*a, **k):
    """The aggregates with the internal reasons (`fewer_than_k_people`, `complementary`), so the tests see which rule
    hid the cell. What is published (`protection`) has its own test (`PublishedReason`)."""
    return aggregates.compute(*a, internal_reasons=True, **k)


def synthetic_rows(seed=7, people=60) -> dict:
    data, rejected = tp.load_rows(synthetic.generate(seed, people, max_conversations=30), NOW, CAT_MEASURED,
                                  "synthetic")
    assert rejected == []
    return data


class Assembly:
    """Rows of the individual tables made by hand: each trigger in its own conversation, inside the window."""

    def __init__(self):
        self.people, self.conversations, self.observations, self.n = [], [], [], 0

    def person(self, name: str, team_id: str | None) -> str:
        pid = contract.person_id(name, SALT)
        self.people.append({"person_id": pid, "team_id": team_id, "roster_origin": "synthetic",
                            "updated_at": NOW})
        return pid

    def triggers(self, pid: str, practiced: int, missed: int, behavior: str = B):
        for verdict in ["practiced"] * practiced + ["missed"] * missed:
            self.conversation(pid, [(verdict, None)], behavior)

    def conversation(self, pid: str, occurrences: list, behavior: str = B) -> str:
        """One conversation with the given occurrences of `behavior`, `[(verdict, na_reason)]`."""
        self.n += 1
        cid = contract.conversation_id(f"conversa-{self.n}", SALT)
        day = (date(2026, 9, 5) + timedelta(days=self.n % 80)).isoformat()
        self.conversations.append({"conversation_id": cid, "person_id": pid, "day": day, "status": "judged",
                                   "source_type": "synthetic"})
        dim = next(c["dimension"] for c in CAT if c["name"] == behavior)
        for i, (verdict, reason) in enumerate(occurrences, 1):
            self.observations.append({"conversation_id": cid, "behavior": behavior, "n": i, "person_id": pid,
                                      "day": day, "dimension": dim, "verdict": verdict, "na_reason": reason})
        return cid

    def tables(self) -> dict:
        return {"person": self.people, "judged_conversation": self.conversations,
                "person_behavior_observation": self.observations}


def team_of_six() -> tuple[Assembly, list[str]]:
    """A team of 6: three practice B (3 of 3), three do not (0 of 3). The rate is 50."""
    m = Assembly()
    ids = [m.person(f"pessoa-{i}", "time-a") for i in range(6)]
    for i, p in enumerate(ids):
        m.triggers(p, 3, 0) if i < 3 else m.triggers(p, 0, 3)
    return m, ids


def cell(agg: dict, group: str, item: str = B) -> dict:
    return next(l for l in agg["company_behavior_practice"] if l["group_code"] == group and l["item"] == item)


class Groups(unittest.TestCase):
    def people(self, sizes: dict) -> list[dict]:
        return [{"person_id": f"{t}-{i}", "team_id": None if t == "sem" else t}
                for t, n in sizes.items() for i in range(n)]

    def test_others_pulls_the_smallest_visible_team(self):
        g = aggregates.groups(self.people({"time-a": 7, "time-b": 6, "time-c": 2}))
        self.assertEqual({p for p, x in g.items() if x == aggregates.OTHER_TEAMS} >= {"time-b-0", "time-c-0"}, True)
        self.assertEqual(sorted(set(g.values())), ["other_teams", "time-a"])

    def test_on_a_tie_the_first_by_name_goes(self):
        g = aggregates.groups(self.people({"time-b": 6, "time-a": 6, "sem": 1}))
        self.assertEqual(sorted(set(g.values())), ["other_teams", "time-b"])

    def test_others_closes_the_sum(self):
        """The company total minus the visible teams never gives 1 to 4 (R2), across many sizes."""
        for seed in range(40):
            data = tp.load_rows(synthetic.generate(seed, 3 + seed % 37), NOW, CAT, "synthetic")[0]
            g = aggregates.groups(data["person"])
            visible = {x for x in g.values() if x != aggregates.OTHER_TEAMS}
            rest = len(g) - sum(1 for x in g.values() if x in visible)
            with self.subTest(seed=seed):
                self.assertTrue(rest == 0 or rest >= aggregates.K or not visible, (rest, visible))
                for t in visible:
                    self.assertGreaterEqual(sum(1 for x in g.values() if x == t), aggregates.K)

    def test_without_team_goes_to_others(self):
        g = aggregates.groups(self.people({"time-a": 5, "sem": 5}))
        self.assertEqual(sum(1 for x in g.values() if x == aggregates.OTHER_TEAMS), 5)


class Cells(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.agg = compute(synthetic_rows(), CAT_MEASURED, MONTH, NOW)

    def test_no_cell_with_a_number_below_k(self):
        below = f"<{aggregates.K}"
        numbers = aggregates.COUNT_COLUMNS + aggregates.PEOPLE_COLUMNS + ("people_observed",)
        for l in self.agg["company_behavior_practice"]:
            if l["suppressed"]:
                self.assertTrue(all(l[c] is None for c in numbers))
                self.assertTrue(l["people_rate_suppressed"])
                # with `internal_reasons`, also the internal ones; what is published is `PublishedReason`
                self.assertIn(l["suppression_reason"], aggregates.SUPPRESSION_REASONS + aggregates.INTERNAL_REASONS)
            else:
                self.assertNotIn(l["people_observed"], (None, below))
            if l["people_rate_suppressed"]:
                self.assertTrue(all(l[c] is None for c in aggregates.PEOPLE_COLUMNS))
            else:
                self.assertNotIn(l["eligible_people"], (None, below))
        self.assertTrue(any(not l["suppressed"] for l in self.agg["company_behavior_practice"]))
        self.assertTrue(any(not l["people_rate_suppressed"] for l in self.agg["company_behavior_practice"]))

    def test_two_observed_people_suppress(self):
        m, ids = team_of_six()
        for p in ids[2:]:
            m.observations = [o for o in m.observations if o["person_id"] != p]
        c = cell(compute(m.tables(), CAT_MEASURED, MONTH, NOW), "time-a")
        self.assertEqual((c["suppressed"], c["suppression_reason"], c["practice_rate"], c["practice_frequency"]),
                         (True, "fewer_than_k_people", None, None))

    def test_count_bands(self):
        cases = {0: "<3", 2: "<3", 3: "3-9", 9: "3-9", 10: "10-19", 19: "10-19", 20: "20", 137: "137"}
        self.assertEqual({n: aggregates.band(n) for n in cases}, cases)
        larger = {4: "<5", 5: "5-9", 9: "5-9", 10: "10-19"}
        self.assertEqual({n: aggregates.band(n, 5) for n in larger}, larger)
        for l in self.agg["company_behavior_practice"] + self.agg["company_coverage"]:
            for col in ("eligible_people", "practicing_people", "people_in_roster", "people_observed"):
                v = l.get(col)
                self.assertTrue(v is None or v in ("<3", "3-9", "10-19") or (v.isdigit() and int(v) >= 20), (col, v))

    def test_the_minimum_group_may_be_raised_never_lowered(self):
        m, _ = team_of_six()
        for k in (2, 0, "3", 3.0, True):
            with self.subTest(k=k), self.assertRaises(ValueError):
                compute(m.tables(), CAT_MEASURED, MONTH, NOW, k=k)
        self.assertFalse(cell(compute(m.tables(), CAT_MEASURED, MONTH, NOW, k=6), "time-a")["suppressed"])
        c = cell(compute(m.tables(), CAT_MEASURED, MONTH, NOW, k=7), aggregates.COMPANY)
        self.assertEqual((c["suppressed"], c["suppression_reason"]), (True, "fewer_than_k_people"))

    def test_people_in_roster_only_for_the_company(self):
        for l in self.agg["company_coverage"]:
            if l["group_type"] == aggregates.COMPANY:
                self.assertIsNotNone(l["people_in_roster"])
            else:
                self.assertIsNone(l["people_in_roster"])

    def test_coverage_counts_k_on_the_observed_people(self):
        """Phase 7: a team with 6 in the roster and only 1 who talks published the ratios of that person's
        conversations. The k of the metrics taken from the conversations is on the observed people: without k, they
        come out without a value, and a partner goes along (the company is the sum)."""
        m = Assembly()
        a = [m.person(f"a-{i}", "time-a") for i in range(6)]
        b = [m.person(f"b-{i}", "time-b") for i in range(8)]
        c = [m.person(f"c-{i}", "time-c") for i in range(9)]
        m.triggers(a[0], 2, 1)
        m.triggers(a[0], 1, 0)
        for p in b + c:
            m.triggers(p, 3, 0)
        t = m.tables()
        t["judged_conversation"][0]["status"] = "unreliable"
        cov = {l["group_code"]: l for l in compute(t, CAT_MEASURED, MONTH, NOW)["company_coverage"]}
        metrics = ("judged_coverage", "unreliable", "sources")
        self.assertEqual([cov["time-a"][x] for x in metrics], [None] * 3)
        self.assertEqual(cov["time-a"]["people_observed"], "<3")
        # the smallest visible one (time-b, 8 observed) goes along; time-c and the company stay
        self.assertEqual([cov["time-b"][x] for x in metrics], [None] * 3)
        self.assertIsNotNone(cov["time-c"]["judged_coverage"])
        self.assertIsNotNone(cov[aggregates.COMPANY]["judged_coverage"])

    def test_no_person_id_and_no_hex64(self):
        for name in tp.COMPANY:
            self.assertNotIn("person_id", [c for c, _ in tp.TABLES[name][0]])
        text = json.dumps(self.agg)
        self.assertIsNone(HEX64.search(text))
        for rows in self.agg.values():
            for l in rows:
                self.assertNotIn("person_id", l)

    def test_columns_are_those_of_the_tables(self):
        agg = compute(synthetic_rows(3, 20), CAT_MEASURED, MONTH, NOW)
        self.assertEqual(sorted(agg), sorted(tp.COMPANY))
        for name, rows in agg.items():
            self.assertTrue(rows, name)
            for l in rows:
                self.assertEqual(list(l), [c for c, _ in tp.TABLES[name][0]], name)

    def test_conversations_only_as_a_ratio(self):
        """V1: the conversation count is vanity (section 5); the coverage only has ratios. The practice table counts
        the conversations in which a behavior's situation appeared, which are the base of its rate, never the volume."""
        for c, _ in tp.TABLES["company_coverage"][0]:
            self.assertFalse(c.startswith("conversations"), c)

    def test_calibration_without_a_number(self):
        agg = compute(synthetic_rows(), CAT, MONTH, NOW)
        for l in agg["company_behavior_practice"]:
            self.assertEqual((l["suppressed"], l["suppression_reason"], l["practice_rate"], l["practice_frequency"]),
                             (True, "calibrating", None, None))
            self.assertEqual(l["measurement_status"], "calibrating")

    def test_dimension_sums_only_the_measured(self):
        m, _ = team_of_six()
        cat = copy.deepcopy(CAT)
        dim = next(c["dimension"] for c in cat if c["name"] == B)
        self.assertEqual(cell(compute(m.tables(), cat, MONTH, NOW), "time-a", dim)["suppression_reason"],
                         "calibrating")
        for c in cat:
            c["status"] = "measured" if c["name"] == B else c["status"]
        d = cell(compute(m.tables(), cat, MONTH, NOW), "time-a", dim)
        self.assertEqual((d["measurement_status"], d["practice_rate"]), ("measured", 50))


class Subtraction(unittest.TestCase):
    """S1 of 7a on 3c: a team's hidden cell does not come out by the difference between the company and the visible
    teams. In each item, if the company shows a number and some team is hidden, there are at least two hidden, and
    they sum to k people or more; the same for the per-person columns, with the eligible people."""

    def probe(self) -> Assembly:
        """The 7a probe: time-a with 6 people, 2 observed who do not practice; time-b with 22 and time-c with 21, all
        practicing."""
        m = Assembly()
        for i in range(6):
            p = m.person(f"a-{i}", "time-a")
            if i < 2:
                m.triggers(p, 0, 3)
        for t, n in (("time-b", 22), ("time-c", 21)):
            for i in range(n):
                m.triggers(m.person(f"{t}-{i}", t), 3, 0)
        return m

    def check_practice(self, individual: dict, agg: dict) -> int:
        """Checks the rule in each item; returns how many items had a hidden team with the company visible."""
        g = aggregates.groups(individual["person"])
        end = aggregates.month_end(MONTH)
        start = end - timedelta(days=aggregates.WINDOW_DAYS)
        folded: dict = {}
        for o in individual["person_behavior_observation"]:
            if start <= date.fromisoformat(o["day"]) <= end:
                folded.setdefault((o["person_id"], o["behavior"], o["conversation_id"]), []).append(
                    (o["verdict"], o.get("na_reason")))
        verdicts: dict = {}
        situations: dict = {}  # {(person, behavior): {conversation: folded verdict with the situation}}
        for (p, b, cid), occ in folded.items():
            verdicts.setdefault((p, b), []).append(aggregates.fold(occ))
            if aggregates.fold(occ) in ("practiced", "missed"):
                situations.setdefault((p, b), {})[cid] = aggregates.fold(occ)
        seen = 0
        for (item_type, item), rows in self.by_item(agg["company_behavior_practice"]).items():
            company = next(l for l in rows if l["group_type"] == aggregates.COMPANY)
            if company["suppression_reason"] == "calibrating":
                continue
            bs = [item] if item_type == "behavior" else [c["name"] for c in CAT_MEASURED if c["dimension"] == item]

            def of_person(p):
                return [v for b in bs for v in verdicts.get((p, b), ())]

            def conversations_with_situation(p):
                return {cid for b in bs for cid in situations.get((p, b), {})}

            hidden = [l for l in rows if l["group_type"] == "team" and l["suppressed"]]
            if not company["suppressed"] and hidden:
                seen += 1
                observed = sum(1 for p, x in g.items() if x in {l["group_code"] for l in hidden} and of_person(p))
                with self.subTest(item=item):
                    self.assertGreaterEqual(len(hidden), 2)
                    self.assertGreaterEqual(observed, aggregates.K)
                    for l in hidden:
                        self.assertTrue(all(l[c] is None for c in aggregates.COUNT_COLUMNS
                                            + aggregates.PEOPLE_COLUMNS))
            no_rate = [l for l in rows if l["group_type"] == "team" and l["people_rate_suppressed"]]
            if not company["people_rate_suppressed"] and no_rate:
                eligible = sum(1 for p, x in g.items() if x in {l["group_code"] for l in no_rate}
                               and len(conversations_with_situation(p)) >= aggregates.MIN_TRIGGERS)
                with self.subTest(item=item, per_person=True):
                    self.assertGreaterEqual(len(no_rate), 2)
                    self.assertGreaterEqual(eligible, aggregates.K)
                    for l in no_rate:
                        self.assertTrue(all(l[c] is None for c in aggregates.PEOPLE_COLUMNS))
        return seen

    @staticmethod
    def by_item(rows: list[dict]) -> dict:
        out: dict = {}
        for l in rows:
            out.setdefault((l["item_type"], l["item"]), []).append(l)
        return out

    def test_the_7a_probe(self):
        m = self.probe()
        agg = compute(m.tables(), CAT_MEASURED, MONTH, NOW)
        a, b, c = (cell(agg, t) for t in ("time-a", "time-b", "time-c"))
        self.assertEqual(a["suppression_reason"], "fewer_than_k_people")
        # the smallest visible team goes along, with the new reason; the largest stays
        self.assertEqual((c["suppressed"], c["suppression_reason"]), (True, "complementary"))
        self.assertFalse(b["suppressed"])
        self.assertFalse(cell(agg, aggregates.COMPANY)["suppressed"])
        self.assertGreaterEqual(self.check_practice(m.tables(), agg), 1)

    def test_without_a_visible_one_to_hide_along_the_company_goes(self):
        m = Assembly()
        for i in range(6):
            p = m.person(f"a-{i}", "time-a")
            if i < 2:
                m.triggers(p, 3, 0)
        for i in range(8):
            m.triggers(m.person(f"b-{i}", "time-b"), 3, 0)
        agg = compute(m.tables(), CAT_MEASURED, MONTH, NOW)
        # time-a hidden (2), time-b goes along (8): the two sum to 10, and the company may stay
        self.assertEqual(cell(agg, "time-b")["suppression_reason"], "complementary")
        self.assertFalse(cell(agg, aggregates.COMPANY)["suppressed"])
        one = Assembly()
        for i in range(6):
            p = one.person(f"a-{i}", "time-a")
            if i < 2:
                one.triggers(p, 3, 0)
        agg = compute(one.tables(), CAT_MEASURED, MONTH, NOW)
        # a single team, hidden: the company would be that team itself
        self.assertEqual(sorted({l["group_code"] for l in agg["company_behavior_practice"]}), ["company", "time-a"])
        self.assertTrue(cell(agg, aggregates.COMPANY)["suppressed"])

    def test_the_per_person_columns_have_their_own_complement(self):
        """time-a: 6 observed, only 2 eligible (the others with the situation in 2 conversations); time-b, 8 eligible;
        time-c, 21. The rows show, but time-a's per-person columns are hidden, and time-b's go along: otherwise the
        company's eligible minus the visible teams would give time-a's."""
        m = Assembly()
        for i in range(6):
            p = m.person(f"a-{i}", "time-a")
            m.triggers(p, 3, 0) if i < 2 else m.triggers(p, 2, 0)
        for t, n in (("time-b", 8), ("time-c", 21)):
            for i in range(n):
                m.triggers(m.person(f"{t}-{i}", t), 3, 0)
        agg = compute(m.tables(), CAT_MEASURED, MONTH, NOW)
        a, b, c, e = (cell(agg, t) for t in ("time-a", "time-b", "time-c", aggregates.COMPANY))
        self.assertFalse(any(l["suppressed"] for l in (a, b, c, e)))
        self.assertEqual((a["people_rate_suppressed"], b["people_rate_suppressed"]), (True, True))
        self.assertTrue(all(x[col] is None for x in (a, b) for col in aggregates.PEOPLE_COLUMNS))
        self.assertEqual((c["people_rate_suppressed"], e["people_rate_suppressed"]), (False, False))
        self.assertEqual(a["practice_rate"], 100)  # the per-conversation numbers of the row stay
        self.assertGreaterEqual(self.check_practice(m.tables(), agg), 0)

    def test_on_the_synthetic_data(self):
        seen = 0
        for seed in range(12):
            data = tp.load_rows(synthetic.generate(seed, 25 + 7 * seed, max_conversations=12), NOW,
                                CAT_MEASURED, "synthetic")[0]
            agg = compute(data, CAT_MEASURED, MONTH, NOW)
            seen += self.check_practice(data, agg)
        self.assertGreater(seen, 0)

    COUNTS = ("conversations_judged", "conversations_practiced", "conversations_missed", "na_no_situation",
              "na_not_judgeable", "na_judge_unsure")

    def reopened(self, rows: list[dict]) -> list[tuple]:
        """The hidden measured cells that come out of the published rows alone: every line (the company is the sum of
        its groups, per item; in each group, a dimension is the sum of its measured behaviors) with a single unknown
        cell gives it away, and what comes out feeds the other lines, until nothing new comes out."""
        cells = {(l["group_code"], l["item"]): l for l in rows if l["measurement_status"] == "measured"}
        known = {k: tuple(l[c] for c in self.COUNTS) for k, l in cells.items() if not l["suppressed"]}
        teams = sorted({g for g, _ in cells if g != aggregates.COMPANY})
        dims = {c["dimension"] for c in CAT_MEASURED}
        lines = [((aggregates.COMPANY, it), [(t, it) for t in teams]) for it in {i for _, i in cells}]
        for g in [aggregates.COMPANY] + teams:
            for d in dims:
                if (g, d) in cells:
                    lines.append(((g, d), [(g, c["name"]) for c in CAT_MEASURED if c["dimension"] == d]))
        changed = True
        while changed:
            changed = False
            for total, parts in lines:
                unknown = [x for x in [total] + parts if x not in known]
                if len(unknown) != 1:
                    continue
                sums = [sum(known[p][i] for p in parts if p in known) for i in range(len(self.COUNTS))]
                known[unknown[0]] = (tuple(sums) if unknown[0] == total
                                     else tuple(known[total][i] - sums[i] for i in range(len(self.COUNTS))))
                changed = True
        # a cell that comes out empty (nobody observed) gives away no one
        return sorted(k for k, l in cells.items() if l["suppressed"] and k in known and known[k][0])

    def test_a_dimension_minus_its_visible_behaviors_does_not_reopen_a_hidden_one(self):
        """The per-conversation counts of a dimension are the sum of its behaviors'. time-a: 5 people in B and a
        single one in another behavior of the same dimension; time-b: 3 people in both. Without the rule between a
        dimension and its behaviors, time-a's dimension minus its B gives that one person's numbers, and the company
        minus time-b gives them again."""
        m = Assembly()
        dim = next(c["dimension"] for c in CAT if c["name"] == B)
        other = next(c["name"] for c in CAT if c["dimension"] == dim and c["name"] != B)
        for i in range(5):
            m.triggers(m.person(f"a-{i}", "time-a"), 1, 1)
        m.triggers(m.person("a-alone", "time-a"), 3, 1, other)
        for i in range(3):
            p = m.person(f"b-{i}", "time-b")
            m.triggers(p, 1, 0)
            m.triggers(p, 0, 1, other)
        agg = compute(m.tables(), CAT_MEASURED, MONTH, NOW)
        self.assertEqual(cell(agg, "time-a", other)["suppression_reason"], "fewer_than_k_people")
        self.assertEqual(self.reopened(agg["company_behavior_practice"]), [])
        # in each group, of the behaviors someone was observed in (B and the other one), a hidden one beside a
        # dimension with a number is never alone
        for g in ("company", "time-a", "time-b"):
            if not cell(agg, g, dim)["suppressed"]:
                self.assertNotEqual(sum(cell(agg, g, b)["suppressed"] for b in (B, other)), 1, g)

    def test_no_hidden_cell_comes_out_of_the_published_rows(self):
        hidden = 0
        for seed in range(8):
            data = tp.load_rows(synthetic.generate(seed, 25 + 7 * seed, max_conversations=12), NOW,
                                CAT_MEASURED, "synthetic")[0]
            rows = aggregates.compute(data, CAT_MEASURED, MONTH, NOW)["company_behavior_practice"]
            hidden += sum(l["suppressed"] for l in rows)
            with self.subTest(seed=seed):
                self.assertEqual(self.reopened(rows), [])
        self.assertGreater(hidden, 0)


class Fold(unittest.TestCase):
    """The fold per conversation × behavior, the per-conversation rates and the `na` split."""

    def test_the_priority(self):
        f = aggregates.fold
        self.assertEqual(f([("practiced", None), ("missed", None), ("na", "no_trigger")]), "missed")
        self.assertEqual(f([("na", "disagreement"), ("practiced", None)]), "practiced")
        self.assertEqual(f([("na", "disagreement"), ("na", "gap"), ("na", "out_of_scope")]), "na_no_situation")
        self.assertEqual(f([("na", "disagreement"), ("na", "not_judgeable")]), "na_not_judgeable")
        self.assertEqual(f([("na", "gap")]), "na_not_judgeable")
        self.assertEqual(f([("na", "disagreement")]), "na_judge_unsure")
        self.assertEqual(f([("na", None)]), "na_not_judgeable")

    def test_the_counts_and_the_rates(self):
        """Three people, one conversation each per kind: the counts are conversations, never occurrences."""
        m = Assembly()
        for i in range(3):
            p = m.person(f"p-{i}", "time-a")
            m.conversation(p, [("practiced", None), ("practiced", None)])   # practiced, once
            m.conversation(p, [("practiced", None), ("missed", None)])      # missed
            m.conversation(p, [("na", "no_trigger"), ("na", "disagreement")])  # no situation
            m.conversation(p, [("na", "gap")])                              # not judgeable
            m.conversation(p, [("na", "disagreement")])                     # judge unsure
        c = cell(compute(m.tables(), CAT_MEASURED, MONTH, NOW), aggregates.COMPANY)
        self.assertEqual({k: c[k] for k in ("conversations_judged", "conversations_with_situation",
                                            "conversations_practiced", "conversations_missed", "na_no_situation",
                                            "na_not_judgeable", "na_judge_unsure", "practice_rate",
                                            "situation_rate", "practice_frequency", "people_observed")},
                         {"conversations_judged": 15, "conversations_with_situation": 6,
                          "conversations_practiced": 3, "conversations_missed": 3, "na_no_situation": 3,
                          "na_not_judgeable": 3, "na_judge_unsure": 3, "practice_rate": 50, "situation_rate": 40,
                          "practice_frequency": 20, "people_observed": "3-9"})
        # 2 conversations with the situation each: nobody is eligible, so the per-person columns are hidden
        self.assertEqual((c["eligible_people"], c["people_practice_rate"], c["people_rate_suppressed"]),
                         (None, None, True))

    def test_the_dimension_counts_conversation_behavior_pairs(self):
        m = Assembly()
        other = next(c["name"] for c in CAT if c["dimension"] == next(x["dimension"] for x in CAT if x["name"] == B)
                     and c["name"] != B)
        for i in range(3):
            p = m.person(f"p-{i}", "time-a")
            cid = m.conversation(p, [("practiced", None)])
            dim = next(c["dimension"] for c in CAT if c["name"] == other)
            m.observations.append({"conversation_id": cid, "behavior": other, "n": 1, "person_id": p,
                                   "day": m.conversations[-1]["day"], "dimension": dim, "verdict": "missed",
                                   "na_reason": None})
        dim = next(c["dimension"] for c in CAT if c["name"] == B)
        d = cell(compute(m.tables(), CAT_MEASURED, MONTH, NOW), aggregates.COMPANY, dim)
        self.assertEqual((d["conversations_judged"], d["conversations_practiced"], d["conversations_missed"],
                          d["practice_rate"], d["practice_frequency"]), (6, 3, 3, 50, 50))

    def test_practice_frequency_is_practiced_over_judged(self):
        """The main measure: of the conversations judged, in how many the practice showed up. It separates what the
        rate when the situation appears does not: with no miss, the rate is 100 in both groups, the frequency is not.
        Rounded half up, like the other rates; with no conversation with the situation, the rate is null and the
        frequency is 0."""
        m = Assembly()
        for i in range(3):
            p = m.person(f"p-{i}", "time-a")
            m.conversation(p, [("practiced", None)])
            m.conversation(p, [("na", "no_trigger")])
            m.conversation(p, [("na", "no_trigger")])
        for i in range(3):
            p = m.person(f"q-{i}", "time-b")
            m.conversation(p, [("practiced", None)])
            m.conversation(p, [("practiced", None)])
            m.conversation(p, [("na", "no_trigger")])
        agg = compute(m.tables(), CAT_MEASURED, MONTH, NOW)
        a, b = cell(agg, "time-a"), cell(agg, "time-b")
        self.assertEqual((a["practice_rate"], a["practice_frequency"]), (100, 33))
        self.assertEqual((b["practice_rate"], b["practice_frequency"]), (100, 67))
        self.assertEqual(cell(agg, aggregates.COMPANY)["practice_frequency"], 50)
        self.assertEqual(aggregates.points(1, 8), 13)  # 12.5 goes up, as in practice_rate and situation_rate
        m = Assembly()
        for i in range(3):
            m.conversation(m.person(f"p-{i}", "time-a"), [("na", "no_trigger")])
        c = cell(compute(m.tables(), CAT_MEASURED, MONTH, NOW), "time-a")
        self.assertEqual((c["suppressed"], c["practice_rate"], c["practice_frequency"]), (False, None, 0))


class PublishedReason(unittest.TestCase):
    """S1-d: what is published has a single reason for what is hidden for protection, and nothing says "fewer than
    k"."""

    def test_only_the_published_reasons(self):
        for seed in range(1, 9):
            agg = aggregates.compute(synthetic_rows(seed=seed, people=30), CAT_MEASURED, MONTH, NOW)
            text = json.dumps(agg, ensure_ascii=False)
            for forbidden in ("fewer_than_k", "complementary", "menos de 5", "menos de 3", "menos de K"):
                self.assertNotIn(forbidden, text, (seed, forbidden))
            reasons = {l.get("suppression_reason") for ls in agg.values() for l in ls} - {None}
            self.assertLessEqual(reasons, set(aggregates.SUPPRESSION_REASONS), seed)

    def test_the_semantics_and_the_dashboard_do_not_say_fewer_than_k(self):
        root = Path(aggregates.__file__).resolve().parent
        for path in (root / "semantics" / "aggregate.json", root / "training_dashboard.py"):
            text = path.read_text(encoding="utf-8")
            for forbidden in ("menos de 5", "fewer than 5", "menos de 3", "fewer than 3", "fewer_than_k",
                              "complementary"):
                self.assertNotIn(forbidden, text, (path.name, forbidden))
        sem = json.loads((root / "semantics" / "aggregate.json").read_text(encoding="utf-8"))
        self.assertIn(aggregates.PROTECTION, json.dumps(sem, ensure_ascii=False))


class PerPerson(unittest.TestCase):
    def test_whoever_talks_a_lot_does_not_change_the_number(self):
        """The per-person rate: each eligible person counts once, however many conversations they have."""
        m, ids = team_of_six()
        base = cell(compute(m.tables(), CAT_MEASURED, MONTH, NOW), "time-a")
        self.assertEqual((base["eligible_people"], base["people_practice_rate"]), ("3-9", 50))
        m.triggers(ids[0], 100, 0)  # someone who already practices, talking a lot
        m.triggers(ids[5], 0, 100)  # someone who does not practice, talking a lot
        after = cell(compute(m.tables(), CAT_MEASURED, MONTH, NOW), "time-a")
        self.assertEqual(after["people_practice_rate"], 50)
        self.assertEqual(after["practicing_people"], base["practicing_people"])

    def test_two_thirds_of_the_situations_make_a_practicing_person(self):
        m = Assembly()
        ids = [m.person(f"p-{i}", "time-a") for i in range(3)]
        m.triggers(ids[0], 2, 1)  # 2 of 3: practices
        m.triggers(ids[1], 1, 2)  # 1 of 3: does not
        m.triggers(ids[2], 4, 2)  # 4 of 6: practices
        c = cell(compute(m.tables(), CAT_MEASURED, MONTH, NOW), "time-a")
        self.assertEqual((c["eligible_people"], c["practicing_people"], c["people_practice_rate"],
                          c["people_rate_suppressed"]), ("3-9", "<3", 67, False))

    def test_in_a_dimension_eligibility_counts_conversations(self):
        """One conversation with the situation of three behaviors of a dimension is one conversation, not three: three
        people like that are not eligible. With three such conversations each, they are; a conversation with some
        behavior missed counts as missed."""
        dim = next(c["dimension"] for c in CAT if c["name"] == B)
        behaviors = [c["name"] for c in CAT if c["dimension"] == dim]
        self.assertGreaterEqual(len(behaviors), 3)

        def assembly(conversations: int) -> Assembly:
            m = Assembly()
            for i in range(3):
                p = m.person(f"p-{i}", "time-a")
                for n in range(conversations):
                    cid = m.conversation(p, [("practiced", None)], behaviors[0])
                    for b in behaviors[1:]:
                        verdict = "missed" if (i, n, b) == (0, 0, behaviors[1]) else "practiced"
                        m.observations.append({"conversation_id": cid, "behavior": b, "n": 1, "person_id": p,
                                               "day": m.conversations[-1]["day"], "dimension": dim,
                                               "verdict": verdict, "na_reason": None})
            return m

        one = cell(compute(assembly(1).tables(), CAT_MEASURED, MONTH, NOW), aggregates.COMPANY, dim)
        self.assertEqual((one["eligible_people"], one["people_practice_rate"], one["people_rate_suppressed"]),
                         (None, None, True))
        self.assertEqual(one["conversations_with_situation"], 3 * len(behaviors))  # the counts stay per pair
        three = cell(compute(assembly(3).tables(), CAT_MEASURED, MONTH, NOW), aggregates.COMPANY, dim)
        # p-0: 2 of 3 conversations practiced (the first has a missed behavior), still practices
        self.assertEqual((three["eligible_people"], three["practicing_people"], three["people_practice_rate"]),
                         ("3-9", "3-9", 100))

    def test_outside_the_window_does_not_count(self):
        m, ids = team_of_six()
        for o in m.observations:
            if o["person_id"] == ids[0]:
                o["day"] = "2026-06-01"
        c = cell(compute(m.tables(), CAT_MEASURED, MONTH, NOW), "time-a")
        self.assertEqual((c["eligible_people"], c["practice_rate"]), ("3-9", 40))

    def test_the_window_is_the_installation_s(self):
        """`aggregate_window_days`: the same conversations, a shorter window, fewer of them."""
        m, ids = team_of_six()
        for o in m.observations:
            if o["person_id"] == ids[0]:
                o["day"] = "2026-10-15"
            else:
                o["day"] = "2026-11-20"
        c = cell(compute(m.tables(), CAT_MEASURED, MONTH, NOW, window_days=20), "time-a")
        self.assertEqual((c["conversations_judged"], c["eligible_people"]), (15, "3-9"))
        self.assertEqual(c["window_start"], "2026-11-10")
        for bad in (0, -1, "90", 1.5, True):
            with self.subTest(days=bad), self.assertRaises(ValueError):
                compute(m.tables(), CAT_MEASURED, MONTH, NOW, window_days=bad)


class ReferenceMonth(unittest.TestCase):
    def test_month_and_last_day(self):
        self.assertEqual(aggregates.month_end("2026-02"), date(2026, 2, 28))
        self.assertEqual(aggregates.month_end("2026-11-30"), date(2026, 11, 30))
        for bad in ("2026-11-29", "2026-13", "nov"):
            with self.assertRaises(ValueError):
                aggregates.month_end(bad)
        self.assertEqual(aggregates.months_before(date(2026, 2, 28), 3), date(2025, 11, 30))


class OnTheSqliteStandIn(unittest.TestCase):
    """The aggregates on what the 1c load writes to the stand-in: the company tables exist and the rows fit them."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_from_the_load_to_the_aggregate(self):
        path = self.folder / "t.db"
        job.run(sqlite.Adapter({"file": path, "free_text": "no"}), synthetic_spec="7:40", as_of="2026-11-30",
                loaded_at=NOW)
        c = sqlite3.connect(str(path))
        try:
            read = {}
            for name in ("person", "judged_conversation", "person_behavior_observation"):
                cols = [n for n, _ in tp.TABLES[name][0]]
                read[name] = [dict(zip(cols, r)) for r in c.execute(f"SELECT {', '.join(cols)} FROM {name}")]
            existing = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        finally:
            c.close()
        self.assertTrue(set(tp.COMPANY) <= existing)
        agg = compute(read, CAT_MEASURED, MONTH, NOW)
        self.assertEqual(agg["company_coverage"][0]["people_in_roster"], "40")
        self.assertTrue(any(not l["suppressed"] for l in agg["company_behavior_practice"]))
        self.assertIsNone(HEX64.search(json.dumps(agg)))


if __name__ == "__main__":
    unittest.main()
