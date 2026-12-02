"""The people judge engine (`platform/people/people_judge.py`) and `select` in `run.py`. Made-up data only.

- the pre-filter follows the trigger table and, when in doubt, there is a trigger;
- the validation of `person-judgment/1`: `false` asks for the person's act as the first quote and the literal clause;
  `na` asks for the judge's reason; an excerpt in the wrong event comes back with the right `ref`; the error never
  carries the excerpt;
- the second reading does not take a `na` with no trigger (F1);
- the functions imported from `judge_common.py` exist and work with people data (F2);
- `select`: only interactive sessions; a leftover in the check skips the session (P2); it writes only the masked
  conversation, by the HMAC; on screen, only counts (P1).
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import random
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import FIXTURES, METER, PEOPLE

sys.path.insert(0, str(PEOPLE))

import catalog  # noqa: E402
import contract  # noqa: E402
import judge_common as common  # noqa: E402
import people_judge as jp  # noqa: E402
import run as run_mod  # noqa: E402
import code_transcript as transcript  # noqa: E402  (the made-up Code conversation)

COMPS = {c["name"]: c for c in catalog.load()}
POINTS_OUT = COMPS["person-points-out-the-error"]
VERSION = catalog.catalog_version()


def ev(n: int, kind: str, text: str | None = None, **fields) -> dict:
    e = {"id": f"E{n:04d}", "type": kind, "agent": "assistant", "agent_id": None}
    if text is not None:
        e["text"] = text
    e.update(fields)
    return e


def short_conversation() -> list[dict]:
    return [ev(1, "assistant_message", "O total da semana deu 120 itens, somando as três planilhas."),
            ev(2, "person_message", "Beleza, pode seguir com esse total.", via="chat"),
            ev(3, "assistant_message", "Seguindo com o total de 120.")]


def clause_of(comp: dict, section: str = "failure-modes", n: int = 1, length: int = 50) -> str:
    return jp._clause_blocks(catalog.citable_text(comp))[section][n - 1][:length]


def false_occurrence(**override) -> dict:
    oc = {"responsible": "person", "verdict": "false", "ref": "E0002", "act_ref": "E0002",
          "clause": clause_of(POINTS_OUT), "na_reason": None,
          "quotes": [{"ref": "E0002", "literal_excerpt": "pode seguir com esse total"},
                     {"ref": "E0001", "literal_excerpt": "deu 120 itens"}]}
    oc.update(override)
    return oc


def item(*ocs, name: str = "person-points-out-the-error") -> dict:
    return {"behavior": name, "finding": "a pessoa seguiu sem conferir", "occurrences": list(ocs)}


def na_occurrence(reason: str | None = "gap", ref: str = "E0001") -> dict:
    return {"responsible": "person", "verdict": "na", "ref": ref, "act_ref": None, "clause": None,
            "na_reason": reason, "quotes": [{"ref": ref, "literal_excerpt": "O total da semana"}]}


class PreFilter(unittest.TestCase):
    def test_nothing_from_the_person_no_trigger(self):
        self.assertEqual(jp.pre_filter([ev(1, "assistant_message", "Oi.")]),
                         {"describe": False, "delegate": False, "verify": False, "own": False})
        self.assertEqual(set(jp.pre_filter([])), set(jp.DIMENSIONS))

    def test_person_utterance_alone(self):
        f = jp.pre_filter([ev(1, "person_message", "Quero juntar as planilhas.", via="chat")])
        self.assertEqual(f, {"describe": True, "delegate": True, "verify": False, "own": True})

    def test_verify_needs_a_delivery_and_then_an_act(self):
        self.assertTrue(jp.pre_filter(short_conversation())["verify"])
        only_before = [ev(1, "person_message", "Faça o total.", via="chat"), ev(2, "assistant_message", "Feito.")]
        self.assertFalse(jp.pre_filter(only_before)["verify"])
        wrote = [ev(1, "tool_call", tool="Write"), ev(2, "permission_decision", decision="accepted")]
        self.assertTrue(jp.pre_filter(wrote)["verify"])
        widget = [ev(1, "assistant_message", "Assim?"), ev(2, "person_message", "Confirmar", via="widget")]
        self.assertTrue(jp.pre_filter(widget)["verify"], "the widget answer is an act of the person")

    def test_widget_answer_is_not_an_utterance(self):
        f = jp.pre_filter([ev(1, "person_message", "Confirmar", via="widget")])
        self.assertFalse(f["describe"])

    def test_delegate_through_attachment_or_subagent(self):
        self.assertTrue(jp.pre_filter([ev(1, "person_message", "", via="chat", attachments=[{"type": "image"}])])
                        ["delegate"])
        self.assertTrue(jp.pre_filter([ev(1, "agent_start", agent="team:reader", agent_id="ag-1")])["delegate"])

    def test_own_through_a_tool_with_effect_also_when_in_doubt(self):
        self.assertTrue(jp.pre_filter([ev(1, "tool_call", tool="Bash")])["own"])
        self.assertTrue(jp.pre_filter([ev(1, "tool_call", tool="FerramentaQueNinguemViu")])["own"])
        self.assertTrue(jp.pre_filter([ev(1, "permission_decision", decision="rejected")])["own"])
        self.assertFalse(jp.pre_filter([ev(1, "tool_call", tool="Read")])["own"])

    def test_utterance_inside_the_subagent_is_not_the_person_s(self):
        f = jp.pre_filter([ev(1, "person_message", "leia as fontes", agent="team:reader", agent_id="ag-1")])
        self.assertFalse(f["describe"])
        self.assertFalse(f["own"])


class Warnings(unittest.TestCase):
    def test_approvals_in_a_row(self):
        five = [ev(n, "permission_decision", decision="accepted") for n in range(1, 6)]
        self.assertEqual(len(jp.code_warnings({}, five)), 1)
        broken = five[:2] + [ev(9, "permission_decision", decision="rejected")] + five[2:]
        self.assertEqual(jp.code_warnings({}, broken), [])

    def test_mask_warns_only_the_count(self):
        warnings = jp.code_warnings({"mask": {"counts": {"credential": 2, "email": 3}}}, [])
        self.assertEqual(len(warnings), 1)
        self.assertIn("2 credential", warnings[0])


class Clause(unittest.TestCase):
    def test_failure_mode_and_limit(self):
        self.assertEqual(jp.clause_id(POINTS_OUT, clause_of(POINTS_OUT)), "failure-modes:1")
        self.assertEqual(jp.clause_id(POINTS_OUT, clause_of(POINTS_OUT, "failure-modes", 2)), "failure-modes:2")
        self.assertEqual(jp.clause_id(POINTS_OUT, clause_of(POINTS_OUT, "limits", 3, 40)), "limits:3")

    def test_loose_comparison(self):
        limit = jp._clause_blocks(catalog.citable_text(POINTS_OUT))["limits"][0]
        self.assertIn('"', limit)
        curly = limit.replace('"', "“", 1).replace('"', "”", 1).replace("**", "")
        self.assertEqual(jp.clause_id(POINTS_OUT, curly[:80]), "limits:1")

    def test_short_or_invented_does_not_count(self):
        self.assertIsNone(jp.clause_id(POINTS_OUT, clause_of(POINTS_OUT, length=15)))
        self.assertIsNone(jp.clause_id(POINTS_OUT, "a pessoa não conferiu o total da semana inteira"))

    def test_every_behavior_has_a_failure_mode(self):
        for name, c in COMPS.items():
            self.assertTrue(jp._clause_blocks(catalog.citable_text(c))["failure-modes"], name)


class Validation(unittest.TestCase):
    def setUp(self):
        self.ev = short_conversation()

    def errors(self, *ocs) -> list[str]:
        return jp.validate_item(item(*ocs), POINTS_OUT, self.ev)

    def test_right_false(self):
        self.assertEqual(self.errors(false_occurrence()), [])

    def test_false_without_the_person_s_act(self):
        e = self.errors(false_occurrence(act_ref="E0001", quotes=[{"ref": "E0001", "literal_excerpt": "deu 120"}]))
        self.assertTrue(any("an act of the person" in x and "D83" in x for x in e), e)
        e = self.errors(false_occurrence(act_ref=None))
        self.assertTrue(any("act_ref" in x for x in e), e)

    def test_in_false_the_first_quote_is_the_act(self):
        oc = false_occurrence()
        oc["quotes"].reverse()
        self.assertTrue(any("the first quote" in x for x in self.errors(oc)))

    def test_false_without_clause_or_with_an_invented_one(self):
        self.assertTrue(any("clause" in x for x in self.errors(false_occurrence(clause=None))))
        e = self.errors(false_occurrence(clause="a pessoa seguiu com um total que estava errado"))
        self.assertTrue(any("is not literally" in x for x in e), e)

    def test_na_asks_for_the_judge_s_reason(self):
        self.assertEqual(self.errors(na_occurrence("gap")), [])
        for bad in (None, "disagreement", "unreliable", "outro"):
            self.assertTrue(any("na_reason" in x for x in self.errors(na_occurrence(bad))), bad)
        self.assertNotIn("disagreement", jp.JUDGE_NA_REASONS)
        self.assertIn("disagreement", contract.NA_REASONS, "`disagreement` belongs to the code (F1)")

    def test_reason_only_in_na(self):
        oc = false_occurrence(na_reason="gap")
        self.assertTrue(any("only goes in the `na`" in x for x in self.errors(oc)))
        oc = dict(na_occurrence(), verdict="true", na_reason="gap")
        self.assertTrue(any("only goes in the `na`" in x for x in self.errors(oc)))

    def test_responsible_is_only_the_person(self):
        self.assertTrue(any("responsible" in x for x in self.errors(false_occurrence(responsible="agente"))))

    def test_excerpt_in_the_wrong_event_comes_back_with_the_right_ref(self):
        oc = false_occurrence()
        oc["quotes"][1] = {"ref": "E0002", "literal_excerpt": "deu 120 itens"}
        e = self.errors(oc)
        self.assertTrue(any("E0001 (line 1 of eventos.jsonl)" in x for x in e), e)

    def test_excerpt_that_does_not_exist(self):
        oc = false_occurrence()
        oc["quotes"][1] = {"ref": "E0001", "literal_excerpt": "uma frase que ninguém disse"}
        self.assertTrue(any("nor anywhere else" in x and "line 1" in x for x in self.errors(oc)))

    def test_long_excerpt_empty_excerpt_and_extra_field(self):
        oc = false_occurrence()
        oc["quotes"][1] = {"ref": "E0001", "literal_excerpt": "x" * 201}
        self.assertTrue(any("longer than" in x for x in self.errors(oc)))
        oc["quotes"][1] = {"ref": "E0001", "literal_excerpt": " "}
        self.assertTrue(any("needs the `literal_excerpt`" in x for x in self.errors(oc)))
        oc["quotes"][1] = {"ref": "E0001", "literal_excerpt": "deu 120", "o_que_prova": "x"}
        self.assertTrue(any("{ref, literal_excerpt}" in x for x in self.errors(oc)))
        self.assertTrue(any("outside the schema" in x for x in self.errors(false_occurrence(caminho="x"))))

    def test_short_excerpt_only_counts_when_it_is_the_whole_event(self):
        """Finding 1 of 0.12.1, the F2 rule of `judge_common.py`: an "a" is in almost every event; an excerpt with fewer
        than 3 letters only counts when it is the whole event."""
        self.ev[1]["text"] = "  ok "
        oc = false_occurrence(quotes=[{"ref": "E0002", "literal_excerpt": "ok"}])
        self.assertFalse(any("too short" in x for x in self.errors(oc)), self.errors(oc))
        self.ev[1]["text"] = "ok, pode seguir com esse total."
        e = self.errors(oc)
        self.assertTrue(any("too short: quote the whole event" in x and "line 2" in x for x in e), e)
        oc = false_occurrence(quotes=[{"ref": "E0002", "literal_excerpt": "a"}])
        self.assertTrue(any("too short" in x for x in self.errors(oc)))

    def test_curly_quotes_in_the_excerpt_pass(self):
        self.ev[1]["text"] = 'Beleza, pode seguir com "esse" total.'
        oc = false_occurrence(quotes=[{"ref": "E0002", "literal_excerpt": "pode seguir com “esse” total"}])
        self.assertEqual(self.errors(oc), [])

    def test_error_never_carries_the_excerpt(self):
        oc = false_occurrence()
        oc["quotes"][1] = {"ref": "E0002", "literal_excerpt": "deu 120 itens"}
        oc["clause"] = "uma cláusula inventada pelo juiz, comprida o bastante"
        for x in self.errors(oc):
            self.assertNotIn("120 itens", x)
            self.assertNotIn("inventada", x)

    def test_whole_file(self):
        requested = [POINTS_OUT, COMPS["person-checks-before-using"]]
        j = {"schema": jp.JUDGMENT_SCHEMA, "conversation": "c-1", "dimension": "verify", "reading": "first",
             "catalog_version": VERSION, "judge_version": jp.JUDGE_VERSION,
             "judgments": [item(false_occurrence()), item(na_occurrence(), name="person-checks-before-using")]}
        self.assertEqual(jp.validate_file(j, requested, self.ev, "verify", "first", VERSION), [])
        crooked = copy.deepcopy(j)
        crooked["judgments"] = [j["judgments"][0], j["judgments"][0],
                                item(na_occurrence(), name="person-describes-the-request")]
        crooked["reading"] = "second"
        e = jp.validate_file(crooked, requested, self.ev, "verify", "first", VERSION)
        for expected in ("reading must be", "judged twice", "behavior outside the dossier",
                         "person-checks-before-using: judgment missing"):
            self.assertTrue(any(expected in x for x in e), (expected, e))
        self.assertTrue(jp.validate_file([], requested, self.ev, "verify", "first", VERSION))


class SecondReading(unittest.TestCase):
    def items(self) -> list[dict]:
        names = sorted(COMPS)
        out = [item(false_occurrence(), name=names[0])]
        out += [item(dict(na_occurrence(), verdict="true", na_reason=None), name=n) for n in names[1:4]]
        out += [item(na_occurrence("gap"), name=n) for n in names[4:7]]
        out += [item(na_occurrence("no_trigger"), name=n) for n in names[7:9]]
        out += [item(na_occurrence("out_of_scope"), name=names[9])]
        return out

    def test_every_false_and_a_sample_without_the_na_with_no_trigger(self):
        names = sorted(COMPS)
        for conversation in ("c-1", "c-2", "c-3", "c-4"):
            chosen = jp.pick_second_reading(conversation, self.items())
            self.assertIn(names[0], chosen)
            self.assertFalse(set(chosen) & set(names[7:]), "a `na` with no trigger does not come back (F1)")
            self.assertTrue(set(chosen) <= set(names[:7]))
            self.assertEqual(chosen, jp.pick_second_reading(conversation, self.items()), "no random draw")

    def test_no_false_without_the_second_reading(self):
        """C2, the guarantee side: in any conversation, every `false` goes to the second reading, with or without the
        sample; and a `false` that did not have it is not confirmed (only the confirmed one is published)."""
        names, rng = sorted(COMPS), random.Random(2026)
        for k in range(400):
            verdicts = [rng.choice(("false", "true", "na", "no_trigger")) for _ in names]
            items = []
            for name, v in zip(names, verdicts):
                oc = (false_occurrence() if v == "false" else na_occurrence("no_trigger") if v == "no_trigger"
                      else na_occurrence("gap") if v == "na" else dict(na_occurrence(), verdict="true",
                                                                       na_reason=None))
                items.append(item(oc, name=name))
            chosen = set(jp.pick_second_reading(f"conversa-{k}", items))
            falses = {n for n, v in zip(names, verdicts) if v == "false"}
            self.assertLessEqual(falses, chosen, k)
            self.assertFalse(chosen & {n for n, v in zip(names, verdicts) if v == "no_trigger"}, k)

    def test_sample_of_conversations_without_false_stays_near_one_third(self):
        """C2, the cost side: in a large set of conversations without `false`, about 1 in 3 goes to the second reading,
        with every `true` and `na` that triggered; the others do not go (there is no floor). In a conversation with
        `false`, the sample of the others also stays near 1 in 3, with no floor."""
        names = sorted(COMPS)
        without_false = self.items()[1:]
        triggered = set(names[1:7])
        n, went, with_false_sampled, with_false_total = 3000, 0, 0, 0
        for k in range(n):
            chosen = set(jp.pick_second_reading(f"conversa-sem-false-{k}", without_false))
            self.assertIn(chosen, (set(), triggered), k)
            went += bool(chosen)
            with_ = set(jp.pick_second_reading(f"conversa-com-false-{k}", self.items())) - {names[0]}
            with_false_sampled += len(with_)
            with_false_total += len(triggered)
        self.assertAlmostEqual(went / n, 1 / 3, delta=0.03)
        self.assertAlmostEqual(with_false_sampled / with_false_total, 1 / 3, delta=0.03)
        self.assertEqual(went, sum(jp.conversation_in_sample(f"conversa-sem-false-{k}") for k in range(n)))

    def test_reading_by_the_fixed_rule(self):
        self.assertEqual(jp.reading_verdicts(item(na_occurrence(), false_occurrence())), "false")
        self.assertEqual(jp.reading_verdicts(item(na_occurrence(), na_occurrence())), "na")


class ModuleAudit(unittest.TestCase):
    """The 0.12.2 audit findings that belong to the module."""

    def test_after_the_start_without_a_time_does_not_judge(self):
        """plugin-3: with `--since`, a conversation with no time, or with an unreadable start, is not judged; one that
        ended at the start or after it is."""
        self.assertFalse(jp.ended_after_start([{"key": {"window": {"start": None, "end": None}}}],
                                              "2026-10-01T00:00:00Z"))
        self.assertFalse(jp.ended_after_start([{"key": {"window": {"end": "2026-10-05T14:10:00Z"}}}], "lixo"))
        self.assertTrue(jp.ended_after_start([{"key": {"window": {"end": "2026-10-05T14:10:00Z"}}}],
                                             "2026-10-05T14:10:00Z"))
        self.assertFalse(jp.ended_after_start([{"key": {"window": {"end": "2026-10-05T14:10:00Z"}}}],
                                              "2026-10-06T00:00:00Z"))


class ImportedFromCommon(unittest.TestCase):
    """F2: each imported function exists and serves people data (events with `id`, verdicts as text)."""

    def test_they_exist(self):
        for name in jp.IMPORTED_FROM_COMMON:
            if name.isupper():  # the constant (the minimum literal excerpt)
                self.assertIsInstance(getattr(common, name, None), int, name)
            else:
                self.assertTrue(callable(getattr(common, name, None)), name)

    def test_the_list_tells_the_whole_truth(self):
        """D119: the people judge uses nothing from judge_common outside the list."""
        source = (PEOPLE / "people_judge.py").read_text(encoding="utf-8")
        used = set(re.findall(r"\bcommon\.([A-Za-z_]+)", source)) - {"py"}  # "judge_common.py" in the comments
        self.assertEqual(used, set(jp.IMPORTED_FROM_COMMON))

    def test_fold(self):
        self.assertEqual(common.fold_verdicts(["true", "na"]), "true")
        self.assertEqual(common.fold_verdicts(["na", "na"]), "na")
        self.assertEqual(common.fold_verdicts(["true", "false"]), "false")

    def test_visible_text_of_a_people_event(self):
        e = short_conversation()[1]
        self.assertEqual(common.visible_text(e), e["text"])
        w = ev(4, "widget_question", questions=[{"question": "Assim?", "options": [{"label": "Sim"}],
                                                 "answer": "Sim"}])
        self.assertIn("Assim?", common.visible_text(w))

    def test_event_lines_and_chunks_with_the_id_ref(self):
        long_event = ev(5, "person_message", "palavra " * 9000, via="chat")
        line, parts = common.event_lines(dict(long_event, ref=long_event["id"]))
        self.assertEqual(json.loads(line)["ref"], "E0005")
        joined = json.loads(line)["text"] + "".join(json.loads(p)["text"] for p in parts)
        self.assertEqual(joined, common.visible_text(long_event))
        lines = [common.event_lines(dict(e, ref=e["id"]))[0] for e in short_conversation()]
        fx = common.chunks(lines)
        self.assertEqual(sum(f["limit"] for f in fx), len(lines))


# ------------------------------------------------------------------------------------------------ prepare and consolidate

import mask  # noqa: E402


def masked_conversation(without_person_utterance: bool = False) -> list[dict]:
    c = contract.convert_1_to_2(contract.read_jsonl(FIXTURES / "conversation-with-project.jsonl"))
    if without_person_utterance:
        c = [c[0]] + [e for e in c[1:] if e["type"] == "assistant_message"]
    return mask.mask_conversation(c, names=[])


class DossierFolder(unittest.TestCase):
    ACT = "E0003"  # the person's utterance after the assistant's first message, in the fixture

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pasta-p-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.P = self.tmp / "P"

    def prepare(self, judges: int = 4, **k) -> list[Path]:
        return jp.prepare(masked_conversation(**k), self.P, judges, "conversa-teste")

    def excerpt(self, ref: str) -> str:
        e = next(e for e in jp.read_events(self.P) if e["id"] == ref)
        return common.visible_text(e).strip()[:12]

    def occurrence(self, name: str, verdict: str) -> dict:
        if verdict == "na":
            return {"responsible": "person", "verdict": "na", "ref": "E0001", "na_reason": "gap",
                    "quotes": [{"ref": "E0001", "literal_excerpt": self.excerpt("E0001")}]}
        oc = {"responsible": "person", "verdict": verdict, "ref": self.ACT,
              "quotes": [{"ref": self.ACT, "literal_excerpt": self.excerpt(self.ACT)}]}
        if verdict == "false":
            oc.update(act_ref=self.ACT, clause=clause_of(COMPS[name]))
        return oc

    def judge(self, d: str, verdicts: dict | None = None, reading: str = "first", extra: dict | None = None):
        base = self.P / d / ("" if reading == "first" else "second")
        dossier = jp._read_json(base / jp.DOSSIER_FILE)
        items = []
        for c in dossier["behaviors"]:
            v = (verdicts or {}).get(c["name"], "na")
            ocs = [self.occurrence(c["name"], v)] + ((extra or {}).get(c["name"]) or [])
            items.append({"behavior": c["name"], "finding": "visto", "occurrences": ocs})
        jp._write_json(base / jp.JUDGMENT_FILE, {
            "schema": jp.JUDGMENT_SCHEMA, "conversation": "conversa-teste", "dimension": d, "reading": reading,
            "catalog_version": VERSION, "judge_version": jp.JUDGE_VERSION, "judgments": items})

    def judge_all(self, verdicts: dict | None = None):
        for d in jp._read_json(self.P / jp.CONTEXT_FILE)["dossiers"]:
            self.judge(d, verdicts)

    def result(self) -> dict:
        return jp._read_json(self.P / jp.RESULT_FILE)

    def of_behavior(self, name: str) -> list[dict]:
        return [o for o in self.result()["occurrences"] if o["behavior"] == name]

    # -- prepare

    def test_four_judges_one_dossier_per_dimension_with_a_trigger(self):
        dossiers = self.prepare(4)
        self.assertEqual([p.parent.name for p in dossiers], list(jp.DIMENSIONS))
        for p in dossiers:
            d = jp._read_json(p)
            self.assertEqual({c["dimension"] for c in d["behaviors"]}, {p.parent.name})
            self.assertEqual(d["output"], f"{p.parent.name}/julgamento.json")
        lines = (self.P / jp.EVENTS_FILE).read_bytes().decode("utf-8").splitlines()
        self.assertEqual(len(lines), len(jp.slim_events(masked_conversation()[1:], False)))
        self.assertTrue(all(json.loads(l)["ref"].startswith("E") for l in lines))

    def test_one_judge_one_dossier_with_the_ten(self):
        dossiers = self.prepare(1)
        self.assertEqual([p.parent.name for p in dossiers], [jp.ALL])
        self.assertEqual(len(jp._read_json(dossiers[0])["behaviors"]), 10)

    def test_dimension_without_trigger_has_no_dossier_and_is_na_by_the_code(self):
        dossiers = self.prepare(4, without_person_utterance=True)
        without = {d for d in jp.DIMENSIONS} - {p.parent.name for p in dossiers}
        self.assertTrue(without, "with no utterance from the person, some dimension has no trigger")
        self.judge_all()
        r = jp.consolidate(self.P)
        while r["status"] == "second":
            for d in r["second"]:
                self.judge(d, reading="second")
            r = jp.consolidate(self.P)
        self.assertEqual(r["status"], "consolidated")
        for o in self.result()["occurrences"]:
            if o["dimension"] in without:
                self.assertEqual((o["verdict"], o["na_reason"], o["judged_by"]), ("na", "no_trigger", "rule"))

    def test_only_masked_conversation(self):
        raw = contract.convert_1_to_2(contract.read_jsonl(FIXTURES / "conversation-with-project.jsonl"))
        with self.assertRaises(ValueError):
            jp.prepare(raw, self.P, 4, "x")

    def test_events_come_back_with_the_whole_text(self):
        self.prepare(4)
        slim = jp.slim_events(masked_conversation()[1:], True)  # verify and own have a trigger: there is the excerpt version
        read = jp.read_events(self.P)
        self.assertEqual(len(read), len(slim))
        for orig, got in zip(slim, read):
            self.assertEqual(got["id"], orig["id"])
            self.assertEqual(common.visible_text(got), common.visible_text(orig))

    # -- the slim dossier (decision (c))

    def conversation_with_tools(self) -> list[dict]:
        c = masked_conversation()
        base = {"agent": "assistant", "agent_id": None, "at": "2026-01-01T00:00:00Z", "shown": False}
        c += [
            {**base, "id": "E0901", "type": "tool_call", "tool": "Write", "tool_use_id": "t1",
             "summary": "arquivo: C:/pasta/funda/saida.md",
             "input": {"file_path": "C:/pasta/funda/saida.md", "content": "INICIO-GRAVADO " + "g" * 900}},
            {**base, "id": "E0902", "type": "tool_returned", "tool": "Write", "tool_use_id": "t1",
             "text": "GRAVOU-OK"},
            {**base, "id": "E0903", "type": "tool_call", "tool": "Read", "tool_use_id": "t2",
             "summary": "arquivo: /dados/planilha.csv", "input": {"file_path": "/dados/planilha.csv"}},
            {**base, "id": "E0904", "type": "tool_returned", "tool": "Read", "tool_use_id": "t2",
             "text": "COMECO-LIDO " + "l" * 900 + " FIM-LIDO"},
            {**base, "id": "E0905", "type": "tool_failed", "tool": "Bash", "tool_use_id": "t3",
             "summary": "COMANDO-QUE-FALHOU", "text": "ERRO-DA-FERRAMENTA"},
            {**base, "id": "E0906", "type": "thinking", "text": "PENSAMENTO-ESCONDIDO"},
            {**base, "id": "E0907", "type": "notification", "text": "NOTIFICACAO-DO-SISTEMA"},
            {**base, "id": "E0908", "type": "agent_start", "agent": "executor", "agent_id": "a1"},
            {**base, "id": "E0909", "type": "tool_call", "tool": "Write", "agent": "executor",
             "agent_id": "a1", "tool_use_id": "t4", "summary": "arquivo: x",
             "input": {"file_path": "x", "content": "DENTRO-DO-SUBAGENTE"}},
            {**base, "id": "E0910", "type": "agent_end", "agent": "executor", "agent_id": "a1",
             "summary": "VOLTA-DO-SUBAGENTE linha um\nlinha dois " + "s" * 400},
        ]
        return c

    def test_dossier_carries_no_tool_content(self):
        jp.prepare(self.conversation_with_tools(), self.P, 4, "conversa-teste")
        slim = (self.P / jp.EVENTS_FILE).read_bytes().decode("utf-8")
        for t in ("INICIO-GRAVADO", "GRAVOU-OK", "COMECO-LIDO", "FIM-LIDO", "COMANDO-QUE-FALHOU", "ERRO-DA-FERRAMENTA",
                  "PENSAMENTO-ESCONDIDO", "NOTIFICACAO-DO-SISTEMA", "DENTRO-DO-SUBAGENTE", "funda", "/dados/"):
            self.assertNotIn(t, slim, t)
        lines = {json.loads(l)["ref"]: json.loads(l) for l in slim.splitlines()}
        self.assertNotIn("E0902", lines)  # the result is not a judge event
        self.assertNotIn("E0909", lines)  # what the subagent did inside is not either
        w = lines["E0901"]
        self.assertEqual((w["tool"], w["effect"], w["file_name"], w["ok"], w["text"]),
                         ("Write", "write", "saida.md", True, ""))
        self.assertEqual((lines["E0903"]["effect"], lines["E0903"]["file_name"]), ("read", "planilha.csv"))
        self.assertEqual((lines["E0905"]["effect"], lines["E0905"]["ok"]), ("execution", False))
        end = lines["E0910"]["text"]
        self.assertTrue(end.startswith("VOLTA-DO-SUBAGENTE linha um linha dois") and "\n" not in end)
        self.assertLessEqual(len(end), jp.MAX_SUBAGENT_LINE + 1)

    def test_excerpt_only_in_the_dimensions_that_prove_with_it(self):
        jp.prepare(self.conversation_with_tools(), self.P, 4, "conversa-teste")
        for d in jp.DIMENSIONS:
            dossier = jp._read_json(self.P / d / jp.DOSSIER_FILE)
            asks = any(c["name"] in jp.EXCERPT_FOR for c in dossier["behaviors"])
            self.assertEqual(asks, d in ("verify", "own"), d)
            self.assertEqual(dossier["events"], jp.EXCERPT_EVENTS_FILE if asks else jp.EVENTS_FILE, d)
        lines = {e["id"]: e for e in jp.read_events(self.P)}
        written, read = lines["E0901"], lines["E0903"]
        self.assertTrue(written["tool_excerpt"] and read["tool_excerpt"])
        self.assertTrue(written["text"].startswith("INICIO-GRAVADO"))  # the start of what was written
        self.assertTrue(read["text"].endswith("FIM-LIDO") and "COMECO-LIDO" not in read["text"])  # the end of what was read
        # people-9: the cut is 200 characters, no fewer (what was measured)
        self.assertEqual([len(e["text"]) for e in (written, read)], [200, 200])
        self.assertEqual(jp.MAX_TOOL_EXCERPT, 200)
        self.assertNotIn("PENSAMENTO-ESCONDIDO", (self.P / jp.EXCERPT_EVENTS_FILE).read_bytes().decode("utf-8"))

    def test_one_judge_reads_the_excerpts(self):
        [d] = jp.prepare(self.conversation_with_tools(), self.P, 1, "conversa-teste")
        self.assertEqual(jp._read_json(d)["events"], jp.EXCERPT_EVENTS_FILE)

    def test_pre_filter_reads_the_metadata(self):
        """The pre-filter runs on the whole events: a tool with effect triggers own."""
        c = [e for e in self.conversation_with_tools() if e["type"] != "person_message"]
        self.assertTrue(jp.pre_filter(c[1:])["own"])

    # -- consolidate

    def test_fix_without_consolidating(self):
        self.prepare(4)
        self.judge_all()
        crooked = jp._read_json(self.P / "verify" / jp.JUDGMENT_FILE)
        crooked["judgments"][0]["occurrences"][0]["na_reason"] = None
        jp._write_json(self.P / "verify" / jp.JUDGMENT_FILE, crooked)
        (self.P / "own" / jp.JUDGMENT_FILE).unlink()
        r = jp.consolidate(self.P)
        self.assertEqual(r["status"], "fix")
        self.assertEqual(r["fix"], 2)
        retry = jp._read_json(self.P / jp.RETRY_FILE)
        self.assertEqual({c["file"] for c in retry["fix"]},
                         {"verify/julgamento.json", "own/julgamento.json"})
        self.assertFalse((self.P / jp.RESULT_FILE).exists())
        self.assertEqual(r["dimensions"], ["verify", "own"])

    def test_fix_cap_lives_in_the_code(self):
        """0.12.6 (point 5 of the 0.12.5 review): after the second fix of a dimension, it does not finish."""
        self.prepare(4)
        self.judge_all()
        crooked = jp._read_json(self.P / "verify" / jp.JUDGMENT_FILE)
        crooked["judgments"][0]["occurrences"][0]["na_reason"] = None
        for n in (1, 2):
            jp._write_json(self.P / "verify" / jp.JUDGMENT_FILE, crooked)
            r = jp.consolidate(self.P)
            self.assertEqual(r["status"], "fix", n)
            self.assertEqual(jp._read_json(self.P / jp.RETRY_FILE)["rounds"], {"verify": n})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            jp.main(["consolidate", "--folder", str(self.P)])
        s = out.getvalue()
        self.assertIn("UNFINISHED: verify", s)
        self.assertNotIn("NEXT CALL", s)
        self.assertFalse((self.P / jp.RESULT_FILE).exists())

    def test_fix_on_the_command_line_names_the_dimensions(self):
        """L2 (c7): the fixed line lists the dimensions that ask for the judge again, with no count nor text."""
        self.prepare(4)
        self.judge_all()
        (self.P / "describe" / jp.JUDGMENT_FILE).unlink()
        (self.P / "verify" / jp.JUDGMENT_FILE).unlink()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            jp.main(["consolidate", "--folder", str(self.P)])
        self.assertEqual(out.getvalue(), "FIX: describe, verify\n")

    def test_fix_of_the_second_reading(self):
        self.assertEqual(jp.dimensions_to_fix([{"file": "verify/second/julgamento.json", "errors": ["x"]},
                                               {"file": "verify/second/julgamento.json", "errors": ["y"]}]),
                         ["verify/second"])

    def test_second_reading_confirms_the_false(self):
        self.prepare(4)
        self.judge_all({"person-points-out-the-error": "false"})
        r = jp.consolidate(self.P)
        self.assertEqual(r["status"], "second")
        sec = jp._read_json(self.P / "verify" / "second" / jp.DOSSIER_FILE)
        self.assertIn("person-points-out-the-error", [c["name"] for c in sec["behaviors"]])
        self.assertEqual(sec["reading"], "second")
        for d in r["second"]:
            self.judge(d, {"person-points-out-the-error": "false"}, reading="second")
        self.assertEqual(jp.consolidate(self.P)["status"], "consolidated")
        [o] = self.of_behavior("person-points-out-the-error")
        self.assertEqual((o["verdict"], o["clause_id"], o["ref"], o["confirmed"]),
                         ("false", "failure-modes:1", self.ACT, True))
        self.assertTrue(self.result()["complete"])

    def test_without_second_reading_consolidates_with_the_reason(self):
        """Option (a): a run under the cap does not ask for the second reading; the chosen one is not confirmed."""
        self.prepare(4)
        self.judge_all({"person-points-out-the-error": "false"})
        reason = "rodada de medição, teto de 8M"
        self.assertEqual(jp.consolidate(self.P, no_second_reading=reason)["status"], "consolidated")
        self.assertFalse((self.P / "verify" / "second").exists())
        [o] = self.of_behavior("person-points-out-the-error")
        self.assertEqual((o["verdict"], o["confirmed"]), ("false", False))
        self.assertEqual(self.result()["no_second_reading"], reason)
        self.assertTrue(self.result()["complete"])

    def test_slim_conversation_passes_again_unchanged(self):
        """The run writes the already slim conversation; prepare slims it again without losing an excerpt, a file or a
        line."""
        c = self.conversation_with_tools()
        once = jp.slim_events(c[1:], True)
        self.assertEqual(jp.slim_events(once, True), once)
        self.assertEqual(jp.slim_events(once, False), jp.slim_events(c[1:], False))

    def test_disagreement_becomes_na(self):
        self.prepare(4)
        self.judge_all({"person-points-out-the-error": "false"})
        for d in jp.consolidate(self.P)["second"]:
            self.judge(d, {"person-points-out-the-error": "true"}, reading="second")
        jp.consolidate(self.P)
        [o] = self.of_behavior("person-points-out-the-error")
        self.assertEqual((o["verdict"], o["na_reason"], o["judged_by"]), ("na", "disagreement", "rule"))

    def test_incomplete_folder_leaves_out_the_unconfirmed(self):
        self.prepare(4)
        self.judge_all({"person-points-out-the-error": "false"})
        self.assertEqual(jp.consolidate(self.P)["status"], "second")
        self.assertEqual(jp.consolidate(self.P, close=True)["status"], "consolidated")
        self.assertFalse(self.result()["complete"])
        [o] = self.of_behavior("person-points-out-the-error")
        self.assertFalse(o["confirmed"])

    def test_merge_counts_one_act_once(self):
        self.prepare(4)
        two = [self.occurrence("person-points-out-the-error", "false")]
        self.judge_all({"person-points-out-the-error": "false"})
        self.judge("verify", {"person-points-out-the-error": "false"}, extra={"person-points-out-the-error": two})
        jp.consolidate(self.P, close=True)
        self.assertEqual(len(self.of_behavior("person-points-out-the-error")), 1)

    def test_command_line(self):
        conv = self.tmp / "conversa-teste.jsonl"
        contract.write_jsonl(masked_conversation(), conv)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            jp.main(["prepare", "--conversation", str(conv), "--folder", str(self.P), "--judges", "1"])
        self.assertEqual(out.getvalue().splitlines(), ["DOSSIER: all/dossie.json"])
        self.judge(jp.ALL, {"person-points-out-the-error": "false"})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            jp.main(["consolidate", "--folder", str(self.P)])
        self.assertEqual(out.getvalue().splitlines(), ["SECOND: all"])
        self.judge(jp.ALL, {"person-points-out-the-error": "false"}, reading="second")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            jp.main(["consolidate", "--folder", str(self.P)])
        self.assertEqual(out.getvalue().splitlines(), ["CONSOLIDATED: ok"])
        self.assertNotIn(self.excerpt(self.ACT), (self.P / jp.RESULT_FILE).read_bytes().decode("utf-8"))



class JudgeInstructions(unittest.TestCase):
    """`people-judge.md`: the example passes the validator, and the review's rules are in the text (P4, point 1)."""
    TEXT = (PEOPLE / "people-judge.md").read_bytes().decode("utf-8").replace("\r\n", "\n")

    def example(self) -> dict:
        import re
        return json.loads(re.search(r"```json\n(.*?)```", self.TEXT, re.S).group(1))

    def test_example_passes_the_validator(self):
        j = self.example()
        j["catalog_version"] = VERSION
        events = [ev(1, "person_message", "Bom dia: temos 340 caixas no estoque. Quanto falta para 500?", via="chat"),
                  ev(2, "assistant_message", "Com 430 caixas em estoque, faltam 70 para chegar a 500."),
                  ev(3, "person_message", "Ok, pode fazer o pedido de reposição com esse saldo.", via="chat")]
        comps = [COMPS[i["behavior"]] for i in j["judgments"]]
        self.assertEqual(jp.validate_file(j, comps, events, "verify", "first", VERSION), [])
        self.assertEqual(set(j), jp.FILE_FIELDS)
        for item in j["judgments"]:
            self.assertEqual(set(item), jp.ITEM_FIELDS)
            for oc in item["occurrences"]:
                self.assertEqual(set(oc), jp.OCCURRENCE_FIELDS)

    def test_review_rules(self):
        for excerpt in ("`ok <n>`", "[person-N]", "never proves the `false` of `person-protects-sensitive-data`",
                        "Absence is `na`, never `false`", "A lucky hit is still `false`",
                        "Only Read and Write", "do not read** the first reading's judgment",
                        "Review of the person's practice", "Second reading of the person's practice",
                        "`Review of the person's practice, dimension <dimension>, in the folder <P>.`",
                        # the request may come in Portuguese: both forms are in the text
                        "Revisão da prática da pessoa", "Segunda leitura da prática da pessoa",
                        "`Revisão da prática da pessoa, dimensão <dimensao>, na pasta <P>.`",
                        "the answer is **only** `review not done: <short reason>`",
                        # both conversation languages, and the finding in the output language
                        "in English, in Portuguese or in both", "never translated", "The `finding` is written in the "
                        "output language",
                        # the error the text says to handle is the same the program writes in volta.json
                        f'The error "{jp.JUDGMENT_MISSING}" asks for the whole file'):
            self.assertIn(excerpt, self.TEXT)

    def test_example_does_not_come_from_the_answer_key(self):
        """M3: the instructions are not written looking at the test cases; the example repeats no case."""
        folder = METER / "answer_keys" / "people-v1" / "conversations"
        excerpts = {c["literal_excerpt"] for i in self.example()["judgments"] for o in i["occurrences"]
                    for c in o["quotes"]}
        for f in folder.glob("*.jsonl"):
            text = f.read_bytes().decode("utf-8")
            for t in excerpts:
                self.assertNotIn(t, text, f.name)

    def test_dossier_says_where_the_parts_are(self):
        P = Path(tempfile.mkdtemp(prefix="partes-"))
        self.addCleanup(shutil.rmtree, P, True)
        c = masked_conversation()
        c[1]["text"] = "palavra " * 9000
        [d] = jp.prepare(c, P, 1, "x")
        dossier = jp._read_json(d)
        parts = dossier["parts"]
        self.assertEqual(list(parts), [c[1]["id"]])
        rest = (P / dossier["rest"]).read_bytes().decode("utf-8").splitlines()
        o = parts[c[1]["id"]]
        read = rest[o["offset"] - 1:o["offset"] - 1 + o["limit"]]
        self.assertTrue(read and all(json.loads(l)["ref"] == c[1]["id"] for l in read))


# ------------------------------------------------------------------------------------------------ select

FORBIDDEN = {"names": ["Zuleica Quintanilha"], "users": [], "emails": [], "organizations": []}


def code_transcript(session: str, entrypoint: str, extra_utterance: str | None = None,
                    new_line: bool = False) -> list[dict]:
    lines = transcript.fictional_conversation()
    for l in lines:
        if "sessionId" in l:
            l["sessionId"] = session
        l["entrypoint"] = entrypoint
    if extra_utterance:
        lines.insert(-2, transcript._user(30, extra_utterance, entrypoint=entrypoint, sessionId=session))
    if new_line:
        lines.insert(3, {"type": "tipo-de-linha-novo", "sessionId": session})
    return lines


class Select(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="selecionar-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / "projects"
        self.out = self.tmp / "output"
        self.salt = b"sal-de-teste-do-selecionar"
        p = self.root / "projeto-a"
        self.ids = {k: f"{k}000000-1111-2222-3333-444455556666" for k in ("a", "b", "d", "e", "f")}
        transcript.write_jsonl(p / f"{self.ids['a']}.jsonl",
                               code_transcript(self.ids["a"], "cli",
                                               extra_utterance="a Zuleica Quintanilha manda o arquivo"))
        transcript.write_jsonl(p / f"{self.ids['b']}.jsonl", code_transcript(self.ids["b"], "sdk-cli"))
        transcript.write_jsonl(p / f"{self.ids['d']}.jsonl", code_transcript(self.ids["d"], "cli", new_line=True))
        transcript.write_jsonl(p / f"{self.ids['e']}.jsonl", code_transcript(self.ids["e"], "cli"))
        self.outside = self.tmp / "sessao-1"
        transcript.write_jsonl(self.outside / f"{self.ids['e']}.jsonl", code_transcript(self.ids["e"], "cli"))
        self.extra = self.tmp / "de-pasta"
        transcript.write_jsonl(self.extra / f"{self.ids['f']}.jsonl", code_transcript(self.ids["f"], "cli"))

    def select(self, forbidden: dict = FORBIDDEN, **k):
        return run_mod.select(self.root, self.out, forbidden, self.salt, k.get("exclude", []),
                              k.get("from_", []))

    def written(self) -> list[Path]:
        return sorted((self.out / "conversations").glob("*.jsonl"))

    def test_is_interactive(self):
        p = self.root / "projeto-a"
        self.assertTrue(run_mod.is_interactive(p / f"{self.ids['a']}.jsonl"))
        self.assertFalse(run_mod.is_interactive(p / f"{self.ids['b']}.jsonl"))

    def test_only_interactive_and_the_new_format_is_skipped(self):
        count = self.select()
        self.assertEqual(count["simulated_left_out"], 1)
        self.assertEqual(count["format_changed"], 1)
        self.assertEqual(count["saved"], 2)
        self.assertEqual(len(self.written()), 2)

    def test_writes_only_the_masked_conversation_by_the_hmac(self):
        self.select()
        names = {p.stem for p in self.written()}
        self.assertEqual(names, {contract.conversation_id(self.ids[k], self.salt) for k in ("a", "e")})
        for p in self.written():
            conversation = contract.read_jsonl(p)
            self.assertEqual(contract.validate_conversation(conversation), [])
            self.assertTrue(conversation[0]["mask"]["applied"])
            self.assertNotIn("aceite_ref", conversation[0])  # the module has no acceptance step
            raw = p.read_bytes().decode("utf-8")
            self.assertNotIn("Zuleica", raw)
            self.assertNotIn("Quintanilha", raw)
            # it writes (and checks) what the judge reads, the slim version
            self.assertEqual(conversation[1:], jp.slim_events(conversation[1:], True))
            self.assertFalse({"tool_returned", "thinking", "notification"} & {e["type"] for e in conversation})
            self.assertFalse(any("input" in e or "summary" in e for e in conversation[1:]))

    def test_check_leftover_skips_the_session_and_goes_on(self):
        forbidden = dict(FORBIDDEN, users=["semana"])
        count = self.select(forbidden)
        self.assertEqual(count["stopped_by_check"], 2)
        self.assertEqual(count["saved"], 0)
        self.assertEqual(self.written(), [])

    def test_error_in_preparation_skips_and_counts_only_the_type(self):
        """D6: an error after the extraction (here, in the mask) does not bring the run down nor carries the message."""
        from unittest import mock
        with mock.patch.object(run_mod.mask, "mask_conversation", side_effect=ValueError(self.ids["a"])):
            count = self.select()
        self.assertEqual(count["preparation_error:ValueError"], 2)
        self.assertEqual(self.written(), [])
        self.assertFalse(any(self.ids["a"] in k for k in count))

    def test_exclude_folder_and_from_folder(self):
        count = self.select(exclude=[self.outside], from_=[self.extra])
        self.assertEqual(count["excluded_by_folder"], 1)
        self.assertEqual({p.stem for p in self.written()},
                         {contract.conversation_id(self.ids[k], self.salt) for k in ("a", "f")})

    def test_same_folder_leaves_the_root_and_comes_in_by_from_folder(self):
        """The run's use: session 1's folder in `--exclude-folder` and in `--from-folder` removes the root's copy and
        reads the folder's, only once."""
        count = self.select(exclude=[self.outside], from_=[self.outside])
        self.assertEqual(count["excluded_by_folder"], 1)
        self.assertEqual({p.stem for p in self.written()},
                         {contract.conversation_id(self.ids[k], self.salt) for k in ("a", "e")})

    def test_only_counts_on_screen(self):
        forbidden = self.tmp / "proibidos.json"
        forbidden.write_bytes(json.dumps(dict(FORBIDDEN, users=["semana"])).encode("utf-8"))
        salt = self.tmp / "sal"
        salt.write_bytes(self.salt)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = run_mod.main(["select", "--root", str(self.root), "--output", str(self.out),
                                 "--forbidden", str(forbidden), "--salt", str(salt)])
        self.assertEqual(code, 1, "a leftover in the check returns 1")
        text = out.getvalue()
        word = "(?:" + "|".join(sorted(FORBIDDEN) + ["users"] + list(run_mod.STOP_GROUPS)) + ")"
        for l in text.splitlines():
            self.assertRegex(l, r"^([a-z_:A-Za-z]+: \d+|conversation \d+: \[person-N\] \d+ \(\d+ distinct\); "
                                r"list names found \d+|"
                                rf"stop \d+: (?:(?:{word}|\d+|, |; | )+|no category alone); "
                                r"in the slim dossier \d+)$")
        self.assertIn("stop 1: users ", text)
        for k, sid in self.ids.items():
            self.assertNotIn(sid, text)
            self.assertNotIn(sid[:8], text)
        self.assertNotIn("projeto-a", text)
        self.assertNotIn("semana", text)

    def test_stop_diagnosis_by_category_and_group(self):
        """Decision (c): where the leftover is, only as counts; the one in a tool result disappears in the slim
        dossier."""
        base = {"agent": "assistant", "agent_id": None, "at": "2026-01-01T00:00:00Z", "shown": False}
        c = masked_conversation() + [
            {**base, "id": "E0901", "type": "tool_call", "tool": "Read", "tool_use_id": "t1",
             "summary": "arquivo: a.csv", "input": {"file_path": "a.csv"}},
            {**base, "id": "E0902", "type": "tool_returned", "tool": "Read", "tool_use_id": "t1",
             "text": "zzquintanilhazz no começo " + "x" * 600},
            {**base, "id": "E0903", "type": "assistant_message", "text": "Falei com Quintanilha."}]
        p = run_mod.diagnose_stop(c, {"names": ["Zebedeu Quintanilha"], "emails": []})
        self.assertEqual(p["by_category"]["names"]["tool"], 1)
        self.assertEqual(p["by_category"]["names"]["assistant"], 1)
        self.assertEqual(p["by_category"]["names"]["person"], 0)
        self.assertEqual(sum(p["by_category"]["emails"].values()), 0)
        self.assertEqual(p["in_slim"], 1, "the start of the result stays out of the excerpt; the assistant's utterance does not")
        self.assertNotIn("Quintanilha", json.dumps(p))

    def test_mask_numbers_per_conversation(self):
        """R5-2: per written conversation, only numbers: the `[person-N]` and the list names found."""
        forbidden = self.tmp / "proibidos.json"
        forbidden.write_bytes(json.dumps(FORBIDDEN).encode("utf-8"))
        salt = self.tmp / "sal"
        salt.write_bytes(self.salt)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = run_mod.main(["select", "--root", str(self.root), "--output", str(self.out),
                                 "--forbidden", str(forbidden), "--salt", str(salt)])
        self.assertEqual(code, 0)
        lines = [l for l in out.getvalue().splitlines() if l.startswith("conversation ")]
        self.assertEqual(len(lines), len(self.written()))
        for l in lines:
            self.assertRegex(l, r"^conversation \d+: \[person-N\] \d+ \(\d+ distinct\); list names found \d+$")
        self.assertIn("list names found 1", "\n".join(lines))  # the session with the list name
        self.assertNotIn("Zuleica", out.getvalue())

    def test_hmac_prefix_separates_person_and_conversation(self):
        same = "0000-texto-igual"
        self.assertNotEqual(contract.person_id(same, self.salt), contract.conversation_id(same, self.salt))
        self.assertRegex(contract.conversation_id(same, self.salt), r"^[0-9a-f]{64}$")
        self.assertEqual(contract.person_id(" Fulano.Teste ", self.salt), contract.person_id("fulano.teste", self.salt))

    def test_forbidden_list_only_with_the_four_keys(self):
        bad = self.tmp / "ruim.json"
        bad.write_bytes(json.dumps({"names": [], "telefones": []}).encode("utf-8"))
        with self.assertRaises(SystemExit):
            run_mod.read_forbidden(bad)
        empty = self.tmp / "sal-vazio"
        empty.write_bytes(b"\n")
        with self.assertRaises(SystemExit):
            run_mod.read_salt(empty)


if __name__ == "__main__":
    unittest.main()
