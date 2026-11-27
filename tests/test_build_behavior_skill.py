"""The `build-behavior` skill.

What this proves: the skill file is well formed (its YAML header parses; every path it says to read or change exists);
and the path it describes, on a copy of the catalog: the candidate draft stays out of judging; taken to `calibrating`,
with the whole `metadata` and the titles (`en`, the BEHAVIOR.md's `# `, and `pt`), it enters, and the catalog version
changes (the judge judges again). Without the titles, the catalog does not load. Made-up data only."""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE, ROOT

SKILL = ROOT / "skills" / "build-behavior"
sys.path.insert(0, str(PEOPLE))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "references" / "agent-behavior" / "validator"))

import catalog  # noqa: E402
import test_candidate_draft as fc  # noqa: E402
import validate_behaviors as vb  # noqa: E402

TOOL_NAMES = re.compile(r"Databricks|Airflow|Jira|Atlassian|GitHub|GitLab|Snowflake|BigQuery|Redshift|Spark|"
                        r"Unity Catalog|Langfuse", re.I)

# what step 4 of the skill does to the draft's metadata: everything filled in, without the candidate's fields
FILLED_IN = {
    "  layer: TO_CONFIRM": "  layer: principle",
    "  expected_level: TO_CONFIRM": "  expected_level: 2",
    "  dimension: TO_CONFIRM": "  dimension: verify",
    "  guided_steps: TO_CONFIRM": "  guided_steps: none",
    "  guided_rungs: TO_CONFIRM": "  guided_rungs: none",
    "  study_pillar: TO_CONFIRM": "  study_pillar: verificacao",
    "  evidence_grade: TO_CONFIRM": "  evidence_grade: emerging",
    "  evidence_source: TO_CONFIRM": "  evidence_source: none",
    "  evidence_type: TO_CONFIRM": "  evidence_type: prescription",
    "  log_visibility: TO_CONFIRM": "  log_visibility: partial",
    "  status: candidate\n": "  status: calibrating\n",
    "  origin: discovery\n": "",
    "  side: good\n": "",
    "  risk_type: none\n": "",
    "\nTO_CONFIRM\n": "\nPositivo construído: pede os passos antes de usar o total. Negativo construído: adota o total.\n",
}


class SkillFile(unittest.TestCase):
    def setUp(self):
        self.text = (SKILL / "SKILL.md").read_bytes().decode("utf-8")

    def test_header_parses_as_yaml(self):
        m = vb.FRONTMATTER.match(self.text)
        fm = vb.read_yaml(m.group(1))
        self.assertEqual(fm["name"], "build-behavior")
        self.assertTrue(isinstance(fm["description"], str) and 50 < len(fm["description"]) <= 1024)
        for line in m.group(1).splitlines():
            _, _, value = line.partition(": ")
            self.assertTrue(value.startswith('"') or ": " not in value, line)

    def test_every_cited_path_exists(self):
        paths = set(re.findall(r"`((?:references|platform|tests|meter)/[^`<>\s]+)`", self.text))
        self.assertGreaterEqual(len(paths), 10)
        for c in sorted(paths):
            with self.subTest(c):
                self.assertTrue((ROOT / c).exists(), c)
        for ref in ("agent-behavior-specification.md", "deciding-what-to-save.md", "calibrating-with-trajectories.md"):
            self.assertTrue((ROOT / "references/agent-behavior/especificacao/writing-agent-behavior/references"
                             / ref).is_file(), ref)
            self.assertIn(ref, self.text)

    def test_steps_in_order_and_rules_present(self):
        for rule in ("entry-filters.md", "--candidate", "calibrating", "titles.json", "CATALOG.md",
                     "catalog_version", "never from a real conversation", "catalog owner"):
            self.assertIn(rule, self.text)
        positions = [self.text.index(f"## {n}. ") for n in range(1, 8)]
        self.assertEqual(positions, sorted(positions))
        self.assertIsNone(TOOL_NAMES.search(self.text))


class CandidateToCatalogPath(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp()) / "catalog"
        shutil.copytree(catalog.find_dir(), self.folder)
        self.addCleanup(shutil.rmtree, self.folder.parent, True)
        self.version = catalog.catalog_version(self.folder)
        self.n = len(catalog.load(self.folder))

    def _write(self, text: str) -> None:
        (self.folder / fc.NAME).mkdir(exist_ok=True)
        (self.folder / fc.NAME / "BEHAVIOR.md").write_bytes(text.encode("utf-8"))

    def _add_titles(self) -> None:
        file = self.folder / catalog.TITLES_FILE
        data = json.loads(file.read_bytes().decode("utf-8"))
        data["titles"][fc.NAME] = {"en": "Asks for the worked calculation", "pt": "Pede a conta aberta"}
        file.write_bytes(json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"))

    def test_candidate_promoted_into_the_catalog(self):
        self._write(fc.draft())
        self.assertEqual((catalog.validate(self.folder), len(catalog.load(self.folder))), ([], self.n))
        text = fc.draft(**FILLED_IN)
        self.assertEqual([c for c, _ in vb.validate_text(text, fc.NAME)], [])
        self._write(text)
        self.assertTrue(any("titles" in e for e in catalog.validate(self.folder)))  # without the title, it does not load
        self._add_titles()
        self.assertEqual(catalog.validate(self.folder), [])
        comps = catalog.load(self.folder)
        self.assertEqual(len(comps), self.n + 1)
        new = next(c for c in comps if c["name"] == fc.NAME)
        self.assertEqual(new["status"], "calibrating")
        self.assertNotEqual(catalog.catalog_version(self.folder), self.version)  # the judge judges again

    def test_candidate_field_rejected_in_the_catalog(self):
        leftover = dict(FILLED_IN)
        del leftover["  risk_type: none\n"]
        self._write(fc.draft(**leftover))
        self._add_titles()
        self.assertTrue(any("risk_type" in e for e in catalog.validate(self.folder)))

    def test_variations_found_rejected_in_the_catalog(self):
        """Variations are paraphrases of real conversations. The draft has them; the promoted behavior, outside
        candidate mode, is refused with them (by the validator and the catalog), without their text in the message."""
        variations = "\n## Variations found\n\n- a pessoa pediu o total da empresa-ficticia antes de mandar.\n"
        text = fc.draft(**FILLED_IN) + variations
        codes = [c for c, _ in vb.validate_text(text, fc.NAME)]
        self.assertEqual(codes, ["variations-outside-draft"])
        self._write(text)
        self._add_titles()
        errors = catalog.validate(self.folder)
        self.assertTrue(any("variations-outside-draft" in e for e in errors), errors)
        self.assertFalse(any("empresa-ficticia" in e for e in errors))
        # the draft with the variations is still accepted in candidate mode
        self.assertNotIn("variations-outside-draft",
                         [c for c, _ in vb.validate_text(fc.draft() + variations, fc.NAME, candidate=True)])


if __name__ == "__main__":
    unittest.main()
