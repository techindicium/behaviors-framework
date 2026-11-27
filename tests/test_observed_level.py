"""M26, front 1c: the observed level rule (D-P24), through the 11 cases of the spec, section 3.1, "The observed level
rule, in cases". P, V and Q are the three of level 1; D, C, A and O, the four of level 2. All `measured` here (in
today's catalog they are calibrating), and nothing guided, except when the case says so. No date comes from the
clock."""

from __future__ import annotations

import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE
sys.path.insert(0, str(PEOPLE))

import catalog  # noqa: E402
import observed_level  # noqa: E402

P, V, Q = "person-protects-sensitive-data", "person-reviews-before-ai-acts", "person-asks-why-to-learn"
D, C = "person-describes-the-request", "person-checks-before-using"
A, O = "person-points-out-the-error", "person-guides-the-fix"
TESTS, SPLITS = "person-tests-before-reuse", "person-splits-and-tracks-delegated-work"
AS_OF = "2026-10-30"
# one Monday per ISO week, from 2026-10-05; two conversations per week
MONDAY = date(2026, 10, 5)


def cat(**statuses) -> dict:
    """The real catalog, all `measured`, except the ones the case changes."""
    return {c["name"]: {"expected_level": c["expected_level"], "status": statuses.get(c["name"], "measured")}
            for c in catalog.load()}


def days(n: int, weeks: int) -> list[str]:
    """`n` conversation days spread over `weeks` ISO weeks, all before `AS_OF`."""
    return [(MONDAY + timedelta(weeks=i % weeks, days=i // weeks)).isoformat() for i in range(n)]


def line(conversation: int, day: str, behavior: str, verdict: str, guided: bool = False) -> dict:
    return {"conversation": f"c{conversation:02d}", "at": day, "behavior": behavior, "verdict": verdict,
            "guided": guided, "confirmed": True}


def case3(dd: list[str]) -> list[dict]:
    """6 conversations; P and Q `true` in 3 of 3; V with a trigger in 1; the others only with `na`."""
    ls = [line(i, dd[i], P, "true") for i in range(3)] + [line(i, dd[i], Q, "true") for i in range(3)]
    ls.append(line(0, dd[0], V, "true"))
    ls += [line(i, dd[i], A, "na") for i in range(6)]
    return ls


def case4(dd: list[str], guided_d: bool = False) -> list[dict]:
    ls = case3(dd)
    ls += [line(i, dd[i], D, "true", guided_d) for i in range(3, 6)]
    ls += [line(3, dd[3], C, "true"), line(4, dd[4], C, "true"), line(5, dd[5], C, "false")]
    return ls


def to_table(ls: list[dict]) -> list[dict]:
    """The same lines, in the `person_behavior_observation` format (only the confirmed ones reach the table). The 11
    cases have no unconfirmed line: there both forms give the same without `judged_conversation`."""
    name = {"true": "practiced", "false": "missed", "na": "na"}
    return [{"conversation_id": x["conversation"], "day": x["at"], "behavior": x["behavior"],
             "verdict": name[x["verdict"]], "guided": x["guided"]} for x in ls if x["confirmed"]]


class Cases(unittest.TestCase):
    def check(self, ls, catal, status, value):
        for entry in (ls, to_table(ls)):
            res = observed_level.compute(entry, catal, AS_OF)
            self.assertEqual((res["sample_status"], res["value"]), (status, value))
        return res

    def test_01_one_conversation(self):
        self.check([line(0, "2026-10-20", P, "true")], cat(), "few_data", None)

    def test_02_none_measured_wins(self):
        dd = days(8, 4)
        ls = [line(i, dd[i], P, "true") for i in range(8)] + [line(i, dd[i], Q, "true") for i in range(8)]
        all_calibrating = {b: "calibrating" for b in cat()}
        self.check(ls, cat(**all_calibrating), "none_measured", None)

    def test_03_complete_1(self):
        res = self.check(case3(days(6, 3)), cat(), "complete", 1)
        self.assertFalse(res["by_behavior"][V]["counted"])

    def test_04_complete_2(self):
        self.check(case4(days(6, 3)), cat(), "complete", 2)

    def test_05_p_not_practiced(self):
        dd = days(6, 3)
        ls = [x for x in case4(dd) if x["behavior"] != P]
        ls += [line(i, dd[i], P, "true") for i in range(2)] + [line(i, dd[i], P, "false") for i in range(2, 5)]
        res = self.check(ls, cat(), "complete", None)
        self.assertTrue(res["by_behavior"][P]["counted"])
        self.assertFalse(res["by_behavior"][P]["practiced"])

    def test_06_six_in_two_weeks_is_partial(self):
        res = self.check(case4(days(6, 2)), cat(), "partial", 2)
        self.assertIsNone(observed_level.value_for_promotion(res))

    def test_07_two_conversations(self):
        dd = days(2, 1)
        ls = [line(i, dd[i], P, "true") for i in range(2)] + [line(i, dd[i], Q, "true") for i in range(2)]
        self.check(ls, cat(), "partial", 1)

    def test_08_guided_d_does_not_count(self):
        res = self.check(case4(days(6, 3), guided_d=True), cat(), "complete", 1)
        self.assertFalse(res["by_behavior"][D]["counted"])

    def test_09_calibrating_c_does_not_count(self):
        res = self.check(case4(days(6, 3)), cat(**{C: "calibrating"}), "complete", 1)
        self.assertNotIn(C, res["by_behavior"])

    def test_10_three_conversations_outside_the_window(self):
        dd = days(6, 3)
        old = (date.fromisoformat(AS_OF) - timedelta(days=100)).isoformat()
        # conversations 0 to 2 stay in the window; in 3 to 5, the occurrences become 100 days old
        ls = [line(i, dd[i], P, "true") for i in range(3)] + [line(i, dd[i], Q, "true") for i in range(3)]
        ls += [line(i, old, A, "na") for i in range(3, 6)] + [line(i, old, P, "false") for i in range(3, 6)]
        res = self.check(ls, cat(), "partial", 1)
        self.assertEqual(res["conversations_in_window"], 3)

    def test_11_never_above_2(self):
        dd = days(6, 3)
        ls = case4(dd) + [line(i, dd[i], b, "true") for i in range(5) for b in (TESTS, SPLITS)]
        self.check(ls, cat(), "complete", 2)


class Rules(unittest.TestCase):
    def test_partial_is_only_shown(self):
        self.assertIsNone(observed_level.value_for_promotion({"sample_status": "partial", "value": 1}))
        self.assertEqual(observed_level.value_for_promotion({"sample_status": "complete", "value": 2}), 2)

    def test_unconfirmed_does_not_count(self):
        dd = days(6, 3)
        ls = case4(dd)
        for x in ls:
            if x["behavior"] == D:
                x["confirmed"] = False
        self.assertEqual(observed_level.compute(ls, cat(), AS_OF)["value"], 1)

    def test_sustained_missed_opportunity_drops_the_level(self):
        dd = days(6, 3)
        ls = case4(dd) + [line(i, dd[i], V, "false") for i in range(3, 6)]
        res = observed_level.compute(ls, cat(), AS_OF)
        self.assertTrue(res["by_behavior"][V]["sustained_missed"])
        self.assertIsNone(res["value"])

    def test_isolated_false_of_an_uncounted_behavior_does_not_drop(self):
        """N1 (orchestrator decision, tightens the letter of section 3.1): sustained counts only in the counted
        behavior. Case 3 with V `false` in its only conversation stays 1, in both forms; with V in 3 conversations, it
        drops."""
        dd = days(6, 3)
        ls = [x if x["behavior"] != V else {**x, "verdict": "false"} for x in case3(dd)]
        res = Cases.check(self, ls, cat(), "complete", 1)
        self.assertFalse(res["by_behavior"][V]["counted"])
        self.assertFalse(res["by_behavior"][V]["sustained_missed"])
        ls += [line(i, dd[i], V, "false") for i in (1, 2)]
        self.assertIsNone(observed_level.compute(ls, cat(), AS_OF)["value"])

    def test_in_partial_sustained_needs_two_conversations(self):
        dd = days(2, 1)
        ls = [line(i, dd[i], P, "true") for i in range(2)] + [line(i, dd[i], Q, "true") for i in range(2)]
        one = observed_level.compute(ls + [line(0, dd[0], V, "false")], cat(), AS_OF)
        self.assertEqual((one["sample_status"], one["value"]), ("partial", 1))
        two = observed_level.compute(ls + [line(i, dd[i], V, "false") for i in range(2)], cat(), AS_OF)
        self.assertTrue(two["by_behavior"][V]["sustained_missed"])
        self.assertIsNone(two["value"])

    def test_guided_and_calibrating_count_as_judged_conversation(self):
        """E4 of 7a: the judged conversation counts the guided lines and those of a calibrating behavior; that is what
        decides between `complete` and `partial`. Here, 3 conversations only with P and Q, and 3 only with lines that
        do not count for the behavior."""
        dd = days(6, 3)
        ls = [line(i, dd[i], P, "true") for i in range(3)] + [line(i, dd[i], Q, "true") for i in range(3)]
        ls += [line(3, dd[3], D, "true", guided=True), line(4, dd[4], C, "false"), line(5, dd[5], C, "true")]
        res = observed_level.compute(ls, cat(**{C: "calibrating"}), AS_OF)
        self.assertEqual((res["conversations_in_window"], res["sample_status"], res["value"]), (6, "complete", 1))
        self.assertEqual(res["by_behavior"][D]["triggered_conversations"], 0)

    def test_session_and_module_count_the_same_window(self):
        """Orchestrator feedback in 1c: the judged conversation with only unconfirmed occurrences counts on both sides.
        In the session, `practice/1` carries the lines; in the module, `person_behavior_observation` does not have
        them, and the window counts through `judged_conversation`."""
        dd = days(6, 3)
        ls = case3(dd)
        for x in ls:
            if x["behavior"] == A and x["conversation"] in ("c03", "c04", "c05"):
                x["confirmed"] = False
        judged = [{"conversation_id": f"c{i:02d}", "day": dd[i]} for i in range(6)]
        session = observed_level.compute(ls, cat(), AS_OF)
        module = observed_level.compute(to_table(ls), cat(), AS_OF, conversations=judged)
        self.assertEqual((session["sample_status"], session["value"], session["conversations_in_window"]),
                         ("complete", 1, 6))
        self.assertEqual(module, session)
        # without judged_conversation, the module would see only 3 conversations: that is the gap the parameter closes
        self.assertEqual(observed_level.compute(to_table(ls), cat(), AS_OF)["sample_status"], "partial")

    def test_judged_conversation_outside_the_window_does_not_count(self):
        judged = [{"conversation_id": "velha", "day": "2026-01-01"}]
        res = observed_level.compute([line(0, "2026-10-20", P, "true")], cat(), AS_OF, conversations=judged)
        self.assertEqual(res["conversations_in_window"], 1)

    def test_accepts_the_catalog_list(self):
        items = [dict(c, status="measured") for c in catalog.load()]
        res = observed_level.compute(case4(days(6, 3)), items, AS_OF)
        self.assertEqual((res["sample_status"], res["value"]), ("complete", 2))

    def test_fields_and_version(self):
        res = observed_level.compute(case3(days(6, 3)), cat(), AS_OF)
        self.assertEqual(set(res), {"value", "sample_status", "computed_on", "rule_version", "conversations_in_window",
                                    "weeks", "by_behavior"})
        self.assertEqual((res["computed_on"], res["rule_version"]), (AS_OF, observed_level.RULE_VERSION))


if __name__ == "__main__":
    unittest.main()
