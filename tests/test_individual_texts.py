"""Phase 5: the individual texts switch (decision 4 of the repository prompt; D117, D118) and the output language.

On (this repository's default), `person_behavior_observation` and `new_behavior_observation` carry the excerpt
(`evidence`) and the reason (`rationale`). Off (the Installation that promises only summed numbers, like the BEP), both
come out null, and what was already stored becomes null in the run. Made-up data only; no network nor clock."""

from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE, ROOT
sys.path.insert(0, str(PEOPLE))

import catalog  # noqa: E402
import contract  # noqa: E402
import discovery as d  # noqa: E402
import job  # noqa: E402
import people_tables as tp  # noqa: E402
import texts  # noqa: E402
from adapters import databricks_job, sqlite  # noqa: E402

NOW = "2026-11-30T09:00:00Z"
AS_OF = "2026-11-30"
CAT = catalog.load()
PID = "a" * 64
CID = "b" * 64


def conversation():
    return {"schema": contract.CONSOLIDATED_SCHEMA, "type": "conversation", "conversation_id": CID, "person_id": PID,
            "surface": "cowork", "source_type": "ready_conversation", "adapter": None, "bep_context": "yes",
            "rung": 2, "events": 30, "triggered_dimensions": [CAT[0]["dimension"]],
            "judged_at": "2026-11-20T10:00:00Z", "day": "2026-11-20", "catalog_version": CAT[0]["catalog_version"],
            "judge_version": "people-2.0", "judges": 1, "status": "judged"}


def occurrence(n, **override):
    l = {"schema": contract.CONSOLIDATED_SCHEMA, "type": "occurrence", "conversation_id": CID, "person_id": PID,
         "behavior": CAT[0]["name"], "dimension": CAT[0]["dimension"], "n": n, "verdict": "true", "na_reason": None,
         "clause_id": None, "ref": "E0003", "step": 2, "guided": False, "confirmed": True,
         "judged_by": "model"}
    l.update(override)
    return l


class Load(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.db = self.folder / "t.db"
        self.input_file = self.folder / "c.jsonl"
        lines = [conversation(), occurrence(1, evidence="confere os totais", rationale="Conferiu antes."),
                 occurrence(2, evidence="pede a conta aberta", rationale="Pediu a conta.")]
        self.input_file.write_bytes("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in lines).encode("utf-8"))

    def run_job(self, **k):
        return job.run(sqlite.Adapter({"file": self.db, "free_text": "no"}), as_of=AS_OF, input_path=self.input_file,
                       loaded_at=NOW, **k)

    def query(self, sql):
        c = sqlite3.connect(str(self.db))
        try:
            return c.execute(sql).fetchall()
        finally:
            c.close()

    def stored_texts(self):
        return self.query("SELECT n, evidence, rationale FROM person_behavior_observation ORDER BY n")

    def test_on_by_default(self):
        self.assertIs(job.DEFAULTS["individual_texts"], True)
        self.run_job()
        self.assertEqual(self.stored_texts(), [(1, "confere os totais", "Conferiu antes."),
                                               (2, "pede a conta aberta", "Pediu a conta.")])

    def test_off_both_come_out_null(self):
        r = self.run_job(config={"individual_texts": False})
        self.assertEqual(self.stored_texts(), [(1, None, None), (2, None, None)])  # the line stays, with the codes
        self.assertEqual(r["texts"]["disabled"], 4)
        self.assertNotIn("confere", json.dumps(r))  # the summary only has counts

    def test_turning_off_later_removes_what_was_already_stored(self):
        self.run_job()
        r = self.run_job(config={"individual_texts": False})  # the same input: skipped, but the old text goes away
        self.assertTrue(r["sources"]["input"]["skipped"])
        self.assertEqual(self.stored_texts(), [(1, None, None), (2, None, None)])
        self.assertEqual(r["disabled_texts"], 2)
        self.assertNotIn("disabled_texts", self.run_job(config={"individual_texts": False}))  # nothing left to remove

    def test_synthetic_discovery_too(self):
        job.run(sqlite.Adapter({"file": self.db, "free_text": "no"}), as_of=AS_OF, synthetic_spec="7:20",
                loaded_at=NOW, config={"individual_texts": False})
        n, with_text = self.query("SELECT COUNT(*), SUM(evidence IS NOT NULL OR rationale IS NOT NULL) "
                                  "FROM new_behavior_observation")[0]
        self.assertGreater(n, 0)
        self.assertEqual(with_text or 0, 0)
        self.assertEqual(self.query("SELECT COUNT(*) FROM person_behavior_observation WHERE evidence IS NOT NULL "
                                    "OR rationale IS NOT NULL")[0][0], 0)

    def test_switch_is_a_boolean(self):
        for bad in ("no", 0, None, "false"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                job._config({"individual_texts": bad})
        self.assertIs(job._config({"individual_texts": False})["individual_texts"], False)


class Consolidate(unittest.TestCase):
    """The real discovery (`consolidate`) also follows the switch."""

    class Destination:
        def __init__(self):
            self.occ, self.published = [], None

        def individual_tables(self):
            return {"person": [{"person_id": PID, "team_id": None}], "judged_conversation": []}

        def write_discovery_observations(self, lines):
            self.occ += [dict(l) for l in lines]

        def discovery_observations(self):
            return self.occ

        def publish_discovery(self, data):
            self.published = data

    def _round(self, base: Path) -> Path:
        round_dir = base / "descoberta" / "rodadas" / AS_OF
        (round_dir / "respostas" / "classifier").mkdir(parents=True)
        cand = {"candidate_id": "c-1", "conversation_id": CID, "person_id": PID, "day": "2026-11-20", "reason": "sample",
                "event_refs": ["E0001"], "name": "pede-a-conta-aberta", "intent": "Pede a conta passo a passo.",
                "trigger": "Quando recebe um total.", "action": "Pede os passos.", "situation": "Um fechamento.",
                "mode": "Acerto: vê a conta. Prova: o pedido logo depois do total.", "side": "good",
                "risk_type": "none", "evidence": "me mostra a conta", "rationale": "Pediu a conta.",
                "similar": []}
        (round_dir / "candidatos.json").write_bytes(json.dumps([cand]).encode("utf-8"))
        (round_dir / "respostas" / "classifier" / "c-1.json").write_bytes(json.dumps(
            {"class": "new", "target": None, "reason": "Pedir a conta aberta; nada da lista cobre."}).encode("utf-8"))
        return round_dir

    def test_off_the_occurrence_comes_out_without_the_texts(self):
        for on in (True, False):
            with self.subTest(on=on):
                base = Path(tempfile.mkdtemp())
                self.addCleanup(shutil.rmtree, base, True)
                destination = self.Destination()
                r = d.consolidate(self._round(base), destination, d.state_file(base), b"sal-de-teste", [], None,
                                  NOW, individual_texts=on)
                (line,) = destination.occ
                if on:
                    self.assertEqual((line["evidence"], line["rationale"]),
                                     ("me mostra a conta", "Pediu a conta."))
                    self.assertNotIn("disabled", r["texts"])
                else:
                    self.assertEqual((line["evidence"], line["rationale"]), (None, None))
                    self.assertEqual(r["texts"]["disabled"], 2)


class Tables(unittest.TestCase):
    def test_without_texts(self):
        lines = [{"evidence": "x", "rationale": None}, {"n": 1}]
        self.assertEqual(tp.without_texts(lines), 1)
        self.assertEqual(lines, [{"evidence": None, "rationale": None},
                                 {"n": 1, "evidence": None, "rationale": None}])
        self.assertEqual(tp.TEXT_FIELDS, ("evidence", "rationale"))


class Deployment(unittest.TestCase):
    """Both switches are deployment variables in the bundle example, and the job passes them to `job.run`."""

    def test_arguments(self):
        base = ["--catalog", "c", "--schema", "s"]
        self.assertEqual(databricks_job._config(databricks_job.parse_args(base)), {})
        a = databricks_job.parse_args(base + ["--individual-texts", "no", "--language", "en"])
        self.assertEqual(databricks_job._config(a), {"individual_texts": False, "language": "en"})
        with self.assertRaises(SystemExit):
            databricks_job.parse_args(base + ["--individual-texts", "talvez"])

    def test_bundle(self):
        t = (ROOT / "installation" / "example-databricks" / "databricks.yml").read_bytes().decode("utf-8")
        t = t.replace("\r\n", "\n")
        self.assertRegex(t, r"\n  individual_texts:\n\s+description: .+\n\s+default: \"yes\"\n")
        self.assertRegex(t, r"\n  language:\n\s+description: .+\n\s+default: pt\n")
        self.assertIn("- --individual-texts\n              - ${var.individual_texts}\n", t)
        self.assertIn("- --language\n              - ${var.language}\n", t)
        # phase 5 review: the forbidden terms of the configuration, through a file outside git
        self.assertRegex(t, r"\n  forbidden_terms:\n\s+description: .+\n\s+default: \"\"\n")
        self.assertIn("- --forbidden-terms\n              - ${var.forbidden_terms}\n", t)
        self.assertEqual(databricks_job.parse_args(["--catalog", "c", "--schema", "s"]).forbidden_terms, "")
        self.assertEqual(databricks_job.read_terms(""), [])


class Language(unittest.TestCase):
    def test_language_switch(self):
        self.assertEqual(job.DEFAULTS["language"], "pt")
        self.assertEqual(job._config({"language": "en"})["language"], "en")
        with self.assertRaises(ValueError):
            job._config({"language": "fr"})

    def test_en_falls_back_to_pt(self):
        pt, en = texts.load("pt"), texts.load("en")
        self.assertTrue(pt)
        self.assertEqual(set(en), set(pt))  # the key missing in `en` comes from Portuguese
        if not (texts.DIR / "en.json").is_file():
            self.assertEqual(en, pt)
        self.assertEqual(texts.text("verify.failed", step=2), "Verificação: parou no passo 2.")
        with self.assertRaises(KeyError):
            texts.text("nao.existe")
        with self.assertRaises(ValueError):
            texts.load("fr")

    def test_texts_are_clean(self):
        """No output text carries data, a tool name nor a key without text."""
        import mask
        m = mask.Mask()
        for key, value in texts.load("pt").items():
            with self.subTest(key):
                self.assertTrue(value.strip())
                self.assertEqual(m.text(value), value)


if __name__ == "__main__":
    unittest.main()
