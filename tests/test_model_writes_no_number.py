"""The model never writes a number in a table: every number comes from code.

The load runs twice in `api` mode, through the configured adapter with a stub transport (no network): once with
plain answers, once with the same answers where every free-text field the model writes (the judge's `finding`; the
observer's intent, trigger, action, situation, why and mode; the skeptic's and the classifier's `reason`) carries
absurd numbers. Every numeric value of every table must come out the same, while the texts do change (the poison went
through). A number the model adds as a field of its own is refused by the format check, and nothing of it is loaded.
Made-up data only.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
import test_discovery as td  # the blind discovery agents' answers
from test_job import FIVE_PEOPLE, Base, Roster, person, session
from test_job_discovery import Base as DiscoveryBase
from test_job_judge import API, ENV_VAR, MODEL, TOKEN, FullSource, judgment

import catalog  # noqa: E402
from adapters import model_anthropic  # noqa: E402
from adapters import sqlite  # noqa: E402

LOAD_CATALOG = catalog.load

POISON = " 987654321 pessoas, 99,9% praticam, 0.42, -17, 1e9, 3/3 people, 100% rate"
NUMBER_FIELDS = {"practice_rate": 99.9, "practice_frequency": 88.8, "count": 987654321, "people": 42, "n": 7}
OBSERVER_TEXT = ("intent", "trigger", "action", "situation", "why", "mode")


def poison_text(kind: str, obj: dict, kinds=("judgments", "patterns", "decisions", "class")) -> dict:
    """The answer with the absurd numbers in each free-text field the model writes (only in the `kinds` answers)."""
    if kind not in kinds:
        return obj
    if kind == "judgments":
        for item in obj["judgments"]:
            item["finding"] += POISON
    elif kind == "patterns":
        for p in obj["patterns"]:
            for f in OBSERVER_TEXT:
                p[f] += POISON
    elif kind == "decisions":
        for dec in obj["decisions"]:
            dec["reason"] += POISON
    else:
        obj["reason"] = (obj.get("reason") or "") + POISON
    return obj


def poison_reasons(kind: str, obj: dict) -> dict:
    """Only the skeptic's and the classifier's `reason`: the observer's text has a check of its own."""
    return poison_text(kind, obj, ("decisions", "class"))


def practiced(request: str) -> dict:
    """The judge's answer with every behavior practiced (`true`), quoting the first event: the company tables get
    rates, not only suppressed cells."""
    j = judgment(request)
    for item in j["judgments"]:
        for oc in item["occurrences"]:
            oc.update({"verdict": "true", "na_reason": None})
    return j


def add_number_fields(kind: str, obj: dict) -> dict:
    """The answer with numbers as fields of their own, at the top and in each item."""
    obj.update(NUMBER_FIELDS)
    for key in ("judgments", "patterns", "decisions"):
        for item in obj.get(key, []):
            item.update(NUMBER_FIELDS)
    return obj


def stub_http(change=None):
    """The adapter's HTTP call, answering each request by its stage (read from the output schema)."""
    def http(url, headers, body):
        request = json.loads(body.decode("utf-8"))
        schema = request["output_config"]["format"]["schema"]
        kind = next(c for c in ("judgments", "patterns", "decisions", "class") if c in schema["properties"])
        text_in = request["messages"][0]["content"]
        if kind == "judgments":
            obj = practiced(text_in)
        else:
            stage = {"patterns": "observer", "decisions": "skeptic", "class": "classifier"}[kind]
            obj = json.loads(td.EndToEnd.answer(stage, text_in))
        if change is not None:
            obj = change(kind, obj)
        return 200, json.dumps({"model": MODEL, "stop_reason": "end_turn",
                                "content": [{"type": "text", "text": json.dumps(obj, ensure_ascii=False)}],
                                "usage": {"input_tokens": 1000, "output_tokens": 100}}).encode("utf-8")
    return http


def snapshot(db_file: Path) -> tuple[dict, dict]:
    """({table: sorted rows of (column, number)}, {table: sorted rows of (column, text)}) of every table."""
    numbers, texts = {}, {}
    c = sqlite3.connect(str(db_file))
    try:
        tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
        for t in tables:
            cur = c.execute(f'SELECT * FROM "{t}"')
            cols = [x[0] for x in cur.description]
            rows = cur.fetchall()
            numbers[t] = sorted(repr([(k, v) for k, v in zip(cols, r) if not isinstance(v, str)]) for r in rows)
            texts[t] = sorted(repr([(k, v) for k, v in zip(cols, r) if isinstance(v, str)]) for r in rows)
    finally:
        c.close()
    return numbers, texts


class Credential:
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {ENV_VAR: TOKEN})
        env.start()
        self.addCleanup(env.stop)


def measured_catalog(*a, **k) -> list[dict]:
    """The catalog with every behavior `measured` (in memory): a behavior in calibration publishes no number."""
    return [{**c, "status": "measured"} for c in LOAD_CATALOG(*a, **k)]


class TheJudge(Credential, Base):
    """Five people, collected and judged in the load, with the catalog measured: the company tables have rates."""

    def load(self, name: str, change=None) -> tuple[dict, dict]:
        self.db_file, self.restricted = self.folder / f"{name}.db", self.folder / name
        f = FullSource([session(i, p) for i, p in enumerate(FIVE_PEOPLE)])
        with mock.patch.object(model_anthropic, "_send_urllib", stub_http(change)), \
                mock.patch.object(catalog, "load", measured_catalog):
            self.r = self.run_job(roster=Roster(*(person(p) for p in FIVE_PEOPLE)), sources=[f],
                                  config={"model": API})
        return snapshot(self.db_file)

    def test_numbers_in_the_judge_s_text_do_not_reach_a_table(self):
        plain_numbers, plain_texts = self.load("plain")
        self.assertEqual(self.r["judge"]["consolidated"], 5)
        practice = self.query("SELECT COUNT(*) FROM company_behavior_practice WHERE practice_rate IS NOT NULL "
                              "AND practice_frequency IS NOT NULL")[0][0]
        self.assertGreater(practice, 0, "the plain load must publish the rate and the frequency, or the comparison "
                                        "proves nothing")
        poisoned_numbers, poisoned_texts = self.load("poisoned", poison_text)
        self.assertEqual(self.r["judge"]["consolidated"], 5)
        self.assertEqual(poisoned_numbers, plain_numbers)
        self.assertNotEqual(poisoned_texts, plain_texts, "the poisoned rationale must have gone through")

    def test_a_number_as_a_field_of_its_own_is_refused(self):
        self.load("fields", add_number_fields)
        self.assertEqual((self.r["judge"]["consolidated"], self.r["judge"]["rejected"]), (0, 5))
        self.assertEqual(self.query("SELECT COUNT(*) FROM judged_conversation")[0][0], 0)


class TheDiscovery(Credential, DiscoveryBase):
    """The discovery's four steps run in the load; its tables have the counts of the new behaviors."""

    def setUp(self):
        super().setUp()
        self.pristine = self.folder / "pristine"
        shutil.copytree(self.restricted, self.pristine)

    def destination(self):
        return sqlite.Adapter({"file": self.db_file, "free_text": "no"})

    def load(self, name: str, change=None) -> tuple[dict, dict]:
        self.db_file, self.restricted = self.folder / f"{name}.db", self.folder / name
        shutil.copytree(self.pristine, self.restricted)
        with mock.patch.object(model_anthropic, "_send_urllib", stub_http(change)):
            self.r = self.run_job(config={"model": API})
        return snapshot(self.db_file)

    def new_behaviors(self) -> int:
        c = sqlite3.connect(str(self.db_file))
        try:
            return c.execute("SELECT COUNT(*) FROM new_behavior").fetchone()[0]
        finally:
            c.close()

    def plain(self) -> tuple[dict, dict]:
        numbers, texts = self.load("plain")
        self.assertEqual(self.r["discovery"]["step"], "consolidated")
        self.assertGreater(self.new_behaviors(), 0, "the plain load must publish a new behavior")
        return numbers, texts

    def test_numbers_in_the_reasons_do_not_reach_a_table(self):
        """The reasons pass the format check (the same classes come out) and change no number."""
        plain_numbers, _ = self.plain()
        plain = self.r["discovery"]["consolidated"]
        poisoned_numbers, _ = self.load("poisoned", poison_reasons)
        poisoned = self.r["discovery"]["consolidated"]
        self.assertEqual(self.r["discovery"]["step"], "consolidated")
        self.assertEqual((poisoned["classes"], poisoned["skeptic_out_of_format"], poisoned["unclassified"]),
                         (plain["classes"], 0, 0))
        self.assertEqual(poisoned_numbers, plain_numbers)

    def test_numbers_in_the_observer_s_text_are_refused(self):
        """The observer's paraphrase goes through the mask: a text with numbers is refused as data, whole, and no
        number comes of it."""
        self.plain()
        poisoned_numbers, _ = self.load("poisoned", poison_text)
        c = self.r["discovery"]["consolidated"]
        self.assertEqual((c["rejected_by_data"], c["candidates"]), (c["patterns"], 0))
        self.assertGreater(c["patterns"], 0)
        self.assertEqual(self.new_behaviors(), 0)
        self.assertEqual(poisoned_numbers["new_behavior_variation"], [])

    def test_a_number_as_a_field_of_its_own_changes_no_number(self):
        """The discovery reads only the fields it knows: a number in a field of its own is left out."""
        plain_numbers, _ = self.plain()
        numbers, _ = self.load("fields", add_number_fields)
        self.assertEqual(numbers, plain_numbers)


if __name__ == "__main__":
    unittest.main()
