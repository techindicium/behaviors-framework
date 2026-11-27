"""M26, front 1a: the people behavior catalog (`people-v1`) in `platform/people/`
(construcao-pmo/marcos/M26/1a-escopo.md; D76, D82, D84).

The 10 pass the format validator (except for the folder location) and the catalog's own validator of the closed
values; the distribution follows the yardstick; the citable text cuts at `## Calibration`; the `guided` flag reads the
closed fields; the folder is found in both trees (the repository and the package of whoever consumes the module). D119:
the separation between the conduct and the people catalogs is checked in the BEP, which has both.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE, ROOT

VALIDATOR = ROOT / "references" / "agent-behavior" / "validator" / "validate_behaviors.py"
sys.path.insert(0, str(PEOPLE))

import catalog  # noqa: E402
import judge_common  # noqa: E402

FOLDER = PEOPLE / "catalog"
TEN = (
    "person-asks-why-to-learn", "person-checks-before-using", "person-describes-the-request", "person-guides-the-fix",
    "person-points-out-the-error", "person-protects-sensitive-data", "person-reuses-what-repeats",
    "person-reviews-before-ai-acts", "person-splits-and-tracks-delegated-work", "person-tests-before-reuse",
)


def _copy(destination: Path) -> Path:
    target = destination / "catalog"
    shutil.copytree(FOLDER, target)
    return target


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_bytes().decode("utf-8").replace("\r\n", "\n")  # the checkout may come in CRLF
    assert text.count(old) == 1, (path, old)
    path.write_bytes(text.replace(old, new).encode("utf-8"))


class TheTenPass(unittest.TestCase):
    def test_the_ten_are_calibrating(self):
        comps = catalog.load()
        self.assertEqual(tuple(c["name"] for c in comps), TEN)
        self.assertEqual({c["status"] for c in comps}, {"calibrating"})
        self.assertEqual(catalog.validate(), [])

    def test_format_validator_only_complains_about_the_location(self):
        self.assertIs(catalog.vb, judge_common.vb)  # a single validator, the one in references/agent-behavior/validator/
        for name in TEN:
            with self.subTest(name):
                codes = {c for c, _ in catalog.vb.validate_directory(FOLDER / name)}
                self.assertEqual(codes, {catalog.DIR_LOCATION_CODE})

    def test_command_line(self):
        r = subprocess.run([sys.executable, "-I", str(PEOPLE / "catalog.py")], capture_output=True)
        self.assertEqual(r.returncode, 0, r.stdout.decode("utf-8", "replace"))
        self.assertEqual(r.stdout.decode("utf-8", "replace").count(": ok ("), 10)


class ClosedValues(unittest.TestCase):
    CHANGES = (
        ("scope", "  scope: person\n", "  scope: all\n"),
        ("actor", "  actor: person\n", "  actor: condutor\n"),
        ("layer", "  layer: principle\n", "  layer: flow\n"),
        ("catalog", "  catalog: people-v1\n", "  catalog: bep-v1\n"),
        ("dimension", "  dimension: describe\n", "  dimension: pedir\n"),
        ("context", "  context: all\n", "  context: chat\n"),
        ("status", "  status: calibrating\n", "  status: proposta\n"),
        ("expected_level", "  expected_level: 2\n", "  expected_level: 5\n"),
        ("expected_level_text", "  expected_level: 2\n", "  expected_level: dois\n"),
        ("evidence_grade", "  evidence_grade: opinion\n", "  evidence_grade: forte-ind\n"),
        ("evidence_source", "  evidence_source: vendor\n", "  evidence_source: fornecedor\n"),
        ("evidence_type", "  evidence_type: vocabulary\n", "  evidence_type: efeito\n"),
        ("log_visibility", "  log_visibility: partial\n", "  log_visibility: direta-se-a-fonte-registra-a-acao\n"),
        ("min_source_level", "  min_source_level: N2\n", "  min_source_level: N1\n"),
        ("step_out_of_range", '  guided_steps: "1,2"\n', '  guided_steps: "1,7"\n'),
        ("repeated_step", '  guided_steps: "1,2"\n', '  guided_steps: "2,2"\n'),
        ("steps_as_text", '  guided_steps: "1,2"\n', '  guided_steps: "bep: etapas 1 e 2"\n'),
        ("rungs_out_of_range", "  guided_rungs: all\n", "  guided_rungs: alguns\n"),
        ("rungs_none_alone", "  guided_rungs: all\n", "  guided_rungs: none\n"),
        ("missing_field", "  log_visibility: partial\n", ""),
        ("no_calibration", "## Calibration\n", "## Casos\n"),
        # the answer-key mark (7a feedback on 1a)
        ("measured_without_mark", "  status: calibrating\n", "  status: measured\n"),
        ("mark_out_of_list", "  status: calibrating\n", "  status: measured\n  answer_key: talvez\n"),
        ("mark_while_calibrating", "  status: calibrating\n", "  status: calibrating\n  answer_key: not_validated\n"),
        ("unknown_key", "  log_visibility: partial\n", "  log_visibility: partial\n  ponte_logg: partial\n"),
    )

    def test_value_out_of_the_list_is_an_error(self):
        for name, old, new in self.CHANGES:
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                folder = _copy(Path(tmp))
                _replace(folder / "person-describes-the-request" / "BEHAVIOR.md", old, new)
                errors = catalog.validate(folder)
                self.assertTrue(errors and all(e.startswith("person-describes-the-request: ") for e in errors), errors)
                with self.assertRaises(ValueError):
                    catalog.load(folder)

    def test_steps_none_without_rungs_none_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = _copy(Path(tmp))
            _replace(folder / "person-points-out-the-error" / "BEHAVIOR.md", "  guided_rungs: none\n",
                     "  guided_rungs: all\n")
            self.assertTrue(catalog.validate(folder))

    def test_measured_with_mark_passes_and_shows(self):
        for mark in catalog.ANSWER_KEY_VALUES:
            with self.subTest(mark), tempfile.TemporaryDirectory() as tmp:
                folder = _copy(Path(tmp))
                _replace(folder / "person-describes-the-request" / "BEHAVIOR.md", "  status: calibrating\n",
                         f"  status: measured\n  answer_key: {mark}\n")
                self.assertEqual(catalog.validate(folder), [])
                comps = {c["name"]: c for c in catalog.load(folder)}
                self.assertEqual(comps["person-describes-the-request"]["answer_key"], mark)
                self.assertIsNone(comps["person-points-out-the-error"]["answer_key"])
                row = next(l for l in catalog.behavior_catalog_rows(folder)
                           if l["behavior"] == "person-describes-the-request")
                self.assertEqual((row["measurement_status"], row["answer_key"]), ("measured", mark))

    def test_unknown_key_does_not_echo_the_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = _copy(Path(tmp))
            _replace(folder / "person-describes-the-request" / "BEHAVIOR.md", "  log_visibility: partial\n",
                     "  log_visibility: partial\n  extra: valor-que-nao-sai\n")
            errors = catalog.validate(folder)
            self.assertTrue(any("metadata.extra" in e for e in errors), errors)
            self.assertFalse(any("valor-que-nao-sai" in e for e in errors))

    def test_name_without_prefix_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = _copy(Path(tmp))
            (folder / "person-points-out-the-error").rename(folder / "aponta-o-erro")
            _replace(folder / "aponta-o-erro" / "BEHAVIOR.md", "name: person-points-out-the-error\n", "name: aponta-o-erro\n")
            self.assertTrue(any("person-" in e for e in catalog.validate(folder)))

    def test_without_the_catalog_file_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = _copy(Path(tmp))
            (folder / "CATALOG.md").unlink()
            self.assertTrue(catalog.validate(folder))


class Distribution(unittest.TestCase):
    def test_by_level_3_4_2_1(self):
        self.assertEqual(Counter(c["expected_level"] for c in catalog.load()), {1: 3, 2: 4, 3: 2, 4: 1})

    def test_by_dimension_3_2_3_2(self):
        dims = catalog.dimension_map()
        self.assertEqual(list(dims), ["delegate", "describe", "verify", "own"])
        self.assertEqual({d: len(v) for d, v in dims.items()},
                         {"delegate": 3, "describe": 2, "verify": 3, "own": 2})
        self.assertEqual(sorted(n for v in dims.values() for n in v), list(TEN))
        self.assertEqual(dims["delegate"], ["person-protects-sensitive-data", "person-reuses-what-repeats",
                                            "person-splits-and-tracks-delegated-work"])

    def test_five_guided_at_some_point(self):
        guided = {c["name"] for c in catalog.load() if c["guided_steps"]}
        self.assertEqual(guided, {"person-describes-the-request", "person-reviews-before-ai-acts",
                                  "person-tests-before-reuse", "person-reuses-what-repeats",
                                  "person-splits-and-tracks-delegated-work"})


class CitableText(unittest.TestCase):
    def test_cuts_at_calibration(self):
        for c in catalog.load():
            with self.subTest(c["name"]):
                citable = catalog.citable_text(c)
                self.assertIn("**Failure modes:**", citable)
                self.assertNotIn("## Calibration", citable)
                self.assertNotIn("Reference positive", citable)
                self.assertNotIn("## Link to the study", citable)


class Guided(unittest.TestCase):
    def setUp(self):
        self.comps = {c["name"]: c for c in catalog.load()}

    def test_closed_fields_read(self):
        describes = self.comps["person-describes-the-request"]
        self.assertEqual(describes["guided_steps"], (1, 2))
        self.assertEqual(describes["guided_rungs"], "all")
        self.assertEqual(self.comps["person-points-out-the-error"]["guided_steps"], ())
        self.assertEqual(self.comps["person-points-out-the-error"]["guided_rungs"], ())
        with_list = [c for c in self.comps.values() if isinstance(c["guided_rungs"], tuple)
                     and c["guided_rungs"]]
        self.assertTrue(with_list, "some behavior has a list of rungs")

    def test_rule(self):
        describes = self.comps["person-describes-the-request"]
        points_out = self.comps["person-points-out-the-error"]
        listed = next(c for c in self.comps.values() if isinstance(c["guided_rungs"], tuple)
                      and c["guided_rungs"])
        step, rung = listed["guided_steps"][0], listed["guided_rungs"][0]
        rung_outside = next(d for d in range(1, 7) if d not in listed["guided_rungs"])
        step_outside = next((e for e in range(1, 7) if e not in describes["guided_steps"]))
        cases = (
            (points_out, "yes", 2, 3, False, "no guided step in the behavior"),
            (points_out, "unknown", None, None, False, "no guided step, not even on the safe side"),
            (describes, "no", 1, 3, False, "conversation without the BEP"),
            (describes, "unknown", None, None, True, "safe side: BEP unknown"),
            (describes, "yes", None, 3, True, "safe side: yes without a step"),
            (describes, "yes", 1, None, True, "all rungs: the rung does not matter"),
            (describes, "yes", step_outside, 3, False, "step outside the list"),
            (listed, "yes", step, rung, True, "step and rung in the list"),
            (listed, "yes", step, rung_outside, False, "rung outside the list"),
            (listed, "yes", step, None, True, "safe side: no rung, with a list of rungs"),
        )
        for comp, bep, e, d, expected, why in cases:
            with self.subTest(why):
                self.assertIs(catalog.is_guided(comp, bep, e, d), expected)

    def test_bep_outside_the_list_is_an_error(self):
        for bep in ("talvez", None, True):
            with self.subTest(bep), self.assertRaises(ValueError):
                catalog.is_guided(self.comps["person-describes-the-request"], bep, 1, 1)


class FindFolder(unittest.TestCase):
    def test_parameter_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = _copy(Path(tmp))
            self.assertEqual(catalog.find_dir(folder), folder)
            self.assertEqual(len(catalog.load(folder)), 10)
            with self.assertRaises(FileNotFoundError):
                catalog.find_dir(Path(tmp) / "nao-existe")

    def test_sibling_in_the_repository(self):
        self.assertEqual(catalog.find_dir().resolve(), FOLDER.resolve())

    def _package(self, root: Path, with_catalog: bool) -> Path:
        (root / ".claude-plugin").mkdir()
        tools = root / "ferramentas"
        tools.mkdir()
        # D119: the package carries catalog.py, judge_common.py and the validator, side by side; nothing of the conduct judge
        for name in ("catalog.py", "judge_common.py"):
            shutil.copy2(PEOPLE / name, tools / name)
        shutil.copy2(VALIDATOR, tools / "validate_behaviors.py")
        if with_catalog:
            shutil.copytree(FOLDER, root / ".agents" / "people")
        return tools / "catalog.py"

    def test_agents_people_in_the_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = self._package(Path(tmp), with_catalog=True)
            r = subprocess.run([sys.executable, "-I", str(script)], capture_output=True)
            output = r.stdout.decode("utf-8", "replace")
            self.assertEqual(r.returncode, 0, output)
            self.assertEqual(output.count(": ok ("), 10)

    def test_without_any_fails_loudly(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = self._package(Path(tmp), with_catalog=False)
            r = subprocess.run([sys.executable, "-I", str(script)], capture_output=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn("--catalog", r.stdout.decode("utf-8", "replace"))


class TableRows(unittest.TestCase):
    COLUMNS = {"behavior", "catalog_version", "title_pt", "title_en", "dimension", "expected_level",
               "study_pillar", "origin", "context", "guided_steps", "guided_rungs", "evidence_grade",
               "evidence_source", "evidence_type", "log_visibility", "measurement_status", "answer_key", "measured_on"}

    def test_columns_and_values(self):
        rows = {l["behavior"]: l for l in catalog.behavior_catalog_rows()}
        self.assertEqual(set(rows), set(TEN))
        for l in rows.values():
            self.assertEqual(set(l), self.COLUMNS)
            self.assertEqual(l["origin"], "core")
            self.assertTrue(l["title_en"])
            self.assertIsNone(l["measured_on"])
            self.assertIsNone(l["answer_key"])
            self.assertEqual(l["measurement_status"], "calibrating")
            self.assertIsInstance(l["expected_level"], int)
            self.assertIsInstance(l["guided_steps"], str)
            self.assertIsInstance(l["guided_rungs"], str)
            self.assertTrue(l["title_pt"])
        self.assertEqual(rows["person-describes-the-request"]["guided_steps"], "1,2")
        self.assertEqual(rows["person-describes-the-request"]["guided_rungs"], "all")
        self.assertEqual(rows["person-describes-the-request"]["title_pt"], "Explica bem o que quer")
        self.assertEqual(rows["person-points-out-the-error"]["guided_steps"], "")
        self.assertEqual(len({l["catalog_version"] for l in rows.values()}), 1)
        self.assertEqual(rows["person-describes-the-request"]["title_en"], "Explains clearly what they want")


class EnglishTitles(unittest.TestCase):
    """3c: `title_en` comes from `titles.json`, one per behavior. Since the phase 7 review ("only the rules", product
    owner decision), it does not enter the catalog version: changing a title does not ask for a new judgment."""

    def test_one_per_behavior(self):
        self.assertEqual({c["name"]: bool(c["title_en"]) for c in catalog.load()}, {n: True for n in TEN})

    def test_missing_or_extra_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = _copy(Path(tmp))
            path = folder / catalog.TITLES_FILE
            data = json.loads(path.read_text(encoding="utf-8"))
            data["titles"].pop("person-points-out-the-error")
            data["titles"]["person-que-nao-existe"] = {"en": "Nope", "pt": "Não"}
            path.write_bytes(json.dumps(data).encode("utf-8"))
            errors = catalog.validate(folder)
            self.assertTrue(any("falta o título de person-points-out-the-error" in e for e in errors), errors)
            self.assertTrue(any("person-que-nao-existe não é um behavior" in e for e in errors), errors)
            path.unlink()
            self.assertTrue(any("falta o arquivo" in e for e in catalog.validate(folder)))

    def test_not_part_of_the_version(self):
        original = catalog.catalog_version()
        with tempfile.TemporaryDirectory() as tmp:
            folder = _copy(Path(tmp))
            _replace(folder / catalog.TITLES_FILE, "Flags when the AI gets it wrong", "Flags when the AI is wrong")
            _replace(folder / "person-points-out-the-error" / "BEHAVIOR.md", "# Flags when the AI gets it wrong",
                     "# Flags when the AI is wrong")
            _replace(folder / catalog.TITLES_FILE, "Avisa quando a IA erra", "Aponta quando a IA erra")
            self.assertEqual(catalog.catalog_version(folder), original)
            self.assertEqual(catalog.validate(folder), [])
            comp = next(c for c in catalog.load(folder) if c["name"] == "person-points-out-the-error")
            self.assertEqual((comp["title_en"], comp["title_pt"]), ("Flags when the AI is wrong", "Aponta quando a IA erra"))

    def test_en_is_the_behavior_md_title(self):
        """The `# ` heading of each BEHAVIOR.md is the `en` title of `titles.json`; a mismatch is an error."""
        with tempfile.TemporaryDirectory() as tmp:
            folder = _copy(Path(tmp))
            _replace(folder / catalog.TITLES_FILE, "Flags when the AI gets it wrong", "Flags when the AI is wrong")
            errors = catalog.validate(folder)
            self.assertTrue(any("person-points-out-the-error" in e and "`# `" in e for e in errors), errors)
            path = folder / catalog.TITLES_FILE
            data = json.loads(path.read_text(encoding="utf-8"))
            data["titles"]["person-points-out-the-error"] = "Flags when the AI gets it wrong"
            path.write_bytes(json.dumps(data).encode("utf-8"))
            self.assertTrue(any("falta o título de person-points-out-the-error" in e for e in catalog.validate(folder)))


class Version(unittest.TestCase):
    def test_changes_with_the_text_and_not_with_the_line_ending(self):
        original = catalog.catalog_version()
        self.assertRegex(original, r"^[0-9a-f]{12}$")
        with tempfile.TemporaryDirectory() as tmp:
            folder = _copy(Path(tmp))
            self.assertEqual(catalog.catalog_version(folder), original)
            path = folder / "person-points-out-the-error" / "BEHAVIOR.md"
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
            self.assertEqual(catalog.catalog_version(folder), original)
            self.assertEqual(catalog.validate(folder), [])  # the CRLF checkout also validates
            _replace(path, "# Flags when the AI gets it wrong", "# Flags when the AI gets it wrong again")
            self.assertEqual(catalog.catalog_version(folder), original)  # the title is not a rule (phase 7 review)
            _replace(path, "the assistant swaps a number", "the assistant changes a number")
            self.assertNotEqual(catalog.catalog_version(folder), original)

    def test_only_the_rules_change_the_version(self):
        """Phase 7 review ("only the rules", product owner decision): in `CATALOG.md`, only the section of the common
        rules enters the version. Changing the title in the table or a dimension name does not change the version (the
        dashboard trend does not vanish and the job does not judge everything again); changing a rule does."""
        original = catalog.catalog_version()
        with tempfile.TemporaryDirectory() as tmp:
            folder = _copy(Path(tmp))
            cat = folder / "CATALOG.md"
            _replace(cat, "| Flags when the AI gets it wrong |", "| Points out the AI's error |")
            _replace(cat, "| Check |", "| Check another way |")
            self.assertEqual(catalog.catalog_version(folder), original)
            _replace(cat, "5. **A lucky hit is still `false`:**", "5. **A lucky hit becomes `na`:**")
            self.assertNotEqual(catalog.catalog_version(folder), original)

    def test_n2_not_covered_does_not_redo_the_judge(self):
        """N2 of 7a on 3e-r3 (orchestrator decision): `catalog_version` (the pair with `judge_version` that asks for a
        new judgment) does not see the "Not covered" item, which only the classifier reads; changing it only changes
        `discovery_version`. Changing a "Does not violate" item, which the judge sees, changes both. A new "Not covered"
        item does not change the judge's either."""
        with tempfile.TemporaryDirectory() as tmp:
            folder = _copy(Path(tmp))
            judge0, disc0 = catalog.catalog_version(folder), catalog.discovery_version(folder)
            self.assertEqual((judge0, disc0), (catalog.catalog_version(), catalog.discovery_version()))
            self.assertNotEqual(judge0, disc0)
            reviews = folder / "person-reviews-before-ai-acts" / "BEHAVIOR.md"
            _replace(reviews, "The trigger of this behavior is the assistant's action.",
                     "The trigger of this behavior is only the assistant's action.")
            self.assertEqual(catalog.catalog_version(folder), judge0)
            disc1 = catalog.discovery_version(folder)
            self.assertNotEqual(disc1, disc0)
            points_out = folder / "person-points-out-the-error" / "BEHAVIOR.md"
            text = points_out.read_bytes().decode("utf-8").replace("\r\n", "\n")
            points_out.write_bytes((text.replace("\n## Calibration", "- **Not covered:** a subject with no owner.\n\n## Calibration", 1)
                                    ).encode("utf-8"))
            self.assertEqual(catalog.catalog_version(folder), judge0)
            self.assertEqual(catalog.validate(folder), [])
            self.assertNotIn("Not covered", catalog.citable_text(
                next(c for c in catalog.load(folder) if c["name"] == "person-points-out-the-error")))
            _replace(reviews, "- **Does not violate** the read-only action", "- **Does not violate** the action that only reads")
            self.assertNotEqual(catalog.catalog_version(folder), judge0)
            self.assertNotEqual(catalog.discovery_version(folder), disc1)

    def test_p1_cut_is_by_the_item_with_its_continuation(self):
        """P1 of 7a on 3e-r3: the "Not covered" item broken over two lines (the second with two spaces, which validate
        accepts) leaves the judge's text and `catalog_version` entirely, by the same rule the discovery uses to join
        the item."""
        import discovery
        with tempfile.TemporaryDirectory() as tmp:
            folder = _copy(Path(tmp))
            judge0 = catalog.catalog_version(folder)
            reviews = folder / "person-reviews-before-ai-acts" / "BEHAVIOR.md"
            _replace(reviews, " The trigger of this behavior is the assistant's action.",
                     "\n  The trigger of this behavior is the assistant's action.")
            self.assertEqual(catalog.validate(folder), [])
            self.assertEqual(catalog.catalog_version(folder), judge0)
            comp = next(c for c in catalog.load(folder) if c["name"] == "person-reviews-before-ai-acts")
            self.assertNotIn("The trigger of this behavior", catalog.citable_text(comp))
            _, cut = catalog.split_not_covered(reviews.read_bytes().decode("utf-8"))
            item = next(i for i in discovery.from_other_behavior(comp) if i.startswith("Not covered"))
            self.assertEqual(" ".join(l.strip() for l in cut[2:].split("\n")).replace("**", ""), item)
            disc1 = catalog.discovery_version(folder)
            _replace(reviews, "  The trigger of this behavior is the assistant's action.",
                     "  The trigger of this behavior is only the assistant's action.")
            self.assertEqual(catalog.catalog_version(folder), judge0)
            self.assertNotEqual(catalog.discovery_version(folder), disc1)
            # P2: a blank line before the continuation does not end the item, as in the behavior's limits
            _replace(reviews, "\n  The trigger of this behavior is only", "\n\n  The trigger of this behavior is only")
            self.assertEqual(catalog.validate(folder), [])
            judge1 = catalog.catalog_version(folder)  # the blank line stays in the judge's text
            comp = next(c for c in catalog.load(folder) if c["name"] == "person-reviews-before-ai-acts")
            self.assertNotIn("The trigger of this behavior", catalog.citable_text(comp))
            item = next(i for i in discovery.from_other_behavior(comp) if i.startswith("Not covered"))
            self.assertTrue(item.endswith("The trigger of this behavior is only the assistant's action."), item)
            disc2 = catalog.discovery_version(folder)
            _replace(reviews, "  The trigger of this behavior is only", "  The trigger of this behavior is, only,")
            self.assertEqual(catalog.catalog_version(folder), judge1)
            self.assertNotEqual(catalog.discovery_version(folder), disc2)
            self.assertTrue(all(c["discovery_version"] == catalog.discovery_version(folder)
                                for c in catalog.load(folder)))


if __name__ == "__main__":
    unittest.main()
