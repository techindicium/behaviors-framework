"""The effect of an enablement action (`enablement.py`, `job._action_effect_part`): the actions file is checked whole
and refused with a fixed message that carries no value; the months are calendar months, never the action's own;
the four frequencies (`practice_frequency`, practiced over judged) come from the company computation, so a suppressed
cell (fewer than k, complementary, calibrating, a team merged into other_teams) gives `too_little_to_conclude` with no
number; the effect is the team's change minus the company's; and nothing depends on the clock."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE
sys.path.insert(0, str(PEOPLE))

import aggregates  # noqa: E402
import enablement as en  # noqa: E402
import job  # noqa: E402
import people_tables as tp  # noqa: E402

B, C = "person-checks-before-using", "person-guides-the-fix"
CAT = [{"name": B, "dimension": "verify", "status": "measured", "catalog_version": "v1"},
       {"name": C, "dimension": "own", "status": "calibrating", "catalog_version": "v1"}]
AS_OF = "2026-06-30"
NOW = "2026-06-30T09:00:00Z"


def person(pid, team):
    return {"person_id": pid, "team_id": team}


def verdicts(pid, month, practiced, missed, behavior=B):
    """`practiced` + `missed` conversations of one person in one month, one observation each."""
    out = []
    for i in range(practiced + missed):
        out.append({"person_id": pid, "behavior": behavior, "conversation_id": f"{pid}-{month}-{i}",
                    "day": f"{month}-1{i % 9}", "verdict": "practiced" if i < practiced else "missed",
                    "na_reason": None})
    return out


def without_situation(pid, month, n, behavior=B):
    """`n` judged conversations of one person in one month where the behavior's situation did not appear."""
    return [{"person_id": pid, "behavior": behavior, "conversation_id": f"{pid}-{month}-na{i}",
             "day": f"{month}-2{i % 9}", "verdict": "na", "na_reason": "no_trigger"} for i in range(n)]


def individual(people, observations):
    return {"person": people, "judged_conversation": [], "person_behavior_observation": observations}


def action(team="team-a", date_="2026-03-10", **item):
    a = {"team": team, "date": date_, "description": "A workshop on checking numbers"}
    a.update(item or {"behavior": B})
    return a


def file_of(actions):
    return {"schema": en.SCHEMA, "actions": actions}


class Months(unittest.TestCase):
    def test_before_is_the_whole_month_before_and_after_holds_the_wait(self):
        self.assertEqual(en.months(date(2026, 3, 10), 30), (date(2026, 2, 28), date(2026, 4, 30)))
        self.assertEqual(en.months(date(2026, 3, 31), 30), (date(2026, 2, 28), date(2026, 4, 30)))
        self.assertEqual(en.months(date(2026, 12, 20), 30), (date(2026, 11, 30), date(2027, 1, 31)))

    def test_after_is_never_the_action_s_own_month(self):
        self.assertEqual(en.months(date(2026, 1, 1), 5), (date(2025, 12, 31), date(2026, 2, 28)))

    def test_wait_days_are_checked(self):
        for bad in (0, -1, True, "30", 1.5):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                en.check_wait_days(bad)
        self.assertEqual(en.check_wait_days(45), 45)


class FileCheck(unittest.TestCase):
    TEAMS = {"team-a", "team-b"}

    def refused(self, data, *must_not_contain):
        with self.assertRaises(en.ActionsRefused) as ctx:
            en.check(data, self.TEAMS, CAT, AS_OF)
        for value in must_not_contain:
            self.assertNotIn(value, str(ctx.exception))
        return str(ctx.exception)

    def test_a_valid_file(self):
        got = en.check(file_of([action(), action("team-b", "2026-04-01", dimension="verify")]), self.TEAMS, CAT,
                       AS_OF)
        self.assertEqual([(a["team"], a["item_type"], a["item"], a["date"]) for a in got],
                         [("team-a", "behavior", B, "2026-03-10"), ("team-b", "dimension", "verify", "2026-04-01")])

    def test_each_rule_refuses_the_whole_file_without_the_value(self):
        self.refused(file_of([action(), action("secret-team")]), "secret-team")
        self.refused(file_of([action(behavior="person-not-there")]), "person-not-there")
        self.refused(file_of([action(dimension="nowhere")]), "nowhere")
        self.refused(file_of([action(date_="2026-02-30")]))
        self.refused(file_of([action(date_="10/03/2026")]), "10/03/2026")
        self.refused(file_of([dict(action(), description="mail x@y.invalid")]), "x@y.invalid")
        self.refused(file_of([dict(action(), description="")]))
        self.refused(file_of([dict(action(), description="x" * 201)]))
        self.refused(file_of([dict(action(), person="someone")]), "someone")
        self.refused(file_of([dict(action(), dimension="verify")]))
        self.refused(file_of([action(), action()]))
        self.refused({"schema": "other/1", "actions": []})
        self.refused({"schema": en.SCHEMA, "actions": {}})
        self.refused({"schema": en.SCHEMA, "actions": [], "extra": 1})
        # an item that is not a text is refused, never a crash that would leave the earlier table in place
        self.refused(file_of([action(behavior=[B])]))
        self.refused(file_of([action(dimension={"x": 1})]))
        self.refused(file_of([dict(action(), team=["team-a"])]))

    def test_a_date_after_as_of_is_refused(self):
        message = self.refused(file_of([action(date_="2026-07-01")]))
        self.assertIn("entry 1", message)
        en.check(file_of([action(date_=AS_OF)]), self.TEAMS, CAT, AS_OF)

    def test_read_takes_the_byte_order_mark_and_refuses_a_repeated_key(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "actions.json"
            p.write_bytes(b"\xef\xbb\xbf" + json.dumps(file_of([action()])).encode("utf-8"))
            self.assertEqual(en.read(p)["schema"], en.SCHEMA)
            p.write_bytes(b'{"schema": "a", "schema": "b", "actions": []}')
            with self.assertRaises(en.ActionsRefused):
                en.read(p)
            p.write_bytes(b"{not json")
            with self.assertRaises(en.ActionsRefused):
                en.read(p)
            with self.assertRaises(en.ActionsRefused):
                en.read(Path(d) / "missing.json")


class Effect(unittest.TestCase):
    """Three teams of 3; the action is in March (before: February, after: April)."""

    def setUp(self):
        self.people = [person(f"{t}{i}", f"team-{t}") for t in "abc" for i in range(3)]

    def obs(self, feb, apr, team_absent_in_april=()):
        """{team: (practiced, missed) per person} in February and April."""
        out = []
        for p in self.people:
            t = p["team_id"][-1]
            out += verdicts(p["person_id"], "2026-02", *feb[t])
            if not (t in team_absent_in_april and p["person_id"].endswith("0")):
                out += verdicts(p["person_id"], "2026-04", *apr[t])
        return out

    def rows(self, observations, actions, as_of=AS_OF):
        return en.rows(actions, individual(self.people, observations), CAT, as_of, 30, 3, NOW)

    def checked(self, *actions_):
        return en.check(file_of(list(actions_)), {"team-a", "team-b", "team-c"}, CAT, AS_OF)

    def test_measured_effect_is_team_change_minus_company_change(self):
        feb = {"a": (1, 1), "b": (1, 1), "c": (1, 1)}
        apr = {"a": (2, 0), "b": (1, 1), "c": (1, 1)}
        [r] = self.rows(self.obs(feb, apr), self.checked(action()))
        self.assertEqual(r["status"], en.MEASURED)
        self.assertEqual((r["month_before"], r["month_after"]), ("2026-02-28", "2026-04-30"))
        # team a: 50% → 100%; company: 9/18 = 50% → 12/18 = 67%
        self.assertEqual((r["team_frequency_before"], r["team_frequency_after"]), (50, 100))
        self.assertEqual((r["company_frequency_before"], r["company_frequency_after"]), (50, 67))
        self.assertEqual((r["team_change"], r["company_change"], r["effect"]), (50, 17, 33))
        self.assertTrue(all(isinstance(r[c], int) for c in ("team_frequency_before", "effect")))

    def test_the_frequencies_are_those_of_the_company_computation(self):
        obs = self.obs({"a": (1, 1), "b": (2, 1), "c": (0, 1)}, {"a": (2, 1), "b": (1, 0), "c": (1, 1)})
        for p in self.people:
            obs += without_situation(p["person_id"], "2026-02", 1) + without_situation(p["person_id"], "2026-04", 2)
        [r] = self.rows(obs, self.checked(action("team-b")))
        for month, team, company in (("2026-02-28", r["team_frequency_before"], r["company_frequency_before"]),
                                     ("2026-04-30", r["team_frequency_after"], r["company_frequency_after"])):
            got = aggregates.compute(individual(self.people, obs), CAT, month, NOW, window_days=int(month[-2:]) - 1,
                                     k=3)["company_behavior_practice"]
            cell = {(l["group_code"], l["item"]): l["practice_frequency"] for l in got}
            self.assertEqual((cell[("team-b", B)], cell[("company", B)]), (team, company))

    def test_the_effect_shows_when_the_per_situation_rate_does_not_move(self):
        """Each person practices whenever the situation appears (`practice_rate` 100% in both months, for every team);
        team a meets it in 3 of 4 conversations in April instead of 1 of 4. The frequency moves, and the effect shows."""
        obs = []
        for p in self.people:
            pid, team_a = p["person_id"], p["team_id"] == "team-a"
            obs += verdicts(pid, "2026-02", 1, 0) + without_situation(pid, "2026-02", 3)
            met = 3 if team_a else 1
            obs += verdicts(pid, "2026-04", met, 0) + without_situation(pid, "2026-04", 4 - met)
        for m, w in (("2026-02-28", 27), ("2026-04-30", 29)):
            got = aggregates.compute(individual(self.people, obs), CAT, m, NOW, window_days=w,
                                     k=3)["company_behavior_practice"]
            self.assertEqual({l["practice_rate"] for l in got if l["item"] == B and not l["suppressed"]}, {100})
        [r] = self.rows(obs, self.checked(action()))
        self.assertEqual(r["status"], en.MEASURED)
        # team a: 3/12 = 25% → 9/12 = 75%; company: 9/36 = 25% → 15/36 = 42%
        self.assertEqual((r["team_frequency_before"], r["team_frequency_after"], r["company_frequency_before"],
                          r["company_frequency_after"]), (25, 75, 25, 42))
        self.assertEqual((r["team_change"], r["company_change"], r["effect"]), (50, 17, 33))

    def test_the_windows_are_exactly_the_two_calendar_months(self):
        # team a: on Feb 1 missed, on Feb 28, Apr 1 and Apr 30 practiced (a day dropped at either end changes the rate); everything on the
        # days around them (Jan 31, the whole of March, May 1) is missed and must not count. Others: practiced
        def one(pid, day, verdict, n):
            return {"person_id": pid, "behavior": B, "conversation_id": f"{pid}-{day}-{n}", "day": day,
                    "verdict": verdict, "na_reason": None}
        obs = []
        for p in self.people:
            pid, team_a = p["person_id"], p["team_id"] == "team-a"
            for n, day in enumerate(("2026-02-01", "2026-02-28", "2026-04-01", "2026-04-30")):
                obs.append(one(pid, day, "missed" if team_a and day == "2026-02-01" else "practiced", n))
            if team_a:
                for n, day in enumerate(("2026-01-31", "2026-03-01", "2026-03-10", "2026-03-31", "2026-05-01")):
                    obs.append(one(pid, day, "missed", 10 + n))
        [r] = self.rows(obs, self.checked(action()))
        self.assertEqual(r["status"], en.MEASURED)
        self.assertEqual((r["team_frequency_before"], r["team_frequency_after"], r["company_frequency_before"],
                          r["company_frequency_after"], r["effect"]), (50, 100, 83, 100, 33))

    def test_no_conversation_with_the_situation_is_a_frequency_of_zero(self):
        """Conversations judged, none with the situation: the frequency is 0 (where `practice_rate` would be null),
        so the effect is measured."""
        obs = []
        for p in self.people:
            for month in ("2026-02", "2026-04"):
                obs += without_situation(p["person_id"], month, 1)
        [r] = self.rows(obs, self.checked(action()))
        self.assertEqual(r["status"], en.MEASURED)
        self.assertEqual((r["team_frequency_before"], r["team_frequency_after"], r["company_frequency_before"],
                          r["company_frequency_after"], r["effect"]), (0, 0, 0, 0, 0))

    def test_waiting_until_the_month_after_ends(self):
        feb = apr = {"a": (1, 1), "b": (1, 1), "c": (1, 1)}
        [r] = self.rows(self.obs(feb, apr), self.checked(action()), as_of="2026-04-29")
        self.assertEqual(r["status"], en.WAITING)
        self.assertTrue(all(r[c] is None for c in ("team_frequency_before", "company_frequency_after", "effect")))

    def test_a_cell_hidden_by_complementary_suppression_gives_no_number(self):
        # in April only 2 people of team b converse: b is hidden (fewer than k), and team a goes with it
        # (complementary). An action on team a must not bring a's frequency back, nor b's by difference
        feb = {"a": (1, 1), "b": (1, 1), "c": (1, 1)}
        apr = {"a": (2, 0), "b": (0, 2), "c": (1, 1)}
        obs = self.obs(feb, apr, team_absent_in_april=("b",))
        april = aggregates.compute(individual(self.people, obs), CAT, "2026-04-30", NOW, window_days=29, k=3,
                                   internal_reasons=True)["company_behavior_practice"]
        reasons = {l["group_code"]: l["suppression_reason"] for l in april if l["item"] == B}
        self.assertEqual(reasons["team-b"], aggregates.FEWER_THAN_K)
        self.assertEqual(reasons["team-a"], aggregates.COMPLEMENTARY)
        rows = self.rows(obs, self.checked(action("team-a"), action("team-b"), action("team-c")))
        by_team = {r["group_code"]: r for r in rows}
        for t in ("team-a", "team-b"):
            self.assertEqual(by_team[t]["status"], en.TOO_LITTLE, t)
            self.assertTrue(all(by_team[t][c] is None for c in
                                ("team_frequency_before", "team_frequency_after", "company_frequency_before",
                                 "company_frequency_after", "team_change", "company_change", "effect")), t)

    def test_every_measured_frequency_is_a_visible_cell(self):
        feb = {"a": (1, 1), "b": (1, 1), "c": (1, 1)}
        apr = {"a": (2, 0), "b": (0, 2), "c": (1, 1)}
        obs = self.obs(feb, apr, team_absent_in_april=("b",))
        rows = self.rows(obs, self.checked(action("team-a"), action("team-b"), action("team-c")))
        hidden = {(l["group_code"], l["month"]) for m, w in (("2026-02-28", 27), ("2026-04-30", 29))
                  for l in aggregates.compute(individual(self.people, obs), CAT, m, NOW, window_days=w,
                                              k=3)["company_behavior_practice"]
                  if l["item"] == B and l["suppressed"]}
        for r in rows:
            if r["status"] == en.MEASURED:
                for g in (r["group_code"], "company"):
                    for m in (r["month_before"], r["month_after"]):
                        self.assertNotIn((g, m), hidden)

    def test_a_behavior_in_calibration_is_too_little(self):
        obs = []
        for p in self.people:
            obs += verdicts(p["person_id"], "2026-02", 1, 1, C) + verdicts(p["person_id"], "2026-04", 2, 0, C)
        [r] = self.rows(obs, self.checked(action(behavior=C)))
        self.assertEqual(r["status"], en.TOO_LITTLE)

    def test_a_small_team_merged_into_other_teams_is_too_little(self):
        self.people = [person(f"a{i}", "team-a") for i in range(3)] + [person(f"b{i}", "team-b") for i in range(3)] \
            + [person("s0", "team-small"), person("s1", "team-small")]
        obs = []
        for p in self.people:
            obs += verdicts(p["person_id"], "2026-02", 1, 1) + verdicts(p["person_id"], "2026-04", 2, 0)
        actions = en.check(file_of([action("team-small")]), {"team-a", "team-b", "team-small"}, CAT, AS_OF)
        [r] = self.rows(obs, actions)
        self.assertEqual(r["status"], en.TOO_LITTLE)


class _Destination:
    def __init__(self, ind):
        self.ind, self.written = ind, None

    def individual_tables(self):
        return self.ind

    def write_action_effect(self, rows):
        self.written = rows


class JobPart(unittest.TestCase):
    def setUp(self):
        self.people = [person(f"{t}{i}", f"team-{t}") for t in "ab" for i in range(3)]
        obs = []
        for p in self.people:
            obs += verdicts(p["person_id"], "2026-02", 1, 1) + verdicts(p["person_id"], "2026-04", 2, 0)
        self.dest = _Destination(individual(self.people, obs))
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "actions.json"

    def tearDown(self):
        self.tmp.cleanup()

    def cfg(self, **extra):
        return job._config({"enablement_actions": str(self.path), **extra})

    def test_the_table_and_the_semantics(self):
        columns = [c for c, _ in tp.TABLES["enablement_action_effect"][0]]
        self.assertNotIn("person_id", columns)
        self.assertIn("enablement_action_effect", tp.PERSON_DERIVED)
        self.assertIn("enablement_action_effect", tp.AGGREGATE)
        # frequencies only: no count nor people band, so no subtraction gives back a hidden count
        self.assertFalse([c for c in columns if any(w in c for w in ("conversations", "people", "count", "observed"))])
        import semantics
        layer = semantics.load()["objects"]["enablement_action_effect"]
        self.assertEqual(set(layer["columns"]), set(columns))
        self.assertEqual(layer["key"], list(tp.TABLES["enablement_action_effect"][1]))

    def test_any_failure_empties_the_table(self):
        self.path.write_bytes(json.dumps(file_of([action()])).encode("utf-8"))
        self.dest.written = ["old"]

        def broken():
            raise RuntimeError("the tables could not be read")
        self.dest.individual_tables = broken
        with self.assertRaises(RuntimeError):
            job._action_effect_part(self.dest, CAT, self.cfg(), AS_OF, NOW)
        self.assertEqual(self.dest.written, [])

    def test_without_the_file_the_table_is_emptied(self):
        self.assertEqual(job._action_effect_part(self.dest, CAT, job._config({}), AS_OF, NOW), {"actions": 0})
        self.assertEqual(self.dest.written, [])

    def test_a_valid_file_writes_one_row_per_action(self):
        self.path.write_bytes(json.dumps(file_of([action(), action("team-b", "2026-06-02")])).encode("utf-8"))
        summary = job._action_effect_part(self.dest, CAT, self.cfg(), AS_OF, NOW)
        self.assertEqual(summary["by_status"], {"waiting": 1, "too_little_to_conclude": 0, "measured": 1})
        self.assertEqual([r["status"] for r in self.dest.written], ["measured", "waiting"])
        self.assertEqual(set(self.dest.written[0]), {c for c, _ in tp.TABLES["enablement_action_effect"][0]})

    def test_a_refused_file_empties_the_table_and_raises_the_fixed_message(self):
        self.path.write_bytes(json.dumps(file_of([action(date_="2026-07-01")])).encode("utf-8"))
        self.dest.written = ["old"]
        with self.assertRaises(en.ActionsRefused) as ctx:
            job._action_effect_part(self.dest, CAT, self.cfg(), AS_OF, NOW)
        self.assertEqual(self.dest.written, [])
        self.assertNotIn("2026-07-01", str(ctx.exception))

    def test_the_configuration_is_checked(self):
        for bad in ({"action_wait_days": 0}, {"action_wait_days": "30"}, {"enablement_actions": ""},
                    {"enablement_actions": 3}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                job._config(bad)
        self.assertEqual(job._config({})["action_wait_days"], 30)


if __name__ == "__main__":
    unittest.main()
