"""M26, front 1c: the load of the people tables (`job.py`) on the SQLite stand-in. The synthetic source only generates
fictitious people; the fixture input (`consolidated-input.jsonl`, made up) goes in with the rejected lines as codes;
the load is idempotent; the company tables cover every month with a conversation; nothing uses the network nor the
clock."""

from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import socket
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import FIXTURES, PEOPLE
sys.path.insert(0, str(PEOPLE))

import job  # noqa: E402
import people_tables as tp  # noqa: E402
from adapters import sqlite  # noqa: E402

INPUT = FIXTURES / "consolidated-input.jsonl"
AS_OF = "2026-11-30"
NOW = "2026-11-30T09:00:00Z"
HEX64 = re.compile(r"\b[0-9a-f]{64}\b")


def no_network(*a, **k):
    raise AssertionError("the load tried to use the network")


class Load(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.db_file = self.folder / "t.db"
        self.network = mock.patch.object(socket, "socket", no_network)
        self.network.start()

    def tearDown(self):
        self.network.stop()
        shutil.rmtree(self.folder, ignore_errors=True)

    def destination(self):
        return sqlite.Adapter({"file": self.db_file, "free_text": "no"})

    def run_job(self, **k):
        return job.run(self.destination(), as_of=AS_OF, loaded_at=NOW, **k)

    def query(self, sql):
        c = sqlite3.connect(str(self.db_file))
        try:
            return c.execute(sql).fetchall()
        finally:
            c.close()

    def count(self):
        return {n: self.query(f"SELECT COUNT(*) FROM {n}")[0][0] for n in tp.TABLES}

    def test_synthetic_only_fictitious_people(self):
        r = self.run_job(synthetic_spec="7:20")
        self.assertEqual(r["people"], 20)
        # without a roster, the observation start stays null, and the origin says it is synthetic
        self.assertEqual(self.query("SELECT DISTINCT observed_since, roster_origin FROM person"),
                         [(None, "synthetic")])
        teams = {t for (t,) in self.query("SELECT DISTINCT team_id FROM person")}
        self.assertTrue(teams <= {t for t, _ in tp.FICTITIOUS_TEAMS})
        self.assertEqual(self.query("SELECT COUNT(*) FROM person")[0][0], 20)
        self.assertEqual(self.query("SELECT COUNT(*) FROM behavior_catalog")[0][0], 10)

    def test_input_with_rejected_lines_as_codes(self):
        r = self.run_job(input_path=INPUT)
        f = r["sources"]["input"]
        self.assertEqual(f["rejected"], 4)
        self.assertEqual(f["reasons"], {"bad_format": 1, "rejected_conversation": 1, "forbidden_field": 1,
                                        "not_an_object": 1})
        reasons = {m for (m,) in self.query("SELECT reason FROM load_rejected")}
        self.assertTrue(reasons <= set(tp.REASONS))
        self.assertEqual(self.query("SELECT DISTINCT roster_origin, team_id FROM person"), [("test_r2", None)])
        self.assertEqual(self.query("SELECT COUNT(*) FROM judged_conversation WHERE conversation_id = '"
                                    + "f" * 64 + "'"),
                         [(0,)])
        dump = "\n".join(str(l) for n in tp.TABLES for l in self.query(f"SELECT * FROM {n}"))
        self.assertNotIn("valor-cru-de-teste", dump)
        self.assertNotIn("ontem", dump)

    def test_load_is_idempotent_and_skips_the_same_mark(self):
        self.run_job(synthetic_spec="3:4", input_path=INPUT)
        before = self.count()
        r = self.run_job(synthetic_spec="3:4", input_path=INPUT)
        self.assertTrue(r["sources"]["synthetic"]["skipped"] and r["sources"]["input"]["skipped"])
        self.assertEqual(self.count(), before)
        r = self.run_job(synthetic_spec="3:4", input_path=INPUT, reread=True)
        self.assertFalse(r["sources"]["input"]["skipped"])
        self.assertEqual(self.count(), before)

    def test_company_tables_for_every_month_with_a_conversation(self):
        """Every load writes the company tables for each month that has a judged conversation, and a second load
        writes the same rows."""
        import aggregates
        self.run_job(synthetic_spec="7:20")
        days = [d for (d,) in self.query("SELECT day FROM judged_conversation")]
        expected = aggregates.months_with_conversations([{"day": d} for d in days])
        self.assertGreater(len(expected), 1)
        for table in tp.COMPANY:
            months = sorted({m for (m,) in self.query(f"SELECT DISTINCT month FROM {table}")})
            self.assertEqual(months, expected, table)
        before = {t: sorted(self.query(f"SELECT * FROM {t}"), key=repr) for t in tp.COMPANY}
        self.run_job(synthetic_spec="7:20", reread=True)
        self.assertEqual({t: sorted(self.query(f"SELECT * FROM {t}"), key=repr) for t in tp.COMPANY}, before)

    def test_window_counts_through_judged_conversation(self):
        """Orchestrator feedback in 1c: the conversation without a confirmed occurrence stays out of
        `person_behavior_observation`, but stays a judged conversation, as in the session."""
        import contract
        from sources import synthetic
        lines = synthetic.generate(5, 1)
        first = next(l["conversation_id"] for l in lines if l["type"] == "conversation")
        for l in lines:
            if l["type"] == "occurrence" and l["conversation_id"] == first:
                l["confirmed"] = False
        input_path = contract.write_jsonl(lines, self.folder / "uma.jsonl")
        self.run_job(input_path=input_path)
        self.assertEqual(self.query("SELECT COUNT(*) FROM person_behavior_observation WHERE conversation_id = '"
                                    + first + "'"), [(0,)])
        self.assertEqual(self.query("SELECT COUNT(*) FROM judged_conversation WHERE conversation_id = '"
                                    + first + "'"), [(1,)])

    def test_new_input_removes_what_left(self):
        """C1 of 7a: removing a conversation or a person is sending the input without it. The conversation leaves
        `judged_conversation` and `person_behavior_observation`; the person who leaves entirely leaves no line."""
        import contract
        from sources import synthetic
        lines = synthetic.generate(5, 2)
        conversations = [l["person_id"] for l in lines if l["type"] == "conversation"]
        p1, p2 = sorted(set(conversations), key=lambda p: (-conversations.count(p), p))  # p1 with more conversations
        self.assertGreater(conversations.count(p1), 1)
        leaving = max((l["day"], l["conversation_id"]) for l in lines if l["type"] == "conversation" and l["person_id"] == p1)[1]
        self.run_job(input_path=contract.write_jsonl(lines, self.folder / "a.jsonl"))
        (before,), = self.query(f"SELECT COUNT(*) FROM judged_conversation WHERE person_id = '{p1}'")
        new = [l for l in lines if l["conversation_id"] != leaving and l["person_id"] != p2]
        self.run_job(input_path=contract.write_jsonl(new, self.folder / "b.jsonl"))
        for table in ("judged_conversation", "person_behavior_observation"):
            self.assertEqual(self.query(f"SELECT COUNT(*) FROM {table} WHERE conversation_id = '{leaving}'"), [(0,)])
        self.assertEqual(self.query(f"SELECT COUNT(*) FROM judged_conversation WHERE person_id = '{p1}'"),
                         [(before - 1,)])
        for table in ("person", "judged_conversation", "person_behavior_observation"):
            self.assertEqual(self.query(f"SELECT COUNT(*) FROM {table} WHERE person_id = '{p2}'"), [(0,)], table)


    def test_invalid_date_fails_before_writing(self):
        with self.assertRaises(ValueError):
            job.run(self.destination(), synthetic_spec="1:1", as_of="30/11/2026", loaded_at=NOW)
        self.assertFalse(self.db_file.exists())

    def test_malformed_synthetic_spec(self):
        for wrong in ("7", "a:b", "7:0", "7:5000"):
            with self.subTest(wrong), self.assertRaises(ValueError):
                job.seed_and_people(wrong)

    def test_command_line_only_counts(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = job.main(["--destination", f"sqlite:{self.db_file}", "--synthetic", "7:5", "--input",
                             str(INPUT), "--as-of", AS_OF])
        self.assertEqual(code, 0)
        text = output.getvalue()
        self.assertIsNone(HEX64.search(text))
        self.assertEqual(json.loads(text)["people"], 7)

    def test_command_line_fails_without_text(self):
        error = io.StringIO()
        with contextlib.redirect_stderr(error), contextlib.redirect_stdout(io.StringIO()):
            code = job.main(["--destination", f"sqlite:{self.db_file}", "--input",
                             str(self.folder / "nao-existe.jsonl"), "--as-of", AS_OF])
        self.assertEqual(code, 2)
        self.assertNotIn("nao-existe", error.getvalue())

    def test_command_line_destination_is_an_adapter(self):
        """Phase 3 (names out of the core): the local destination comes by name, from adapters/; the job imports
        none."""
        for wrong in ("sem-dois-pontos", "nao_existe:x.db", "origem_github:x.db", ":x.db"):
            with self.subTest(wrong):
                error = io.StringIO()
                with contextlib.redirect_stderr(error), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(job.main(["--destination", wrong, "--synthetic", "7:5", "--as-of", AS_OF]), 2)
                self.assertNotIn("x.db", error.getvalue())
        self.assertFalse(self.db_file.exists())


class PlatformEntryPoint(unittest.TestCase):
    """The job's entry point on the platform, with an executor that only records (no Spark)."""

    def test_fails_only_with_the_type(self):
        from adapters import databricks_job

        class Broken:
            def sql(self, text, params=None):
                raise RuntimeError("valor-cru-de-teste")

            def temp_view(self, *a):
                raise RuntimeError("valor-cru-de-teste")

        a = databricks_job.parse_args(["--catalog", "c", "--schema", "s", "--synthetic", "1:1", "--as-of", AS_OF])
        r = databricks_job.run(a, Broken())
        self.assertIn("failure", r)
        self.assertNotIn("valor-cru-de-teste", r["failure"])
        # the DestinationError says which operation failed (feedback from the first run on the platform)
        self.assertEqual(r["failure"], "load: DestinationError: prepare: the columns of behavior_catalog: the "
                                     "platform refused (RuntimeError)")

    def test_restricted_folder_under_an_earlier_name_shows_the_fixed_message(self):
        from adapters import databricks_job
        import restricted_layout as layout
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        (folder / "descoberta").mkdir()

        class Untouched:
            def sql(self, text, params=None):
                raise AssertionError("the platform was called before the restricted storage check")

            def temp_view(self, *a):
                raise AssertionError("the platform was called before the restricted storage check")

        a = databricks_job.parse_args(["--catalog", "c", "--schema", "s", "--synthetic", "1:1", "--as-of", AS_OF,
                                       "--restricted", str(folder)])
        r = databricks_job.run(a, Untouched())
        self.assertEqual(r["failure"], "load: LayoutError: " + layout.MESSAGE + "descoberta -> discovery.")
        self.assertEqual([p.name for p in folder.iterdir()], ["descoberta"])

    def test_free_text_only_no(self):
        from adapters import databricks_job
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            databricks_job.parse_args(["--catalog", "c", "--schema", "s", "--free-text", "sim"])

    def test_empty_3b_parameters_take_the_default(self):
        """The job passes the empty parameter when nobody fills it: the default holds, never an error."""
        from adapters import databricks, databricks_job
        a = databricks_job.parse_args(["--catalog", "c", "--schema", "s", "--restricted", "",
                                       "--history-retention-hours", "", "--rejudge", "no"])
        self.assertEqual(a.history_retention_hours, databricks.DEFAULT_RETENTION_HOURS)
        self.assertFalse(a.restricted)
        self.assertEqual(databricks_job._config(a), {})

    def test_3b_parameters_reach_the_destination_and_the_job(self):
        from adapters import databricks_job
        a = databricks_job.parse_args(["--catalog", "c", "--schema", "s", "--history-retention-hours", "720",
                                       "--cap-per-person", "3", "--conversation-budget", "40"])
        self.assertEqual(a.history_retention_hours, 720)
        self.assertEqual(databricks_job._config(a), {"cap_per_person": 3, "conversation_budget": 40})
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            databricks_job.parse_args(["--catalog", "c", "--schema", "s", "--history-retention-hours", "-1"])

    def test_cost_parameters(self):
        """3b-cost: empty ones take the default; the prices come from a file and go through the prices/1 check."""
        from adapters import databricks_job
        a = databricks_job.parse_args(["--catalog", "c", "--schema", "s", "--prices", "", "--grace-days", "",
                                       "--divergence-threshold", ""])
        self.assertEqual(databricks_job._config(a), {})
        self.assertIsNone(databricks_job.read_prices(a.prices))
        a = databricks_job.parse_args(["--catalog", "c", "--schema", "s", "--grace-days", "3",
                                       "--divergence-threshold", "0.25"])
        self.assertEqual(databricks_job._config(a), {"grace_days": 3, "divergence_threshold": 0.25})
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        path = folder / "precos.json"
        path.write_bytes(json.dumps({"schema": "prices/1", "version": 1, "currency": "USD", "exchange_rate_brl": "TO_CONFIRM",
                                     "models": {}}).encode("utf-8"))
        self.assertEqual(databricks_job.read_prices(str(path))["version"], 1)
        path.write_bytes(b'{"schema": "outro"}')
        with self.assertRaises(ValueError):
            databricks_job.read_prices(str(path))
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            databricks_job.parse_args(["--catalog", "c", "--schema", "s", "--divergence-threshold", "-0.1"])

    def test_secret_with_control_characters_is_refused(self):
        from adapters import databricks_job
        for bad in ("", "  ", "a\x01b", None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                databricks_job.clean_secret(bad)


if __name__ == "__main__":
    unittest.main()
