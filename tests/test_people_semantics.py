"""M26, 3b: the whole semantic layer of the people tables (D64, D-P23) and what each measure does not measure (D-P17).
The fine coverage (key, relations, the column order) belongs to `semantics.check`, which `test_people_tables`
exercises; here are the whole list, the two languages and the measures. No network, no clock."""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE
sys.path.insert(0, str(PEOPLE))

import semantics  # noqa: E402
import people_tables as tp  # noqa: E402

SEM = semantics.load()
GROUPS = {"individual.json": tp.INDIVIDUAL + tp.DISCOVERY_INDIVIDUAL, "aggregate.json": tp.AGGREGATE,
          "control.json": tp.CONTROL, "discovery.json": tp.DISCOVERY}
# where there are measures: the company aggregates and the discovery's count by variation (D122);
# the control tables count the load, not the person
WITH_MEASURE = tp.COMPANY + ("new_behavior_variation",)


def texts(piece: dict):
    """Each bilingual text of the piece: the description, the grain and, per column, the description and
    `does_not_measure`."""
    yield "description", piece["description"]
    yield "grain", piece["grain"]
    for c, d in piece["columns"].items():
        yield f"{c}.description", d["description"]
        if "does_not_measure" in d:
            yield f"{c}.does_not_measure", d["does_not_measure"]


def looks_like_measure(column: dict) -> bool:
    """A number read as a result: an integer or the suppression band (R5)."""
    return column["format"].startswith("integer") or "(R5)" in column["format"]


class Whole(unittest.TestCase):
    def test_every_table_and_every_column_in_the_right_file(self):
        self.assertEqual(semantics.check(tp.TABLES, SEM, GROUPS), [])
        self.assertEqual(set(SEM["objects"]), set(tp.TABLES))

    def test_the_3b_tables_are_there(self):
        for name in ("deletion_log", "individual_access_log",
                     "load_cost"):
            self.assertEqual(SEM["object_file"][name], "control.json", name)
        # 2026-11-25: with no acceptance, `person` carries the start of the observation, and no acceptance column
        self.assertIn("observed_since", SEM["objects"]["person"]["columns"])
        self.assertFalse([c for c in SEM["objects"]["person"]["columns"] if "aceite" in c or "revogado" in c])

    def test_pt_filled_and_en_ready(self):
        for name, piece in SEM["objects"].items():
            self.assertIsInstance(piece["relations"], list, name)
            self.assertTrue(piece["key"], name)
            for where, t in texts(piece):
                with self.subTest(f"{name}.{where}"):
                    self.assertTrue(semantics.text(t, "pt").strip())
                    self.assertIn("en", t)

    def test_variation_carries_the_en_and_the_relations(self):
        piece = SEM["objects"]["new_behavior_variation"]
        self.assertEqual(SEM["object_file"]["new_behavior_variation"], "discovery.json")
        for where, t in texts(piece):
            with self.subTest(where):
                self.assertTrue(semantics.text(t, "en").strip())
        self.assertEqual({r["object"] for r in piece["relations"]}, {"new_behavior"})
        self.assertEqual(piece["columns"]["slice"]["values"], ["month", "window"])
        self.assertEqual(piece["columns"]["suppression_reason"]["values"], ["protection"])


class WhatItDoesNotMeasure(unittest.TestCase):
    """D-P17: every measure says it is not tested proficiency, performance nor business value."""

    def test_every_result_number_is_a_measure(self):
        missing = [f"{n}.{c}" for n in WITH_MEASURE for c, d in SEM["objects"][n]["columns"].items()
                   if looks_like_measure(d) and not d.get("measure")]
        self.assertEqual(missing, [])

    def test_there_are_measures_and_each_says_what_it_does_not_measure(self):
        measures = [(n, c, d) for n, p in SEM["objects"].items() for c, d in p["columns"].items() if d.get("measure")]
        self.assertGreaterEqual(len(measures), 15)
        for n, c, d in measures:
            with self.subTest(f"{n}.{c}"):
                not_measured = semantics.text(d["does_not_measure"]).lower()
                for t in semantics.NOT_MEASURED:
                    self.assertIn(t, not_measured)
                self.assertIn("Não mede:", semantics.column_comment(SEM, n, c))

    def test_measure_only_where_there_is_a_result(self):
        outside = [f"{n}.{c}" for n, p in SEM["objects"].items() if n not in WITH_MEASURE
                   for c, d in p["columns"].items() if d.get("measure")]
        self.assertEqual(outside, [])

    def test_practice_frequency_is_the_main_measure(self):
        """`practice_frequency` (practiced over judged) is described in both languages, comes from code and is the main
        measure; `practice_rate` no longer says it is."""
        cols = SEM["objects"]["company_behavior_practice"]["columns"]
        f = cols["practice_frequency"]
        self.assertTrue(f["measure"])
        self.assertEqual(f["derived_from"], "aggregates.py")
        for language in ("pt", "en"):
            with self.subTest(language):
                self.assertIn("conversations_judged", semantics.text(f["description"], language))
                self.assertIn("conversations_practiced", semantics.text(f["description"], language))
        self.assertIn("main measure", semantics.text(f["description"], "en"))
        self.assertIn("main measure is practice_frequency", semantics.text(cols["practice_rate"]["description"], "en"))

    def test_check_enforces_it(self):
        cases = {
            "does not say what it does not measure": lambda c: c.pop("does_not_measure"),
            "measure only accepts true": lambda c: c.update(measure="yes"),
        }
        for piece, change in cases.items():
            with self.subTest(piece):
                sem = copy.deepcopy(SEM)
                change(sem["objects"]["company_behavior_practice"]["columns"]["practice_rate"])
                self.assertTrue(any(piece in e for e in semantics.check(tp.TABLES, sem)), piece)
        sem = copy.deepcopy(SEM)
        sem["objects"]["company_behavior_practice"]["columns"]["people_practice_rate"]["does_not_measure"]["pt"] = "não é desempenho."
        self.assertTrue(any("does not say what it does not measure" in e for e in semantics.check(tp.TABLES, sem)))


if __name__ == "__main__":
    unittest.main()
