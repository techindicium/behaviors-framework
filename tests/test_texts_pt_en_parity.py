"""The two text files (`platform/people/texts/pt.json` and `en.json`): the same keys, in `texts` and in each section,
and the same value placeholders (`{name}`) in each key. A new key goes into both, translated."""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE
sys.path.insert(0, str(PEOPLE))

import texts  # noqa: E402
from sources import interface  # noqa: E402

PLACEHOLDER = re.compile(r"\{(\w*)\}")


def read(language: str) -> dict:
    return json.loads((PEOPLE / "texts" / f"{language}.json").read_bytes().decode("utf-8"))


def leaves(block: dict, prefix: str = "") -> dict:
    """{path: text} of a block, with the inner blocks (the `dashboard_queries`) opened."""
    out = {}
    for k, v in block.items():
        if isinstance(v, dict):
            out.update(leaves(v, f"{prefix}{k}/"))
        else:
            out[prefix + k] = v
    return out


class TheTwoFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pt, cls.en = read("pt"), read("en")

    def test_schema_and_language(self):
        for language, d in (("pt", self.pt), ("en", self.en)):
            self.assertEqual((d["schema"], d["language"]), ("texts/1", language))

    def test_same_sections(self):
        self.assertEqual(sorted(k for k, v in self.pt.items() if isinstance(v, dict)),
                         sorted(k for k, v in self.en.items() if isinstance(v, dict)))

    def test_same_keys_in_each_section(self):
        for section in (k for k, v in self.pt.items() if isinstance(v, dict)):
            with self.subTest(section=section):
                self.assertEqual(sorted(leaves(self.pt[section])), sorted(leaves(self.en[section])))

    def test_same_value_placeholders(self):
        for section in (k for k, v in self.pt.items() if isinstance(v, dict)):
            pt, en = leaves(self.pt[section]), leaves(self.en[section])
            for key in pt:
                with self.subTest(section=section, key=key):
                    self.assertEqual(sorted(PLACEHOLDER.findall(pt[key])), sorted(PLACEHOLDER.findall(en[key])))

    def test_every_text_is_text_and_none_is_empty(self):
        for section in (k for k, v in self.en.items() if isinstance(v, dict)):
            for key, v in leaves(self.en[section]).items():
                with self.subTest(section=section, key=key):
                    self.assertIsInstance(v, str)
                    self.assertTrue(v.strip() or v == " ", key)

    def test_en_differs_from_pt(self):
        """Sentence texts (two words or more) are not equal to the pt ones, except proper names."""
        equal = [k for k, v in self.pt["texts"].items()
                 if v == self.en["texts"][k] and re.search(r"[a-zà-ú]{3,}\s+[a-zà-ú]{3,}", v)]
        self.assertEqual(equal, [])

    def test_text_comes_out_in_the_requested_language(self):
        self.assertEqual(texts.text("verify.ok", "en"), "Verification: ok.")
        self.assertEqual(texts.text("verify.ok", "pt"), "Verificação: ok.")
        self.assertEqual(texts.text("verify.failed", "en", step=2), "Verification: stopped at step 2.")
        self.assertEqual(texts.section("dashboard", "en")["lang"], "en")

    def test_code_rationale_follows_the_language(self):
        import model_judge as mj
        o = {"judged_by": "rule", "na_reason": "no_trigger", "behavior": "b", "n": 1}
        self.assertEqual(mj._occurrence_texts(o, {}), {"rationale": texts.text("judge.code_rationale.no_trigger")})
        self.assertEqual(mj._occurrence_texts(o, {}, "en"),
                         {"rationale": texts.text("judge.code_rationale.no_trigger", "en")})
        self.assertEqual(mj.CODE_RATIONALE, mj.code_rationale("pt"))


class AdminStep(unittest.TestCase):
    """The admin step of the source that delivers everyone's text accepts the sentence in Portuguese and in English."""

    class Source(interface.Source):
        NAME = "duble"
        TYPE = "telemetry"
        FILTERS_BY_USER = "no"

    def test_accepts_pt_and_en(self):
        for language in ("pt", "en"):
            with self.subTest(language=language):
                sentence = texts.text("sources.admin_step", language)
                interface.enable(self.Source(), {"sources": {"duble": {"admin_step": sentence}}})
        self.assertEqual(interface.ADMIN_STEP, texts.text("sources.admin_step", "pt"))

    def test_refuses_another_sentence(self):
        for sentence in (texts.text("sources.admin_step", "en")[:-1], "", None):
            with self.subTest(sentence=sentence), self.assertRaises(interface.SourceRejected):
                interface.enable(self.Source(), {"sources": {"duble": {"admin_step": sentence}}})


if __name__ == "__main__":
    unittest.main()
