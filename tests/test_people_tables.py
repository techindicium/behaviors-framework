"""M26, front 1c: the people tables (D-P23), the SQLite stand-in, the platform adapter (with an executor that only
records the SQL) and the module semantics. No network, no clock."""

from __future__ import annotations

import copy
from unittest import mock
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import FIXTURES, PEOPLE
sys.path.insert(0, str(PEOPLE))

import catalog  # noqa: E402
import contract  # noqa: E402
import run_cost  # noqa: E402
import semantics  # noqa: E402
import people_tables as tp  # noqa: E402
from adapters import databricks, sqlite  # noqa: E402
from sources import synthetic  # noqa: E402

NOW = "2026-11-18T12:00:00Z"
RAW = "valor-cru-de-teste"
CAT = catalog.load()


def consolidated():
    return synthetic.generate(5, 3)


class Columns(unittest.TestCase):
    def test_only_the_five_types(self):
        for name, (columns, key) in tp.TABLES.items():
            self.assertTrue({t for _, t in columns} <= set(tp.TYPES), name)
            self.assertTrue(set(key) <= {c for c, _ in columns}, name)

    FORBIDDEN = {"token", "tokens", "texto", "trecho", "achado", "citacoes", "conteudo", "nome", "email", "text",
                 "excerpt", "finding", "citations", "content", "name"}

    def parts(self, table) -> set[str]:
        """The parts of the column names, split by `_` (`source_type` is not `type`)."""
        return {p for c, _ in tp.TABLES[table][0] for p in c.split("_")}

    def test_judged_conversation_without_tokens_or_text(self):
        self.assertFalse(self.parts("judged_conversation") & self.FORBIDDEN)

    def test_observation_without_free_text_or_level_at_time(self):
        self.assertNotIn("level_at_time", [c for c, _ in tp.TABLES["person_behavior_observation"][0]])
        self.assertFalse(self.parts("person_behavior_observation") & self.FORBIDDEN)

    def test_lists_go_as_comma_separated_text(self):
        data, _ = tp.load_rows(consolidated(), NOW, CAT)
        kind = dict(tp.TABLES["judged_conversation"][0])["triggered_dimensions"]
        self.assertEqual(kind, "text")
        for l in data["judged_conversation"]:
            self.assertIsInstance(l["triggered_dimensions"], str)
            self.assertTrue(set(l["triggered_dimensions"].split(",")) <= set(contract.DIMENSIONS))

    def test_table_verdicts_and_only_confirmed(self):
        c = consolidated()
        data, rejected = tp.load_rows(c, NOW, CAT)
        self.assertEqual(rejected, [])
        self.assertEqual(len(data["person_behavior_observation"]),
                         sum(1 for l in c if l["type"] == "occurrence" and l["confirmed"]))
        self.assertTrue({l["verdict"] for l in data["person_behavior_observation"]} <= {"practiced", "missed", "na"})


class Rejected(unittest.TestCase):
    """E1 of 7a: the reason is a closed code, never the validator's message."""

    def bad_line(self, tamper):
        c = consolidated()
        oc = next(l for l in c if l["type"] == "occurrence")
        tamper(c, oc)
        return tp.load_rows(c, NOW, CAT)

    def test_forbidden_field_becomes_a_code_without_value_or_key(self):
        data, rejected = self.bad_line(lambda c, oc: oc.update(text=RAW))
        self.assertEqual([r["reason"] for r in rejected], ["forbidden_field"])
        self.assertNotIn(RAW, json.dumps([data, rejected]))

    def test_unknown_key_does_not_reach_the_table(self):
        _, rejected = self.bad_line(lambda c, oc: oc.update({"nome_de_alguem_" + RAW: 1}))
        self.assertEqual([r["reason"] for r in rejected], ["unlisted_field"])
        self.assertNotIn(RAW, json.dumps(rejected))

    def test_each_validator_message_has_a_code(self):
        cases = {
            "not_an_object": lambda c, oc: c.append(None),
            "unknown_type": lambda c, oc: oc.update(type="outro"),
            "missing_field": lambda c, oc: oc.pop("ref"),
            "bad_format": lambda c, oc: oc.update(ref="evento-1"),
            "no_conversation": lambda c, oc: oc.update(conversation_id="e" * 64),
            "different_person": lambda c, oc: oc.update(person_id="d" * 64),
            "repeated_occurrence": lambda c, oc: c.append(dict(oc)),
            "false_without_clause": lambda c, oc: oc.update(verdict="false", clause_id=None, na_reason=None),
            "na_without_reason": lambda c, oc: oc.update(verdict="na", na_reason=None, clause_id=None),
            "reason_outside_na": lambda c, oc: oc.update(verdict="true", na_reason="out_of_scope", clause_id=None),
        }
        for code, tamper in cases.items():
            with self.subTest(code):
                _, rejected = self.bad_line(tamper)
                self.assertIn(code, {r["reason"] for r in rejected})
                self.assertTrue({r["reason"] for r in rejected} <= set(tp.REASONS))

    def test_repeated_conversation_and_observations_of_the_rejected_one(self):
        def tamper(c, oc):
            conv = next(l for l in c if l["type"] == "conversation" and l["conversation_id"] == oc["conversation_id"])
            c.append(dict(conv))
        data, rejected = self.bad_line(tamper)
        reasons = {r["reason"] for r in rejected}
        self.assertEqual(reasons, {"repeated_conversation", "rejected_conversation"})
        target = next(l for l in consolidated() if l["type"] == "occurrence")["conversation_id"]
        self.assertNotIn(target, {l["conversation_id"] for l in data["person_behavior_observation"]})
        # C2: both lines of the repeated conversation go; it does not count in the window without the observations
        self.assertNotIn(target, {l["conversation_id"] for l in data["judged_conversation"]})
        self.assertEqual(sum(1 for r in rejected if r["reason"] == "repeated_conversation"), 2)

    def test_behavior_outside_the_catalog(self):
        """C3: the right shape is not enough; the (behavior, dimension) pair has to be in the load's catalog."""
        name = "person-" + RAW
        for tamper in (lambda c, oc: oc.update(behavior=name),
                       lambda c, oc: oc.update(dimension=next(d for d in contract.DIMENSIONS if d != oc["dimension"]))):
            with self.subTest():
                data, rejected = self.bad_line(tamper)
                self.assertEqual([r["reason"] for r in rejected], ["behavior_not_in_catalog"])
                self.assertNotIn(RAW, json.dumps([data, rejected]))

    def test_no_repeated_key(self):
        """C5: the stand-in swallows the repeated key (`ON CONFLICT`), and the platform's `MERGE` fails with it. The
        load rows never bring it, not even with bad lines in the middle."""
        import job
        _, bad = job.read_input(FIXTURES / "consolidated-input.jsonl")
        repeated = consolidated()
        repeated += [dict(l) for l in repeated[:4]]
        for c in (consolidated(), synthetic.generate(11, 40), bad, repeated):
            data, _ = tp.load_rows(c, NOW, CAT)
            for name, rows in data.items():
                key = tp.TABLES[name][1]
                keys = [tuple(l[k] for k in key) for l in rows]
                self.assertEqual(len(keys), len(set(keys)), name)

    def test_unknown_message_becomes_other(self):
        self.assertEqual(tp.reason_code("line 3: something new " + RAW), "other")


class Sqlite(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.path = self.folder / "t.db"
        self.d = sqlite.Adapter({"file": self.path, "free_text": "no"})
        self.d.prepare()

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def count(self) -> dict:
        c = sqlite3.connect(str(self.path))
        try:
            return {n: c.execute(f"SELECT COUNT(*) FROM {n}").fetchone()[0] for n in tp.TABLES}
        finally:
            c.close()

    def test_idempotent_merge(self):
        data, rejected = tp.load_rows(consolidated(), NOW, CAT)
        self.d.write("synthetic", "m1", NOW, data, rejected)
        before = self.count()
        self.d.write("synthetic", "m1", NOW, copy.deepcopy(data), rejected)
        self.assertEqual(self.count(), before)
        self.assertEqual(before["person"], 3)
        self.assertEqual(self.d.last_mark("synthetic"), "m1")

    def test_old_observations_of_the_conversation_go(self):
        data, _ = tp.load_rows(consolidated(), NOW, CAT)
        self.d.write("synthetic", "m1", NOW, data, [])
        target = data["person_behavior_observation"][0]["conversation_id"]
        data["person_behavior_observation"] = [o for o in data["person_behavior_observation"]
                                               if o["conversation_id"] != target]
        self.d.write("synthetic", "m2", NOW, data, [])
        self.assertEqual([o for o in self.observations(data["person"][0]["person_id"])
                          if o["conversation_id"] == target], [])

    def rows_of(self, table, person) -> list:
        c = sqlite3.connect(str(self.path))
        try:
            return c.execute(f"SELECT * FROM {table} WHERE person_id = ?", (person,)).fetchall()
        finally:
            c.close()

    def observations(self, person) -> list[dict]:
        c = sqlite3.connect(str(self.path))
        c.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in c.execute("SELECT * FROM person_behavior_observation WHERE person_id = ?",
                                               (person,))]
        finally:
            c.close()

    def test_the_source_replaces_what_it_brought_before(self):
        """C1: the conversation that no longer comes in the input leaves the judged conversation and the
        observations; the person with no conversation at all leaves entirely. The other source is not touched."""
        data, _ = tp.load_rows(consolidated(), NOW, CAT, "input")
        other, _ = tp.load_rows(synthetic.generate(9, 2), NOW, CAT, "synthetic")
        self.d.write("synthetic", "s1", NOW, other, [])
        self.d.write("input", "m1", NOW, data, [])
        p1, p2 = data["person"][0]["person_id"], data["person"][1]["person_id"]
        gone = next(l["conversation_id"] for l in data["judged_conversation"] if l["person_id"] == p1
                    and any(o["conversation_id"] == l["conversation_id"] for o in data["person_behavior_observation"]))
        new, _ = tp.load_rows([l for l in consolidated() if l["conversation_id"] != gone and l["person_id"] != p2],
                              NOW, CAT, "input")
        other_before = self.count()["judged_conversation"] - len(data["judged_conversation"])
        self.d.write("input", "m2", NOW, new, [])
        self.assertNotIn(gone, {r[0] for r in self.rows_of("judged_conversation", p1)})
        self.assertEqual([o for o in self.observations(p1) if o["conversation_id"] == gone], [])
        for table in ("person", "judged_conversation", "person_behavior_observation"):
            self.assertEqual(self.rows_of(table, p2), [], table)
        self.assertEqual(self.count()["judged_conversation"] - len(new["judged_conversation"]), other_before)

    def test_rejected_of_the_source_are_replaced(self):
        self.d.write("input", "m1", NOW, {}, [{"line": 3, "reason": "other"}])
        self.d.write("input", "m2", NOW, {}, [{"line": 5, "reason": "missing_field"}])
        c = sqlite3.connect(str(self.path))
        try:
            self.assertEqual(c.execute("SELECT mark, line, reason FROM load_rejected").fetchall(),
                             [("m2", 5, "missing_field")])
        finally:
            c.close()

    def test_table_of_another_owner_fails_without_deleting(self):
        c = sqlite3.connect(str(self.folder / "outro.db"))
        with c:
            c.execute("CREATE TABLE person (x TEXT)")
            c.execute("INSERT INTO person VALUES ('dela')")
        c.close()
        d = sqlite.Adapter({"file": self.folder / "outro.db"})
        with self.assertRaises(tp.DestinationError):
            d.prepare()
        c = sqlite3.connect(str(self.folder / "outro.db"))
        try:
            self.assertEqual(c.execute("SELECT x FROM person").fetchall(), [("dela",)])
        finally:
            c.close()

    def test_does_not_accept_free_text(self):
        for value in ("sim", "s", True):
            with self.assertRaises(ValueError):
                sqlite.Adapter({"file": self.path, "free_text": value})


def roster_person(pid: str, team_id: str = "time-a") -> dict:
    return {"person_id": pid, "team_id": team_id, "observed_since": "2026-10-01",
            "roster_origin": "installation",
            "updated_at": NOW}


class Sqlite3b(unittest.TestCase):
    """3b: the `person` of section 6.1, the earlier version, the erase, the aggregates, idempotence, accesses and
    cost."""

    setUp, tearDown, count, rows_of = Sqlite.setUp, Sqlite.tearDown, Sqlite.count, Sqlite.rows_of

    def test_the_roster_person_stays_without_a_conversation(self):
        data, _ = tp.load_rows(consolidated(), NOW, CAT, "input")
        rostered = "c" * 64
        self.d.write_people([roster_person(rostered)])
        self.d.write("input", "m1", NOW, data, [])
        self.d.write("input", "m2", NOW, {"person": [], "judged_conversation": [], "person_behavior_observation": []}, [])
        # the one from the phase 1 sources left with the last conversation; the roster one stayed
        self.assertEqual([r[0] for r in self.rows_of("person", rostered)], [rostered])
        self.assertEqual(self.count()["person"], 1)
        for l in data["person"]:
            self.assertIn(l["roster_origin"], tp.PHASE_1_ORIGINS)
            self.assertIsNone(l["observed_since"])

    def test_earlier_load_version_fails_without_deleting(self):
        """A made-up earlier version of `person` proves the rule."""
        path = self.folder / "velho.db"
        old = ("person_id", "aceite_ref", "team_id", "origem", "loaded_at")
        c = sqlite3.connect(str(path))
        with c:
            c.execute(f"CREATE TABLE person ({', '.join(v + ' TEXT' for v in old)})")
            c.execute("INSERT INTO person VALUES ('p', 'R1-2026-11-18', NULL, 'test_r2', 'x')")
        c.close()
        with mock.patch.dict(tp.PREVIOUS_VERSIONS, {"person": old}), \
                self.assertRaises(tp.DestinationError) as e:
            sqlite.Adapter({"file": path}).prepare()
        self.assertIn("earlier load version", str(e.exception))
        c = sqlite3.connect(str(path))
        try:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM person").fetchone()[0], 1)
        finally:
            c.close()

    def test_the_tables_of_the_previous_load_are_recognized(self):
        """A storage the previous load wrote: `behavior_catalog` and `company_behavior_practice` with the earlier
        columns are the load's own (recreate with the admin's OK), not another owner's; nothing is deleted. The same
        for `enablement_action_effect` with the columns of the per-situation rate."""
        for name in ("behavior_catalog", "company_behavior_practice", "enablement_action_effect"):
            with self.subTest(table=name):
                path = self.folder / f"{name}.db"
                c = sqlite3.connect(str(path))
                with c:
                    c.execute(f"CREATE TABLE {name} ({', '.join(tp.PREVIOUS_VERSIONS[name])})")
                    c.execute(f"INSERT INTO {name} ({tp.PREVIOUS_VERSIONS[name][0]}) VALUES ('x')")
                c.close()
                with self.assertRaises(tp.DestinationError) as e:
                    sqlite.Adapter({"file": path}).prepare()
                self.assertIn("earlier load version", str(e.exception))
                c = sqlite3.connect(str(path))
                try:
                    self.assertEqual(c.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0], 1)
                finally:
                    c.close()

    def test_company_practice_without_practice_frequency_is_an_earlier_version(self):
        """The company table written before `practice_frequency` is the load's own (drop it with the admin's OK; the
        next load refills it for every month), and so is the one before it."""
        current = [c for c, _ in tp.TABLES["company_behavior_practice"][0]]
        self.assertIn("practice_frequency", current)
        before = tuple(c for c in current if c != "practice_frequency")
        self.assertEqual(tp.PREVIOUS_VERSIONS["company_behavior_practice"], before)
        self.assertTrue(tp.from_previous_version("company_behavior_practice", before))
        for older in tp.OLDER_VERSIONS["company_behavior_practice"]:
            self.assertTrue(tp.from_previous_version("company_behavior_practice", older))
        self.assertFalse(tp.from_previous_version("company_behavior_practice", ("x", "y")))

    def test_action_effect_with_rate_columns_is_an_earlier_version(self):
        """The action effect written when it compared `practice_rate` (`*_rate_before`, `*_rate_after`) is the load's
        own; the current one names the four frequencies instead, in the same places."""
        current = [c for c, _ in tp.TABLES["enablement_action_effect"][0]]
        before = tuple(c.replace("_frequency_", "_rate_") for c in current)
        self.assertNotEqual(tuple(current), before)
        self.assertEqual(tp.PREVIOUS_VERSIONS["enablement_action_effect"], before)
        self.assertTrue(tp.from_previous_version("enablement_action_effect", before))
        self.assertFalse(tp.from_previous_version("enablement_action_effect", tuple(current)))

    def test_a_table_the_load_no_longer_has_must_be_dropped(self):
        """`person_level` (with `person_id`), `company_level` and `company_training_focus` left the load: while one is
        there, `prepare` fails without deleting it, so no person's row stays out of the erasure's reach. One with the
        same name and other columns is another owner's, and is left alone."""
        self.assertIn("person_id", tp.RETIRED["person_level"])
        for name, columns in tp.RETIRED.items():
            self.assertNotIn(name, tp.TABLES)
            with self.subTest(table=name):
                path = self.folder / f"retired-{name}.db"
                c = sqlite3.connect(str(path))
                with c:
                    c.execute(f"CREATE TABLE {name} ({', '.join(columns)})")
                c.close()
                with self.assertRaises(tp.DestinationError) as e:
                    sqlite.Adapter({"file": path}).prepare()
                self.assertIn("no longer has it", str(e.exception))
                c = sqlite3.connect(str(path))
                try:
                    self.assertEqual(c.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall(),
                                     [(name,)])
                finally:
                    c.close()
        other = self.folder / "other-owner.db"
        c = sqlite3.connect(str(other))
        with c:
            c.execute("CREATE TABLE person_level (something TEXT)")
        c.close()
        sqlite.Adapter({"file": other}).prepare()

    def test_erase_removes_the_rows_of_earlier_runs(self):
        """The 7a request: the person has rows from two old runs (two marks) and asks to be erased."""
        data, _ = tp.load_rows(consolidated(), NOW, CAT, "manual")
        p = data["person"][0]["person_id"]
        first = {t: [l for l in data[t] if l["person_id"] == p] for t in data}
        self.d.write("manual", "r1", NOW, first, [], replace=False)
        self.d.write("manual", "r2", "2026-11-19T12:00:00Z", data, [], replace=False)
        other = data["person"][1]["person_id"]
        access = {"access_id": "d" * 32, "person_id": p, "reader_role": "enablement", "reader_ref": "leitor-1",
                  "reason": tp.QUERY_REASON, "request_ref": "pedido-1", "tables_read": "person",
                  "accessed_at": NOW}
        self.d.log_access(access)
        self.d.log_access({**access, "access_id": "e" * 32, "person_id": other})
        n = self.d.erase_people([{"person_id": p, "request_id": "a" * 32, "requested_on": "2026-11-20"}],
                                "2026-11-21T06:00:00Z")
        self.assertEqual(n, 1)
        for t in tp.INDIVIDUAL:
            self.assertEqual(self.rows_of(t, p), [], t)
        self.assertNotEqual(self.rows_of("judged_conversation", other), [])
        c = sqlite3.connect(str(self.path))
        try:
            log = c.execute("SELECT * FROM deletion_log").fetchall()
            accesses = c.execute("SELECT access_id, person_id FROM individual_access_log "
                                 "ORDER BY access_id").fetchall()
        finally:
            c.close()
        # B2: SQLite keeps no history; the purge is the erase itself, and it is already confirmed; B5: the mark of the
        # deleted rows, in the same transaction
        self.assertFalse(self.d.keeps_history)
        # phase 7: the derived tables (discovery and the aggregates with a month) enter the log
        self.assertEqual(log, [("a" * 32, "2026-11-20", "2026-11-21T06:00:00Z",
                                "person,judged_conversation,person_behavior_observation,"
                                "individual_access_log," + ",".join(tp.PERSON_DERIVED),
                                "2026-11-21T06:00:00Z",
                                "2026-11-21T06:00:00Z", "2026-11-21T06:00:00Z")])
        self.assertEqual(self.d.pending_purges(), [])
        self.assertNotIn(p, json.dumps(log))
        # B1: the access row stays as proof, without the pseudonym; another person's does not change
        self.assertEqual(accesses, [("d" * 32, None), ("e" * 32, other)])
        self.assertEqual(self.d.accesses(p), [])
        # again: nothing to remove, nothing to log
        self.assertEqual(self.d.erase_people([{"person_id": p, "request_id": "b" * 32, "requested_on": "2026-11-20"}],
                                             "2026-11-22T06:00:00Z"), 0)

    def test_without_replacing_nothing_goes(self):
        data, _ = tp.load_rows(consolidated(), NOW, CAT, "manual")
        one = data["judged_conversation"][:1]
        self.d.write("manual", "r1", NOW, data, [], replace=False)
        self.d.write("manual", "r2", NOW, {"person": [], "judged_conversation": one, "person_behavior_observation": []}, [],
                     replace=False)
        self.assertEqual(self.count()["judged_conversation"], len(data["judged_conversation"]))

    def test_individual_judged_and_aggregates(self):
        data, _ = tp.load_rows(consolidated(), NOW, CAT, "input")
        self.d.write("input", "m1", NOW, data, [])
        ind = self.d.individual_tables()
        self.assertEqual({t: len(v) for t, v in ind.items()},
                         {t: len(data[t]) for t in ("person", "judged_conversation", "person_behavior_observation")})
        c0 = data["judged_conversation"][0]
        self.assertEqual(self.d.judged([c0["conversation_id"], "nao-existe"]),
                         {c0["conversation_id"]: (c0["judge_version"], c0["catalog_version"])})
        row = {c: None for c, _ in tp.TABLES["company_coverage"][0]}

        def cov(month, group):
            return dict(row, group_type="company", group_code=group, month=month, suppressed=False, written_at=NOW)

        self.d.write_aggregates(["2026-10-31", "2026-11-30"], {"company_coverage": [cov("2026-10-31", "a"),
                                                                                     cov("2026-11-30", "a")]})
        self.d.write_aggregates(["2026-11-30"], {"company_coverage": [cov("2026-11-30", "b")]})
        c = sqlite3.connect(str(self.path))
        try:
            self.assertEqual(c.execute("SELECT month, group_code FROM company_coverage ORDER BY month").fetchall(),
                             [("2026-10-31", "a"), ("2026-11-30", "b")])
        finally:
            c.close()

    def test_accesses_query_and_cost(self):
        data, _ = tp.load_rows(consolidated(), NOW, CAT, "input")
        self.d.write("input", "m1", NOW, data, [])
        p = data["person"][0]["person_id"]
        access = {"access_id": "d" * 32, "person_id": p, "reader_role": "enablement", "reader_ref": "leitor-1",
                  "reason": tp.QUERY_REASON, "request_ref": "pedido-1", "tables_read": "person",
                  "accessed_at": NOW}
        self.d.log_access(access)
        self.assertEqual(self.d.accesses(p), [access])
        self.assertEqual(self.d.accesses("outra"), [])
        read = self.d.read_individual(p, ["person", "judged_conversation"])
        self.assertEqual(len(read["person"]), 1)
        self.assertTrue(all(l["person_id"] == p for l in read["judged_conversation"]))
        # R3 of 7a: the destination is the last door; a table outside the list is not read
        for wrong in (["individual_access_log"], ["person", "load_cost"], [],
                      "person"):
            with self.subTest(wrong), self.assertRaises(tp.DestinationError):
                self.d.read_individual(p, wrong)
        # 3b cost (Y1): only the month (month x stage x model), idempotent by the key
        restricted = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, restricted, True)
        usage = [{"dimension": "d1", "model": "modelo-a", "input_tokens": 100, "output_tokens": 10}]
        run_cost.accumulate(restricted, "2026-11-10T09:00:00Z", [f"p{i}" for i in range(5)],
                            {"conversations": 3, "over_cap": 1, "over_budget": 0}, usage)
        rows = run_cost.publish(restricted, "2026-12-08T09:00:00Z", None)
        self.d.write_cost(rows)
        self.d.write_cost(rows)
        self.assertEqual(self.count()["load_cost"], 2)


class Recorder:
    """An executor that only records the SQL and the temporary views; no table exists."""

    def __init__(self):
        self.sql_done, self.temp_views = [], {}

    def sql(self, text, params=None):
        self.sql_done.append((text, params))
        return []

    def temp_view(self, name, columns, rows):
        self.temp_views[name] = rows


class Platform(unittest.TestCase):
    def setUp(self):
        self.ex = Recorder()
        self.d = databricks.Adapter({"catalog": "cat_teste", "schema": "sch_teste", "free_text": "no"}, self.ex)

    def test_the_aggregate_months_without_repeating(self):
        """Phase 7: the `month` values already published in the three company tables with a month, in a single
        read."""
        import datetime as dt

        class Months(Recorder):
            def sql(self, text, params=None):
                super().sql(text, params)
                return [(dt.date(2026, 11, 30),), ("2026-10-31",), (None,), (dt.date(2026, 11, 30),)]
        self.ex = Months()
        self.d = databricks.Adapter({"catalog": "cat_teste", "schema": "sch_teste"}, self.ex)
        self.assertEqual(self.d.aggregate_months(), ["2026-10-31", "2026-11-30"])
        (text, params), = self.ex.sql_done
        self.assertIsNone(params)
        for t in tp.WITH_MONTH:
            self.assertIn(f"SELECT DISTINCT month FROM `cat_teste`.`sch_teste`.`{t}`", text)

    def test_does_not_accept_free_text(self):
        with self.assertRaises(ValueError):
            databricks.Adapter({"catalog": "c", "schema": "s", "free_text": "sim"}, self.ex)

    def test_invalid_names_refused(self):
        with self.assertRaises(ValueError):
            databricks.Adapter({"catalog": "c; DROP", "schema": "s"}, self.ex)

    def test_no_row_value_in_the_sql(self):
        self.d.prepare()
        data, _ = tp.load_rows(consolidated(), NOW, CAT)
        self.d.write("synthetic", "m1", NOW, data, [{"line": 1, "reason": "other"}])
        text = "\n".join(t for t, _ in self.ex.sql_done)
        for l in data["person_behavior_observation"] + data["judged_conversation"]:
            self.assertNotIn(l["conversation_id"], text)
            self.assertNotIn(l["person_id"], text)
        self.assertIn("MERGE INTO `cat_teste`.`sch_teste`.`person_behavior_observation`", text)
        self.assertEqual(len(self.ex.temp_views["people_load_person_behavior_observation"]), len(data["person_behavior_observation"]))

    def with_old(self, old, with_conversation=(), in_person=()):
        """An executor that answers the C1 reads: the source's old conversations and the people of each table
        (`in_person` are those from the phase 1 sources; the roster one never leaves for lack of a conversation)."""
        class Answers(Recorder):
            def sql(self, text, params=None):
                super().sql(text, params)
                if text.startswith("SELECT conversation_id, person_id FROM"):
                    return list(old)
                if text.startswith("SELECT person_id FROM") and "roster_origin IN" in text:
                    self.origins = params
                    return [(p,) for p in in_person]
                if text.startswith("SELECT DISTINCT person_id FROM"):
                    target = text.split("`")[-2]
                    return [(p,) for p in {"judged_conversation": with_conversation, "person": in_person}[target]]
                return []
        self.ex = Answers()
        self.d = databricks.Adapter({"catalog": "cat_teste", "schema": "sch_teste"}, self.ex)

    def test_write_order_state_last(self):
        """C1 without a `DELETE` with a subquery: the removals come from simple reads and go by `MERGE ... DELETE`."""
        data, _ = tp.load_rows(consolidated(), NOW, CAT, "synthetic")
        new = data["judged_conversation"][0]
        self.with_old([("c-velha", "p-velha"), (new["conversation_id"], new["person_id"])],
                      with_conversation=[new["person_id"]], in_person=["p-velha"])
        self.d.write("synthetic", "m1", NOW, data, [])
        texts = [t for t, _ in self.ex.sql_done]
        self.assertFalse(any(t.startswith("DELETE") and "SELECT" in t for t in texts))
        erase = [t.split(" AS t")[0].split("`")[-2] for t in texts if t.endswith("WHEN MATCHED THEN DELETE")]
        # the old observations, those of the arriving ones, and whoever was left without a conversation
        self.assertEqual(erase, ["person_behavior_observation", "person_behavior_observation", "person"])
        self.assertEqual(self.ex.temp_views["people_erase_person"], [{"person_id": "p-velha"}])
        i = texts.index("DELETE FROM `cat_teste`.`sch_teste`.`judged_conversation` WHERE load_source = :source")
        self.assertEqual(self.ex.sql_done[i][1], {"source": "synthetic"})
        self.assertLess(i, next(j for j, t in enumerate(texts) if t.startswith("MERGE INTO `cat_teste`.`sch_teste`."
                                                                              "`judged_conversation`")))
        self.assertIn("load_state", texts[-1])

    def found(self, properties=None, logged=False):
        """An executor in which the person is in every table except `person_behavior_observation`; `properties` are
        the table's ({logical: {key: value}}), and `logged` says whether the request already has a log row."""
        properties = properties or {}

        class Found(Recorder):
            def sql(self, text, params=None):
                super().sql(text, params)
                if text.startswith("SHOW TBLPROPERTIES"):
                    return list(properties.get(text.split("`")[-2], {}).items())
                if text.startswith("SELECT 1 FROM") and "`deletion_log`" in text:
                    return [(1,)] if logged else []
                return [(1,)] if text.startswith("SELECT 1 FROM") and "`person_behavior_observation`" not in text else []
        self.ex = Found()
        self.d = databricks.Adapter({"catalog": "cat_teste", "schema": "sch_teste"}, self.ex)

    def test_erase_without_a_value_in_the_sql_and_log_without_the_person(self):
        self.found()
        p = "e" * 64
        self.assertEqual(self.d.erase_people([{"person_id": p, "request_id": "f" * 32, "requested_on": "2026-11-20"}],
                                             NOW), 1)
        texts = [t for t, _ in self.ex.sql_done]
        self.assertNotIn(p, "\n".join(texts))
        # B2: with history, the purge is the erase plus the retention plus a day; the confirmation, later. N4: without
        # the log property, its default 30 days hold, more than the Installation's 168 h
        self.assertTrue(self.d.keeps_history)
        self.assertEqual(self.ex.temp_views["people_load_deletion_log"],
                         [{"request_id": "f" * 32, "requested_on": "2026-11-20", "executed_at": NOW,
                           "affected_tables": "person,judged_conversation,"
                                              "new_behavior_observation,session_retry,individual_access_log,"
                                              + ",".join(tp.PERSON_DERIVED),
                           "rows_deleted_at": None,
                           "purge_by": "2026-12-19T12:00:00Z", "purge_confirmed_at": None}])
        # N1: the log is written before erasing
        log = next(i for i, t in enumerate(texts)
                   if t.startswith("MERGE INTO `cat_teste`.`sch_teste`.`deletion_log`"))
        deletes = [i for i, t in enumerate(texts) if t.startswith("DELETE FROM")]
        self.assertTrue(deletes and log < min(deletes))
        # B2-b.1: DELETE with a parameter, not MERGE ... DELETE
        i = texts.index("DELETE FROM `cat_teste`.`sch_teste`.`person` WHERE person_id = :p")
        self.assertEqual(self.ex.sql_done[i][1], {"p": p})
        self.assertFalse(any(t.endswith("WHEN MATCHED THEN DELETE") for t in texts))
        # B1: the access log loses the pseudonym, by parameter, and does not lose the row
        i = texts.index("UPDATE `cat_teste`.`sch_teste`.`individual_access_log` SET person_id = "
                        "NULL WHERE person_id = :p")
        self.assertEqual(self.ex.sql_done[i][1], {"p": p})
        self.assertFalse(any("DELETE" in t and "individual_access" in t for t in texts))
        # B2: the history cleanup of each affected table, at the end, without forcing the retention or touching a
        # property; phase 7: also the derived ones, which have no `person_id` and counted the person
        vacuum = [t for t in texts if t.startswith("VACUUM")]
        self.assertEqual(vacuum, [f"VACUUM `cat_teste`.`sch_teste`.`{t}`" for t in sorted(
            ["person", "judged_conversation", "new_behavior_observation", "session_retry",
             "individual_access_log", *tp.PERSON_DERIVED])])
        self.assertFalse(any(t.startswith("DELETE") and any(f"`{d}`" in t for d in tp.PERSON_DERIVED)
                             for t in texts))  # nothing is deleted in them: the count changes at the next publication
        self.assertGreater(texts.index(vacuum[0]), max(deletes))
        self.assertFalse(any(t.startswith("REORG") for t in texts))  # no table with deletion vectors
        self.assertFalse(any("RETAIN" in t or "SET TBLPROPERTIES" in t or "ALTER TABLE" in t for t in texts))

    def test_with_deletion_vectors_the_purge_comes_before_the_cleanup(self):
        """B2-b.1: only in tables with `delta.enableDeletionVectors = true`, read from the property."""
        self.found({"person": {databricks.PROP_VECTORS: "true"},
                    "judged_conversation": {databricks.PROP_VECTORS: "TRUE", "delta.enableRowTracking": "true"},
                    "new_behavior_observation": {databricks.PROP_VECTORS: "false"}})
        self.d.erase_people([{"person_id": "e" * 64, "request_id": "f" * 32, "requested_on": "2026-11-20"}], NOW)
        texts = [t for t, _ in self.ex.sql_done]
        cleanup = [t for t in texts if t.startswith(("REORG", "VACUUM"))]
        n = "`cat_teste`.`sch_teste`"
        self.assertEqual(cleanup, [f"VACUUM {n}.`company_behavior_practice`", f"VACUUM {n}.`company_coverage`",
                                   f"VACUUM {n}.`enablement_action_effect`",
                                   f"VACUUM {n}.`individual_access_log`", f"VACUUM {n}.`judge_audit`",
                                   f"REORG TABLE {n}.`judged_conversation` APPLY (PURGE)",
                                   f"VACUUM {n}.`judged_conversation`", f"VACUUM {n}.`new_behavior`",
                                   f"VACUUM {n}.`new_behavior_observation`",
                                   f"VACUUM {n}.`new_behavior_variation`",
                                   f"REORG TABLE {n}.`person` APPLY (PURGE)", f"VACUUM {n}.`person`",
                                   f"VACUUM {n}.`session_retry`"])
        self.assertFalse(any("SET TBLPROPERTIES" in t or "ALTER TABLE" in t for t in texts))

    def test_the_table_s_larger_retention_holds(self):
        """B2-b.3: the largest among the Installation's (168 h), the table's files' and the log's (N4)."""
        self.found({"judged_conversation": {databricks.PROP_RETENTION: "interval 60 days"}})
        self.d.erase_people([{"person_id": "e" * 64, "request_id": "f" * 32, "requested_on": "2026-11-20"}], NOW)
        row, = self.ex.temp_views["people_load_deletion_log"]
        self.assertEqual(row["purge_by"], "2027-01-18T12:00:00Z")  # 1440 h + 24 h
        for text, hours in (("interval 7 days", 168), ("interval 1 weeks", 168), ("interval 36 hours", 36),
                            ("interval 90 minutes", 2), ("2 days", 48), ("sem forma", None), (None, None)):
            with self.subTest(text):
                self.assertEqual(databricks.interval_hours(text), hours)

    def test_an_already_logged_request_is_not_logged_again_but_erases(self):
        """N1: resuming a half-done deletion finds the log and only finishes the erase."""
        self.found(logged=True)
        self.assertEqual(self.d.erase_people([{"person_id": "e" * 64, "request_id": "f" * 32,
                                               "requested_on": "2026-11-20"}], NOW), 0)
        texts = [t for t, _ in self.ex.sql_done]
        self.assertNotIn("people_load_deletion_log", self.ex.temp_views)
        self.assertTrue(any(t.startswith("DELETE FROM") for t in texts))

    def with_log(self):
        """B5: an executor that keeps the erase log like the platform (the MERGE, the two marks and the read of the
        pending ones); `broken` makes the DELETE fail, like the run that falls between the log and the end of the
        erase, and `present` says whether the person is still in the tables."""
        columns = [c for c, _ in tp.TABLES["deletion_log"][0]]

        class WithLog(Recorder):
            broken, present, log = False, True, {}

            def temp_view(self, name, cols, rows):
                super().temp_view(name, cols, rows)
                if name.endswith("deletion_log"):
                    for l in rows:
                        self.log.setdefault(l["request_id"], dict(l))

            def sql(self, text, params=None):
                super().sql(text, params)
                if text.startswith("SHOW TBLPROPERTIES"):
                    return []
                if "`deletion_log`" in text:
                    if text.startswith("SELECT 1 FROM"):
                        return [(1,)] if params["id"] in self.log else []
                    if text.startswith("SELECT "):
                        return [tuple(l[c] for c in columns) for _, l in sorted(self.log.items())
                                if l["purge_confirmed_at"] is None]
                    if text.startswith("UPDATE"):
                        field = "rows_deleted_at" if "rows_deleted_at =" in text else "purge_confirmed_at"
                        l = self.log.get(params["id"])
                        if l is not None and (field != "rows_deleted_at" or l[field] is None):
                            l[field] = params["at"]
                    return []
                if text.startswith("DELETE") and self.broken:
                    raise RuntimeError("valor-cru-de-teste")
                if text.startswith("SELECT 1 FROM"):
                    return [(1,)] if self.present and "`person_behavior_observation`" not in text else []
                return []
        self.ex = WithLog()
        self.ex.log = {}
        self.d = databricks.Adapter({"catalog": "cat_teste", "schema": "sch_teste"}, self.ex)
        return {"person_id": "e" * 64, "request_id": "f" * 32, "requested_on": "2026-11-20"}

    def test_b5_a_fall_between_the_log_and_the_delete_does_not_become_proof(self):
        """B5 of 7a: the log went in, the DELETE fell, the person left the roster. The confirmation never comes, and
        the request counts as `incomplete_deletion`."""
        request = self.with_log()
        self.ex.broken = True
        with self.assertRaises(tp.DestinationError):
            self.d.erase_people([request], NOW)
        self.assertIsNone(self.ex.log[request["request_id"]]["rows_deleted_at"])
        for when in ("2026-12-30T12:00:00Z", "2027-03-01T12:00:00Z"):  # long after any retention
            r = self.d.clear_pending(when, set())
            self.assertEqual((r["confirmed"], r[tp.INCOMPLETE_DELETION]), (0, 1))
        self.assertIsNone(self.ex.log[request["request_id"]]["purge_confirmed_at"])
        self.assertFalse(any(t.startswith("UPDATE") and "SET purge_confirmed_at" in t for t, _ in self.ex.sql_done))
        # with an unreadable roster (None), it is unknown who left: nothing is counted, and nothing is confirmed
        self.assertNotIn(tp.INCOMPLETE_DELETION, self.d.clear_pending("2027-03-01T12:00:00Z", None))

    def test_b5_the_next_run_with_the_request_finishes_and_confirms(self):
        request = self.with_log()
        self.ex.broken = True
        with self.assertRaises(tp.DestinationError):
            self.d.erase_people([request], NOW)
        self.ex.broken = False
        self.assertEqual(self.d.erase_people([request], "2026-11-19T12:00:00Z"), 0)  # already logged
        self.assertEqual(self.ex.log[request["request_id"]]["rows_deleted_at"], "2026-11-19T12:00:00Z")
        r = self.d.clear_pending("2026-12-19T12:00:00Z", {request["request_id"]})  # 720 h after the mark
        self.assertEqual((r["confirmed"], r.get(tp.INCOMPLETE_DELETION)), (1, None))

    def test_b5_the_mark_comes_after_the_deletes(self):
        request = self.with_log()
        self.d.erase_people([request], NOW)
        texts = [t for t, _ in self.ex.sql_done]
        mark = next(i for i, t in enumerate(texts) if "SET rows_deleted_at" in t)
        self.assertGreater(mark, max(i for i, t in enumerate(texts) if t.startswith(("DELETE", "UPDATE `cat_teste`"
                                                                                     ".`sch_teste`.`individual_a"))))
        self.assertLess(mark, min(i for i, t in enumerate(texts) if t.startswith("VACUUM")))
        # the person who is no longer in the tables: the log row left without the mark gets it
        self.ex.present = False
        self.ex.log[request["request_id"]]["rows_deleted_at"] = None
        self.d.erase_people([request], "2026-11-21T12:00:00Z")
        self.assertEqual(self.ex.log[request["request_id"]]["rows_deleted_at"], "2026-11-21T12:00:00Z")

    def test_n4_the_transaction_log_enters_the_deadline(self):
        """N4: without the log property, the default 30 days; with it, the table's value; the largest holds."""
        self.found()
        self.assertEqual(self.d.retention_hours(["person"]), 720)
        self.found({"person": {databricks.PROP_LOG: "interval 60 days"}})
        self.assertEqual(self.d.retention_hours(["person"]), 1440)
        self.found({"person": {databricks.PROP_LOG: "interval 2 days", databricks.PROP_RETENTION: "interval 3 days"}})
        self.assertEqual(self.d.retention_hours(["person"]), 168)  # the Installation's, the largest here
        self.assertFalse(any("SET TBLPROPERTIES" in t or "ALTER TABLE" in t for t, _ in self.ex.sql_done))

    def test_history_retention_comes_from_the_installation(self):
        d = databricks.Adapter({"catalog": "c", "schema": "s", "history_retention_hours": 720}, self.ex)
        self.assertEqual(d.purge_by("2026-11-01T00:00:00Z"), "2026-12-02T00:00:00Z")
        for wrong in (0, -1, "168", True, 1.5):
            with self.subTest(wrong), self.assertRaises(ValueError):
                databricks.Adapter({"catalog": "c", "schema": "s", "history_retention_hours": wrong}, self.ex)

    def test_read_individual_only_from_the_list(self):
        with self.assertRaises(tp.DestinationError):
            self.d.read_individual("e" * 64, ["individual_access_log"])
        self.assertEqual(self.ex.sql_done, [])

    def test_person_with_the_old_columns_and_earlier_version(self):
        """A made-up earlier version of `person` proves the rule."""
        old = ("person_id", "aceite_ref", "team_id", "origem", "loaded_at")

        class Old(Recorder):
            def sql(self, text, params=None):
                super().sql(text, params)
                if "information_schema.columns" in text and params["table"] == "person":
                    return [(c,) for c in old]
                return []
        self.ex = Old()
        self.d = databricks.Adapter({"catalog": "cat_teste", "schema": "sch_teste"}, self.ex)
        with mock.patch.dict(tp.PREVIOUS_VERSIONS, {"person": old}), \
                self.assertRaises(tp.DestinationError) as e:
            self.d.prepare()
        self.assertIn("earlier load version", str(e.exception))
        self.assertFalse(any(t.startswith(("CREATE", "DROP", "DELETE")) for t, _ in self.ex.sql_done))

    def test_a_retired_table_fails_before_any_write(self):
        class Retired(Recorder):
            def sql(self, text, params=None):
                super().sql(text, params)
                if "information_schema.columns" in text and params["table"] == "person_level":
                    return [(c,) for c in tp.RETIRED["person_level"]]
                return []
        self.ex = Retired()
        self.d = databricks.Adapter({"catalog": "cat_teste", "schema": "sch_teste"}, self.ex)
        with self.assertRaises(tp.DestinationError) as e:
            self.d.prepare()
        self.assertIn("no longer has it", str(e.exception))
        self.assertFalse(any(t.startswith(("CREATE", "DROP", "DELETE")) for t, _ in self.ex.sql_done))

    def test_empty_input_still_replaces(self):
        """C1: the input without any valid conversation removes everything the source brought."""
        self.with_old([("c-velha", "p-velha")], in_person=["p-velha"])
        self.d.write("input", "m1", NOW, {"person": [], "judged_conversation": [], "person_behavior_observation": []}, [])
        self.assertIn("DELETE FROM `cat_teste`.`sch_teste`.`judged_conversation` WHERE load_source = :source",
                      [t for t, _ in self.ex.sql_done])
        self.assertEqual(self.ex.temp_views["people_erase_person"], [{"person_id": "p-velha"}])

    def test_failure_says_the_operation_and_the_class_without_the_text(self):
        """The feedback of the first run on the platform: the message says which operation fell and the error class,
        never the exception text or the SQL."""
        class PlatformFailure(Exception):
            def getErrorClass(self):
                return "DELTA_MERGE_UNRESOLVED_EXPRESSION"

            def getSqlState(self):
                return "42601"

        class BreaksOnMerge(Recorder):
            def sql(self, text, params=None):
                super().sql(text, params)
                if text.startswith("MERGE INTO `cat_teste`.`sch_teste`.`judged_conversation`"):
                    raise PlatformFailure("a linha " + RAW)
                return []
        d = databricks.Adapter({"catalog": "cat_teste", "schema": "sch_teste"}, BreaksOnMerge())
        data, _ = tp.load_rows(consolidated(), NOW, CAT, "synthetic")
        with self.assertRaises(tp.DestinationError) as e:
            d.write("synthetic", "m1", NOW, data, [])
        msg = str(e.exception)
        self.assertEqual(msg, "MERGE of judged_conversation: the platform refused (PlatformFailure, "
                              "DELTA_MERGE_UNRESOLVED_EXPRESSION, SQLSTATE 42601)")

    def test_class_out_of_shape_does_not_come_out(self):
        class Strange(Exception):
            errorClass = "texto livre " + RAW
        self.assertEqual(databricks._error_type(Strange()), "Strange")

    def test_semantics_has_a_label_per_operation(self):
        pairs = self.d.semantics_sql(semantics.load(), list(tp.TABLES))
        labels = [r for r, _ in pairs]
        self.assertEqual(len(labels), len(set(labels)))
        self.assertIn("semantics: NOT NULL on person.person_id", labels)
        self.assertIn("semantics: the FK of person_behavior_observation to person", labels)

    def test_catalog_does_not_touch_the_conversations(self):
        self.d.write("catalog", "c1", NOW, {"behavior_catalog": []}, [])
        self.assertFalse(any("judged_conversation" in t for t, _ in self.ex.sql_done))

    def test_marked_table_with_other_columns_fails(self):
        """C4: an earlier version of the load itself (marked) with other columns fails before any write."""
        class Old(Recorder):
            def sql(self, text, params=None):
                super().sql(text, params)
                if "information_schema" in text:
                    return [("coluna_velha",)] if params["table"] == "person" else []
                if text.startswith("SHOW TBLPROPERTIES"):
                    return [(databricks.PROPERTY, "v0")]
                return []
        ex = Old()
        d = databricks.Adapter({"catalog": "cat_teste", "schema": "sch_teste"}, ex)
        with self.assertRaises(tp.DestinationError) as e:
            d.prepare()
        self.assertIn("earlier load version", str(e.exception))
        self.assertFalse(any(t.startswith(("CREATE", "DELETE", "MERGE", "DROP")) for t, _ in ex.sql_done))

    def test_platform_error_only_with_the_type(self):
        def breaks(text, params=None):
            raise RuntimeError("a linha " + RAW + " não entrou")
        self.ex.sql = breaks
        with self.assertRaises(tp.DestinationError) as e:
            self.d.last_mark("synthetic")
        self.assertNotIn(RAW, str(e.exception))

    def test_semantics_applies_comment_and_keys(self):
        self.d.apply_semantics(semantics.load())
        text = "\n".join(t for t, _ in self.ex.sql_done)
        for name, (_, key) in tp.TABLES.items():
            self.assertIn(f"COMMENT ON TABLE `cat_teste`.`sch_teste`.`{name}`", text)
            self.assertIn(f"ADD CONSTRAINT pk_{name} PRIMARY KEY ({', '.join(key)})", text)
        self.assertIn("FOREIGN KEY (person_id) REFERENCES `cat_teste`.`sch_teste`.`person`", text)
        self.assertIn("behaviors.semantics.version", text)

    def test_every_fk_cites_the_target_key(self):
        """The feedback of the second run on the platform: an FK that does not cite the target's whole PK is refused
        (SQLSTATE XXKCM). Each FK cites exactly the columns of the target's key, in order, with the same types."""
        fks = [s for _, s in self.d.semantics_sql(semantics.load(), list(tp.TABLES)) if "FOREIGN KEY" in s]
        self.assertTrue(fks)
        for s in fks:
            with self.subTest(s[:60]):
                m = re.search(r"`(\w+)` ADD CONSTRAINT \w+ FOREIGN KEY \(([^)]*)\) REFERENCES `[^`]+`\.`[^`]+`\."
                              r"`(\w+)` \(([^)]*)\)", s)
                src, cols, dst, dst_cols = m.group(1), m.group(2).split(", "), m.group(3), m.group(4).split(", ")
                self.assertEqual(tuple(dst_cols), tuple(tp.TABLES[dst][1]))
                types, dst_types = dict(tp.TABLES[src][0]), dict(tp.TABLES[dst][0])
                self.assertEqual([types[c] for c in cols], [dst_types[c] for c in dst_cols])
        # the relation with the catalog, which does not carry the version, stays only in the comment
        self.assertFalse(any("REFERENCES `cat_teste`.`sch_teste`.`behavior_catalog`" in s for s in fks))


class Semantics(unittest.TestCase):
    GROUPS = {"individual.json": tp.INDIVIDUAL + tp.DISCOVERY_INDIVIDUAL, "aggregate.json": tp.AGGREGATE,
              "control.json": tp.CONTROL, "discovery.json": tp.DISCOVERY}

    def test_the_semantics_covers_each_table(self):
        self.assertEqual(semantics.check(tp.TABLES, groups=self.GROUPS), [])

    def test_groups_cover_all(self):
        self.assertEqual(set(tp.INDIVIDUAL + tp.DISCOVERY_INDIVIDUAL + tp.AGGREGATE + tp.CONTROL
                             + tp.DISCOVERY), set(tp.TABLES))

    def test_na_reason_accepts_disagreement(self):
        """F1 of the 1d scope critique: the `na_reason` column takes `disagreement`, and the semantics lists the
        contract's reasons."""
        c = consolidated()
        oc = next(l for l in c if l["type"] == "occurrence" and l["confirmed"])
        oc.update(verdict="na", na_reason="disagreement", clause_id=None)
        data, rejected = tp.load_rows(c, NOW, CAT)
        self.assertEqual(rejected, [])
        self.assertIn("disagreement", {l["na_reason"] for l in data["person_behavior_observation"]})
        values = semantics.load()["objects"]["person_behavior_observation"]["columns"]["na_reason"]["values"]
        self.assertEqual(tuple(values), contract.NA_REASONS)

    def test_the_reason_values_are_the_codes(self):
        sem = semantics.load()
        self.assertEqual(tuple(sem["objects"]["load_rejected"]["columns"]["reason"]["values"]),
                         tp.REASONS)

    def broken(self, tamper) -> list[str]:
        sem = copy.deepcopy(semantics.load())
        tamper(sem["objects"])
        return semantics.check(tp.TABLES, sem)

    def test_requires_description_grain_key_relations_and_columns(self):
        cases = {
            "missing description": lambda p: p["person"]["description"].update(pt=""),
            "missing grain": lambda p: p["person"]["grain"].update(pt=""),
            "the key": lambda p: p["person"].update(key=["column_that_does_not_exist"]),
            "does not exist in the phase": lambda p: p["person_behavior_observation"]["relations"].append(
                {"columns": ["person_id"], "object": "time", "object_columns": ["team_id"], "cardinality": "N:1"}),
            "missing the description, the format": lambda p: p["judged_conversation"]["columns"]["day"].pop("derived_from"),
            "the columns are not": lambda p: p["judged_conversation"]["columns"].pop("day"),
            "table without semantics": lambda p: p.pop("person"),
            "does not cite the key of behavior_catalog": lambda p: p["person_behavior_observation"]["relations"][2].pop(
                "descriptive_only"),
            "descriptive_only of the relation": lambda p: p["person_behavior_observation"]["relations"][2].update(descriptive_only="yes"),
        }
        for excerpt, tamper in cases.items():
            with self.subTest(excerpt):
                self.assertTrue(any(excerpt in e for e in self.broken(tamper)), excerpt)

    def test_comment_without_single_quote(self):
        sem = semantics.load()
        for name in tp.TABLES:
            self.assertNotIn("'", semantics.object_comment(sem, name))
            for c in sem["objects"][name]["columns"]:
                self.assertNotIn("'", semantics.column_comment(sem, name, c))


if __name__ == "__main__":
    unittest.main()
