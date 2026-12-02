"""The monitoring file adapters and the per-person listing.

- `otlp_file`: the OpenTelemetry export (OTLP logs in JSON), with made-up events in the documented format of Claude's
  telemetry: https://code.claude.com/docs/en/monitoring-usage and https://claude.com/docs/cowork/monitoring.md
  (the events, the standard attributes and `service.name`), and https://opentelemetry.io/docs/specs/otlp/#json-protobuf-encoding
  (the `resourceLogs` → `scopeLogs` → `logRecords` envelope and `AnyValue`). The text only comes with the content
  options turned on; without them, `prompt` is missing and `response` is `<REDACTED>`;
- `generic`: JSON/JSONL files guided by a mapping (`telemetry-mapping/1`);
- the LLM tracing one: the listing of a person's sessions, with the transport injected (no network);
- every adapter has both operations (list a person's sessions and fetch a session's events).
Made-up identities only (`@exemplo.invalid`), no network.
"""

from __future__ import annotations

import importlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import MONITORING, PLATFORM

sys.path.insert(0, str(PLATFORM))
from monitoring import interface  # noqa: E402
from monitoring.adapters import generic, langfuse, otlp_file  # noqa: E402
from monitoring.interface import MalformedResponse, fetch_conversation  # noqa: E402
from monitoring.vocabulary import vocabulary  # noqa: E402
CLAUDE = json.loads((PLATFORM / "people" / "profiles" / "assistant.json").read_text(encoding="utf-8"))  # the assistant profile (tool names)

A, B = "pessoa-a@exemplo.invalid", "pessoa-b@exemplo.invalid"
S1, S2, S3 = "5b1d2c3e-0000-4000-8000-0000000000a1", "5b1d2c3e-0000-4000-8000-0000000000a2", \
    "5b1d2c3e-0000-4000-8000-0000000000b1"
START, END = "2026-11-20T00:00:00Z", "2026-11-21T00:00:00Z"
B_UTTERANCE = "texto-que-so-a-pessoa-b-escreveu"


def kv(key, value):
    if isinstance(value, bool):
        v = {"boolValue": value}
    elif isinstance(value, int):
        v = {"intValue": str(value)}
    else:
        v = {"stringValue": value}
    return {"key": key, "value": v}


def log(event, session, email, minute, service="claude-code", **attributes):
    """A log record as Claude's telemetry exports it in OTLP/JSON (an `ExportLogsServiceRequest`)."""
    attrs = {"event.name": event, "event.timestamp": f"2026-11-20T10:{minute:02d}:00.000Z", "session.id": session,
             "user.email": email, "user.account_uuid": f"conta-{email[:8]}", "user.id": "aparelho-anonimo",
             "event.sequence": minute, **attributes}
    return {"resourceLogs": [{"resource": {"attributes": [kv("service.name", service)]},
                              "scopeLogs": [{"scope": {"name": "com.anthropic.claude_code.events"},
                                             "logRecords": [{"timeUnixNano": "1795168800000000000",
                                                             "body": {"stringValue": f"claude_code.{event}"},
                                                             "attributes": [kv(k, v) for k, v in attrs.items()]}]}]}]}


def conversation_with_text(session, email, minute=1, utterance="Quero um resumo semanal das vendas."):
    return [log("user_prompt", session, email, minute, prompt=utterance, prompt_length=len(utterance)),
            log("assistant_response", session, email, minute + 1, response="Entendi. Vou montar o resumo.",
                model="modelo-x"),
            log("api_request", session, email, minute + 1, model="modelo-x", input_tokens=10, output_tokens=5)]


def redacted_conversation(session, email, minute=20):
    """The telemetry default: without `OTEL_LOG_USER_PROMPTS`, `prompt` does not come and `response` is
    `<REDACTED>`."""
    return [log("user_prompt", session, email, minute, prompt_length=30),
            log("assistant_response", session, email, minute + 1, response="<REDACTED>", response_length=40)]


class TempFolder(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)

    def write(self, name, lines, per_line=True):
        data = b"".join(json.dumps(l).encode("utf-8") + b"\n" for l in lines) if per_line \
            else json.dumps(lines).encode("utf-8")
        (self.folder / name).write_bytes(data)


class OtlpFile(TempFolder):
    def setUp(self):
        super().setUp()
        self.write("logs.json", conversation_with_text(S1, A) + redacted_conversation(S2, A)
                   + conversation_with_text(S3, B, 5, B_UTTERANCE))
        self.write("spans.jsonl", [{"resourceSpans": []}])  # another signal: stays out
        self.ad = otlp_file.Adapter(str(self.folder))

    def test_lists_only_the_person_s_sessions(self):
        sessions = self.ad.list_user_sessions(A.upper(), interface.parse_time(START), interface.parse_time(END))
        self.assertEqual([s["session"] for s in sessions], sorted([S1, S2]))
        self.assertEqual({s["identity"] for s in sessions}, {A})
        # the listing carries the service names as they came; the assistant profile turns them into the surface
        self.assertEqual([s["surface"] for s in sessions], [["claude-code"], ["claude-code"]])
        self.assertEqual({vocabulary(CLAUDE).listing_surface(s["surface"]) for s in sessions}, {"code"})
        self.assertNotIn(B_UTTERANCE, json.dumps(sessions))
        self.assertEqual(self.ad.list_user_sessions("ninguem@exemplo.invalid", interface.parse_time(START),
                                                    interface.parse_time(END)), [])

    def test_the_listing_surface_is_the_same_as_before_for_the_claude_profile(self):
        """By exact service name, as the adapter's fixed map did: both Code names are one surface; a name only
        resembling one (by case or by a part) gives none; two surfaces give none."""
        v = vocabulary(CLAUDE)
        for names, surface in ((["claude-code", "claude-code-desktop"], "code"), (["cowork"], "cowork"),
                               (["Cowork"], None), (["cowork-desktop"], None), (["claude-code", "cowork"], None),
                               (["claude-code", "outro-servico"], "code"), ([], None)):
            self.assertEqual(v.listing_surface(names), surface, names)
        self.assertEqual(v.listing_surface("cowork"), "cowork")
        with self.assertRaises(ValueError):  # a surface the mapping states must be the profile's
            v.listing_surface("cowrk")

    def test_window_cuts_the_listing(self):
        outside = self.ad.list_user_sessions(A, interface.parse_time("2026-11-22T00:00:00Z"),
                                             interface.parse_time("2026-11-23T00:00:00Z"))
        self.assertEqual(outside, [])

    def test_another_identity_of_the_person_also_lists(self):
        sessions = self.ad.list_user_sessions(f"conta-{A[:8]}", interface.parse_time(START),
                                              interface.parse_time(END))
        self.assertEqual(len(sessions), 2)

    def test_device_id_is_not_a_person(self):
        self.assertEqual(self.ad.list_user_sessions("aparelho-anonimo", interface.parse_time(START),
                                                    interface.parse_time(END)), [])

    def test_fetches_the_conversation_with_the_utterance_and_the_answer(self):
        r = fetch_conversation(self.ad, S1, START, END, "code", profile=CLAUDE)
        kinds = [(e["type"], e["text"]) for e in r["events"]]
        self.assertEqual(kinds, [("person_message", "Quero um resumo semanal das vendas."),
                                 ("assistant_message", "Entendi. Vou montar o resumo.")])
        self.assertEqual(r["level"], "N3")
        self.assertEqual(r["adapter"], "otlp_file")
        self.assertTrue(all(e["source"]["uuid"].startswith("logs.json:") for e in r["events"]))

    def test_without_the_content_options_it_is_n1(self):
        r = fetch_conversation(self.ad, S2, START, END, "code", profile=CLAUDE)
        self.assertEqual(r["events"], [])
        self.assertEqual(r["level"], "N1")
        self.assertIn("no_content", {f["code"] for f in r["missing"]})

    def test_time_from_time_unix_nano_and_cowork(self):
        record = log("user_prompt", S1, A, 1, service="cowork", prompt="oi")
        lr = record["resourceLogs"][0]["scopeLogs"][0]["logRecords"][0]
        lr["attributes"] = [x for x in lr["attributes"] if x["key"] != "event.timestamp"]
        self.write("logs.json", [record])
        ad = otlp_file.Adapter(str(self.folder))
        s, = ad.list_user_sessions(A, interface.parse_time(START), interface.parse_time(END))
        self.assertEqual((s["surface"], s["start"]), (["cowork"], "2026-11-20T10:00:00Z"))
        self.assertEqual(vocabulary(CLAUDE).listing_surface(s["surface"]), "cowork")

    def test_session_with_two_owners_has_no_owner(self):
        self.write("logs.json", conversation_with_text(S1, A) + [log("user_prompt", S1, B, 9, prompt="x")])
        ad = otlp_file.Adapter(str(self.folder))
        s, = ad.list_user_sessions(A, interface.parse_time(START), interface.parse_time(END))
        self.assertIsNone(s["identity"])

    def test_owner_looks_at_all_person_fields_together(self):
        """Person A in one field and B (outside the roster) only in another, or the person's utterance with no person
        field, is not a single person's session. The same person in two fields linked by one record stays the owner;
        an answer with no person field stays."""
        mapping = {"schema": "telemetry-mapping/1",
                   "fields": {"session": "s", "person": ["email", "conta"], "time": "h", "role": "r", "text": "t"},
                   "roles": {"person": ["u"], "ai": ["a"]}, "surface": {"fixed": "code"}}

        def ev(minute, role, text, **person):
            return {"s": "s-1", "h": f"2026-11-20T10:{minute:02d}:00Z", "r": role, "t": text, **person}
        cases = {
            "another field": ([ev(1, "u", "pedido", email=A), ev(2, "a", "ok", email=A),
                               ev(3, "u", B_UTTERANCE, conta="conta-de-b")], None),
            "utterance with no person": ([ev(1, "u", "pedido", email=A), ev(3, "u", B_UTTERANCE)], None),
            "two linked fields": ([ev(1, "u", "pedido", email=A, conta="conta-de-a"),
                                   ev(2, "u", "mais", conta="conta-de-a"), ev(3, "a", "resposta sem pessoa")], A),
        }
        for case, (lines, owner) in cases.items():
            with self.subTest(case):
                self.write("eventos.jsonl", lines)
                ad = generic.Adapter(mapping, folder=str(self.folder))
                s, = ad.list_user_sessions(A, interface.parse_time(START), interface.parse_time(END))
                self.assertEqual(s["identity"], owner)

    def test_line_that_is_not_json_fails_loudly_without_the_content(self):
        (self.folder / "ruim.jsonl").write_bytes(b'{"resourceLogs": []}\n' + B_UTTERANCE.encode() + b"\n")
        ad = otlp_file.Adapter(str(self.folder))
        with self.assertRaises(MalformedResponse) as e:
            ad.list_user_sessions(A, interface.parse_time(START), interface.parse_time(END))
        self.assertNotIn(B_UTTERANCE, str(e.exception))
        self.assertIn("ruim.jsonl:2", str(e.exception))

    def test_object_that_is_not_otlp_fails_loudly(self):
        self.write("x.jsonl", [{"outra": "coisa"}])
        with self.assertRaises(MalformedResponse):
            otlp_file.Adapter(str(self.folder)).fetch_records(S1, None, None, None)

    def test_records_of_one_event_across_all_sessions(self):
        regs = self.ad.list_records_by_event("api_request", interface.parse_time(START), interface.parse_time(END))
        self.assertEqual(len(regs), 2)
        self.assertEqual({r["attributes"]["input_tokens"] for r in regs}, {10})

    def test_folder_that_does_not_exist(self):
        with self.assertRaises(interface.SourceError):
            otlp_file.Adapter(str(self.folder / "nao-ha")).fetch_records(S1, None, None, None)

    def test_any_value(self):
        self.assertEqual(otlp_file.any_value({"arrayValue": {"values": [{"intValue": "3"}, {"boolValue": True}]}}),
                         [3, True])
        self.assertEqual(otlp_file.any_value({"kvlistValue": {"values": [kv("a", "b")]}}), {"a": "b"})
        self.assertIsNone(otlp_file.any_value({}))


MAPPING = {"schema": "telemetry-mapping/1",
           "origin": {"files": "*.jsonl"},
           "fields": {"session": "conversa", "person": ["quem/email", "quem/conta"], "time": "quando",
                      "role": "papel", "text": "conteudo", "tool": "ferramenta/nome",
                      "input": "ferramenta/entrada", "extras": {"tool_use_id": "ferramenta/id"}},
           "roles": {"person": ["user"], "ai": ["assistant"], "tool": ["tool"]},
           "time": "unix_ms",
           "surface": {"fixed": "code"}}
MS = 1795168800000  # 2026-11-20T10:00:00Z


def event(conversation, email, role, n, content=None, **extra):
    e = {"conversa": conversation, "quem": {"email": email}, "papel": role, "quando": MS + n * 60000}
    if content is not None:
        e["conteudo"] = content
    e.update(extra)
    return e


class Generic(TempFolder):
    def setUp(self):
        super().setUp()
        self.write("eventos.jsonl", [
            event("c1", A, "user", 1, "Preciso conferir a planilha."),
            event("c1", A, "assistant", 2, "Vou ler a planilha."),
            event("c1", A, "tool", 3, ferramenta={"nome": "Read", "entrada": {"file_path": "dados.csv"},
                                                  "id": "t1"}),
            event("c1", A, "system", 4, "aviso do sistema"),
            event("c2", B, "user", 5, B_UTTERANCE),
            {"metrica": 1},  # no session: another signal
        ])
        self.ad = generic.Adapter(MAPPING, folder=str(self.folder))

    def test_lists_and_fetches(self):
        s, = self.ad.list_user_sessions(A, interface.parse_time(START), interface.parse_time(END))
        self.assertEqual((s["session"], s["identity"], s["surface"]), ("c1", A, "code"))
        r = fetch_conversation(self.ad, "c1", START, END, s["surface"], profile=CLAUDE)
        self.assertEqual([e["type"] for e in r["events"]], ["person_message", "assistant_message", "tool_call"])
        self.assertEqual(r["events"][2]["summary"], "file: dados.csv")
        self.assertEqual(r["records"]["ignored"], {"other": 1})
        self.assertNotIn(B_UTTERANCE, json.dumps(r))

    def test_event_already_named_as_in_the_telemetry(self):
        mapping = {"schema": "telemetry-mapping/1", "list": "dados",
                   "fields": {"session": "atributos/session.id", "person": "atributos/user.email", "time": "hora",
                              "event": "nome", "attributes": "atributos"}}
        (self.folder / "export.json").write_bytes(json.dumps({"dados": [
            {"nome": "user_prompt", "hora": "2026-11-20T10:00:00Z",
             "atributos": {"session.id": "s9", "user.email": A, "prompt": "oi, preciso de ajuda com o relatório"}},
            {"nome": "assistant_response", "hora": "2026-11-20T10:01:00Z",
             "atributos": {"session.id": "s9", "user.email": A, "response": "claro"}}]}).encode("utf-8"))
        mapping["origin"] = {"files": "*.json"}
        ad = generic.Adapter(mapping, folder=str(self.folder))
        r = fetch_conversation(ad, "s9", START, END, "code", profile=CLAUDE)
        self.assertEqual([e["type"] for e in r["events"]], ["person_message", "assistant_message"])

    def test_unreadable_time_fails_loudly_without_the_value(self):
        self.write("eventos.jsonl", [{"conversa": "c1", "quem": {"email": A}, "papel": "user",
                                      "quando": "ontem-a-tarde"}])
        with self.assertRaises(MalformedResponse) as e:
            generic.Adapter(MAPPING, folder=str(self.folder)).fetch_records("c1", None, None, None)
        self.assertNotIn("ontem-a-tarde", str(e.exception))

    def test_mapping_out_of_format(self):
        bad_ones = [
            {**MAPPING, "schema": "outro"},
            {**MAPPING, "fields": {k: v for k, v in MAPPING["fields"].items() if k != "session"}},
            {**MAPPING, "fields": {**MAPPING["fields"], "event": "nome"}},
            {**MAPPING, "roles": {"person": ["user"], "ai": ["user"]}},
            {**MAPPING, "roles": {"chefe": ["user"]}},
            {**MAPPING, "origin": {"files": "../*.jsonl"}},
            {**MAPPING, "time": "relativa"},
            {**MAPPING, "surface": {"fixed": "Outra Superficie"}},
            {**MAPPING, "surface": {"values": {"x": 3}}},
            {**MAPPING, "chave_nova": 1},
        ]
        for m in bad_ones:
            with self.subTest(m=m), self.assertRaises(generic.MappingRejected):
                generic.Adapter(m, folder=str(self.folder))

    def test_surface_outside_the_profile_stops_in_the_core(self):
        """The mapping takes short surface names; which ones exist is the assistant profile's, checked by the core."""
        ad = generic.Adapter({**MAPPING, "surface": {"fixed": "other"}}, folder=str(self.folder))
        with self.assertRaisesRegex(ValueError, "surface"):
            fetch_conversation(ad, "c1", START, END, "other", profile=CLAUDE)

    def test_without_folder_is_refused(self):
        with self.assertRaises(generic.MappingRejected):
            generic.Adapter(MAPPING)


class LlmTracing(unittest.TestCase):
    """The per-person listing in the tracing adapter, with the transport injected (no network)."""

    def test_lists_by_the_person_s_traces(self):
        requests = []

        def transport(url, headers, timeout):
            requests.append(url)
            data = [{"id": "t1", "sessionId": "s1", "userId": A, "timestamp": "2026-11-20T10:00:00.000Z"},
                    {"id": "t2", "sessionId": "s1", "userId": A, "timestamp": "2026-11-20T10:30:00.000Z"},
                    {"id": "t3", "sessionId": "s2", "userId": A, "timestamp": "2026-11-20T11:00:00.000Z"},
                    {"id": "t4", "sessionId": "s2", "userId": B, "timestamp": "2026-11-20T11:05:00.000Z"},
                    {"id": "t5", "userId": A, "timestamp": "2026-11-20T12:00:00.000Z"}]
            return 200, json.dumps({"data": data, "meta": {"page": 1, "totalPages": 1}}).encode()

        env = {"BEHAVIORS_TEST_FILE_PUB": "pk", "BEHAVIORS_TEST_FILE_SEC": "sk",
               "BEHAVIORS_TEST_FILE_END": "https://tracing.exemplo.invalid"}
        with mock.patch.dict(os.environ, env):
            ad = langfuse.Adapter("BEHAVIORS_TEST_FILE_PUB", "BEHAVIORS_TEST_FILE_SEC", "BEHAVIORS_TEST_FILE_END",
                                  transport=transport)
            sessions = ad.list_user_sessions(A, interface.parse_time(START), interface.parse_time(END))
        self.assertIn("userId=pessoa-a%40exemplo.invalid", requests[0])
        self.assertEqual([(s["session"], s["identity"]) for s in sessions], [("s1", A), ("s2", None)])
        self.assertEqual((sessions[0]["start"], sessions[0]["end"]),
                         ("2026-11-20T10:00:00.000Z", "2026-11-20T10:30:00.000Z"))


class BothOperations(unittest.TestCase):
    def test_every_adapter_lists_by_person_and_fetches(self):
        folder = MONITORING / "adapters"
        seen = []
        for p in sorted(folder.glob("*.py")):
            if p.stem == "__init__":
                continue
            mod = importlib.import_module(f"monitoring.adapters.{p.stem}")
            cls = mod.Adapter
            self.assertTrue(interface.lists_by_user(cls), p.stem)
            self.assertIsNot(cls.fetch_records, interface.MonitoringSource.fetch_records, p.stem)
            seen.append(p.stem)
        self.assertEqual(set(seen), {"compliance_api", "generic", "langfuse", "otlp_file"})

    def test_base_does_not_count_as_listing(self):
        class BaseOnly(interface.MonitoringSource):
            def fetch_records(self, *a):
                return []
        self.assertFalse(interface.lists_by_user(BaseOnly()))

    def test_fetch_loads_the_adapter_with_parameters(self):
        from monitoring import fetch
        with tempfile.TemporaryDirectory() as d:
            ad = fetch.load_adapter("otlp_file", {"folder": d})
            self.assertEqual(ad.name, "otlp_file")
        for old, new in (("otlp_arquivo", "otlp_file"), ("generico", "generic")):
            with self.subTest(old=old), self.assertRaisesRegex(ValueError, new):
                fetch.load_adapter(old, {"folder": "x"})
        for bad in ("_privado", "Maiuscula", "../x"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                fetch.load_adapter(bad)
        with self.assertRaises(ValueError):
            fetch.load_adapter("otlp_file", {"does_not_exist": 1})


if __name__ == "__main__":
    unittest.main()
