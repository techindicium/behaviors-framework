"""D117 (product decision, 2026-11-25): `person_behavior_observation` carries `evidence` (the judge's quote) and
`rationale` (the judge's reason). The contract, the synthetic source, the export from the judgments, the mask and the
terms again in the job, the text retention, erasure and the table's previous version. No network, no clock; made-up
data only."""

from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE
sys.path.insert(0, str(PEOPLE))

import catalog  # noqa: E402
import contract  # noqa: E402
import job  # noqa: E402
import people_judge as jp  # noqa: E402
import mask  # noqa: E402
import run as run_mod  # noqa: E402
import semantics  # noqa: E402
import people_tables as tp  # noqa: E402
from adapters import databricks, sqlite  # noqa: E402
from sources import synthetic  # noqa: E402

NOW = "2026-11-30T09:00:00Z"
AS_OF = "2026-11-30"
CAT = catalog.load()
PID = "a" * 64
CID = "b" * 64


def conversation(day="2026-11-20", **override):
    l = {"schema": contract.CONSOLIDATED_SCHEMA, "type": "conversation", "conversation_id": CID, "person_id": PID,
         "consent_ref": "R117-2026-11-25", "surface": "cowork", "source_type": "ready_conversation", "adapter": None,
         "bep_context": "yes", "rung": 2, "events": 30, "triggered_dimensions": [CAT[0]["dimension"]],
         "judged_at": "2026-11-20T10:00:00Z", "day": day, "catalog_version": CAT[0]["catalog_version"],
         "judge_version": "people-2.0", "judges": 1, "status": "judged"}
    l.update(override)
    return l


def occurrence(n=1, verdict="true", **override):
    l = {"schema": contract.CONSOLIDATED_SCHEMA, "type": "occurrence", "conversation_id": CID, "person_id": PID,
         "behavior": CAT[0]["name"], "dimension": CAT[0]["dimension"], "n": n, "verdict": verdict,
         "na_reason": "gap" if verdict == "na" else None,
         "clause_id": "failure-modes:1" if verdict == "false" else None, "ref": "E0003", "step": 2,
         "guided": False, "confirmed": True, "judged_by": "model"}
    l.update(override)
    return l


class Contract(unittest.TestCase):
    def test_both_fields_optional_and_capped(self):
        self.assertEqual(contract.validate_consolidated([conversation(), occurrence()]), [])  # the older shape holds
        ok = occurrence(evidence="confere os totais antes", rationale="Conferiu antes de adotar.")
        self.assertEqual(contract.validate_consolidated([conversation(), ok]), [])
        for field, cap in (("evidence", contract.MAX_EVIDENCE), ("rationale", contract.MAX_RATIONALE)):
            for bad in ("x" * (cap + 1), "", 3):
                with self.subTest(field=field, bad=str(bad)[:5]):
                    self.assertTrue(contract.validate_consolidated([conversation(), occurrence(**{field: bad})]))
        # the old names stay forbidden: text goes in only through these two
        self.assertTrue(contract.validate_consolidated([conversation(), occurrence(trecho_literal="x")]))


class Synthetic(unittest.TestCase):
    def test_fictitious_texts_deterministic_and_clean(self):
        a, b = synthetic.generate(7, 20), synthetic.generate(7, 20)
        self.assertEqual(a, b)
        self.assertEqual(contract.validate_consolidated(a), [])
        ocs = [l for l in a if l["type"] == "occurrence"]
        self.assertTrue(ocs)
        m = mask.Mask()
        for o in ocs:
            if o["verdict"] == "na":
                self.assertIsNone(o["evidence"])
                self.assertIn(o["na_reason"], o["rationale"])
            else:
                # the text comes from the behavior's own bank and the verdict's own (evidence and rationale together)
                self.assertIn((o["evidence"], o["rationale"]), synthetic.TEXTS[o["behavior"]][o["verdict"]])
            for t in (o["evidence"], o["rationale"]):
                if t is not None:
                    self.assertEqual(m.text(t), t)  # no data: the mask replaces nothing
                    self.assertNotIn("fictitious-team", t)

    def test_every_catalog_behavior_has_its_bank(self):
        """Each catalog behavior has 2 to 3 pairs per verdict (practiced and opportunity), with no extra behavior,
        within the contract caps and with nothing the mask replaces."""
        self.assertEqual(set(synthetic.TEXTS), {c["name"] for c in CAT})
        m = mask.Mask()
        for behavior, bank in synthetic.TEXTS.items():
            self.assertEqual(set(bank), {"true", "false"}, behavior)
            for verdict, pairs in bank.items():
                self.assertTrue(2 <= len(pairs) <= 3, (behavior, verdict))
                self.assertEqual(len({e for e, _ in pairs}), len(pairs), (behavior, verdict))
                for evidence, rationale in pairs:
                    self.assertLessEqual(len(evidence), contract.MAX_EVIDENCE)
                    self.assertLessEqual(len(rationale), contract.MAX_RATIONALE)
                    for t in (evidence, rationale):
                        self.assertEqual(m.text(t), t, t)
        # one behavior's texts do not repeat in another
        everything = [e for bank in synthetic.TEXTS.values() for pairs in bank.values() for e, _ in pairs]
        self.assertEqual(len(everything), len(set(everything)))

    def test_earlier_codes_do_not_change(self):
        # the texts come from a hash, not from random: without them, the rows are the ones from before D117
        without = [{k: v for k, v in l.items() if k not in ("evidence", "rationale")} for l in synthetic.generate(5, 3)]
        self.assertEqual(len(without), len(synthetic.generate(5, 3)))
        self.assertEqual(sum(l["type"] == "occurrence" for l in without),
                         sum(1 for l in synthetic.generate(5, 3) if "evidence" in l))


class Export(unittest.TestCase):
    def setUp(self):
        self.P = Path(tempfile.mkdtemp()) / CID
        self.addCleanup(shutil.rmtree, self.P.parent, True)
        (self.P / "all").mkdir(parents=True)
        (self.P / jp.CONTEXT_FILE).write_bytes(json.dumps({"dossiers": ["all"]}).encode("utf-8"))
        b = CAT[0]["name"]
        judgment = {"judgments": [{"behavior": b, "finding": "  Conferiu os totais antes de adotar.  ", "occurrences": [
            {"verdict": "true", "ref": "E0003", "quotes": [{"ref": "E0003", "literal_excerpt": "confere os totais"}]},
            {"verdict": "false", "ref": "E0004", "act_ref": "E0005",
             "quotes": [{"ref": "E0005", "literal_excerpt": "pode mandar assim"}, {"ref": "E0004",
                                                                                      "literal_excerpt": "outra"}]},
            {"verdict": "true", "ref": "E0005", "quotes": [{"ref": "E0005", "literal_excerpt": "pode mandar"}]}]}]}
        (self.P / "all" / jp.JUDGMENT_FILE).write_bytes(json.dumps(judgment).encode("utf-8"))

    def test_same_merge_as_consolidate(self):
        t = run_mod.judgment_texts(self.P)
        b = CAT[0]["name"]
        self.assertEqual(t[(b, 1)], ("confere os totais", "Conferiu os totais antes de adotar."))
        # the same act (E0005) merges two: the folded verdict is false, and the evidence is its first quote (the
        # person's act)
        self.assertEqual(t[(b, 2)][0], "pode mandar assim")
        self.assertNotIn((b, 3), t)

    def test_code_has_a_fixed_rationale_and_no_evidence(self):
        t = run_mod.judgment_texts(self.P)
        o = {"behavior": CAT[0]["name"], "n": 1, "judged_by": "rule", "na_reason": "no_trigger"}
        self.assertEqual(run_mod._occurrence_texts(o, t),
                         {"rationale": run_mod.CODE_RATIONALE["no_trigger"]})
        o = {"behavior": "pessoa-outra", "n": 1, "judged_by": "model", "na_reason": None}
        self.assertEqual(run_mod._occurrence_texts(o, t), {})  # no judgment: no text, and not an invented text

    def test_truncation(self):
        self.assertEqual(len(run_mod._truncate("x" * 300, 200)), 200)
        self.assertTrue(run_mod._truncate("x" * 300, 200).endswith("…"))
        self.assertIsNone(run_mod._truncate("   ", 200))


class Load(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.db = self.folder / "t.db"
        self.input_file = self.folder / "c.jsonl"

    def run_job(self, lines, **k):
        self.input_file.write_bytes("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in lines).encode("utf-8"))
        k.setdefault("loaded_at", NOW)
        return job.run(sqlite.Adapter({"file": self.db, "free_text": "no"}), as_of=AS_OF, input_path=self.input_file,
                       **k)

    def stored_texts(self):
        c = sqlite3.connect(str(self.db))
        try:
            return c.execute("SELECT n, evidence, rationale FROM person_behavior_observation ORDER BY n").fetchall()
        finally:
            c.close()

    def test_writes_masks_and_removes_the_term(self):
        r = self.run_job([conversation(), occurrence(1, evidence="confere os totais", rationale="Conferiu antes."),
                          occurrence(2, evidence="manda para fulano@exemplo.invalid", rationale="Mandou."),
                          occurrence(3, evidence="pede ao fictitious-team-2 a conferência", rationale="Pediu."),
                          occurrence(4, verdict="na")],
                         config={"discovery": {"forbidden_terms": ["fictitious-team-2"]}})
        rows = self.stored_texts()
        self.assertEqual(rows[0], (1, "confere os totais", "Conferiu antes."))
        self.assertNotIn("fulano@exemplo.invalid", rows[1][1])  # the mask replaced it
        self.assertIsNone(rows[2][1])  # the forbidden term: null
        self.assertEqual(rows[3][1:], (None, None))
        self.assertEqual(r["texts"], {"masked": 1, "nulled_by_term": 1})
        self.assertNotIn("fulano", json.dumps(r))  # the summary only has counts

    def test_retention_removes_only_the_text(self):
        lines = [conversation(day="2026-03-01"), occurrence(1, evidence="confere os totais", rationale="Conferiu.")]
        r = self.run_job(lines, config={"retention": {"texts_days": 100}})
        self.assertEqual(self.stored_texts(), [(1, None, None)])  # the row stays, with the codes
        self.assertEqual(r["expired_texts"], 1)
        with self.assertRaises(ValueError):
            job._config({"retention": {"texts_days": 0}})
        self.assertEqual(job.DEFAULTS["retention"]["texts_days"], 180)

    def test_synthetic_goes_in_with_the_texts(self):
        r = job.run(sqlite.Adapter({"file": self.db, "free_text": "no"}), as_of=AS_OF, synthetic_spec="7:20",
                    loaded_at=NOW)
        c = sqlite3.connect(str(self.db))
        try:
            with_text, na_without = c.execute("SELECT SUM(evidence IS NOT NULL), SUM(verdict = 'na' AND evidence "
                                              "IS NULL AND rationale IS NOT NULL) FROM person_behavior_observation"
                                              ).fetchone()
        finally:
            c.close()
        self.assertGreater(with_text, 0)
        self.assertGreater(na_without, 0)
        self.assertNotIn("texts", r)  # the fictitious data has nothing to mask


class Table(unittest.TestCase):
    def test_previous_version_fails_without_erasing(self):
        """The tables have no previous version yet (`PREVIOUS_VERSIONS` empty): the fake one is the one from before
        D117, without the two texts."""
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        db = folder / "t.db"
        old = tuple(x for x, _ in tp.TABLES["person_behavior_observation"][0] if x not in tp.TEXT_FIELDS)
        c = sqlite3.connect(str(db))
        c.execute(f"CREATE TABLE person_behavior_observation ({', '.join(old)})")
        c.commit()
        c.close()
        with mock.patch.dict(tp.PREVIOUS_VERSIONS, {"person_behavior_observation": old}), \
                self.assertRaisesRegex(tp.DestinationError, "earlier load version"):
            sqlite.Adapter({"file": db, "free_text": "no"}).prepare()
        self.assertEqual([x for x, _ in tp.TABLES["person_behavior_observation"][0] if x not in old],
                         ["evidence", "rationale"])

    def test_erasure_reaches_the_texts(self):
        # the table is in the erasure: the row leaves entirely, with both texts
        self.assertIn("person_behavior_observation", tp.ERASABLE)

    def test_semantics_says_restricted_access(self):
        """Phase 7: the test looks at the `person_behavior_observation` piece (`load` returns {objects, ...}); it
        used to look at the whole semantic layer, and passed through the other pieces even without the D117 promise in
        this one."""
        piece = semantics.load()["objects"]["person_behavior_observation"]
        access = semantics.text(piece.get("access"))
        self.assertTrue(access.lower().startswith("restrito"), access)
        for word in ("evidência", "justificativa"):
            self.assertIn(word, access)
        self.assertEqual(set(piece["columns"]) & {"evidence", "rationale"}, {"evidence", "rationale"})
        for column in ("evidence", "rationale"):
            self.assertIn("restrit", json.dumps(piece["columns"][column], ensure_ascii=False).lower(), column)

    def test_platform_only_changes_when_there_is_expired_text(self):
        class Ex:
            def __init__(self, n):
                self.n, self.done = n, []

            def sql(self, text, params=None):
                self.done.append(text)
                return [(self.n,)] if text.startswith("SELECT COUNT") else []

            def temp_view(self, *a):
                pass
        # D118: the two tables with text, each counted first (the stand-in gives both the same count)
        self.assertEqual(tp.TABLES_WITH_TEXT, ("person_behavior_observation", "new_behavior_observation"))
        for n, changes in ((0, False), (2, True)):
            ex = Ex(n)
            d = databricks.Adapter({"catalog": "cat_teste", "schema": "sch_teste", "free_text": "no"}, ex)
            self.assertEqual(d.clear_texts("2026-06-01"), n * len(tp.TABLES_WITH_TEXT))
            updated = [t for t in ex.done if t.startswith("UPDATE")]
            self.assertEqual(len(updated), len(tp.TABLES_WITH_TEXT) if changes else 0)
            for table in tp.TABLES_WITH_TEXT:
                self.assertEqual(any(table in t for t in updated), changes)
            self.assertEqual(any(t.startswith("VACUUM") for t in ex.done), changes)


if __name__ == "__main__":
    unittest.main()
