"""D118 (product decision, 2026-11-25, following D117): `new_behavior_observation` carries the person's team on the
conversation day (`team_id_at_time`), the excerpt that supports the pattern (`evidence`) and the short reason
(`rationale`), under the D117 rules: the mask and the terms again, null with a term, the text retention, erasure and
restricted access; the critical-risk pattern without an excerpt (S2). And the synthetic discovery, with up to 12
months, for the demo. No network, no clock; made-up data only.

The candidate that enters `apply_classification` keeps its internal field names."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE
sys.path.insert(0, str(PEOPLE))

import contract  # noqa: E402
import discovery  # noqa: E402
import synthetic_discovery as ds  # noqa: E402
import job  # noqa: E402
import mask  # noqa: E402
import semantics  # noqa: E402
import people_tables as tp  # noqa: E402
from adapters import sqlite  # noqa: E402
from sources import synthetic  # noqa: E402

NOW = "2026-11-30T09:00:00Z"
AS_OF = "2026-11-30"
SALT = b"sal-de-teste-d118"
PID = "a" * 64
CID = "b" * 64


def _destination(folder: str, name: str = "d.db"):
    return sqlite.Adapter({"file": str(Path(folder) / name), "free_text": "no"})


class Table(unittest.TestCase):
    def test_new_columns_and_no_previous_version(self):
        columns = [c for c, _ in tp.TABLES["new_behavior_observation"][0]]
        for c in ("team_id_at_time", "evidence", "rationale"):
            self.assertIn(c, columns)
        self.assertEqual(tp.TABLES["new_behavior_observation"][1], ("variation_id", "conversation_id"))
        self.assertEqual(columns, [c for c, _ in discovery.OBSERVATION_COLUMNS])
        # the table starts without a previous version
        self.assertNotIn("new_behavior_observation", tp.PREVIOUS_VERSIONS)
        self.assertIn("new_behavior_observation", tp.TABLES_WITH_TEXT)
        self.assertIn("new_behavior_observation", tp.ERASABLE)

    def test_caps_are_the_contract_s(self):
        self.assertEqual(discovery.MAX_EVIDENCE, contract.MAX_EVIDENCE)
        self.assertEqual(discovery.MAX_RATIONALE, contract.MAX_RATIONALE)

    def test_semantics_says_restricted_access(self):
        cols = semantics.load()["objects"]["new_behavior_observation"]["columns"]
        for c in ("evidence", "rationale"):
            self.assertIn("restrito", cols[c]["description"]["pt"])
            self.assertIn("D118", cols[c]["description"]["pt"])
        self.assertIn("team_id_at_time", cols)

    def test_retention_reaches_the_discovery(self):
        with tempfile.TemporaryDirectory() as d:
            dest = _destination(d)
            dest.prepare()
            base = {"new_behavior_id": "g-1", "person_id": PID, "team_id_at_time": "time-x", "reason": "sample",
                    "event_refs": "E0001", "loaded_at": NOW}
            dest.write_discovery_observations([
                {**base, "variation_id": "g-1", "conversation_id": CID, "day": "2026-01-10",
                 "evidence": "um trecho antigo.", "rationale": "um porquê antigo."},
                {**base, "variation_id": "g-1", "conversation_id": "c" * 64, "day": "2026-11-10",
                 "evidence": "um trecho novo.", "rationale": "um porquê novo."}])
            self.assertEqual(dest.clear_texts("2026-06-01"), 1)
            rows = {o["day"][:10]: o for o in dest.discovery_observations()}
            self.assertIsNone(rows["2026-01-10"]["evidence"])
            self.assertIsNone(rows["2026-01-10"]["rationale"])
            self.assertEqual(rows["2026-01-10"]["team_id_at_time"], "time-x")  # the row stays
            self.assertEqual(rows["2026-11-10"]["evidence"], "um trecho novo.")
            self.assertEqual(dest.clear_texts("2026-06-01"), 0)


class Texts(unittest.TestCase):
    def test_mask_term_risk_and_cap(self):
        rows = [
            {"variation_id": "g-a", "evidence": "manda para fulano@exemplo.com o resumo.", "rationale": "ok."},
            {"variation_id": "g-b", "evidence": "pede ao time financeiro a tabela.", "rationale": "porquê."},
            {"variation_id": "g-c", "evidence": "cola o trecho.", "rationale": "porquê crítico."},
            {"variation_id": "g-d", "evidence": "x" * 500, "rationale": "   "}]
        risks = {"g-a": "none", "g-b": "none", "g-c": "credential", "g-d": "none"}
        terms = discovery.forbidden_terms(["financeiro"])
        count = discovery.discovery_texts(rows, risks, terms, discovery.critical_types())
        self.assertNotIn("fulano@exemplo.com", rows[0]["evidence"])
        self.assertEqual(rows[0]["evidence"], mask.Mask().text("manda para fulano@exemplo.com o resumo."))
        self.assertIsNone(rows[1]["evidence"])
        self.assertEqual(rows[1]["rationale"], "porquê.")
        self.assertIsNone(rows[2]["evidence"])
        self.assertIsNone(rows[2]["rationale"])
        self.assertEqual(len(rows[3]["evidence"]), discovery.MAX_EVIDENCE)
        self.assertIsNone(rows[3]["rationale"])
        self.assertEqual(count, {"masked": 1, "nulled_by_term": 1, "nulled_by_risk": 2})

    def test_term_at_the_cut_edge_does_not_escape(self):
        # aa, note 2: the term is checked on the whole text, before the 200 cut
        text = "a" * 190 + " pede ao time financeiro a tabela."
        self.assertFalse(discovery.has_term(discovery._cut(text, discovery.MAX_EVIDENCE),
                                            discovery.forbidden_terms(["financeiro"])))
        rows = [{"variation_id": "g-a", "evidence": text, "rationale": None}]
        count = discovery.discovery_texts(rows, {}, discovery.forbidden_terms(["financeiro"]), [])
        self.assertIsNone(rows[0]["evidence"])
        self.assertEqual(count["nulled_by_term"], 1)

    def test_s2_uses_the_worst_risk(self):
        # aa, note 1: a `none` candidate joined to a `credential` group stays without text
        state = discovery.new_state()
        state["new_behaviors"]["g-x"] = {"risk_type": "credential"}
        state["variations"]["v-y"] = {"risk_type": "none", "new_behavior_id": "g-x"}
        row = {"variation_id": "v-y", "new_behavior_id": "g-x", "evidence": "um trecho.", "rationale": "um porquê."}
        risks = {"v-y": discovery.row_risks(state, row, "none")}
        self.assertEqual(set(risks["v-y"]), {"none", "credential"})
        count = discovery.discovery_texts([row], risks, [], discovery.critical_types())
        self.assertEqual((row["evidence"], row["rationale"]), (None, None))
        self.assertEqual(count["nulled_by_risk"], 2)

    def test_row_carries_the_team_and_the_texts(self):
        state = discovery.new_state()
        cand = {"candidate_id": "c-1", "conversation_id": CID, "person_id": PID, "day": "2026-11-10",
                "reason": "sample", "event_refs": ["E0002"], "name": "um-padrao", "intent": "faz algo.",
                "trigger": "g", "action": "a", "situation": "s", "mode": "m", "side": "good",
                "risk_type": "none", "evidence": "o trecho.", "rationale": "o porquê."}
        row = discovery.apply_classification(state, cand, {"class": "new"}, SALT, NOW, None, "time-y")
        self.assertEqual([c for c, _ in tp.TABLES["new_behavior_observation"][0]], list(row))
        self.assertEqual((row["team_id_at_time"], row["evidence"], row["rationale"], row["reason"]),
                         ("time-y", "o trecho.", "o porquê.", "sample"))
        without = {k: v for k, v in cand.items() if k not in ("evidence", "rationale")}  # a round from before D118
        row = discovery.apply_classification(state, {**without, "candidate_id": "c-2"}, {"class": "new"}, SALT,
                                             NOW)
        self.assertEqual((row["team_id_at_time"], row["evidence"], row["rationale"]), (None, None, None))

    def test_closing_carries_no_text(self):
        entry = {"conversation_id": CID, "person_id": PID, "day": "2026-11-10", "count": {"candidates": 1},
                 "candidates": [{"order": 1, "name": "um-padrao", "intent": "faz algo.", "trigger": "g",
                                 "action": "a", "situation": "s", "mode": "m", "side": "good",
                                 "risk_type": "none"}]}
        cands, _ = discovery.closing_candidates([entry], [], SALT)
        self.assertEqual(len(cands), 1)
        self.assertIsNone(cands[0]["evidence"])
        self.assertIsNone(cands[0]["rationale"])


class Synthetic(unittest.TestCase):
    def test_without_months_the_same_rows_as_before(self):
        self.assertEqual(synthetic.generate(7, 12), synthetic.generate(7, 12, months=None))
        self.assertEqual(synthetic.window(), (synthetic.START, synthetic.DAYS))
        self.assertEqual(job.synthetic_parts("7:12"), (7, 12, None))
        self.assertEqual(job.max_conversations_for_months(None), 8)

    def test_twelve_months(self):
        start, days = synthetic.window(12)
        self.assertEqual(start.isoformat(), "2025-12-01")
        self.assertEqual(days, 365)
        rows = synthetic.generate(7, 30, max_conversations=job.max_conversations_for_months(12), months=12)
        months = {l["day"][:7] for l in rows if l["type"] == "conversation"}
        self.assertEqual(len(months), 12)
        self.assertEqual(job.synthetic_parts("7:30:12"), (7, 30, 12))
        for wrong in ("7:30:0", "7:30:13", "7:30:x", "7:30:1:2"):
            with self.assertRaises(ValueError):
                job.synthetic_parts(wrong)
        with self.assertRaises(ValueError):
            synthetic.window(13)

    def test_fictitious_texts_pass_the_mask_and_the_caps(self):
        m = mask.Mask()
        for name, p in list(ds.PATTERNS.items()) + [ds.RARE, ds.RARE_IN_CATALOG]:
            for ev, ra in p["texts"]:
                self.assertEqual(m.text(ev), ev, name)
                self.assertEqual(m.text(ra), ra, name)
                self.assertLessEqual(len(ev), discovery.MAX_EVIDENCE)
                self.assertLessEqual(len(ra), discovery.MAX_RATIONALE)
            if discovery.RISK_LEVEL[p["risk_type"]] == "critical":
                self.assertEqual(p["texts"], (), name)  # S2: the critical one has no excerpt
            self.assertIn(p["side"], discovery.SIDES)
            self.assertIn(p["risk_type"], discovery.RISK_TYPES)

    def test_synthetic_discovery_in_the_job(self):
        with tempfile.TemporaryDirectory() as d:
            summaries, tables = [], []
            for n in (1, 2):
                dest = _destination(d, f"{n}.db")
                summaries.append(job.run(dest, synthetic_spec="7:30", as_of=AS_OF, loaded_at=NOW))
                tables.append((dest.discovery_observations(), dest.discovery_for_enablement()))
            self.assertEqual(tables[0], tables[1])  # deterministic
            r = summaries[0]["synthetic_discovery"]
            self.assertNotIn("failures", summaries[0])
            self.assertEqual(summaries[0]["sources"]["synthetic"]["mark"], "synthetic:7:30")
            observations, published = tables[0]
            self.assertEqual(r["observations"], len(observations))
            self.assertTrue(all(o["team_id_at_time"] for o in observations))
            self.assertTrue(any(o["evidence"] for o in observations))
            self.assertTrue(any(o["reason"] == "signal" for o in observations))
            critical = set(discovery.critical_types())
            state, _ = ds.generate(synthetic.generate(7, 30), synthetic.SALT, NOW)
            risks = {**{k: g["risk_type"] for k, g in state["new_behaviors"].items()},
                     **{k: v["risk_type"] for k, v in state["variations"].items()}}
            for o in observations:
                if risks.get(o["variation_id"]) in critical:
                    self.assertIsNone(o["evidence"])
                    self.assertIsNone(o["rationale"])
            cands = [discovery.from_table(c, discovery.NEW_BEHAVIOR_COLUMNS) for c in published["new_behavior"]]
            visible = [c for c in cands if c["published_as"] == "visible"]
            self.assertGreaterEqual(len(visible), 5)
            self.assertTrue(all(c["distinct_people"] for c in visible))  # the K of 3 people
            self.assertTrue(any(c["distinct_teams"] for c in visible))
            self.assertTrue(any(c["side"] == "risky" for c in visible))
            self.assertEqual(sum(c["published_as"] == "alert" for c in cands), 2)
            self.assertEqual(sum(c["published_as"] == "catalog_variation" for c in cands), 1)
            self.assertTrue([v for v in published["new_behavior_variation"]
                             if v["slice"] == "window" and v["relation"] != "original"])
            self.assertEqual({c["published_as"] for c in published["new_behavior"]},
                             {"visible", "alert", "catalog_variation"})
            # aa, note 7: the form id, in the semantics format (like the real discovery's)
            for o in observations:
                self.assertRegex(o["variation_id"], r"^[gv]-[0-9a-f]{16}$")
                self.assertRegex(o["new_behavior_id"], r"^g-[0-9a-f]{16}$")

    def test_synthetic_does_not_run_with_restricted(self):
        # aa, point 5: with restricted on, the round may be real; the synthetic discovery does not run
        with tempfile.TemporaryDirectory() as d:
            dest = _destination(d)
            restricted = Path(d) / "restrito"
            restricted.mkdir()
            r = job.run(dest, synthetic_spec="7:30", as_of=AS_OF, loaded_at=NOW, restricted=restricted)
            self.assertNotIn("synthetic_discovery", r)
            self.assertNotIn("synthetic_discovery", r.get("failures", {}))
            self.assertEqual(dest.discovery_observations(), [])
            self.assertEqual(dest.discovery_for_enablement()["new_behavior"], [])

    def test_months_in_the_job(self):
        with tempfile.TemporaryDirectory() as d:
            dest = _destination(d)
            r = job.run(dest, synthetic_spec="7:30:12", as_of=AS_OF, loaded_at=NOW)
            self.assertEqual(r["sources"]["synthetic"]["mark"], "synthetic:7:30:12")
            observations = dest.discovery_observations()
            self.assertEqual(len({str(o["day"])[:7] for o in observations}), 12)
            # D117 and D118: the excerpt older than 180 days already comes out null in the same run
            for o in observations:
                if str(o["day"])[:10] < "2026-06-03":
                    self.assertIsNone(o["evidence"])
            self.assertTrue(any(o["evidence"] for o in observations))


if __name__ == "__main__":
    unittest.main()
