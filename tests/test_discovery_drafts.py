"""The discovery speaks Agent Behavior.

What this proves: the observer receives only the EMPTY template (the blindness remains) and returns `status: candidate`
drafts; a malformed draft does not enter and counts in `rejected_by_format`, without bringing down the other patterns;
the paraphrase checks (mask, terms, copy) apply to the draft's whole text; the skeptic checks and rewrites the draft;
the classifier receives the draft and keeps one consolidated draft per group; the saved draft passes the validator's
candidate mode. A pattern given as fields is still accepted and comes out written in the template. Made-up data only."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE
sys.path.insert(0, str(PEOPLE))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import catalog  # noqa: E402
import discovery as d  # noqa: E402
import test_candidate_draft as fc  # noqa: E402
import test_discovery as base  # noqa: E402

SALT = b"sal-de-teste-do-rascunho"
AT = "2026-11-20T03:00:00Z"


def draft(**replace) -> str:
    """The made-up draft from `test_candidate_draft`, as bad practice with risk `unverified_decision`."""
    return fc.draft(**{"  side: good": "  side: risky",
                       "  risk_type: none": "  risk_type: unverified_decision", **replace})


def pattern(text: str | None = None, ref: str = "E0001", excerpt: str = "mande direto") -> dict:
    return {"draft": draft() if text is None else text, "why": "Um total sem conta passa adiante.",
            "quotes": [{"ref": ref, "literal_excerpt": excerpt}]}


def conversation(seed: str = "rasc", who: int = 1) -> dict:
    return {**base.conversation(seed, who, base.events(*base.UTTERANCES, assistant=("Pronto.",))), "reason": "sample"}


def close(*patterns, decisions=None, terms=()):
    decisions = decisions or [{"decision": "kept", "reason": "ok"} for _ in patterns]
    return d.close_debate(conversation(), {"patterns": list(patterns)}, {"decisions": decisions}, terms, SALT)


class Blindness(unittest.TestCase):
    def test_observer_and_skeptic_receive_only_the_empty_template(self):
        c = conversation()
        for request in (d.observer_request(c["lines"]), d.skeptic_request(c["lines"], [pattern()])):
            self.assertIn(d.empty_template().rstrip("\n"), request)
            for name in base.NAMES:
                self.assertNotIn(name, request)
            for comp in base.CAT:  # not even the intent of a catalog behavior
                self.assertNotIn(comp["description"][:60], request)

    def test_empty_template_is_not_a_behavior(self):
        text = d.empty_template()
        self.assertIn("status: candidate", text)
        self.assertTrue(d.draft_errors(text))  # the `<...>` are still there
        for name in base.NAMES:
            self.assertNotIn(name.removeprefix("person-"), text)

    def test_skeptic_sees_the_draft_without_the_why(self):
        request = d.skeptic_request(conversation()["lines"], [pattern()])
        self.assertIn("name: person-asks-for-the-open-account", request)
        self.assertNotIn("Um total sem conta passa adiante", request)
        self.assertIn("field by field", request)


class Format(unittest.TestCase):
    def test_well_formed_draft_becomes_a_candidate(self):
        cands, counts = close(pattern())
        self.assertEqual((counts["candidates"], counts["rejected_by_format"]), (1, 0))
        (c,) = cands
        self.assertEqual((c["name"], c["side"], c["risk_type"]),
                         ("asks-for-the-open-account", "risky", "unverified_decision"))
        self.assertEqual(c["action"], "adota o total e pede o próximo passo")  # the bad practice is the `false`
        self.assertEqual(c["draft"], draft())
        self.assertEqual((c["evidence"], c["rationale"]), ("mande direto", "Um total sem conta passa adiante."))
        self.assertEqual(d.draft_errors(c["draft"]), [])

    def test_malformed_draft_does_not_enter_nor_bring_down_the_others(self):
        cases = {
            "section": draft(**{"## Limits": "## Boundaries"}),
            "template": draft(**{"a adoção logo depois do total": "<o que no log mostra isso>"}),
            "ref": draft(**{"a adoção logo depois do total": "a adoção no E0002"}),
            "side": draft(**{"  side: risky": "  side: talvez"}),
            "risk": draft(**{"  risk_type: unverified_decision": "  risk_type: outro"}),
            "origin": draft(**{"  origin: discovery": "  origin: catalog"}),
            "status": draft(**{"  status: candidate": "  status: measured"}),
        }
        for case, text in cases.items():
            with self.subTest(case):
                cands, counts = close(pattern(text), pattern())
                self.assertEqual((len(cands), counts["rejected_by_format"]), (1, 1))

    def test_evidence_is_checked_before_format(self):
        _, counts = close(pattern(draft(**{"## Limits": "## Boundaries"}), excerpt="nada disso"))
        self.assertEqual((counts["rejected_by_evidence"], counts["rejected_by_format"]), (1, 0))

    def test_paraphrase_checks_apply_to_the_whole_draft(self):
        terms = d.forbidden_terms(["time-ficticio-2"])
        cases = {
            "rejected_by_copy": {"pede os passos antes de usar o total": "faça o resumo da semana e siga"},
            "rejected_by_data": {"conversa sem cálculo": "conversa com contato@exemplo.invalid"},
            "rejected_by_term": {"a adoção logo depois do total": "a adoção no time ficticio 2"},
        }
        for reason, replace in cases.items():
            with self.subTest(reason):
                cands, counts = close(pattern(draft(**replace)), terms=terms)
                self.assertEqual((cands, counts[reason]), ([], 1))

    def test_text_outside_the_skeleton_does_not_escape(self):
        """Text in an extra `## ` heading or an extra top-level key is refused by the format; and, as defense in depth,
        the checks also read it."""
        terms = d.forbidden_terms(["comercial"])
        phrases = {"term": "Relatorio do time comercial", "data": "Relatorio de contato@exemplo.invalid"}
        for reason, phrase in phrases.items():
            places = {"heading": {"## Calibration": f"## {phrase}\n\n## Calibration"},
                      "top-level key": {"metadata:\n": f'notas: "{phrase}"\nmetadata:\n'}}
            for place, replace in places.items():
                with self.subTest(reason=reason, place=place):
                    text = draft(**replace)
                    self.assertTrue(d.draft_errors(text))
                    self.assertEqual(d.check_pattern(pattern(text), conversation()["lines"], terms), "format")
                    cands, counts = close(pattern(text), terms=terms)
                    self.assertEqual((cands, counts["rejected_by_format"]), ([], 1))
        # defense in depth: with the format out of the way, the checks find the heading's and the key's text
        no_format = mock.patch.object(d, "draft_errors", lambda _t: [])
        with no_format:
            for reason, phrase in phrases.items():
                for replace in ({"## Calibration": f"## {phrase}\n\n## Calibration"},
                                {"metadata:\n": f'notas: "{phrase}"\nmetadata:\n'}):
                    with self.subTest(defense=reason, replace=next(iter(replace))):
                        text = draft(**replace)
                        self.assertTrue(any(phrase in t for t in d.draft_texts(text)))
                        self.assertEqual(d.check_pattern(pattern(text), conversation()["lines"], terms), reason)

    def test_agents_draft_has_only_the_template(self):
        """The catalog's sections and the variations-found section do not come from the agents: the skill and the code
        write them."""
        for section in ("## Variations found", "## Design notes"):
            with self.subTest(section):
                self.assertTrue(d.draft_errors(draft() + f"\n{section}\n\nx\n"))

    def test_closed_list_value_is_not_free_text(self):
        """Only the frontmatter's free text enters the checks: a closed-list value and `TO_CONFIRM` do not."""
        texts = d.draft_texts(draft(**{"  dimension: TO_CONFIRM": "  dimension: verify",
                                       "  study_pillar: TO_CONFIRM": "  study_pillar: conferir o total"}))
        self.assertIn("conferir o total", texts)
        for closed in ("verify", "person", "candidate", "discovery", "risky", "TO_CONFIRM"):
            self.assertNotIn(closed, texts)

    def test_skeptic_rewrites_the_draft(self):
        new = draft(**{"  risk_type: unverified_decision": "  risk_type: none",
                       "  side: risky": "  side: good"})
        cands, _ = close(pattern(), decisions=[{"decision": "rewritten", "reason": "o parece mudou",
                                                "pattern": pattern(new)}])
        self.assertEqual((cands[0]["side"], cands[0]["risk_type"], cands[0]["draft"]),
                         ("good", "none", new))
        self.assertEqual(d.skeptic_errors(json.dumps({"decisions": [{"decision": "rewritten", "reason": "m",
                                                                     "pattern": {"draft": ""}}]}), 1)[:1],
                         ["decision 1: `quotes` missing"])

    def test_observer_answer_format(self):
        self.assertEqual(d.observer_errors(json.dumps({"patterns": [pattern()]})), [])
        for bad in ({"draft": 3, "quotes": [{"ref": "E0001", "literal_excerpt": "x"}]},
                    {"draft": draft(), "quotes": []}, {"draft": draft()}):
            with self.subTest(bad=str(bad)[:40]):
                self.assertTrue(d.observer_errors(json.dumps({"patterns": [bad]})))


class FieldsFormat(unittest.TestCase):
    """A pattern given as paraphrase fields comes out written in the template, already well formed."""

    def test_fields_become_a_well_formed_draft(self):
        p = base.pattern()
        text = d.draft_from_fields(p)
        self.assertEqual(d.draft_errors(text), [])
        fields = d.draft_fields(text)
        self.assertEqual({k: fields[k] for k in ("name", "intent", "action", "situation", "side", "risk_type")},
                         {k: p[k] for k in ("name", "intent", "action", "situation", "side", "risk_type")})
        self.assertIn("Proof:", fields["mode"])

    def test_mode_without_proof_gets_an_open_proof(self):
        text = d.draft_from_fields(base.pattern(mode="Segue sem ler."))
        self.assertEqual(d.draft_errors(text), [])
        self.assertIn("Segue sem ler. Proof: TO_CONFIRM", text)

    def test_fields_candidate_carries_the_draft(self):
        cands, _ = close(base.pattern())
        self.assertEqual(cands[0]["draft"], d.draft_from_fields(base.pattern()))


class Classifier(unittest.TestCase):
    def test_request_carries_the_candidates_and_the_groups_drafts(self):
        state = d.new_state()
        state["new_behaviors"]["g-1"] = base.group()
        cand, = close(pattern())[0]
        request = d.classifier_request(cand, base.CAT, d.similar(cand, state))
        self.assertIn(draft().rstrip(), request.split("## The candidate (the draft)")[1])
        (g,) = json.loads(request.split("## The similar groups\n\n")[1])
        self.assertEqual(d.draft_errors(g["draft"]), [])  # a group without a draft comes out written in the template
        self.assertIn(base.NAMES[0], request)

    def test_consolidated_draft_in_the_answer(self):
        ok = {"class": "duplicate_of", "target": "g-1", "reason": "O mesmo ato.", "draft": draft()}
        self.assertEqual(d.classifier_errors(json.dumps(ok), ["g-1"], ()), [])
        self.assertEqual(d.classifier_errors(json.dumps({**ok, "draft": None}), ["g-1"], ()), [])
        self.assertTrue(d.classifier_errors(json.dumps({**ok, "draft": ""}), ["g-1"], ()))

    def test_consolidate_draft(self):
        cand, = close(pattern())[0]
        state = d.new_state()
        gid = d.apply_classification(state, cand, {"class": "new", "target": None}, SALT, AT)["new_behavior_id"]
        self.assertEqual(state["new_behaviors"][gid]["draft"], draft())
        better = draft(**{"conversa sem cálculo": "conversa sem cálculo nem total"})
        refused = {
            "name": draft(**{f"name: {fc.NAME}": "name: person-outro-nome"}),
            "risk": draft(**{"  risk_type: unverified_decision": "  risk_type: credential"}),
            "data": draft(**{"conversa sem cálculo": "conversa com contato@exemplo.invalid"}),
            "term": draft(**{"conversa sem cálculo": "conversa do time ficticio 2"}),
            "format": draft(**{"## Limits": "## Boundaries"}),
            # text in an extra heading or an extra top-level key
            "term in heading": draft(**{"## Calibration": "## Relatorio do time comercial\n\n## Calibration"}),
            "data in heading": draft(**{"## Calibration": "## Para contato@exemplo.invalid\n\n## Calibration"}),
            "term in top-level key": draft(**{"metadata:\n": 'notas: "Relatorio do time comercial"\nmetadata:\n'}),
            "data in top-level key": draft(**{"metadata:\n": 'notas: "contato@exemplo.invalid"\nmetadata:\n'}),
        }
        terms = d.forbidden_terms(["time-ficticio-2", "comercial"])
        for case, text in refused.items():
            with self.subTest(case):
                self.assertFalse(d.consolidate_draft(state, gid, text, terms))
                self.assertEqual(state["new_behaviors"][gid]["draft"], draft())
        with mock.patch.object(d, "draft_errors", lambda _t: []):  # defense in depth, with the format out of the way
            for case in ("term in heading", "data in heading", "term in top-level key", "data in top-level key"):
                with self.subTest(defense=case):
                    self.assertFalse(d.consolidate_draft(state, gid, refused[case], terms))
                    self.assertEqual(state["new_behaviors"][gid]["draft"], draft())
        self.assertTrue(d.consolidate_draft(state, gid, better))
        self.assertEqual(state["new_behaviors"][gid]["draft"], better)


class EndToEnd(unittest.TestCase):
    """A run in manual mode, with drafts: two of the same pattern become one group, with the consolidated draft, and the
    saved draft passes the validator's candidate mode. The catalog does not change."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        yes = base.seeds(True, 2, "rasc")
        self.conversations = [base.conversation(s, i + 1, base.events(*base.UTTERANCES, assistant=("Pronto.",)))
                              for i, s in enumerate(yes)]
        self.better = draft(**{"conversa sem cálculo": "conversa sem cálculo nem total"})

    def answer(self, stage: str, request: str) -> str:
        if stage == "observer":
            return json.dumps({"patterns": [pattern(), pattern(draft(**{"## Limits": "## Boundaries"}))]})
        if stage == "skeptic":
            return json.dumps({"decisions": [{"decision": "kept", "reason": "passa"}] * 2})
        if stage == "classifier":
            return json.dumps({"class": "new", "target": None, "reason": "Nada da lista cobre o ato."})
        listing = json.loads(request.split("## The similar groups\n\n")[1])
        return json.dumps({"class": "duplicate_of", "target": listing[0]["new_behavior_id"], "reason": "O mesmo ato.",
                           "draft": self.better})

    def test_run_with_drafts(self):
        version = catalog.catalog_version()
        restricted = self.tmp / "restrito"
        run_dir, state_file = d.run_dir(restricted, AT), d.state_file(restricted)
        judged = {c["conversation_id"] for c in self.conversations}
        d.prepare_observer(run_dir, self.conversations, judged)
        for stage in d.STAGES:
            if stage == "skeptic":
                d.prepare_skeptic(run_dir, self.conversations)
            elif stage == "classifier":
                counts = d.prepare_classifier(run_dir, self.conversations, base.CAT, d.read_state(state_file), (), SALT)
                self.assertEqual((counts["candidates"], counts["rejected_by_format"]), (2, 2))
            elif stage == "merge":
                d.prepare_merge(run_dir)
            for line in (run_dir / f"requests-{stage}.txt").read_bytes().decode("utf-8").splitlines():
                path = Path(line.split("\t")[1])
                d.write_answer(run_dir, stage, path.stem, self.answer(stage, path.read_bytes().decode("utf-8")))
        destination = base.Destination([(c["person_id"], None) for c in self.conversations])
        r = d.consolidate(run_dir, destination, state_file, SALT, base.NAMES, None, AT)
        self.assertEqual((r["merged_in_run"], r["drafts_consolidated"], r["drafts_consolidated_rejected"]),
                         (1, 1, 0))
        state = d.read_state(state_file)
        (gid,) = state["new_behaviors"]
        self.assertEqual(state["new_behaviors"][gid]["draft"], self.better)
        file = d.write_draft(restricted, state, gid)
        text = file.read_bytes().decode("utf-8")
        self.assertEqual(catalog.candidate_errors(text), [])
        self.assertIn("## Variations found", text)
        self.assertEqual(catalog.catalog_version(), version)


if __name__ == "__main__":
    unittest.main()
