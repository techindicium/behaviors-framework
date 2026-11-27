"""M26, front 1b: the `conversation/2` contract, the `1 -> 2` converter, the pseudonym, `person-consolidated/1` and
the sources (construcao-pmo/marcos/M26/1b-escopo.md; D81, D84, D86, D98). Made-up data only.
"""

from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import FIXTURES, PEOPLE

sys.path.insert(0, str(PEOPLE))

import catalog  # noqa: E402
import contract  # noqa: E402
from sources import SourceRejected  # noqa: E402
from sources import file as file_source  # noqa: E402
from sources import synthetic  # noqa: E402

SALT = b"sal-de-teste-do-contrato"


def conversation1() -> list[dict]:
    return contract.read_jsonl(FIXTURES / "conversation-with-project.jsonl")


class Converter(unittest.TestCase):
    def setUp(self):
        self.c1 = conversation1()
        self.c2 = contract.convert_1_to_2(self.c1, {"bep": "yes", "rung": 2})

    def test_valid(self):
        self.assertEqual(contract.validate_conversation(self.c2), [])
        self.assertEqual(self.c2[0]["schema"], "conversation/2")
        self.assertEqual(self.c2[0]["context"], {"bep": "yes", "rung": 2})
        self.assertFalse(self.c2[0]["mask"]["applied"])
        self.assertIn(self.c2[0]["language"], ("pt", "en", "other"))
        self.assertEqual(self.c2[0]["language"], "pt")

    def test_loses_no_event(self):
        self.assertEqual(len(self.c2), len(self.c1))
        for e1, e2 in zip(self.c1[1:], self.c2[1:]):
            without = {k: v for k, v in e2.items() if k != "step"}
            self.assertEqual(without, e1)
        self.assertEqual(self.c1, conversation1(), "the input does not change")

    def test_conductor_becomes_assistant(self):
        agents = {e["agent"] for e in self.c2[1:]}
        self.assertNotIn("condutor", agents)
        self.assertEqual(agents, {"assistant", "bep:leitor"})

    def test_step_of_each_event(self):
        steps = {e["id"]: e["step"] for e in self.c2[1:]}
        expected = {
            "E0001": None, "E0002": None,           # before the first step skill
            "E0003": 1, "E0004": 1,                 # /bep:iniciar typed (no skill event)
            "E0005": 2, "E0006": 2, "E0007": 2, "E0008": 2,
            "E0009": 2,                             # the subagent's skill does not change the step
            "E0010": 2,
            "E0011": None, "E0012": None,           # retomar resets
            "E0013": 3, "E0014": 3, "E0015": 3,     # `sabatina` without the prefix
            "E0016": 3,                             # another prefix does not count
            "E0017": 3,
        }
        self.assertEqual(steps, expected)

    def test_without_bep_no_step(self):
        for bep in ("no", "unknown"):
            with self.subTest(bep):
                c2 = contract.convert_1_to_2(self.c1, {"bep": bep, "rung": None})
                self.assertEqual({e["step"] for e in c2[1:]}, {None})
                self.assertEqual(contract.validate_conversation(c2), [])

    def test_skill_step(self):
        self.assertEqual(contract.skill_step("bep:iniciar"), 1)
        self.assertEqual(contract.skill_step("planejar"), 3)
        self.assertEqual(contract.skill_step("bep:sabatina"), 3)
        self.assertEqual(contract.skill_step("bep:publicar"), 6)
        self.assertEqual(contract.skill_step("bep:retomar"), "retomar")
        self.assertIsNone(contract.skill_step("bep:configurar"))
        self.assertIsNone(contract.skill_step("outro:entender"))
        self.assertIsNone(contract.skill_step(None))

    def test_context_refused(self):
        with self.assertRaises(ValueError):
            contract.convert_1_to_2(self.c1, {"bep": "talvez"})
        with self.assertRaises(ValueError):
            contract.convert_1_to_2(self.c1, {"bep": "yes", "rung": "2"})
        with self.assertRaises(ValueError):
            contract.convert_1_to_2(self.c2, {"bep": "yes"})  # already conversation/2

    def test_validate_flags(self):
        cases = {
            "step out of range": lambda c: c[3].update(step=7),
            "no step": lambda c: c[3].pop("step"),
            "step in the header": lambda c: c[0]["context"].update(step=2),
            "bep out of range": lambda c: c[0]["context"].update(bep="talvez"),
            "raw person_id": lambda c: c[0].update(person_id="pessoa.ficticia@exemplo.invalid"),
            "surface out of range": lambda c: c[0]["key"].update(surface="desconhecida"),
            "repeated id": lambda c: c[2].update(id="E0001"),
            "attachment with a name": lambda c: c[1].update(attachments=[{"type": "document", "count": 1, "name": "x.pdf"}]),
            "attachment with content": lambda c: c[1].update(attachments=[{"type": "document", "conteudo": "texto"}]),
            "decision out of range": lambda c: c.append(dict(c[1], id="E0099", type="permission_decision", decision="talvez")),
        }
        for name, change in cases.items():
            with self.subTest(name):
                c = copy.deepcopy(self.c2)
                change(c)
                self.assertTrue(contract.validate_conversation(c))

    def test_valid_attachments_and_decision(self):
        c = copy.deepcopy(self.c2)
        c[1]["attachments"] = [{"type": "spreadsheet", "count": 2}]
        c.append({"id": "E0018", "type": "permission_decision", "at": None, "agent": "assistant", "agent_id": None,
                  "shown": False, "source": {"line": None, "uuid": None}, "tool": "Write",
                  "decision": "accepted", "tool_use_id": "tu-09", "step": 3})
        self.assertEqual(contract.validate_conversation(c), [])

    def test_error_message_without_raw_value(self):
        c = copy.deepcopy(self.c2)
        c[0]["person_id"] = "conta.ficticia.secreta"
        c[0]["consent_ref"] = "aceite com espaço e texto livre"
        errors = " ".join(contract.validate_conversation(c))
        self.assertNotIn("conta.ficticia.secreta", errors)
        self.assertNotIn("texto livre", errors)


class Pseudonym(unittest.TestCase):
    def test_stable_and_changes_with_the_salt(self):
        a = contract.person_id("Conta-Ficticia-A", SALT)
        self.assertRegex(a, r"^[0-9a-f]{64}$")
        self.assertEqual(a, contract.person_id("  conta-ficticia-a ", SALT), "canonical identifier")
        self.assertEqual(a, contract.person_id("conta-ficticia-a", SALT.decode("utf-8")))
        self.assertNotEqual(a, contract.person_id("conta-ficticia-a", b"outro-sal"))
        self.assertNotEqual(a, contract.person_id("conta-ficticia-b", SALT))
        self.assertNotIn("ficticia", a)

    def test_conversation_id(self):
        self.assertRegex(contract.conversation_id("sessao-ficticia-0001", SALT), r"^[0-9a-f]{64}$")
        self.assertNotEqual(contract.conversation_id("sessao-ficticia-0001", SALT),
                            contract.person_id("sessao-ficticia-0001", SALT) + "x")

    def test_empty_refused_without_the_value(self):
        for ident, salt in (("", SALT), ("   ", SALT), ("conta-ficticia-a", b""), ("conta-ficticia-a", None)):
            with self.subTest(repr(ident)), self.assertRaises(ValueError) as cm:
                contract.person_id(ident, salt)
            self.assertNotIn("conta-ficticia-a", str(cm.exception))


def minimal_consolidated() -> list[dict]:
    cid = contract.conversation_id("sessao-ficticia-0001", SALT)
    pid = contract.person_id("conta-ficticia-a", SALT)
    conversation = {"schema": "person-consolidated/1", "type": "conversation", "conversation_id": cid,
                    "person_id": pid, "surface": "code", "source_type": "ready_conversation",
                    "bep_context": "yes", "rung": 2, "events": 17, "triggered_dimensions": ["describe", "verify"],
                    "judged_at": "2026-10-05T18:00:00Z", "day": "2026-10-05", "catalog_version": "abc123def456",
                    "judge_version": "synthetic-1", "judges": 4, "status": "judged"}
    base = {"schema": "person-consolidated/1", "type": "occurrence", "conversation_id": cid, "person_id": pid,
            "dimension": "describe", "step": 2, "guided": True, "confirmed": True}
    return [conversation,
            dict(base, behavior="person-describes-the-request", n=1, verdict="true", ref="E0006"),
            dict(base, behavior="person-guides-the-fix", n=1, verdict="false", ref="E0012",
                 clause_id="failure-modes:1", guided=False),
            dict(base, behavior="person-checks-before-using", dimension="verify", n=1, verdict="na",
                 ref="E0015", na_reason="no_trigger")]


class Consolidated(unittest.TestCase):
    def test_minimal_passes(self):
        self.assertEqual(contract.validate_consolidated(minimal_consolidated()), [])

    def test_refuses_text_finding_excerpt(self):
        for field, value in (("text", "o que a pessoa escreveu"), ("achado", "o juiz viu"),
                             ("trecho_literal", "a frase que ela disse"), ("clausula", "texto do catálogo"), ("name", "Ana"),
                             ("identificador", "conta-ficticia-a"), ("claude_session", "sessao-ficticia-0001"),
                             ("observacao", "campo novo de texto")):
            with self.subTest(field):
                lines = minimal_consolidated()
                lines[1][field] = value
                errors = contract.validate_consolidated(lines)
                self.assertTrue(errors)
                self.assertNotIn(str(value), " ".join(errors))

    def test_refuses_text_in_an_allowed_field(self):
        for line, field, value in ((0, "consent_ref", "aceite com texto livre"), (0, "judge_version", "uma frase longa"),
                                   (2, "clause_id", "Pedir sem objetivo e rejeitar"), (1, "ref", "a fala dela"),
                                   (1, "behavior", "descreve-o-pedido"), (0, "person_id", "conta-ficticia-a"),
                                   (0, "day", "5 de outubro")):
            with self.subTest(field):
                lines = minimal_consolidated()
                lines[line][field] = value
                self.assertTrue(contract.validate_consolidated(lines))

    def test_four_code_fields_refuse_an_identifier(self):
        """7a feedback on 1b: none of the four code fields accepts a session UUID, a user name or a nickname (what the
        old `SHORT` let through)."""
        intruders = ("0b7c2f4e-9a1d-4c3b-8e6f-2d5a7b9c1e30", "fulano.silva_acme", "conta-ficticia-a", "sessao-ficticia-0001")
        for field in ("consent_ref", "adapter", "catalog_version", "judge_version"):
            for value in intruders:
                with self.subTest(field=field, value=value):
                    lines = minimal_consolidated()
                    lines[0][field] = value
                    errors = contract.validate_consolidated(lines)
                    self.assertTrue(errors)
                    self.assertNotIn(value, " ".join(errors))
        c = contract.convert_1_to_2(contract.read_jsonl(FIXTURES / "conversation-with-project.jsonl"), {"bep": "yes", "rung": 2})
        c[0]["consent_ref"] = intruders[0]
        self.assertTrue(contract.validate_conversation(c))

    def test_consent_ref_is_optional_and_only_checks_the_format(self):
        """2026-11-25: the module has no acceptance. A `consent_ref` the consumer sends is ignored, but, like the other
        code fields, it carries no text (above)."""
        lines = minimal_consolidated()
        self.assertNotIn("consent_ref", lines[0])
        self.assertEqual(contract.validate_consolidated(lines), [])
        lines[0]["consent_ref"] = None
        self.assertEqual(contract.validate_consolidated(lines), [])

    def test_accepted_formats(self):
        for field, value in (("consent_ref", "R2-2026-11-18"), ("consent_ref", "sintetico"), ("adapter", "file"),
                             ("adapter", None), ("catalog_version", "0123456789ab"), ("judge_version", "people-2.0"),
                             ("judge_version", "synthetic-1")):
            with self.subTest(field=field, value=value):
                lines = minimal_consolidated()
                lines[0][field] = value
                self.assertEqual(contract.validate_consolidated(lines), [])

    def test_adapter_list_matches_the_sources(self):
        import importlib
        names = set()
        for path in sorted((PEOPLE / "sources").glob("*.py")):
            # the interface (3a) is not an adapter; neither are the configuration and the probe (framework phase 3)
            if path.stem not in ("__init__", "interface", "config", "probe"):
                names.add(importlib.import_module(f"sources.{path.stem}").Adapter.NAME)
        self.assertEqual(names, set(contract.ADAPTERS))

    def test_rules_between_lines(self):
        cases = {
            "false without clause": lambda l: l[2].pop("clause_id"),
            "na without reason": lambda l: l[3].pop("na_reason"),
            "reason outside na": lambda l: l[1].update(na_reason="out_of_scope"),
            "occurrence without conversation": lambda l: l.pop(0),
            "different person": lambda l: l[1].update(person_id="f" * 64),
            "repeated": lambda l: l.append(dict(l[1])),
            "judges": lambda l: l[0].update(judges=2),
            "missing field": lambda l: l[0].pop("status"),
        }
        for name, change in cases.items():
            with self.subTest(name):
                lines = minimal_consolidated()
                change(lines)
                self.assertTrue(contract.validate_consolidated(lines))

    def test_jsonl_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = contract.write_jsonl(minimal_consolidated(), Path(tmp) / "c.jsonl")
            self.assertNotIn(b"\r", path.read_bytes())
            self.assertEqual(contract.read_jsonl(path), minimal_consolidated())


class Language(unittest.TestCase):
    def test_languages(self):
        self.assertEqual(contract.detect_language(["Preciso de um resumo para a reunião, com os números do mês"]), "pt")
        self.assertEqual(contract.detect_language(["Please make a summary of this for the team and the board"]), "en")
        self.assertEqual(contract.detect_language(["ok"]), "other")
        self.assertEqual(contract.detect_language([]), "other")


class FolderSource(unittest.TestCase):
    FOLDER = FIXTURES / "file"

    def test_declares_that_it_filters(self):
        self.assertEqual(file_source.Adapter.FILTERS_BY_USER, "yes")
        self.assertEqual(synthetic.Adapter.FILTERS_BY_USER, "yes")
        for a in (file_source.Adapter, synthetic.Adapter):
            self.assertIn(a.FILTERS_BY_USER, ("yes", "no"))

    def test_lists_only_the_identities_of_the_list(self):
        source = file_source.Adapter(self.FOLDER)
        sessions = source.list_sessions(None, ["Conta-Ficticia-A"])
        self.assertEqual([s["session"] for s in sessions], ["sessao-ficticia-a"])
        self.assertEqual(source.list_sessions(None, []), [])
        lines = source.fetch_conversation("sessao-ficticia-a")
        self.assertEqual(lines[0]["schema"], "conversation/1")
        c2 = contract.convert_1_to_2(lines, {"bep": "unknown", "rung": None,
                                             "person_id": contract.person_id("conta-ficticia-a", SALT)})
        self.assertEqual(contract.validate_conversation(c2), [])

    def test_does_not_fetch_who_was_not_listed(self):
        source = file_source.Adapter(self.FOLDER)
        source.list_sessions(None, ["conta-ficticia-a"])
        with self.assertRaises(SourceRejected) as cm:
            source.fetch_conversation("sessao-ficticia-b")
        self.assertNotIn("ficticia-b", str(cm.exception))

    def test_window(self):
        source = file_source.Adapter(self.FOLDER)
        everyone = ["conta-ficticia-a", "conta-ficticia-b"]
        self.assertEqual(len(source.list_sessions(None, everyone)), 2)
        self.assertEqual([s["session"] for s in source.list_sessions({"start": "2026-10-11T00:00:00Z"}, everyone)],
                         ["sessao-ficticia-b"])

    def test_without_map_refused(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(SourceRejected):
            file_source.Adapter(tmp)


class Synthetic(unittest.TestCase):
    def test_deterministic_and_valid(self):
        a = synthetic.generate(7, 5)
        self.assertEqual(a, synthetic.generate(7, 5))
        self.assertNotEqual(a, synthetic.generate(8, 5))
        self.assertEqual(contract.validate_consolidated(a), [])
        people = {l["person_id"] for l in a}
        self.assertEqual(len(people), 5)
        self.assertEqual(people, {contract.person_id(synthetic.identifier(7, n), synthetic.SALT)
                                  for n in range(1, 6)})
        self.assertFalse(any("consent_ref" in l for l in a))  # the module has no acceptance (2026-11-25)

    def test_one_judge(self):
        lines = synthetic.generate(3, 2, judges=1)
        self.assertEqual({l["judges"] for l in lines if l["type"] == "conversation"}, {1})
        with self.assertRaises(ValueError):
            synthetic.generate(3, 2, judges=2)

    def test_guided_by_the_catalog_rule(self):
        comps = {c["name"]: c for c in catalog.load()}
        lines = synthetic.generate(11, 8)
        conversations = {l["conversation_id"]: l for l in lines if l["type"] == "conversation"}
        occurrences = [l for l in lines if l["type"] == "occurrence"]
        self.assertTrue(occurrences)
        for o in occurrences:
            c = conversations[o["conversation_id"]]
            self.assertIs(o["guided"], catalog.is_guided(comps[o["behavior"]], c["bep_context"], o["step"],
                                                         c["rung"]))
            self.assertIn(o["dimension"], c["triggered_dimensions"])
        self.assertTrue(any(o["guided"] for o in occurrences))
        self.assertTrue(any(not o["guided"] for o in occurrences))


class Disagreement(unittest.TestCase):
    """F1 of the 1d scope review: the second reading's `na` that disagrees (`disagreement`) is a contract reason."""

    def with_reason(self, reason):
        lines = synthetic.generate(2, 1)
        oc = next(l for l in lines if l["type"] == "occurrence")
        oc.update(verdict="na", na_reason=reason, clause_id=None)
        return contract.validate_consolidated(lines)

    def test_disagreement_passes(self):
        self.assertIn("disagreement", contract.NA_REASONS)
        self.assertEqual(self.with_reason("disagreement"), [])

    def test_reason_outside_the_list_stays_refused(self):
        self.assertTrue(any("na_reason" in e for e in self.with_reason("discordou")))

    def test_synthetic_does_not_draw_disagreement(self):
        self.assertNotIn("disagreement", {l.get("na_reason") for l in synthetic.generate(7, 20)})


if __name__ == "__main__":
    unittest.main()
