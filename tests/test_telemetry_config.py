"""The source built from the configuration, the text probe and the texts per language.

- `sources/config.py`: the adapter and the mapping come from the configuration; a secret in the parameters is refused;
- collection through the built source lists only the sessions of people in the roster, with made-up events in the
  documented format of Claude's telemetry (https://code.claude.com/docs/en/monitoring-usage and
  https://claude.com/docs/cowork/monitoring.md);
- `sources/probe.py`: confirms the person's utterance and the AI's answer; without both, it says which option to turn
  on (the text only comes with the prompt log option on: `OTEL_LOG_USER_PROMPTS` in Code, `otlpContentCapture` in
  Cowork);
- `texts.py`: the message comes from `texts/<language>.json`, and a key missing in `en` falls back to `pt`.
Made-up identities only (`@exemplo.invalid`), no network.
"""

from __future__ import annotations

import json
import shutil
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE, PLATFORM, ROOT
sys.path.insert(0, str(PEOPLE))
sys.path.insert(0, str(PLATFORM))
sys.path.insert(0, str(ROOT / "tests"))

import roster  # noqa: E402
import contract  # noqa: E402
import texts  # noqa: E402
from sources import config, interface, probe, telemetry  # noqa: E402
from test_monitoring_files import (A, B, B_UTTERANCE, S1, S2, S3, conversation_with_text,  # noqa: E402
                                   redacted_conversation, log)

SALT = b"sal-de-teste-da-telemetria"
WINDOW = {"start": "2026-11-19T00:00:00Z", "end": "2026-11-21T00:00:00Z"}
CLOSED_UNTIL = "2026-11-21T00:00:00Z"


def write(folder: Path, name: str, lines) -> None:
    (folder / name).write_bytes(b"".join(json.dumps(l).encode("utf-8") + b"\n" for l in lines))


class NoNetwork(unittest.TestCase):
    def setUp(self):
        def refuse(*_a, **_k):
            raise AssertionError("the telemetry test does not use the network")
        p = mock.patch.object(socket, "socket", refuse)
        p.start()
        self.addCleanup(p.stop)
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)


class Configuration(NoNetwork):
    def test_builds_the_telemetry_source_on_the_adapter(self):
        sources = config.build({"adapter": "otlp_file", "params": {"folder": str(self.folder)}})
        self.assertEqual(len(sources), 1)
        self.assertIsInstance(sources[0], telemetry.Adapter)
        self.assertEqual(config.build(None), [])

    def test_generic_with_the_mapping_in_a_relative_file(self):
        mapping = {"schema": "telemetry-mapping/1",
                   "fields": {"session": "s", "person": "p", "time": "h", "role": "r", "text": "t"},
                   "roles": {"person": ["u"], "ai": ["a"]}}
        (self.folder / "map.json").write_bytes(json.dumps(mapping).encode("utf-8"))
        m = config.monitor({"adapter": "generic", "params": {"folder": str(self.folder)},
                            "mapping": "map.json"}, base=self.folder)
        self.assertEqual(m.name, "generic")

    def test_an_old_adapter_name_stops_naming_the_new_one(self):
        """The renamed adapters: the old name is never accepted silently, in either language."""
        for old, new in (("otlp_arquivo", "otlp_file"), ("generico", "generic")):
            for language in ("pt", "en"):
                with self.subTest(old=old, language=language), self.assertRaises(config.ConfigRejected) as e:
                    config.check({"adapter": old, "params": {"folder": "x"}}, language)
                self.assertIn(new, str(e.exception))
                self.assertIn(old, str(e.exception))

    def test_refusals(self):
        bad_ones = [
            None, {}, {"adapter": "nao_existe"}, {"adapter": "otlp_file", "outra": 1},
            {"adapter": "generic", "params": {"folder": "x"}},
            {"adapter": "otlp_file", "params": {"folder": "x"}, "mapping": {}},
            {"adapter": "langfuse", "params": {"token": "valor-que-nao-pode-vazar"}},
            {"adapter": "otlp_file", "params": {"folder": "x", "nao_aceito": 1}},
        ]
        for conf in bad_ones:
            with self.subTest(conf=conf), self.assertRaises(config.ConfigRejected) as e:
                config.monitor(conf)
            self.assertNotIn("valor-que-nao-pode-vazar", str(e.exception))

    def test_variable_names_pass(self):
        c = config.check({"adapter": "langfuse", "params": {"var_secret_key": "MINHA_VAR"}})
        self.assertEqual(c["params"], {"var_secret_key": "MINHA_VAR"})

    def test_secret_by_the_widened_name_and_by_the_variable_value(self):
        """More secret names refuse the parameter, and `var_*` carries the name of a variable, never the value (a
        secret pasted there would go to the telemetry file). The message never carries the value."""
        value = "sk-lf-" + "a1b2c3d4" * 4
        for key in ("credential", "auth", "authorization", "bearer", "pwd", "pass", "dsn", "connection_string",
                    "salt", "cookie", "private", "pat"):
            with self.subTest(key=key), self.assertRaises(config.ConfigRejected):
                config.check({"adapter": "otlp_file", "params": {key: "x"}})
        for bad in (value, "a1b2c3d4" * 5, 3, "https://usuario:senha@host"):
            with self.subTest(bad=bad), self.assertRaises(config.ConfigRejected) as e:
                config.check({"adapter": "langfuse", "params": {"var_secret_key": bad}})
            self.assertNotIn(str(bad), str(e.exception))
        # today's parameters still pass
        for conf in ({"adapter": "otlp_file", "params": {"folder": "/x", "files": "*.json",
                                                         "person_fields": ["user.email"]}},
                     {"adapter": "langfuse", "params": {"var_public_key": "LANGFUSE_PUBLIC_KEY",
                                                        "var_host": "BEHAVIORS_TEST_MON_END"}}):
            self.assertEqual(config.check(conf)["params"], conf["params"])

    def test_local_list(self):
        f = self.folder / "lista.json"
        f.write_bytes(json.dumps({"names": ["Fulana Ficticia", " "], "emails": []}).encode("utf-8"))
        self.assertEqual(config.read_local_list(f),
                         {"names": ["Fulana Ficticia"], "users": [], "emails": [], "organizations": []})
        for bad in (b"[]", b'{"pessoas": []}', b'{"nomes": "Fulana Ficticia"}', b"nao e json"):
            f.write_bytes(bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError) as e:
                config.read_local_list(f)
            self.assertNotIn("Fulana", str(e.exception))

    def test_collection_lists_only_people_in_the_roster(self):
        write(self.folder, "logs.json", conversation_with_text(S1, A) + conversation_with_text(S3, B, 5, B_UTTERANCE))
        source, = config.build({"adapter": "otlp_file", "params": {"folder": str(self.folder)}})
        link = roster.IdentityLink([{"identity": A, "other_identities": [], "team_id": None, "since": None,
                                     "erase": None}])
        conversations, summary = interface.collect(source, WINDOW, link, SALT, None, CLOSED_UNTIL)
        self.assertEqual(summary["collected"], 1)
        self.assertNotIn(B_UTTERANCE, json.dumps(conversations))
        self.assertNotIn(A, json.dumps(conversations))
        self.assertEqual([e["type"] for e in conversations[0]["lines"][1:]], ["person_message", "assistant_message"])

    def test_session_of_a_person_with_other_identities_gets_in_once(self):
        """The roster has the person's e-mail and account; the same session comes back in both listings. It gets in
        only once, before the cap and the counts (it used to be 2 conversations with the same id)."""
        write(self.folder, "logs.json", conversation_with_text(S1, A) + conversation_with_text(S2, A, 10))
        source, = config.build({"adapter": "otlp_file", "params": {"folder": str(self.folder)}})
        link = roster.IdentityLink([{"identity": A, "other_identities": [f"conta-{A[:8]}"], "team_id": None,
                                     "since": None, "erase": None}])
        conversations, summary = interface.collect(source, WINDOW, link, SALT, None, CLOSED_UNTIL)
        self.assertEqual(len(conversations), 2)
        self.assertEqual(len({c["conversation_id"] for c in conversations}), 2)
        self.assertEqual((summary["listed"], summary["collected"]), (2, 2))
        import job
        kept, over_cap, _ = job.apply_cap(conversations, 2, None)
        self.assertEqual((len(kept), over_cap), (2, 0))

    def test_core_removes_the_duplicate_from_any_source(self):
        """A source that lists the same session twice: one gets in; with different owners, it has no identity and is
        counted once."""
        class Doubled(interface.Source):
            NAME, TYPE, FILTERS_BY_USER = "dobrada", "synthetic", "yes"

            def __init__(self, listing):
                self.listing = listing

            def list_sessions(self, window, identities):
                return self.listing

            def fetch_conversation(self, session):
                raise AssertionError("does not fetch the session with no owner")
        link = roster.IdentityLink([{"identity": A, "other_identities": [], "team_id": None, "since": None, "erase": None},
                                    {"identity": B, "other_identities": [], "team_id": None, "since": None, "erase": None}])
        base = {"session": "s-1", "surface": "code", "start": "2026-11-20T10:00:00Z", "end": "2026-11-20T11:00:00Z"}
        _, r = interface.collect(Doubled([dict(base, identity=A), dict(base, identity=B)]), WINDOW, link, SALT,
                                 None, CLOSED_UNTIL)
        self.assertEqual((r["no_identity"], r["listed"], r["rejected"]),
                         (1, 0, [{"line": 1, "reason": "no_identity"}]))

    def test_source_refuses_a_monitor_with_only_the_base(self):
        from monitoring import interface as mon

        class BaseOnly(mon.MonitoringSource):
            def fetch_records(self, *a):
                return []
        with self.assertRaises(interface.SourceRejected):
            telemetry.Adapter(BaseOnly())


class Probe(NoNetwork):
    def monitor(self, lines):
        write(self.folder, "logs.json", lines)
        return config.monitor({"adapter": "otlp_file", "params": {"folder": str(self.folder)}})

    def test_ok_with_both_sides(self):
        r = probe.probe(self.monitor(conversation_with_text(S1, A)), A, WINDOW["start"], WINDOW["end"])
        self.assertEqual((r["ok"], r["person_text"], r["assistant_text"], r["enable"]), (True, True, True, []))
        self.assertNotIn("Quero um resumo", json.dumps(r))
        self.assertNotIn(A, json.dumps(r))

    def test_without_the_prompt_says_which_option_to_turn_on_in_code(self):
        r = probe.probe(self.monitor(redacted_conversation(S2, A)), A, WINDOW["start"], WINDOW["end"])
        self.assertFalse(r["ok"])
        self.assertEqual(r["enable"], ["OTEL_LOG_USER_PROMPTS=1", "OTEL_LOG_ASSISTANT_RESPONSES=1"])
        self.assertIn("OTEL_LOG_USER_PROMPTS=1", r["message"])
        self.assertIn("a fala da pessoa nem a resposta da IA", r["message"])

    def test_only_the_answer_is_missing_in_cowork(self):
        lines = [log("user_prompt", S1, A, 1, service="cowork", prompt="Preciso de ajuda."),
                 log("assistant_response", S1, A, 2, service="cowork", response="<REDACTED>")]
        r = probe.probe(self.monitor(lines), A, WINDOW["start"], WINDOW["end"])
        self.assertEqual((r["person_text"], r["assistant_text"]), (True, False))
        self.assertEqual(r["enable"], ["otlpContentCapture com assistantResponses"])

    def test_no_session(self):
        r = probe.probe(self.monitor(conversation_with_text(S1, B)), A, WINDOW["start"], WINDOW["end"])
        self.assertEqual((r["ok"], r["sessions_read"], r["enable"]), (False, 0, []))
        self.assertEqual(r["message"], texts.text("telemetry.probe.no_session"))

    def test_on_pasted_records(self):
        regs = [{"event": "user_prompt", "at": "2026-11-20T10:00:00Z", "ref": "r1",
                 "attributes": {"session.id": S1, "prompt_length": 12}},
                {"event": "assistant_response", "at": "2026-11-20T10:01:00Z", "ref": "r2",
                 "attributes": {"session.id": S1, "response": "Claro."}}]
        r = probe.probe_records(regs, S1, WINDOW["start"], WINDOW["end"], "code")
        self.assertEqual((r["person_text"], r["assistant_text"], r["enable"]),
                         (False, True, ["OTEL_LOG_USER_PROMPTS=1"]))


class ProbeWithAnotherProfile(unittest.TestCase):
    """The option to turn on comes from the assistant profile, not from the core."""

    def setUp(self):
        self.addCleanup(contract.default_profiles)

    @staticmethod
    def profile(**override):
        return {"schema": "assistant-profile/1", "surfaces": ["terminal"],
                "tools": {"read": [], "write": [], "send": [], "delegation": []}, **override}

    def test_no_option_in_the_profile_invents_none(self):
        contract.use_profiles(assistant=self.profile())
        r = probe.result(False, False, 1, "terminal")
        self.assertEqual(r["enable"], [])
        self.assertIn(texts.text("telemetry.probe.no_option_in_profile"), r["message"])
        for name in ("OTEL_", "otlpContentCapture"):
            self.assertNotIn(name, json.dumps(r))

    def test_profile_option(self):
        contract.use_profiles(assistant=self.profile(content_options={
            "person_text": {"terminal": ["LOG_FALA=1"]}, "assistant_text": {"terminal": ["LOG_RESPOSTA=1"]}}))
        self.assertEqual(probe.result(False, False, 1, "terminal")["enable"], ["LOG_FALA=1", "LOG_RESPOSTA=1"])
        self.assertEqual(probe.result(True, False, 1, None)["enable"], ["LOG_RESPOSTA=1"])

    def test_default_is_the_built_in_one(self):
        self.assertEqual(probe.result(False, True, 1, None)["enable"],
                         ["OTEL_LOG_USER_PROMPTS=1", "otlpContentCapture com userPrompts"])

    def test_synthetic_outside_the_profile_comes_out_as_other(self):
        from sources import synthetic
        contract.use_profiles(assistant=self.profile())
        lines = synthetic.generate(7, 3)
        surfaces = {l["surface"] for l in lines if l["type"] == "conversation"}
        self.assertEqual(surfaces, {"other"})
        self.assertEqual(contract.validate_consolidated(lines), [])


class Texts(unittest.TestCase):
    def test_en_falls_back_to_pt_and_unknown_language_is_refused(self):
        self.assertEqual(texts.text("telemetry.probe.and", "en"), " nor ")
        # a key missing in en.json falls back to pt
        en = texts._read("en")
        try:
            texts._CACHE["en"] = {**en, "texts": {k: v for k, v in en["texts"].items()
                                                  if k != "telemetry.probe.and"}}
            self.assertEqual(texts.text("telemetry.probe.and", "en"), texts.text("telemetry.probe.and", "pt"))
        finally:
            texts._CACHE["en"] = en
        self.assertEqual(texts.language_of({}), "pt")
        self.assertEqual(texts.language_of({"language": "en"}), "en")
        with self.assertRaises(ValueError):
            texts.language_of({"language": "fr"})
        with self.assertRaises(KeyError):
            texts.text("nao.existe")

    def test_every_key_used_exists(self):
        used = set()
        for p in (PEOPLE / "sources" / "probe.py", PEOPLE / "sources" / "config.py"):
            t = p.read_bytes().decode("utf-8")
            used |= set(__import__("re").findall(r'"(telemetry\.[a-z_.]+)"', t))
        used |= {f"telemetry.probe.{l}" for l in ("person_text", "assistant_text")}
        self.assertTrue(used)
        for key in sorted(used):
            with self.subTest(key=key):
                self.assertTrue(texts.text(key, language="pt"))


if __name__ == "__main__":
    unittest.main()
