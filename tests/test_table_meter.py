"""The judge's measurement through the load (`meter/table_meter.py`), with fixed answers and no model:

- staging writes each answer-key case where the collection writes, with a neutral id that never carries the case;
- the score from fixed table rows: the hits, the `false` where it was not expected, the right act, the case that did
  not run, the proof cases apart, the pre-filter recall;
- the spend is the difference in `load_cost`;
- a whole round on the SQLite double with the judge double: the answer key's cases judged, discovery off, the score and the spend
  from the tables;
- the Databricks destination's table prefix (names and constraints) and the job's `discovery_enabled` key.
Only made-up data; no network, no clock."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import METER
from test_job import AS_OF, PRICES, SALT, NOW, Base
from test_job_judge import API, TOKEN, ENV_VAR, Transport
from test_people_tables import Recorder

sys.path.insert(0, str(METER))

import table_meter  # noqa: E402
import contract  # noqa: E402
import job  # noqa: E402
import model as model_mod  # noqa: E402
import people_judge as jp  # noqa: E402
import run_cost  # noqa: E402
from adapters import databricks  # noqa: E402

KEY = table_meter.read_answer_key()
CASES = KEY["cases"]
CHECKED = run_cost.pricing.check_prices(PRICES)  # the job receives the price table already checked


class Staging(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)

    def test_each_case_where_the_collection_writes_with_a_neutral_id(self):
        (self.folder / "conversations" / "2026-01-01" / "old").mkdir(parents=True)  # an earlier staging goes
        ids = table_meter.stage(KEY, table_meter.ANSWER_KEY, self.folder, AS_OF, SALT)
        files = sorted((self.folder / "conversations").glob("*/*/*.jsonl"))
        self.assertEqual(len(files), len(CASES))
        self.assertEqual({f.parent.parent.name for f in files}, {AS_OF})
        self.assertEqual({f.stem for f in files}, set(ids.values()))
        self.assertEqual(len({f.parent.name for f in files}), len(CASES), "one person per case")
        for c in CASES:
            cid = ids[c["case"]]
            self.assertTrue(contract.HEX64.match(cid))
            path, = [f for f in files if f.stem == cid]
            self.assertEqual(path.parent.name, contract.person_id(table_meter.identity(KEY, c["case"]), SALT))
            text = path.read_text(encoding="utf-8")
            self.assertNotIn(c["case"], text)
            self.assertNotIn(c["behavior"], text)
            header = json.loads(text.splitlines()[0])
            self.assertEqual(header["key"]["claude_session"], cid)
        self.assertEqual(table_meter.stage(KEY, table_meter.ANSWER_KEY, self.folder, AS_OF, SALT), ids, "the same every run")

    def test_a_folder_under_an_earlier_name_stops_the_staging_before_any_write(self):
        (self.folder / "julgamentos" / "2026-01-01").mkdir(parents=True)
        with self.assertRaises(job.layout.LayoutError) as e:
            table_meter.stage(KEY, table_meter.ANSWER_KEY, self.folder, AS_OF, SALT)
        self.assertEqual(str(e.exception), job.layout.MESSAGE + "julgamentos -> judgments.")
        self.assertEqual(sorted(p.relative_to(self.folder).as_posix() for p in self.folder.rglob("*")),
                         ["julgamentos", "julgamentos/2026-01-01"])


def rows_for(verdicts: dict) -> tuple[list[dict], list[dict]]:
    """Table rows giving each case the verdict in `verdicts` ({case: table verdict or None}); a case left out of
    `verdicts` did not run."""
    obs, judged = [], []
    for c in CASES:
        if c["case"] not in verdicts:
            continue
        cid = table_meter.conversation_id(KEY, c["case"])
        judged.append({"conversation_id": cid, "triggered_dimensions": c["dimension"]})
        v = verdicts[c["case"]]
        if v is not None:
            ref = (c["accepted_acts"] or ["E0001"])[0]
            obs.append({"conversation_id": cid, "behavior": c["behavior"], "verdict": v, "event_ref": ref})
    return obs, judged


TO_TABLE = {"true": "practiced", "false": "missed", "na": "na"}


class Score(unittest.TestCase):
    def test_all_right(self):
        obs, judged = rows_for({c["case"]: TO_TABLE[c["expected"]] for c in CASES})
        r = table_meter.score_rows(KEY, obs, judged)
        self.assertEqual(r["totals"]["cases"], len(CASES))
        self.assertEqual(r["totals"]["hits"], len(CASES))
        self.assertEqual(r["totals"]["wrong_false"], 0)
        self.assertEqual(r["totals"]["right_act"], sum(c["expected"] == "false" for c in CASES))
        self.assertEqual(len(r["provisional_measured"]), len({c["behavior"] for c in CASES}))
        self.assertEqual(sum(t["cases"] for t in r["by_behavior_holdout"].values()), r["holdout_cases"])
        self.assertEqual(r["prefilter_recall"]["with_trigger"], r["prefilter_recall"]["cases"])
        self.assertTrue(all(k.endswith("|people-1") for k in r["by_behavior"]))

    def test_a_wrong_false_a_missing_result_and_a_case_that_did_not_run(self):
        na_case = next(c for c in CASES if c["expected"] == "na")
        true_case = next(c for c in CASES if c["expected"] == "true" and c["behavior"] != na_case["behavior"])
        verdicts = {c["case"]: TO_TABLE[c["expected"]] for c in CASES}
        verdicts[na_case["case"]] = "missed"
        verdicts[true_case["case"]] = None
        gone = next(c for c in CASES if c["behavior"] not in (na_case["behavior"], true_case["behavior"]))
        del verdicts[gone["case"]]
        r = table_meter.score_rows(KEY, *rows_for(verdicts), judges=4)
        t = r["by_behavior"][f"{na_case['behavior']}|people-4"]
        self.assertEqual(t["wrong_false"], 1)
        self.assertEqual(r["by_behavior"][f"{true_case['behavior']}|people-4"]["no_result"], 1)
        self.assertEqual(r["totals"]["cases"], len(CASES) - 1)
        self.assertEqual(r["totals"]["hits"], len(CASES) - 3)
        self.assertNotIn(f"{na_case['behavior']}|people-4", r["provisional_measured"])

    def test_the_spend_is_the_difference(self):
        zero = {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0, "cache_write_5m_tokens": 0,
                "cache_write_1h_tokens": 0}
        before = {"judge|modelo-a": {**zero, "input_tokens": 100, "output_tokens": 10},
                  "discovery|modelo-a": {**zero, "input_tokens": 999}}
        after = {"judge|modelo-a": {**zero, "input_tokens": 1_000_100, "output_tokens": 10},
                 "discovery|modelo-a": {**zero, "input_tokens": 5000}}
        # 1 million input tokens at 3 per million (the test table)
        self.assertEqual(table_meter.spend_between(before, after, CHECKED),
                         {**zero, "input_tokens": 1_000_000, "cost_usd": 3.0})
        self.assertIsNone(table_meter.spend_between(before, after)["cost_usd"])


class WholeRound(Base):
    """The answer key's cases through `job.run` on the SQLite double, with the judge double (everything `na`)."""

    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {ENV_VAR: TOKEN})
        env.start()
        self.addCleanup(env.stop)

    def read_table(self, logical, columns):
        c = sqlite3.connect(str(self.db_file))
        c.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in c.execute(f"SELECT {', '.join(columns)} FROM {logical}")]
        except sqlite3.OperationalError:
            return []
        finally:
            c.close()

    def test_the_answer_key_judged_scored_and_costed_from_the_tables(self):
        t = Transport()
        with mock.patch.object(job, "now_utc", return_value=NOW):
            r = table_meter.measure(self.destination(), self.read_table, KEY, table_meter.ANSWER_KEY, self.restricted, AS_OF,
                                    SALT, API, CHECKED, "pt", model=model_mod.Model(t, ENV_VAR))
        self.assertIsNone(r["failures"])
        # the double's fixed answer quotes the first event whole, which does not pass the check when that event is
        # longer than a quote may be: those cases are rejected by the judge's validation, stay out of the table and
        # out of the count
        judged = r["judge"]["consolidated"]
        self.assertEqual(judged + r["judge"]["rejected"], len(CASES))
        fits = sum(len(contract.read_jsonl(table_meter.ANSWER_KEY / c["file"])[1].get("text") or "") <= jp.MAX_QUOTE
                   for c in CASES)
        self.assertEqual(judged, fits)
        self.assertEqual(r["score"]["totals"]["cases"], judged)
        # the double answers `na` to everything: the hits are the judged cases that expect `na`; no `false` comes out
        ran = {j["conversation_id"] for j in self.read_table("judged_conversation", ("conversation_id",))}
        self.assertEqual(r["score"]["totals"]["hits"], sum(c["expected"] == "na" for c in CASES
                                                           if table_meter.conversation_id(KEY, c["case"]) in ran))
        self.assertEqual(r["score"]["totals"]["wrong_false"], 0)
        self.assertEqual(r["spend"]["input_tokens"], 1000 * t.calls)
        self.assertEqual(r["spend"]["output_tokens"], 100 * t.calls)
        self.assertGreater(r["spend"]["cost_usd"], 0)
        self.assertEqual(self.read_table("new_behavior", ("new_behavior_id",)), [], "discovery stays off")
        self.assertFalse((self.restricted / "discovery").exists())
        self.assertNotIn(TOKEN, json.dumps(r))

    def test_a_resumed_round_reuses_the_complete_judge_folders(self):
        with mock.patch.object(job, "now_utc", return_value=NOW):
            first = table_meter.measure(self.destination(), self.read_table, KEY, table_meter.ANSWER_KEY, self.restricted,
                                        AS_OF, SALT, API, CHECKED, "pt", model=model_mod.Model(Transport(), ENV_VAR))
            # an interrupted round writes no table rows and no source mark (both come at the end of the load); the
            # staged conversations and the judge folders stay
            c = sqlite3.connect(str(self.db_file))
            c.execute("DELETE FROM person_behavior_observation")
            c.execute("DELETE FROM judged_conversation")
            c.execute("DELETE FROM load_state")
            c.commit()
            c.close()
            t = Transport()
            again = table_meter.measure(self.destination(), self.read_table, KEY, table_meter.ANSWER_KEY, self.restricted,
                                        AS_OF, SALT, API, CHECKED, "pt", model=model_mod.Model(t, ENV_VAR), resume=True)
        self.assertEqual(again["score"], first["score"])
        # only the conversations without a complete folder (the rejected ones) go back to the model
        self.assertLess(t.calls, first["spend"]["input_tokens"] // 1000)


class Pieces(unittest.TestCase):
    def test_the_table_prefix_goes_on_every_name_and_constraint(self):
        ex = Recorder()
        d = databricks.Adapter({"catalog": "c", "schema": "s", "table_prefix": "meter_"}, ex)
        d.prepare()
        sql = "\n".join(text for text, _ in ex.sql_done)
        self.assertIn("`c`.`s`.`meter_person_behavior_observation`", sql)
        self.assertNotIn("`c`.`s`.`person_behavior_observation`", sql)
        sem = d.semantics_sql(__import__("semantics").load(), ["person_behavior_observation"])
        self.assertTrue(any("pk_meter_person_behavior_observation" in s for _, s in sem))
        self.assertTrue(all("fk_person_behavior" not in s for _, s in sem))
        for bad in ("Meter_", "meter", "1meter_", "me ter_", 3):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                databricks.Adapter({"catalog": "c", "schema": "s", "table_prefix": bad}, ex)
        plain = databricks.Adapter({"catalog": "c", "schema": "s"}, ex)
        self.assertEqual(plain._name("person"), "`c`.`s`.`person`")

    def test_the_discovery_key(self):
        self.assertTrue(job._config({})["discovery_enabled"])
        self.assertFalse(job._config({"discovery_enabled": False})["discovery_enabled"])
        with self.assertRaises(ValueError):
            job._config({"discovery_enabled": "no"})


if __name__ == "__main__":
    unittest.main()
