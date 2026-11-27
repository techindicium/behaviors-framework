"""M26, front 3c: the privacy guard of the company aggregates (`aggregates.py`; dashboard section 2.4). No cell with a
number has fewer than 5 eligible people; `other_teams` closes the sum; the counts go in bands; `people_in_roster` only
for the company; no company table has `person_id` or a 64-hex value; the behavior in calibration has no number; the
measure is per person (whoever talks a lot does not change the number); the cap of 10; the training focus entries refuse
a field outside the list. Everything on made-up data; no network and no clock."""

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
from unittest import mock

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

    def triggers(self, pid: str, practiced: int, missed: int, behavior: str = B, guided: bool = False):
        for verdict in ["practiced"] * practiced + ["missed"] * missed:
            self.n += 1
            cid = contract.conversation_id(f"conversa-{self.n}", SALT)
            day = (date(2026, 9, 5) + timedelta(days=self.n % 80)).isoformat()
            self.conversations.append({"conversation_id": cid, "person_id": pid, "day": day, "status": "judged",
                                       "source_type": "synthetic"})
            dim = next(c["dimension"] for c in CAT if c["name"] == behavior)
            self.observations.append({"conversation_id": cid, "behavior": behavior, "n": 1, "person_id": pid,
                                      "day": day, "dimension": dim, "verdict": verdict, "guided": guided})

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
        for l in self.agg["company_behavior_practice"]:
            if l["suppressed"]:
                self.assertTrue(all(l[c] is None for c in ("eligible_people", "practicing_people", "practice_rate",
                                                           "capped_triggers", "capped_practiced", "guided")))
                # with `internal_reasons`, also the internal ones; what is published is `PublishedReason`
                self.assertIn(l["suppression_reason"], aggregates.SUPPRESSION_REASONS + aggregates.INTERNAL_REASONS)
            else:
                self.assertNotIn(l["eligible_people"], (None, "<5"))
        for l in self.agg["company_level"]:
            self.assertEqual(l["people"] is None, l["suppressed"])
            self.assertNotEqual(l["people"], "<5")
        self.assertTrue(any(not l["suppressed"] for l in self.agg["company_behavior_practice"]))

    def test_three_eligible_people_suppress(self):
        m, ids = team_of_six()
        for p in ids[3:]:
            m.observations = [o for o in m.observations if o["person_id"] != p]
        c = cell(compute(m.tables(), CAT_MEASURED, MONTH, NOW), "time-a")
        self.assertEqual((c["suppressed"], c["suppression_reason"], c["practice_rate"]), (True, "fewer_than_k_people", None))

    def test_count_bands(self):
        cases = {0: "<5", 4: "<5", 5: "5-9", 9: "5-9", 10: "10-19", 19: "10-19", 20: "20", 137: "137"}
        self.assertEqual({n: aggregates.band(n) for n in cases}, cases)
        for l in self.agg["company_behavior_practice"] + self.agg["company_coverage"] + self.agg["company_level"]:
            for col in ("eligible_people", "practicing_people", "people_in_roster", "people_observed",
                        "people", "reassessed_quarter"):
                v = l.get(col)
                # the "0" only in the level (the empty band stays visible; the orchestrator's decision in round 2)
                zero = v == "0" and col == "people"
                # the ten-band (S1-c): only the observed people of a group with a hidden level band
                tens = col == "people_observed" and bool(re.fullmatch(r"([2-9]|\d{2,})0-(?:\1)9", v or ""))
                self.assertTrue(v is None or zero or tens or v in ("<5", "5-9", "10-19")
                                or (v.isdigit() and int(v) >= 20), (col, v))

    def test_people_in_roster_only_for_the_company(self):
        for l in self.agg["company_coverage"]:
            if l["group_type"] == aggregates.COMPANY:
                self.assertIsNotNone(l["people_in_roster"])
            else:
                self.assertIsNone(l["people_in_roster"])

    def test_coverage_counts_k_on_the_observed_people(self):
        """Phase 7: a team with 6 in the roster and only 1 who talks published the ratios of that person's
        conversations. The k of the metrics taken from the conversations is on the observed people: without 5, they
        come out without a value, and a partner goes along (the company is the sum)."""
        m = Assembly()
        a = [m.person(f"a-{i}", "time-a") for i in range(6)]
        b = [m.person(f"b-{i}", "time-b") for i in range(8)]
        c = [m.person(f"c-{i}", "time-c") for i in range(9)]
        m.triggers(a[0], 2, 1)
        m.triggers(a[0], 1, 0, guided=True)
        for p in b + c:
            m.triggers(p, 3, 0)
        t = m.tables()
        t["judged_conversation"][0]["status"] = "unreliable"
        cov = {l["group_code"]: l for l in compute(t, CAT_MEASURED, MONTH, NOW)["company_coverage"]}
        metrics = ("judged_coverage", "unreliable", "sources", "guided")
        self.assertEqual([cov["time-a"][x] for x in metrics], [None] * 4)
        self.assertEqual(cov["time-a"]["people_observed"], "<5")
        # the smallest visible one (time-b, 8 observed) goes along; time-c and the company stay
        self.assertEqual([cov["time-b"][x] for x in metrics], [None] * 4)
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
        focus, _ = aggregates.read_focus({"esquema": "frentes/1", "frentes": [FOCUS]}, CAT)
        agg = compute(synthetic_rows(3, 20), CAT_MEASURED, MONTH, NOW, focus, "frentes.json@teste")
        for name, rows in agg.items():
            self.assertTrue(rows, name)
            for l in rows:
                self.assertEqual(list(l), [c for c, _ in tp.TABLES[name][0]], name)

    def test_conversations_only_as_a_ratio(self):
        """V1: the conversation count is vanity (section 5); the coverage only has ratios."""
        for name in tp.COMPANY:
            for c, _ in tp.TABLES[name][0]:
                self.assertFalse(c.startswith("conversations"), (name, c))

    def test_calibration_without_a_number(self):
        agg = compute(synthetic_rows(), CAT, MONTH, NOW)
        for l in agg["company_behavior_practice"]:
            self.assertEqual((l["suppressed"], l["suppression_reason"], l["practice_rate"]), (True, "calibrating", None))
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
    teams. In each item (and in each level band, and in the movement), if the company shows a number and some team is
    hidden, there are at least two hidden, and they sum to 5 people or more (10 reassessed, in the movement)."""

    def probe(self) -> Assembly:
        """The 7a probe: time-a with 6 people, 3 eligible who do not practice; time-b with 22 and time-c with 21, all
        practicing."""
        m = Assembly()
        for i in range(6):
            p = m.person(f"a-{i}", "time-a")
            if i < 3:
                m.triggers(p, 0, 3)
        for t, n in (("time-b", 22), ("time-c", 21)):
            for i in range(n):
                m.triggers(m.person(f"{t}-{i}", t), 3, 0)
        return m

    def check_practice(self, individual: dict, agg: dict) -> int:
        """Checks the rule in each item; returns how many items had a hidden team with the company visible."""
        g = aggregates.groups(individual["person"])
        trig: dict = {}
        for o in individual["person_behavior_observation"]:
            if not o.get("guided") and o["verdict"] in ("practiced", "missed"):
                trig[(o["person_id"], o["behavior"])] = trig.get((o["person_id"], o["behavior"]), 0) + 1
        seen = 0
        for (item_type, item), rows in self.by_item(agg["company_behavior_practice"]).items():
            company = next(l for l in rows if l["group_type"] == aggregates.COMPANY)
            hidden = [l for l in rows if l["group_type"] == "team" and l["suppressed"]]
            if company["suppressed"] or not hidden or company["suppression_reason"] == "calibrating":
                continue
            seen += 1
            bs = [item] if item_type == "behavior" else [c["name"] for c in CAT_MEASURED if c["dimension"] == item]
            elig = sum(1 for p, x in g.items() if x in {l["group_code"] for l in hidden}
                       and sum(trig.get((p, b), 0) for b in bs) >= aggregates.MIN_TRIGGERS)
            with self.subTest(item=item):
                self.assertGreaterEqual(len(hidden), 2)
                self.assertGreaterEqual(elig, aggregates.K)
                for l in hidden:
                    self.assertTrue(all(l[c] is None for c in ("eligible_people", "practicing_people",
                                                                "practice_rate", "capped_triggers",
                                                                "capped_practiced", "guided")))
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
            if i < 3:
                m.triggers(p, 3, 0)
        for i in range(8):
            m.triggers(m.person(f"b-{i}", "time-b"), 3, 0)
        agg = compute(m.tables(), CAT_MEASURED, MONTH, NOW)
        # time-a hidden (3), time-b goes along (8): the two sum to 11, and the company may stay
        self.assertEqual(cell(agg, "time-b")["suppression_reason"], "complementary")
        self.assertFalse(cell(agg, aggregates.COMPANY)["suppressed"])
        one = Assembly()
        for i in range(6):
            p = one.person(f"a-{i}", "time-a")
            if i < 3:
                one.triggers(p, 3, 0)
        agg = compute(one.tables(), CAT_MEASURED, MONTH, NOW)
        # a single team, hidden: the company would be that team itself
        self.assertEqual(sorted({l["group_code"] for l in agg["company_behavior_practice"]}), ["company", "time-a"])
        self.assertTrue(cell(agg, aggregates.COMPANY)["suppressed"])

    def test_on_the_synthetic_data(self):
        seen = 0
        for seed in range(12):
            data = tp.load_rows(synthetic.generate(seed, 25 + 7 * seed, max_conversations=12), NOW,
                                CAT_MEASURED, "synthetic")[0]
            agg = compute(data, CAT_MEASURED, MONTH, NOW)
            seen += self.check_practice(data, agg)
        self.assertGreater(seen, 0)

    def test_level_and_movement(self):
        for seed in range(8):
            data = tp.load_rows(synthetic.generate(seed, 30 + 9 * seed, max_conversations=12), NOW,
                                CAT_MEASURED, "synthetic")[0]
            agg = compute(data, CAT_MEASURED, MONTH, NOW)
            g = aggregates.groups(data["person"])
            end = aggregates.month_end(MONTH)
            now = aggregates._bands(list(g), data["person_behavior_observation"], data["judged_conversation"], CAT_MEASURED,
                                    end)
            before = aggregates._bands(list(g), data["person_behavior_observation"], data["judged_conversation"], CAT_MEASURED,
                                       aggregates.months_before(end, aggregates.TREND_MONTHS))
            level = agg["company_level"]
            for f in aggregates.LEVEL_BANDS:
                of_band = [l for l in level if l["level_band"] == f]
                company = next(l for l in of_band if l["group_type"] == aggregates.COMPANY)
                hidden = {l["group_code"] for l in of_band if l["group_type"] == "team" and l["suppressed"]}
                if company["suppressed"] or not hidden:
                    continue
                with self.subTest(seed=seed, band=f):
                    self.assertGreaterEqual(len(hidden), 2)
                    self.assertGreaterEqual(sum(1 for p, x in g.items() if x in hidden and now[p] == f),
                                            aggregates.K)
            by_group = {(l["group_type"], l["group_code"]): l for l in level}
            company = by_group[(aggregates.COMPANY, aggregates.COMPANY)]
            nulls = {gr for (r, gr), l in by_group.items() if r == "team" and l["moved_up_quarter"] is None}
            if company["moved_up_quarter"] is not None and nulls:
                reassessed = sum(1 for p, x in g.items() if x in nulls
                                 and now[p] != "no_evidence" and before[p] != "no_evidence")
                with self.subTest(seed=seed, movement=True):
                    self.assertGreaterEqual(len(nulls), 2)
                    self.assertGreaterEqual(reassessed, aggregates.MIN_REASSESSED)
            # among the company's bands: never a single hidden one
            hid = [l for l in level if l["group_type"] == aggregates.COMPANY and l["suppressed"]]
            self.assertNotEqual(len(hid), 1)
            def n(gr, f):
                return sum(1 for p, x in g.items() if (gr == aggregates.COMPANY or x == gr) and now[p] == f)

            def size(gr):
                return sum(1 for x in g.values() if gr == aggregates.COMPANY or x == gr)

            with self.subTest(seed=seed, chain=True):
                self.check_chain({(l["group_code"], l["level_band"]): l for l in level}, n)
                self.audit({(l["group_code"], l["level_band"]): l for l in level}, n, size)

    def test_level_and_movement_assembled(self):
        """The 7a case on the level, with the bands fixed: time-a (6) with 3 in `2_or_more`, time-b (22) with 10 and
        time-c (21) with 8; before, everyone in `1`."""
        m = Assembly()
        how_many = {"time-a": (6, 3), "time-b": (22, 10), "time-c": (21, 8)}
        two = set()
        for t, (n, d) in how_many.items():
            for i in range(n):
                p = m.person(f"{t}-{i}", t)
                if i < d:
                    two.add(p)
        end = aggregates.month_end(MONTH)

        def bands(people, _o, _c, _cat, as_of):
            return {p: ("2_or_more" if p in two else "1") if as_of == end else "1" for p in people}

        with mock.patch.object(aggregates, "_bands", bands):
            agg = compute(m.tables(), CAT_MEASURED, MONTH, NOW)
        level = {(l["group_code"], l["level_band"]): l for l in agg["company_level"]}
        self.assertEqual(level[("time-a", "2_or_more")]["suppression_reason"], "fewer_than_k_people")
        # S1-c (round 3): time-a's 1 (3) takes time-b's (12) in the column, and time-a's 2 takes time-c's (8); then
        # each one's row takes the other band with people. The three teams end up with 1 and 2 hidden
        for t in ("time-b", "time-c"):
            for f in ("1", "2_or_more"):
                self.assertEqual(level[(t, f)]["suppression_reason"], "complementary", (t, f))
        self.assertEqual(level[("time-b", "no_evidence")]["people"], "0")
        # time-a's movement (6 reassessed) is null; the smallest visible one's (time-c, 21) goes along
        self.assertIsNone(level[("time-a", "1")]["moved_up_quarter"])
        self.assertIsNone(level[("time-c", "1")]["moved_up_quarter"])
        self.assertIsNotNone(level[("time-b", "1")]["moved_up_quarter"])
        self.assertIsNotNone(level[("company", "1")]["moved_up_quarter"])
        # the company's `no_evidence` band has 0 people: it stays visible and does not take another band along
        self.assertEqual((level[("company", "no_evidence")]["people"],
                          level[("company", "no_evidence")]["suppressed"]), ("0", False))
        self.assertFalse(any(level[("company", f)]["suppressed"] for f in aggregates.LEVEL_BANDS))

    @staticmethod
    def counter(how_many: dict):
        def n(g, f):
            return sum(q.get(f, 0) for t, q in how_many.items() if g in (t, aggregates.COMPANY))
        return n

    @staticmethod
    def compute_assembled(how_many: dict, published: bool = False) -> dict:
        """The tables with the bands fixed: {team: {band: people}}; before and now equal; one conversation per person
        in the window (everyone observed: the coverage gives the group total). `published`: with the reason that is
        published (S1-d)."""
        m, band_of = Assembly(), {}
        for t, per_band in how_many.items():
            i = 0
            for f, n in per_band.items():
                for _ in range(n):
                    p = m.person(f"{t}-{i}", t)
                    band_of[p] = f
                    m.conversations.append({"conversation_id": contract.conversation_id(f"c-{t}-{i}", SALT),
                                            "person_id": p, "day": "2026-10-10", "status": "judged",
                                            "source_type": "synthetic"})
                    i += 1

        def bands(people, _o, _c, _cat, _as_of):
            return {p: band_of[p] for p in people}

        with mock.patch.object(aggregates, "_bands", bands):
            if published:
                return aggregates.compute(m.tables(), CAT_MEASURED, MONTH, NOW)
            return compute(m.tables(), CAT_MEASURED, MONTH, NOW)

    def assembled_level(self, how_many: dict) -> dict:
        agg = self.compute_assembled(how_many)
        return {(l["group_code"], l["level_band"]): l for l in agg["company_level"]}

    def audit(self, level: dict, n, size) -> None:
        """S1-c, the generic check. Known: the visible cells and each group's total (`size(group)`: the company's is
        published in `people_in_roster`, the team's in `people_observed` when everyone talked). The sums are the rows
        (a group's bands sum to the group) and the columns (a band's teams sum to the company).
        1. in each row and each column, "published total minus the visible ones" gives 0 or 5 or more, and there is
           never a single hidden cell with people;
        2. solving, until nothing changes, every sum with a single unknown, no cell of 1 to 4 becomes known."""
        groups = sorted({g for g, _ in level})
        teams = [g for g in groups if g != aggregates.COMPANY]
        sums = [([(g, f) for f in aggregates.LEVEL_BANDS], [], size(g)) for g in groups]
        sums += [([(t, f) for t in teams], [(aggregates.COMPANY, f)], 0) for f in aggregates.LEVEL_BANDS]
        known = {k: n(*k) for k, l in level.items() if not l["suppressed"]}
        for plus, minus, total in sums:
            if any(k not in known for k in minus):
                continue  # the column total (the company) is hidden
            hidden = [k for k in plus if k not in known and n(*k) > 0]
            rest = total + sum(known[k] for k in minus) - sum(known[k] for k in plus if k in known)
            with self.subTest(sum=plus[0]):
                self.assertTrue(rest == 0 or rest >= aggregates.K, (plus, rest))
                self.assertNotEqual(len(hidden), 1, plus)
        changed = True
        while changed:
            changed = False
            for plus, minus, total in sums:
                missing = [k for k in plus + minus if k not in known]
                if len(missing) != 1:
                    continue
                k = missing[0]
                value = total + sum(known[x] for x in minus if x in known) - sum(known[x] for x in plus
                                                                                 if x in known)
                known[k] = value if k in plus else -value
                changed = True
        exposed = [k for k in known if 0 < n(*k) < aggregates.K]
        self.assertEqual(exposed, [])

    def test_s1c_the_chain_inside_the_team(self):
        """Case D of round 3: time-c with 45 observed, 21 in 1 and 22 with no evidence; before, 45 - 21 - 22 = 2 in
        2 or more. One conversation per person."""
        how_many = {"time-b": {"1": 20, "2_or_more": 1, "no_evidence": 20},
                    "time-c": {"1": 21, "2_or_more": 2, "no_evidence": 22}}
        agg = self.compute_assembled(how_many)
        level = {(l["group_code"], l["level_band"]): l for l in agg["company_level"]}
        n = self.counter(how_many)
        self.audit(level, n, lambda g: sum(n(g, f) for f in aggregates.LEVEL_BANDS))
        for g in ("time-b", "time-c", aggregates.COMPANY):
            with_people = [f for f in aggregates.LEVEL_BANDS if n(g, f) > 0]
            self.assertGreaterEqual(sum(1 for f in with_people if level[(g, f)]["suppressed"]), 2, g)
        cov = {l["group_code"]: l for l in agg["company_coverage"]}
        # the reinforcement: the total of a group with a hidden band comes out in the ten-band
        self.assertEqual(cov["time-c"]["people_observed"], "40-49")
        self.assertEqual(cov[aggregates.COMPANY]["people_observed"], "80-89")
        self.assertEqual(aggregates.wide_band(19), "10-19")

    def check_chain(self, level: dict, n) -> None:
        """S1-b: every hidden band of the company has a hidden team in it, with people; zero is never hidden.
        `n(group, band)` is the true count of people in the cell."""
        groups = {g for g, _ in level} - {aggregates.COMPANY}
        for f in aggregates.LEVEL_BANDS:
            if level[(aggregates.COMPANY, f)]["suppressed"]:
                self.assertTrue(any(level[(g, f)]["suppressed"] and n(g, f) > 0 for g in groups), f)
        for (g, f), l in level.items():
            if n(g, f) == 0:
                self.assertEqual((l["people"], l["suppressed"]), ("0", False), (g, f))

    def test_s1b_the_7a_chain(self):
        """The round 2 probe: company 86; time-b 20, 1 and 20; time-c 21, 2 and 22 (in 1, in 2 or more and with no
        evidence). Before, the company's 1 (41) came back through the sum of the teams, and 86 - 41 - 42 = 3."""
        how_many = {"time-b": {"1": 20, "2_or_more": 1, "no_evidence": 20},
                    "time-c": {"1": 21, "2_or_more": 2, "no_evidence": 22}}
        level = self.assembled_level(how_many)
        e = aggregates.COMPANY
        self.assertEqual(level[(e, "2_or_more")]["suppression_reason"], "fewer_than_k_people")
        self.assertEqual(level[(e, "1")]["suppression_reason"], "complementary")
        self.assertFalse(level[(e, "no_evidence")]["suppressed"])
        # the company's 1 does not come back through the sum: its smallest visible team (time-b, 20) goes along. Since
        # S1-c, time-c's 1 also goes, through the row: its 2 or more (2) was alone among the team's hidden cells
        self.assertEqual(level[("time-b", "1")]["suppression_reason"], "complementary")
        self.assertEqual(level[("time-c", "1")]["suppression_reason"], "complementary")
        self.assertFalse(level[("time-c", "no_evidence")]["suppressed"])
        self.check_chain(level, self.counter(how_many))

    def test_zero_shows_and_is_not_a_partner(self):
        """The orchestrator's decision: the band with 0 people shows ("no people") and never counts as the second
        hidden one. Company: 3 in 1, 0 in 2 or more, 22 with no evidence."""
        how_many = {"time-a": {"1": 3, "no_evidence": 10}, "time-b": {"no_evidence": 12}}
        level = self.assembled_level(how_many)
        e = aggregates.COMPANY
        self.assertEqual(level[(e, "1")]["suppression_reason"], "fewer_than_k_people")
        # with the 0 visible and the exact total, the 1 would come out by the difference: the other band with people
        # goes along
        self.assertEqual((level[(e, "2_or_more")]["people"], level[(e, "2_or_more")]["suppressed"]), ("0", False))
        self.assertEqual(level[(e, "no_evidence")]["suppression_reason"], "complementary")
        # time-b's zero in 1 stays visible and is not time-a's partner
        self.assertEqual(level[("time-b", "1")]["people"], "0")
        self.assertEqual(level[("time-a", "no_evidence")]["suppression_reason"], "complementary")
        self.assertFalse(level[("time-b", "no_evidence")]["suppressed"])
        self.check_chain(level, self.counter(how_many))
        import training_dashboard
        self.assertEqual(training_dashboard._people("0"), training_dashboard.T("people.none"))
        self.assertEqual(training_dashboard._people("0")["pt"], "nenhuma pessoa")

    @staticmethod
    def attack(agg: dict) -> dict:
        """The attacker of the 7a r4 probe, with only what is published: each cell becomes an interval (the hidden one,
        (0, infinity); the one that says "fewer than K" by its reason, (0, K - 1)), propagated through the row and
        column sums until it stops. Returns {(group, band): (lo, hi)} of the hidden ones."""
        inf = 10 ** 6

        def interval(txt):
            t = str(txt)
            if t == "<5":
                return (0, aggregates.K - 1)
            if "-" in t:
                a, b = t.split("-")
                return (int(a), int(b))
            return (int(t), int(t))

        lev, cov = agg["company_level"], agg["company_coverage"]
        e = aggregates.COMPANY
        teams = sorted({l["group_code"] for l in lev if l["group_code"] != e})
        cells = {}
        for l in lev:
            k = (l["group_code"], l["level_band"])
            cells[k] = (0, inf) if l["suppressed"] else interval(l["people"])
            if l["suppressed"] and l["suppression_reason"] == "fewer_than_k_people":
                cells[k] = (0, aggregates.K - 1)
        tot = {}
        for l in cov:
            v = l["people_in_roster"] if l["group_code"] == e else l["people_observed"]
            tot[l["group_code"]] = (0, inf) if v is None else interval(v)
        sums = [(("tot", g), [(g, f) for f in aggregates.LEVEL_BANDS]) for g in [e] + teams]
        sums += [(("cel", (e, f)), [(t, f) for t in teams]) for f in aggregates.LEVEL_BANDS]
        changed = True
        while changed:
            changed = False
            for (kind, key), parts in sums:
                total = tot[key] if kind == "tot" else cells[key]
                for x in parts:
                    others = [cells[y] for y in parts if y != x]
                    new = (max(cells[x][0], total[0] - sum(o[1] for o in others)),
                           min(cells[x][1], total[1] - sum(o[0] for o in others)))
                    if new != cells[x] and new[0] <= new[1]:
                        cells[x], changed = new, True
                new = (max(total[0], sum(cells[y][0] for y in parts)), min(total[1], sum(cells[y][1] for y in parts)))
                if new != total and new[0] <= new[1]:
                    if kind == "tot":
                        tot[key] = new
                    else:
                        cells[key] = new
                    changed = True
        return {(l["group_code"], l["level_band"]): cells[(l["group_code"], l["level_band"])] for l in lev if l["suppressed"]}

    def test_s1d_case_e(self):
        """Case E of round 4: in the no-evidence column, company 29, time-a 21 visible and time-d 0; time-b and
        time-c (4 each) hidden. With "fewer than 5" on screen, 29 - 21 = 8 = 4 + 4 gave both exactly."""
        how_many = {"time-a": {"no_evidence": 21, "1": 10}, "time-b": {"no_evidence": 4, "1": 6},
                    "time-c": {"no_evidence": 4, "1": 7}, "time-d": {"1": 8}}
        n = self.counter(how_many)
        internal = self.compute_assembled(how_many)
        level = {(l["group_code"], l["level_band"]): l for l in internal["company_level"]}
        self.assertEqual(level[("time-b", "no_evidence")]["suppression_reason"], "fewer_than_k_people")
        self.audit(level, n, lambda g: sum(n(g, f) for f in aggregates.LEVEL_BANDS))
        # the internal reason leaks: the attacker finds both 4s
        self.assertEqual(self.attack(internal)[("time-b", "no_evidence")], (4, 4))
        published = self.compute_assembled(how_many, published=True)
        for k, (lo, hi) in self.attack(published).items():
            with self.subTest(cell=k):
                self.assertFalse(lo == hi and 0 < n(*k) < aggregates.K, (k, lo, hi))


class PublishedReason(unittest.TestCase):
    """S1-d: what is published has a single reason for what is hidden for protection, and nothing says "fewer than
    5"."""

    def test_only_the_published_reasons(self):
        for seed in range(1, 9):
            agg = aggregates.compute(synthetic_rows(seed=seed, people=30), CAT_MEASURED, MONTH, NOW)
            text = json.dumps(agg, ensure_ascii=False)
            for forbidden in ("fewer_than_k", "complementary", "menos de 5", "menos de K"):
                self.assertNotIn(forbidden, text, (seed, forbidden))
            reasons = {l.get("suppression_reason") for ls in agg.values() for l in ls} - {None}
            self.assertLessEqual(reasons, set(aggregates.SUPPRESSION_REASONS), seed)

    def test_the_semantics_and_the_dashboard_do_not_say_fewer_than_5(self):
        root = Path(aggregates.__file__).resolve().parent
        for path in (root / "semantics" / "aggregate.json", root / "training_dashboard.py"):
            text = path.read_text(encoding="utf-8")
            for forbidden in ("menos de 5", "fewer than 5", "fewer_than_k", "complementary"):
                self.assertNotIn(forbidden, text, (path.name, forbidden))
        sem = json.loads((root / "semantics" / "aggregate.json").read_text(encoding="utf-8"))
        self.assertIn(aggregates.PROTECTION, json.dumps(sem, ensure_ascii=False))


class PerPerson(unittest.TestCase):
    def test_whoever_talks_a_lot_does_not_change_the_number(self):
        m, ids = team_of_six()
        base = cell(compute(m.tables(), CAT_MEASURED, MONTH, NOW), "time-a")
        self.assertEqual((base["eligible_people"], base["practice_rate"]), ("5-9", 50))
        m.triggers(ids[0], 100, 0)  # someone who already practices, talking a lot
        m.triggers(ids[5], 0, 100)  # someone who does not practice, talking a lot
        after = cell(compute(m.tables(), CAT_MEASURED, MONTH, NOW), "time-a")
        self.assertEqual(after["practice_rate"], 50)
        self.assertEqual(after["practicing_people"], base["practicing_people"])

    def test_cap_of_10_and_r4(self):
        m, ids = team_of_six()
        base = cell(compute(m.tables(), CAT_MEASURED, MONTH, NOW), "time-a")
        self.assertIsNone(base["capped_triggers"])  # 18 conversations: fewer than 20 (R4)
        m.triggers(ids[0], 100, 0)
        c = cell(compute(m.tables(), CAT_MEASURED, MONTH, NOW), "time-a")
        # 10 (cap) from the one who talks a lot + 3 from each of the other 5
        self.assertEqual((c["capped_triggers"], c["capped_practiced"]), (25, 16))

    def test_guided_stays_out_and_counts_apart(self):
        m, ids = team_of_six()
        m.triggers(ids[5], 50, 0, guided=True)
        c = cell(compute(m.tables(), CAT_MEASURED, MONTH, NOW), "time-a")
        self.assertEqual((c["practice_rate"], c["guided"]), (50, 50))

    def test_outside_the_window_does_not_count(self):
        m, ids = team_of_six()
        for o in m.observations:
            if o["person_id"] == ids[0]:
                o["day"] = "2026-06-01"
        c = cell(compute(m.tables(), CAT_MEASURED, MONTH, NOW), "time-a")
        self.assertEqual((c["eligible_people"], c["practice_rate"]), ("5-9", 40))


FOCUS = {"frente_id": "oficina-conferencia", "tipo": "workshop", "alvo_tipo": "dimension", "alvo": "verify",
         "times": ["fictitious-team-1"], "inicio": "2026-08-01", "fim": "2026-08-31", "situacao": "done"}


class TrainingFocus(unittest.TestCase):
    def read(self, *entries):
        return aggregates.read_focus({"esquema": "frentes/1", "frentes": list(entries)}, CAT)

    def test_valid_entry(self):
        valid, rejected = self.read(FOCUS)
        self.assertEqual((len(valid), rejected), (1, 0))

    def test_field_outside_the_list_refuses_the_whole_entry(self):
        for extra in ({"participantes": ["alguem"]}, {"facilitador": "alguem"}, {"nota": ""}):
            with self.subTest(extra=list(extra)):
                valid, rejected = self.read(FOCUS, {**FOCUS, "frente_id": "outra", **extra})
                self.assertEqual(([f["frente_id"] for f in valid], rejected), (["oficina-conferencia"], 1))

    def test_values_out_of_format(self):
        bad = [{**FOCUS, "tipo": "palestra"}, {**FOCUS, "alvo": "pessoa-nao-existe", "alvo_tipo": "behavior"},
               {**FOCUS, "inicio": "2026-09-01"}, {**FOCUS, "times": []}, {**FOCUS, "times": ["Time A"]},
               {**FOCUS, "alvo_tipo": "none"}, {k: v for k, v in FOCUS.items() if k != "situacao"}]
        self.assertEqual(self.read(*bad), ([], len(bad)))

    def test_file_outside_the_schema(self):
        with self.assertRaises(ValueError):
            aggregates.read_focus({"frentes": [FOCUS]}, CAT)
        with self.assertRaises(ValueError):
            aggregates.read_focus({"esquema": "frentes/1", "frentes": [], "pessoas": []}, CAT)

    def test_one_row_per_team_without_a_person(self):
        valid, _ = self.read({**FOCUS, "times": ["fictitious-team-2", "fictitious-team-1"]})
        rows = compute({"person": []}, CAT, MONTH, NOW, valid, None)["company_training_focus"]
        self.assertEqual([l["team_id"] for l in rows], ["fictitious-team-1", "fictitious-team-2"])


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
