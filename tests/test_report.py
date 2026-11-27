"""M26, front 1c: the per-conversation report and the portrait (`report.py`). No conversation excerpt (no sequence of
12 or more characters of an event), no name, no `person_id`, no `conversation_id`; "praticou" and "oportunidade",
never the word for failure; the portrait without aggregates; the answer-key mark also on the level (E5); written only
outside git, with `.git` as a folder or a file (E3)."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import FIXTURES, PEOPLE, ROOT
sys.path.insert(0, str(PEOPLE))

import catalog  # noqa: E402
import contract  # noqa: E402
import report  # noqa: E402

CONVERSATION = FIXTURES / "conversation-with-project.jsonl"
NAMES = FIXTURES / "names.json"
SALT = b"sal-de-teste-do-relatorio"
AS_OF = "2026-10-30"
D, C, P = "person-describes-the-request", "person-checks-before-using", "person-protects-sensitive-data"
FAILURE = "falh"


def events() -> list[dict]:
    return [l for l in contract.read_jsonl(CONVERSATION) if l.get("id")]


def consolidated() -> list[dict]:
    """The `person-consolidated/1` lines of a judged conversation of the fixture, with its refs."""
    evs = events()
    pid = contract.person_id("ficticia-relatorio-1", SALT)
    cid = contract.conversation_id("sessao-ficticia-0001", SALT)
    base = {"schema": contract.CONSOLIDATED_SCHEMA, "conversation_id": cid, "person_id": pid}
    conversation = {**base, "type": "conversation", "surface": "code",
                    "source_type": "ready_conversation", "adapter": "file", "bep_context": "yes", "rung": 2,
                    "events": len(evs), "triggered_dimensions": ["describe", "verify"],
                    "judged_at": "2026-10-05T18:00:00Z", "day": "2026-10-05", "catalog_version": "0" * 12,
                    "judge_version": "synthetic-1", "judges": 4, "status": "judged"}

    def oc(behavior, dimension, n, verdict, ref, **k):
        return {**base, "type": "occurrence", "behavior": behavior, "dimension": dimension, "n": n,
                "verdict": verdict, "na_reason": k.get("na_reason"), "clause_id": k.get("clause_id"),
                "ref": ref, "step": k.get("step"), "guided": k.get("guided", False),
                "confirmed": k.get("confirmed", True)}
    return [conversation,
            oc(D, "describe", 1, "false", evs[0]["id"], clause_id="failure-modes:1"),
            oc(D, "describe", 2, "true", evs[2]["id"], step=2, guided=True),
            oc(C, "verify", 1, "true", evs[4]["id"]),
            oc(C, "verify", 2, "na", evs[5]["id"], na_reason="no_trigger"),
            oc(P, "delegate", 1, "false", evs[1]["id"], clause_id="failure-modes:1", confirmed=False)]


def with_measured(not_validated: bool) -> list[dict]:
    """The real catalog, with `checks` turned to `measured` (with or without the validated answer key)."""
    cat = catalog.load()
    for c in cat:
        if c["name"] == C:
            c.update(status="measured", answer_key="not_validated" if not_validated else "validated")
    return cat


def practice() -> list[dict]:
    return [{"schema": "practice/1", "at": "2026-10-05T18:00:00Z", "conversation": "c-local-1", "project": "p-1",
             "behavior": l["behavior"], "dimension": l["dimension"], "verdict": l["verdict"],
             "clause_id": l["clause_id"], "ref": l["ref"], "guided": l["guided"],
             "confirmed": l["confirmed"]} for l in consolidated() if l["type"] == "occurrence"]


class NoExcerpt(unittest.TestCase):
    def assert_no_conversation(self, text: str):
        for ev in events():
            t = ev.get("text") or ""
            for i in range(max(0, len(t) - 11)):
                self.assertNotIn(t[i:i + 12], text, f"excerpt of {ev['id']}")
        for l in consolidated():
            self.assertNotIn(l["person_id"], text)
            self.assertNotIn(l["conversation_id"], text)
        self.assertNotIn("sessao-ficticia", text)
        names = json.loads(NAMES.read_text(encoding="utf-8"))
        for n in (names.get("names") if isinstance(names, dict) else names) or []:
            self.assertNotIn(str(n), text)
        self.assertNotIn(FAILURE, text.lower())

    def test_conversation_report(self):
        text = report.conversation_report(consolidated(), with_measured(True), 3)
        self.assert_no_conversation(text)
        self.assertIn("## Conversa 3", text)
        self.assertIn("oportunidade", text)
        self.assertIn("praticou", text)
        self.assertIn("conduzida pelo BEP", text)
        self.assertIn(report.CALIBRATING, text)
        self.assertIn(report.NOT_VALIDATED, text)

    def test_only_confirmed(self):
        text = report.conversation_report(consolidated(), with_measured(False), 1)
        title_p = next(c["title_pt"] for c in catalog.load() if c["name"] == P)
        self.assertNotIn(title_p, text)
        self.assertNotIn(report.NOT_VALIDATED, text)

    def test_clause_comes_from_the_catalog(self):
        comp = next(c for c in catalog.load() if c["name"] == D)
        text = report.clause(comp, "failure-modes:1")
        self.assertTrue(text.startswith("Asking for new work"))
        self.assertNotIn("Proof:", text)
        self.assertIsNone(report.clause(comp, "failure-modes:9"))
        self.assertIsNone(report.clause(comp, "nao-existe:1"))
        self.assertIn(f"(o ponto do catálogo: {text.rstrip('.')})",
                      report.conversation_report(consolidated(), catalog.load(), 1))

    def test_portrait_in_markdown(self):
        cat = with_measured(True)
        text = report.portrait_markdown(report.portrait(practice(), cat, AS_OF), cat)
        self.assert_no_conversation(text)

    def test_clause_not_found_becomes_the_catalog_point(self):
        """C6 of 7a: without the clause, the person reads "o ponto N do catálogo", never the raw `clause_id`."""
        lines = consolidated()
        lines[1]["clause_id"] = "failure-modes:9"
        text = report.conversation_report(lines, catalog.load(), 1)
        self.assertIn("(o ponto 9 do catálogo)", text)
        cat = catalog.load()
        pr = [{**l, "clause_id": "failure-modes:9"} for l in practice()]
        md = report.portrait_markdown(report.portrait(pr, cat, AS_OF), cat)
        self.assertIn("o ponto 9 do catálogo", md)
        for t in (text, md):
            self.assertNotIn("failure-modes", t)
            self.assertNotIn(FAILURE, t.lower())
        self.assertEqual(report.point(None), "um ponto do catálogo")


class Portrait(unittest.TestCase):
    def test_fields_and_no_aggregate(self):
        r = report.portrait(practice(), with_measured(False), AS_OF)
        self.assertEqual(set(r), {"schema", "window", "catalog_version", "observed_level", "behaviors",
                                  "dimensions", "coverage", "accesses"})
        self.assertEqual(r["schema"], "person-portrait/1")
        text = json.dumps(r)
        for forbidden in ("media", "média", "time", "colega", "ranking", "percentil", "pessoa_id", "nivel_bep"):
            self.assertNotIn(forbidden, text)
        self.assertEqual(r["accesses"], [])

    def test_counts_and_rate_only_for_measured(self):
        r = report.portrait(practice(), with_measured(False), AS_OF)
        by = {b["behavior"]: b for b in r["behaviors"]}
        self.assertEqual((by[C]["practiced"], by[C]["missed"], by[C]["rate"]), (1, 0, 1.0))
        self.assertEqual((by[D]["practiced"], by[D]["missed"], by[D]["guided"]), (0, 1, 1))
        self.assertNotIn("rate", by[D])
        self.assertEqual(by[D]["misses"][0]["clause_id"], "failure-modes:1")
        self.assertEqual(by[P]["missed"], 0)  # the unconfirmed one does not count
        self.assertEqual(set(r["dimensions"]), {"verify"})

    def test_answer_key_mark_on_the_level(self):
        """E5 of 7a: the observed level value carries the mark when there is a provisional `measured`."""
        cat = with_measured(True)
        r = report.portrait(practice(), cat, AS_OF)
        self.assertTrue(r["observed_level"]["answer_key_not_validated"])
        line = next(l for l in report.portrait_markdown(r, cat).splitlines() if l.startswith("**Nível observado:**"))
        self.assertIn(report.NOT_VALIDATED, line)
        r = report.portrait(practice(), with_measured(False), AS_OF)
        self.assertFalse(r["observed_level"]["answer_key_not_validated"])
        self.assertNotIn(report.NOT_VALIDATED, report.portrait_markdown(r, with_measured(False)))

    def test_also_reads_the_table(self):
        table = [{"conversation_id": "c-local-1", "day": "2026-10-05", "behavior": l["behavior"],
                  "verdict": {"true": "practiced", "false": "missed", "na": "na"}[l["verdict"]],
                  "guided": l["guided"], "clause_id": l["clause_id"], "event_ref": l["ref"]}
                 for l in practice() if l["confirmed"]]
        a = report.portrait(practice(), with_measured(False), AS_OF)
        b = report.portrait(table, with_measured(False), AS_OF)
        self.assertEqual(a["behaviors"], b["behaviors"])
        self.assertEqual(a["observed_level"], b["observed_level"])


class Write(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_writes_outside_git_with_lf(self):
        path = report.write("a\r\nb\n", self.folder / "fora" / "r.md")
        self.assertEqual(path.read_bytes(), b"a\nb\n")

    def test_refuses_inside_git_with_a_folder(self):
        (self.folder / "repo" / ".git").mkdir(parents=True)
        with self.assertRaises(ValueError):
            report.write("x", self.folder / "repo" / "sub" / "r.md")
        self.assertFalse((self.folder / "repo" / "sub").exists())

    def test_refuses_inside_a_worktree_with_a_file(self):
        """E3 of 7a: in a worktree, `.git` is a file."""
        (self.folder / "wt").mkdir()
        (self.folder / "wt" / ".git").write_bytes(b"gitdir: ../repo/.git/worktrees/wt\n")
        with self.assertRaises(ValueError):
            report.write("x", self.folder / "wt" / "r.md")

    def test_refuses_in_this_repository(self):
        with self.assertRaises(ValueError):
            report.write("x", ROOT / "do-not-write-here.md")
        self.assertFalse((ROOT / "do-not-write-here.md").exists())


if __name__ == "__main__":
    unittest.main()
