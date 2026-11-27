"""M26, front 3b, step 3: a person's portrait from the tables (`portrait.py`), on the SQLite stand-in.

`accesses` without who read; the dimension and the expected level in each behavior; the observed level at the top; no
excerpt, finding, name, pseudonym, conversation nor BEP level. Made-up data; no network nor clock."""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE
sys.path.insert(0, str(PEOPLE))

import catalog  # noqa: E402
import contract  # noqa: E402
import job  # noqa: E402
import report  # noqa: E402
import portrait  # noqa: E402
import people_tables as tp  # noqa: E402
from adapters import sqlite  # noqa: E402
from sources import synthetic  # noqa: E402

AS_OF = "2026-11-30"
NOW = "2026-11-30T09:00:00Z"
HEX = re.compile(r"[0-9a-f]{32,64}")
FORBIDDEN = {"excerpt", "finding", "name", "person_id", "conversation_id", "rung", "source_level", "reader_ref",
             "bep_context", "text"}


def keys(x):
    if isinstance(x, dict):
        for k, v in x.items():
            yield k
            yield from keys(v)
    elif isinstance(x, list):
        for v in x:
            yield from keys(v)


class Portrait(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = Path(tempfile.mkdtemp())
        lines = synthetic.generate(11, 2)
        input_path = contract.write_jsonl(lines, cls.folder / "e.jsonl")
        cls.d = sqlite.Adapter({"file": cls.folder / "t.db", "free_text": "no"})
        job.run(cls.d, input_path=input_path, as_of=AS_OF, loaded_at=NOW)
        cls.p, cls.other = sorted({l["person_id"] for l in lines})
        cls.cat = catalog.load(None)
        base = {"reader_role": "enablement", "reader_ref": "leitor-secreto-1", "reason": tp.QUERY_REASON,
                "request_ref": "contestacao-7", "tables_read": "person,judged_conversation"}
        cls.d.log_access({**base, "access_id": "a" * 32, "person_id": cls.p,
                                "accessed_at": "2026-11-20T10:00:00Z"})
        cls.d.log_access({**base, "access_id": "b" * 32, "person_id": cls.other,
                                "accessed_at": "2026-11-21T10:00:00Z"})
        cls.r = portrait.module_portrait(cls.d, cls.p, cls.cat, AS_OF)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    def test_is_portrait_1_with_the_observed_level_at_the_top(self):
        self.assertEqual(self.r["schema"], report.PORTRAIT_SCHEMA)
        self.assertEqual(set(self.r["observed_level"]),
                         {"value", "sample_status", "computed_on", "rule_version", "answer_key_not_validated"})
        stored, = self.d.read_individual(self.p, ["person_level"])["person_level"]
        self.assertEqual(self.r["observed_level"]["sample_status"], stored["sample_status"])

    def test_each_behavior_with_the_dimension_and_the_expected_level(self):
        from_catalog = {c["name"]: (c["dimension"], c["expected_level"]) for c in self.cat}
        self.assertEqual({i["behavior"]: (i["dimension"], i["expected_level"]) for i in self.r["behaviors"]},
                         from_catalog)

    def test_counts_her_conversations_and_only_hers(self):
        hers = self.d.read_individual(self.p, ["judged_conversation"])["judged_conversation"]
        start = "2026-09-01"
        self.assertEqual(self.r["coverage"]["conversations"],
                         len({o["conversation_id"] for o in self.d.observations([self.p]) if o["day"] >= start}))
        self.assertTrue(hers)
        self.assertEqual(self.r["coverage"]["sources"],
                         sorted({c["source_type"] for c in hers if c["conversation_id"] in
                                 {o["conversation_id"] for o in self.d.observations([self.p])}}))

    def test_accesses_without_who_read(self):
        self.assertEqual(self.r["accesses"], [{"accessed_at": "2026-11-20T10:00:00Z", "reader_role": "enablement",
                                              "reason": tp.QUERY_REASON, "request_ref": "contestacao-7",
                                              "tables_read": "person,judged_conversation"}])
        self.assertNotIn("leitor-secreto-1", json.dumps(self.r))

    def test_no_excerpt_finding_name_pseudonym_nor_bep_level(self):
        self.assertEqual(set(keys(self.r)) & FORBIDDEN, set())
        text = json.dumps(self.r, ensure_ascii=False)
        self.assertIsNone(HEX.search(text))
        self.assertNotIn(self.p, text)

    def test_without_conversations_the_portrait_comes_out_empty_and_without_error(self):
        r = portrait.module_portrait(self.d, "c" * 64, self.cat, AS_OF)
        self.assertEqual((r["coverage"]["conversations"], r["accesses"]), (0, []))


if __name__ == "__main__":
    unittest.main()
