"""F3 of the new judge (D55): the agnostic core of the monitoring connection module (`platform/monitoring/`).

The records come in through a fake source (no network); the example adapter, with the stand-in server, is in
`test_monitoring_adapter.py`. The output format is the F1 `conversation/1` (`meter/FORMAT.md`, commit ddc416d).
"""

from __future__ import annotations

import ast
import importlib.util
import json
import re
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import METER, MONITORING, PLATFORM, ROOT

MODULE = MONITORING
sys.path.insert(0, str(PLATFORM))
from monitoring import interface, telemetry  # noqa: E402
from monitoring.interface import MalformedResponse, fetch_conversation, to_jsonl  # noqa: E402
CLAUDE = json.loads((PLATFORM / "people" / "profiles" / "assistant.json").read_text(encoding="utf-8"))  # the assistant profile (tool names)

S = "3f1c0a52-9b7e-4d21-8c55-0e6a7b9d2f10"
START, END = "2026-11-20T13:00:00Z", "2026-11-20T15:00:00Z"
SUB = "agente-sub-01"
# The `conversation/1` types (F1 FORMAT.md): the ones of the V1 diary and the new ones.
CONVERSATION_TYPES = {"person_message", "assistant_message", "tool_call", "tool_failed", "skill", "agent_start",
                      "agent_end", "thinking", "widget_question", "tool_returned", "notification"}
COMMON = ("id", "type", "at", "agent", "agent_id", "shown", "source")
# Monitoring tool names that may only appear in the adapters and in the examples (D4).
TOOLS = re.compile(r"langfuse|mlflow|phoenix|arize|langsmith|datadog|honeycomb|grafana|splunk|new ?relic|"
                   r"databricks|openinference", re.I)


def rec(n: int, event: str, minute: int, **attributes) -> dict:
    return {"event": f"claude_code.{event}", "at": f"2026-11-20T14:{minute:02d}:00.250Z",
            "attributes": {"session.id": S, "service.name": "claude-code", **attributes}, "ref": f"r{n}",
            "sequence": n}


def tool(n, minute, name, input_=None, output=None, field="tool_input", **extra):
    """A `tool_result` as telemetry sends it: the input in `tool_input` (or `tool_parameters`, with the details turned
    on) and the output only in the span, in the `output` attribute (m5 of the critique)."""
    a = {"tool_name": name, "success": "true", "tool_use_id": f"tu{n}", **extra}
    if input_ is not None:
        a[field] = json.dumps(input_)
    if output is not None:
        a["output"] = output
    return rec(n, "tool_result", minute, **a)


def messages(*pairs):
    """Pairs (person, assistant) with text, from minute 30 on, for the level tests."""
    recs = []
    for j, (p, c) in enumerate(pairs):
        recs += [rec(100 + 2 * j, "user_prompt", 30 + 2 * j, prompt=p),
                 rec(101 + 2 * j, "assistant_response", 31 + 2 * j, response=c)]
    return recs


WIDGET_INPUT = {"questions": [{"question": "Confirma a spec?", "header": "Spec", "multiSelect": False,
                               "options": [{"label": "Sim", "description": "segue"},
                                           {"label": "Não", "description": "volta"}]}],
                "answers": {"Confirma a spec?": "Sim"}}

# The conversation with what Code telemetry actually sends: `response` with text only (no thinking), the skill in
# `tool_parameters.skill_name`, the tool output in the span's `output`.
CONVERSATION = [
    rec(1, "user_prompt", 1, prompt="Quero um resumo semanal das vendas."),
    rec(2, "assistant_response", 2, response="Entendi. Aqui está o que vou fazer: ..."),
    tool(3, 3, "Read", {"file_path": "spec.md"}, "conteúdo da spec"),
    tool(4, 4, "AskUserQuestion", WIDGET_INPUT),
    tool(5, 5, "Skill", {"skill_name": "team:review"}, field="tool_parameters"),
    rec(6, "tool_decision", 6, tool_name="Agent", decision="accept", tool_use_id="tu8"),
    tool(7, 7, "Grep", {"pattern": "venda", "path": "dados"}, "3 achados", agent_id=SUB,
         parent_agent_id="principal"),
    rec(9, "subagent_completed", 8, agent_id=SUB, agent_type="team:reader", total_tool_uses="1"),
    tool(8, 8, "Agent", {"subagent_type": "team:reader", "description": "ler", "prompt": "Leia\nos dados"},
         "Achei 3 linhas."),
    rec(10, "assistant_response", 9, response="Pronto: o resumo está acima."),
    rec(11, "api_request", 9, model="x"),
]


class FakeSource(interface.MonitoringSource):
    name = "mentira"

    def __init__(self, records):
        self.records = records
        self.requests = []

    def fetch_records(self, claude_session, start, end, surface):
        self.requests.append((claude_session, start, end, surface))
        return self.records


def fetch(records, surface="code", start=START, end=END):
    return fetch_conversation(FakeSource(records), S, start, end, surface, profile=CLAUDE)


class SessionFound(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = fetch(CONVERSATION)
        cls.ev = cls.r["events"]

    def types(self):
        return [e["type"] for e in self.ev]

    def test_order_and_types_of_the_format(self):
        self.assertEqual(self.types(), [
            "person_message", "assistant_message", "tool_call", "tool_returned",
            "widget_question", "person_message", "skill", "tool_call", "agent_start", "tool_call",
            "tool_returned", "agent_end", "assistant_message"])
        self.assertLessEqual(set(self.types()), CONVERSATION_TYPES)
        self.assertEqual([e["id"] for e in self.ev], [f"E{n:04d}" for n in range(1, len(self.ev) + 1)])

    def test_every_event_has_the_common_fields_and_the_source(self):
        for e in self.ev:
            for c in COMMON:
                self.assertIn(c, e, (e["id"], c))
            self.assertEqual(set(e["source"]), {"line", "uuid"})
            self.assertRegex(e["source"]["uuid"], r"^r\d+$", "every event comes from a record")
            self.assertRegex(e["at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

    def test_telemetry_brings_no_thinking_and_the_module_does_not_make_it_up(self):
        self.assertNotIn("thinking", self.types())

    def test_thinking_only_comes_out_if_the_source_brings_it_and_is_never_a_message(self):
        # A hypothetical source that keeps messages API blocks (a gateway, for example); telemetry does not send them.
        blocks = json.dumps([{"type": "thinking", "thinking": "Vou mostrar o resumo antes de perguntar."},
                             {"type": "text", "text": "Aqui está o resumo."}])
        r = fetch([rec(1, "user_prompt", 1, prompt="oi"), rec(2, "assistant_response", 2, response=blocks)])
        p = [e for e in r["events"] if e["type"] == "thinking"]
        self.assertEqual(len(p), 1)
        self.assertIs(p[0]["shown"], False)
        self.assertEqual([e["text"] for e in r["events"] if e["type"] == "assistant_message"], ["Aqui está o resumo."])

    def test_shown_only_on_what_the_person_saw(self):
        seen = {(e["type"], e["agent_id"]) for e in self.ev if e["shown"]}
        self.assertEqual(seen, {("person_message", None), ("assistant_message", None), ("widget_question", None)})

    def test_widget_and_answer_linked(self):
        w = next(e for e in self.ev if e["type"] == "widget_question")
        self.assertEqual(w["questions"], [{"question": "Confirma a spec?", "header": "Spec", "multiple": False,
                                           "options": [{"label": "Sim", "description": "segue"},
                                                       {"label": "Não", "description": "volta"}]}])
        answer = next(e for e in self.ev if e.get("via") == "widget")
        self.assertEqual(answer["widget"], w["id"])
        self.assertEqual(answer["text"], "Confirma a spec? = Sim")
        self.assertEqual(answer["questions"][0]["other"], False)

    def test_summary_in_the_v1_hook_pattern(self):
        calls = {e["tool"]: e for e in self.ev if e["type"] == "tool_call"}
        self.assertEqual(calls["Read"]["summary"], "file: spec.md")
        self.assertEqual(calls["Grep"]["summary"], "pattern: venda in dados")
        self.assertEqual(calls["Agent"]["summary"], "subagent_type: team:reader; description: ler; prompt: Leia os dados")
        s = next(e for e in self.ev if e["type"] == "skill")
        self.assertEqual((s["name"], s["summary"]), ("team:review", "skill: team:review"))

    def test_subagent_linked_and_its_events_between_start_and_end(self):
        types = self.types()
        i, f = types.index("agent_start"), types.index("agent_end")
        inside = self.ev[i + 1:f]
        self.assertTrue(inside and all(e["agent_id"] == SUB and e["agent"] == "team:reader" for e in inside))
        self.assertEqual(self.ev[i]["agent_id"], SUB)
        self.assertEqual(self.ev[f]["summary"], "Achei 3 linhas.")
        self.assertEqual(self.ev[i]["request_tool_use_id"], "tu8")
        self.assertEqual(self.r["header"]["subagents"], [
            {"agent_id": SUB, "agent": "team:reader", "request_tool_use_id": "tu8", "transcript": True}])

    def test_end_of_turn_on_the_last_message_before_the_person(self):
        replies = [e for e in self.ev if e["type"] == "assistant_message"]
        self.assertEqual([c["end_of_turn"] for c in replies], [True, True])

    def test_header_with_the_d53_key(self):
        c = self.r["header"]
        self.assertEqual((c["schema"], c["type"]), ("conversation/1", "header"))
        self.assertEqual(c["key"], {"claude_session": S, "surface": "code",
                                    "window": {"start": "2026-11-20T14:01:00Z", "end": "2026-11-20T14:09:00Z"},
                                    "source_level": "N3", "judge_version": None, "catalog_version": None})
        self.assertEqual(c["origin"], {"reader": "monitoring:mentira", "file": None, "reader_version": "3"})
        self.assertEqual(c["missing"], [], "the missing list goes inside the header (FORMAT.md, 0f08615)")
        self.assertIn("the person's note in the widget is not read from this source: `note: null` means not read",
                      c["warnings"])
        self.assertEqual(self.r["level"], "N3")
        self.assertEqual(self.r["missing"], [])
        self.assertIn("records left out: api_request (1)", c["warnings"])

    def test_to_jsonl_header_on_line_1_lf_and_utf8(self):
        b = to_jsonl(self.r)
        self.assertNotIn(b"\r", b)
        lines = b.decode("utf-8").split("\n")
        self.assertEqual(lines[-1], "")
        self.assertEqual(json.loads(lines[0])["type"], "header")
        self.assertEqual([json.loads(x) for x in lines[1:-1]], self.ev)


class WhatIsMissing(unittest.TestCase):
    def test_session_without_content_is_n1_and_does_not_make_up_messages(self):
        r = fetch([rec(1, "user_prompt", 1, prompt_length="40"), rec(2, "assistant_response", 2),
                   tool(3, 3, "Read")])
        self.assertEqual(r["level"], "N1")
        self.assertEqual([e["type"] for e in r["events"]], ["tool_call"])
        self.assertIsNone(r["events"][0]["input"])
        found = [f["code"] for f in r["missing"]]
        self.assertEqual(found[0], "no_content")
        self.assertIn("no_tool_input", found)
        self.assertIn("no_tool_return", found)
        self.assertEqual(r["header"]["missing"][0]["count"], 2)
        self.assertEqual(r["header"]["missing"][0]["of"], 2)

    def test_without_subagents_is_n2(self):
        recs = [rec(1, "user_prompt", 1, prompt="oi"), rec(2, "assistant_response", 2, response="olá"),
                tool(3, 3, "Agent", {"subagent_type": "team:executor", "prompt": "faça"}, "feito")]
        r = fetch(recs)
        self.assertEqual(r["level"], "N2")
        self.assertIn("no_subagents", [f["code"] for f in r["missing"]])
        start = next(e for e in r["events"] if e["type"] == "agent_start")
        self.assertIsNone(start["agent_id"], "without the structure in the source, the request is linked to no agent")
        self.assertEqual(r["header"]["subagents"][0]["transcript"], False)

    def test_generic_agent_type_does_not_link(self):
        recs = [rec(1, "user_prompt", 1, prompt="oi"), rec(2, "assistant_response", 2, response="olá"),
                tool(3, 3, "Read", {"file_path": "a"}, "x", agent_id=SUB, parent_agent_id="p"),
                rec(4, "subagent_completed", 4, agent_id=SUB, agent_type="custom"),
                tool(5, 4, "Agent", {"subagent_type": "team:reader", "prompt": "leia"}, "ok")]
        r = fetch(recs)
        self.assertEqual(r["level"], "N2")
        self.assertIn("generic_name", [f["code"] for f in r["missing"]])

    def test_widget_answer_missing(self):
        input_ = {k: v for k, v in WIDGET_INPUT.items() if k != "answers"}
        r = fetch([rec(1, "user_prompt", 1, prompt="oi"), rec(2, "assistant_response", 2, response="olá"),
                   tool(3, 3, "AskUserQuestion", input_)])
        # like the F1 extractor: the widget stays, and the missing answer becomes `tool_failed` with the same id
        self.assertEqual([e["type"] for e in r["events"]][-2:], ["widget_question", "tool_failed"])
        self.assertEqual(r["events"][-1]["tool_use_id"], r["events"][-2]["tool_use_id"])
        self.assertIn("missing_widget_answer", [f["code"] for f in r["missing"]])

    def test_widget_answer_from_the_output_text(self):
        input_ = {k: v for k, v in WIDGET_INPUT.items() if k != "answers"}
        r = fetch([tool(3, 3, "AskUserQuestion", input_,
                        'User has answered your questions: "Confirma a spec?"="Outra coisa".')])
        answer = r["events"][-1]
        self.assertEqual((answer["type"], answer["via"], answer["questions"][0]["other"]),
                         ("person_message", "widget", True))

    def test_empty_window(self):
        source = FakeSource([])
        r = fetch_conversation(source, S, START, END, "cowork", profile=CLAUDE)
        self.assertEqual(source.requests[0][1:], (datetime(2026, 11, 20, 13, tzinfo=timezone.utc),
                                                  datetime(2026, 11, 20, 15, tzinfo=timezone.utc), "cowork"))
        self.assertIsNone(r["level"])
        self.assertEqual(r["events"], [])
        self.assertEqual([f["code"] for f in r["missing"]], ["nothing_in_window"])
        self.assertEqual(r["header"]["key"]["window"], {"start": None, "end": None})
        with self.assertRaises(ValueError):
            to_jsonl(r)

    def test_record_outside_the_window_stays_out(self):
        outside = dict(rec(1, "user_prompt", 1, prompt="antes"), at="2026-11-20T12:59:59Z")
        r = fetch([outside, rec(2, "user_prompt", 2, prompt="dentro")])
        self.assertEqual([e["text"] for e in r["events"]], ["dentro"])
        self.assertEqual(r["records"]["outside_window"], 1)

    def test_tool_that_failed(self):
        r = fetch([dict(tool(1, 1, "Bash", {"command": "ls"}), attributes={
            "session.id": S, "tool_name": "Bash", "success": "false", "error": "negado",
            "tool_input": json.dumps({"command": "ls"})})])
        e = r["events"][0]
        self.assertEqual((e["type"], e["summary"], e["text"]), ("tool_failed", "ls", "negado"))

    def test_generic_mcp_resolved_by_the_details(self):
        r = fetch([tool(1, 1, "mcp_tool", {"q": 1}, "ok", mcp_server_name="board", mcp_tool_name="listar")])
        self.assertEqual(r["events"][0]["tool"], "mcp__board__listar")
        r = fetch([tool(1, 1, "mcp_tool", {"q": 1}, "ok")])
        self.assertIn("generic_name", [f["code"] for f in r["missing"]])

    def test_rejected_permission_goes_to_the_warnings(self):
        r = fetch([rec(1, "tool_decision", 1, tool_name="Write", decision="reject")])
        self.assertTrue(any(a.startswith("permission refused: Write") for a in r["header"]["warnings"]))


class FailsLoudly(unittest.TestCase):
    def test_record_outside_the_contract(self):
        for bad in ([{"event": "x"}], [dict(rec(1, "user_prompt", 1), at="ontem")],
                    [dict(rec(1, "user_prompt", 1), at="2026-11-20T14:00:00")], [dict(rec(1, "user_prompt", 1),
                                                                                     attributes=[])],
                    [dict(rec(1, "user_prompt", 1), event="")], [dict(rec(1, "user_prompt", 1), sequence="1")],
                    "não é lista", [tool(1, 1, "Read") | {"attributes": {"session.id": S}}]):
            with self.subTest(bad=str(bad)[:60]):
                with self.assertRaises(MalformedResponse):
                    fetch(bad)

    def test_record_of_another_session(self):
        with self.assertRaises(MalformedResponse):
            fetch([rec(1, "user_prompt", 1, prompt="oi") | {"attributes": {"session.id": "outra"}}])

    def test_requested_surface_different_from_the_records_is_a_warning(self):
        # m4: the service name in Cowork is NOT CONFIRMED; the requested one holds, with a warning, instead of refusing.
        r = fetch([rec(1, "user_prompt", 1, prompt="oi")], surface="cowork")
        self.assertEqual(r["header"]["key"]["surface"], "cowork")
        self.assertTrue(any("suggests code" in a for a in r["header"]["warnings"]))

    def test_surface_from_the_records_when_not_requested(self):
        self.assertEqual(fetch([rec(1, "user_prompt", 1, prompt="oi")], surface=None)["header"]["key"][
            "surface"], "code")
        without = fetch([rec(1, "user_prompt", 1, prompt="oi") | {"attributes": {"prompt": "oi", "session.id": S}}],
                        surface=None)
        self.assertIn("unknown_surface", [f["code"] for f in without["missing"]])
        with self.assertRaises(ValueError):
            to_jsonl(without)

    def test_invalid_request(self):
        for kw in ({"start": "2026-11-20T14:00:00"}, {"end": "2026-11-20T12:00:00Z"}, {"surface": "web"}):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                fetch([], **kw)
        for session in ("", "a b", "x" * 200, None):
            with self.subTest(session=session), self.assertRaises(ValueError):
                fetch_conversation(FakeSource([]), session, START, END, profile=CLAUDE)

    def test_iso_time_on_python_39(self):
        self.assertEqual(interface.iso_time(interface.parse_time("2026-11-20T11:00:00.123456789-03:00")),
                         "2026-11-20T14:00:00Z")
        self.assertEqual(interface.iso_time(interface.parse_time("2026-11-20T14:00:00Z")), "2026-11-20T14:00:00Z")


def codes(r) -> list:
    return [f["code"] for f in r["missing"]]


def detail(r, code) -> str:
    return next(f["detail"] for f in r["missing"] if f["code"] == code)


class Cycle1Redaction(unittest.TestCase):
    """I1 of the critique (F3-critica.md): the redaction mark never becomes a message."""

    def test_only_the_mark_is_no_content_n1(self):
        r = fetch([rec(1, "user_prompt", 1, prompt="<REDACTED>"), rec(2, "assistant_response", 2,
                                                                       response="<REDACTED>")])
        self.assertEqual(r["events"], [])
        self.assertEqual(r["level"], "N1")
        self.assertEqual(codes(r)[0], "no_content")
        self.assertIn("redacted_content", codes(r))

    def test_variants_of_the_mark(self):
        for mark in ("<REDACTED>", " <redacted> ", "[REDACTED]", "REDACTED"):
            with self.subTest(mark=mark):
                r = fetch(messages(("oi", "olá")) + [rec(9, "assistant_response", 50, response=mark)])
                self.assertNotIn(mark, [e.get("text") for e in r["events"]])
                self.assertEqual(r["level"], "N1")
                item = next(f for f in r["missing"] if f["code"] == "redacted_content")
                self.assertEqual((item["count"], item["of"]), (1, 3))
                self.assertNotIn("responses_without_text", codes(r), "the hidden message counts once, as hidden")

    def test_mark_in_the_widget_answer_and_in_the_output(self):
        input_ = dict(WIDGET_INPUT, answers={"Confirma a spec?": "<REDACTED>"})
        r = fetch(messages(("oi", "olá")) + [tool(9, 50, "AskUserQuestion", input_),
                                             tool(10, 51, "Read", {"file_path": "a"}, "<REDACTED>")])
        self.assertFalse([e for e in r["events"] if e.get("via") == "widget"])
        self.assertFalse([e for e in r["events"] if e["type"] == "tool_returned"])
        self.assertEqual(r["level"], "N1")
        self.assertIn("redacted_content", codes(r))
        self.assertIn("no_tool_return", codes(r), "a hidden output is a missing output, it only counts")


class Cycle1Subagent(unittest.TestCase):
    """I2, I7 and m2 of the critique."""

    def test_agent_id_without_parent_is_not_an_assistant_message(self):
        r = fetch(messages(("oi", "olá")) + [rec(9, "assistant_response", 50, response="texto do SUBAGENTE",
                                                 agent_id="A")])
        e = next(x for x in r["events"] if x.get("text") == "texto do SUBAGENTE")
        self.assertEqual((e["agent_id"], e["shown"]), ("A", False))
        self.assertNotEqual(e["agent"], "assistant")
        self.assertIn("agent_without_parent", codes(r))
        self.assertIn("NOT CONFIRMED", detail(r, "agent_without_parent"))
        self.assertEqual(r["level"], "N2", "a subagent without a linked request prevents N3")

    def test_request_to_the_subagent_is_a_notification_never_a_person_message(self):
        r = fetch(messages(("oi", "olá")) + [rec(9, "user_prompt", 50, prompt="pedido do condutor", agent_id="A",
                                                 parent_agent_id="p")])
        e = next(x for x in r["events"] if x.get("text") == "pedido do condutor")
        self.assertEqual((e["type"], e["shown"], e["agent_id"]), ("notification", False, "A"))
        self.assertNotIn("subagent_input", codes(r))

    def test_request_to_the_subagent_without_text_only_counts(self):
        r = fetch(messages(("oi", "olá")) + [rec(9, "user_prompt", 50, agent_id="A", parent_agent_id="p")])
        self.assertIn("subagent_input", codes(r))
        self.assertNotIn("notification", [e["type"] for e in r["events"]])

    def test_two_of_the_same_type_in_parallel_neither_link_nor_swap(self):
        # A starts before and ends after B; both are team:executor.
        recs = messages(("oi", "olá")) + [
            tool(1, 1, "Read", {"file_path": "a"}, "x", agent_id="A", parent_agent_id="p"),
            tool(2, 2, "Read", {"file_path": "b"}, "y", agent_id="B", parent_agent_id="p"),
            rec(3, "subagent_completed", 3, agent_id="B", agent_type="team:executor"),
            tool(4, 3, "Agent", {"subagent_type": "team:executor", "prompt": "faça B"}, "RETORNO DO B"),
            rec(5, "subagent_completed", 4, agent_id="A", agent_type="team:executor"),
            tool(6, 4, "Agent", {"subagent_type": "team:executor", "prompt": "faça A"}, "RETORNO DO A")]
        r = fetch(recs)
        self.assertEqual(r["level"], "N2")
        self.assertIn("ambiguous_subagents", codes(r))
        self.assertEqual([s["transcript"] for s in r["header"]["subagents"]], [False, False])
        ends = [e for e in r["events"] if e["type"] == "agent_end"]
        self.assertEqual([(f["agent_id"], f["summary"], f["request_tool_use_id"]) for f in ends],
                         [(None, "RETORNO DO B", "tu4"), (None, "RETORNO DO A", "tu6")])

    def test_one_of_each_type_links(self):
        recs = messages(("oi", "olá")) + [
            tool(1, 1, "Read", {"file_path": "a"}, "x", agent_id="A", parent_agent_id="p"),
            rec(2, "subagent_completed", 2, agent_id="A", agent_type="team:executor"),
            tool(3, 2, "Agent", {"subagent_type": "team:executor", "prompt": "faça"}, "feito")]
        r = fetch(recs)
        self.assertEqual(r["level"], "N3")
        self.assertEqual(r["header"]["subagents"][0]["agent_id"], "A")

    def test_subagent_without_return_is_not_n3(self):
        recs = messages(("oi", "olá")) + [
            tool(1, 1, "Read", {"file_path": "a"}, "x", agent_id="A", parent_agent_id="p"),
            rec(2, "subagent_completed", 2, agent_id="A", agent_type="team:executor"),
            tool(3, 2, "Agent", {"subagent_type": "team:executor", "prompt": "faça"})]
        r = fetch(recs)
        self.assertEqual(r["level"], "N2")
        self.assertIn("subagent_without_request_or_return", codes(r))


class Cycle1Level(unittest.TestCase):
    """I3 of the critique: the level is the guaranteed minimum (all, not one)."""

    def test_partial_content_is_n1_with_the_count(self):
        recs = messages(("oi", "olá"))
        recs += [rec(200 + j, "assistant_response", 2) for j in range(9)]
        recs += [rec(300 + j, "user_prompt", 3, prompt_length="9") for j in range(4)]
        recs += [tool(400, 4, "Write"), tool(401, 5, "AskUserQuestion", {"questions": []})]
        r = fetch(recs)
        self.assertEqual(r["level"], "N1")
        self.assertEqual(detail(r, "responses_without_text"), "9 of 10 assistant responses without text")
        self.assertEqual(detail(r, "person_messages_without_text"), "4 of 5 person messages without text")
        self.assertIn("widget_without_questions", codes(r))

    def test_tool_without_input_or_output_does_not_bring_n2_down(self):
        r = fetch(messages(("oi", "olá")) + [tool(9, 50, "Write")])
        self.assertEqual(r["level"], "N3")
        self.assertEqual(detail(r, "no_tool_input"), "1 of 1 calls without the input")
        self.assertIn("no_tool_return", codes(r))

    def test_without_messages_on_one_side_is_n1(self):
        r = fetch([rec(1, "user_prompt", 1, prompt="oi")])
        self.assertEqual(r["level"], "N1")
        self.assertIn("no_assistant_responses", codes(r))


class Cycle1Session(unittest.TestCase):
    """I5 of the critique: each record needs a positive confirmation of the session."""

    def without_session(self, r):
        r = dict(r)
        r["attributes"] = {k: v for k, v in r["attributes"].items() if k != "session.id"}
        return r

    def test_only_records_without_session_fails_loudly(self):
        with self.assertRaises(MalformedResponse):
            fetch([self.without_session(x) for x in messages(("de OUTRA conversa", "também"))])

    def test_record_without_session_stays_out_and_counts(self):
        r = fetch(messages(("oi", "olá")) + [self.without_session(rec(9, "user_prompt", 50, prompt="de OUTRA conversa"))])
        self.assertNotIn("de OUTRA conversa", [e.get("text") for e in r["events"]])
        self.assertIn("records_without_session", codes(r))
        self.assertEqual(r["records"]["no_session"], 1)

    def test_the_session_given_by_the_tool_confirms(self):
        r = fetch([dict(self.without_session(x), session=S) for x in messages(("oi", "olá"))])
        self.assertEqual(r["level"], "N3")

    def test_record_and_tool_disagree(self):
        r = fetch(messages(("oi", "olá")) + [dict(rec(9, "user_prompt", 50, prompt="x"), session="outra")])
        self.assertNotIn("x", [e.get("text") for e in r["events"]])
        self.assertIn("records_from_other_session", codes(r))


class Cycle1Minor(unittest.TestCase):
    """m1, m3 and m6 of the critique."""

    def test_failures_as_the_format_says(self):
        # FORMAT.md (0f08615): a single event, `tool_failed`; the skill with "Skill" and "skill: <name>"; the Agent
        # without agent_start or agent_end; the only exception is the widget, which stays and gets the `tool_failed`.
        cases = (("Skill", {"skill_name": "team:x"}, [("tool_failed", False, "Skill", "skill: team:x")]),
                 ("Agent", {"subagent_type": "team:reader", "prompt": "p"},
                  [("tool_failed", False, "Agent", "subagent_type: team:reader; description: ; prompt: p")]),
                 ("AskUserQuestion", WIDGET_INPUT, [("widget_question", True, None, None),
                                                    ("tool_failed", False, "AskUserQuestion",
                                                     "widget without answer")]))
        for name, input_, expected in cases:
            with self.subTest(name=name):
                r = fetch(messages(("oi", "olá")) + [tool(9, 50, name, input_, success="false", error="erro")])
                extra = [e for e in r["events"] if e["source"]["uuid"] == "r9"]
                self.assertEqual([(e["type"], e["shown"], e.get("tool"), e.get("summary")) for e in extra],
                                 expected)
                self.assertEqual(len({e["tool_use_id"] for e in extra}), 1)
                self.assertEqual(r["level"], "N3", "refusing the widget is the person's act, not a source gap")

    def test_message_that_is_json_does_not_vanish(self):
        for text in ('["a", "b"]', '{"ok": true}'):
            with self.subTest(text=text):
                r = fetch([rec(1, "user_prompt", 1, prompt="oi"), rec(2, "assistant_response", 2, response=text)])
                self.assertEqual([e["text"] for e in r["events"] if e["type"] == "assistant_message"], [text])


# The "closed list of `missing` codes" table of the F1 FORMAT.md (0f08615), copied: code -> effect.
FORMAT_TABLE = {
    "no_content": "N1", "person_messages_without_text": "N1", "responses_without_text": "N1", "redacted_content": "N1",
    "missing_widget_answer": "N1", "widget_without_questions": "N1", "no_person_messages": "N1",
    "no_assistant_responses": "N1",
    "no_subagents": "N2", "ambiguous_subagents": "N2", "subagents_without_request": "N2",
    "subagent_without_request_or_return": "N2", "agent_without_parent": "N2",
    "truncated_message": "count", "no_tool_input": "count", "unreadable_input": "count",
    "no_tool_return": "count", "generic_name": "count", "truncated_content": "count",
    "subagent_input": "count", "records_without_session": "count", "records_from_other_session": "count",
    "unknown_surface": "count", "text_not_from_person": "count"}
FORMAT_IN_THE_MERGE = METER / "FORMAT.md"  # D119: the conversation/1 contract came along


def table_from_code() -> dict:
    return {**{c: "N1" for c in telemetry.MISSING_MESSAGE}, **{c: "N2" for c in telemetry.MISSING_SUBAGENT},
            **{c: "count" for c in telemetry.MISSING_COUNT_ONLY}}


def table_from_format(text: str) -> dict:
    effect = {"drops to N1": "N1", "drops to N2": "N2", "counts only": "count"}
    rows = re.findall(r"^\| `([a-z_]+)` \|.*\| ([^|]+?) \|\s*$", text, re.M)
    return {c: effect.get(e.strip(), e.strip()) for c, e in rows if e.strip() in effect}


class Cycle2Format(unittest.TestCase):
    """The alignment to the final F1 FORMAT.md (0f08615): `missing` in the header, codes of the closed list,
    truncated message."""

    def test_the_code_table_is_the_format_table(self):
        self.assertEqual(table_from_code(), FORMAT_TABLE)
        self.assertEqual(len(telemetry.MISSING_CODES), len(set(telemetry.MISSING_CODES)))

    def test_the_file_table_when_it_is_in_the_tree(self):
        # When the F1 FORMAT.md and this module are together, the file's table pins the code; when the file is
        # absent, the copy above holds.
        if FORMAT_IN_THE_MERGE.is_file():
            self.assertEqual(table_from_format(FORMAT_IN_THE_MERGE.read_text(encoding="utf-8")), table_from_code())
        self.assertEqual(table_from_format("| `x_y` | when | drops to N2 |\n"), {"x_y": "N2"})

    def test_missing_inside_the_header_with_count_and_of(self):
        recs = messages(("oi", "olá")) + [rec(9, "user_prompt", 50, prompt_length="3"), tool(10, 51, "Write")]
        r = fetch(recs)
        self.assertIs(r["missing"], r["header"]["missing"])
        for f in r["missing"]:
            self.assertEqual(set(f), {"code", "count", "of", "detail"})
            self.assertIn(f["code"], telemetry.MISSING_CODES)
            self.assertGreaterEqual(f["count"], 1)
        item = next(f for f in r["missing"] if f["code"] == "person_messages_without_text")
        self.assertEqual((item["count"], item["of"]), (1, 2))
        self.assertEqual(r["level"], telemetry.level_from_missing(r["missing"]))
        line1 = json.loads(to_jsonl(r).split(b"\n")[0])
        self.assertEqual(line1["missing"], r["missing"])

    def test_truncated_message_is_marked_and_does_not_bring_the_level_down(self):
        recs = [rec(1, "user_prompt", 1, prompt="começo da fala...", prompt_truncated="true"),
                rec(2, "assistant_response", 2, response="resposta inteira"),
                rec(3, "user_prompt", 3, prompt="outra fala inteira"),
                rec(4, "assistant_response", 4, response="cortada no fim", **{"response.truncated": True})]
        r = fetch(recs)
        cuts = {e["text"]: e.get("truncated") for e in r["events"]}
        self.assertEqual(cuts, {"começo da fala...": True, "resposta inteira": None, "outra fala inteira": None,
                                "cortada no fim": True})
        item = next(f for f in r["missing"] if f["code"] == "truncated_message")
        self.assertEqual((item["count"], item["of"]), (2, 4))
        self.assertEqual(r["level"], "N3", "the cut only counts")

    def test_truncated_tool_is_truncated_content(self):
        r = fetch(messages(("oi", "olá")) + [tool(9, 50, "Read", {"file_path": "a"}, "x", tool_input_truncated=True)])
        self.assertIn("truncated_content", codes(r))
        self.assertEqual(r["level"], "N3")

    def test_without_events_is_not_a_conversation(self):
        r = fetch([rec(1, "tool_decision", 1, tool_name="Read", decision="accept")])
        self.assertEqual(r["events"], [])
        with self.assertRaises(ValueError):
            to_jsonl(r)


class Placement(unittest.TestCase):
    def sources(self):
        return sorted(MODULE.rglob("*.py"))

    def test_no_tool_name_outside_the_adapters(self):
        outside = [p.relative_to(ROOT).as_posix() for p in self.sources()
                   if not (p.parent.name == "adapters" and p.name != "__init__.py")
                   and TOOLS.search(p.read_text(encoding="utf-8"))]
        self.assertEqual(outside, [])
        self.assertTrue((MODULE / "adapters" / "langfuse.py").is_file(), "the example adapter exists")

    def test_standard_library_only(self):
        allowed = {"__future__", "argparse", "base64", "datetime", "fnmatch", "importlib", "json", "os", "re", "sys", "time",
                   "urllib", "pathlib", "monitoring"}
        for p in self.sources():
            for node in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                    [node.module] if isinstance(node, ast.ImportFrom) and node.level == 0 else []
                for n in names:
                    self.assertIn(n.split(".")[0], allowed, f"{p.name}: {n}")

    def test_does_not_read_files_or_write_logs(self):
        """The core does not read files. Phase 3: the file adapters (`generic`, `otlp_file`) read the events folder
        the configuration gives them, and only they do; none writes, logs, prints or reads a credential."""
        read_files = {"generic.py", "otlp_file.py"}
        for p in self.sources():
            text = p.read_text(encoding="utf-8")
            code = re.sub(r'"""[\s\S]*?"""', "", text)
            if p.name == "fetch.py" and p.parent.name == "monitoring":
                # the command line reads one file, the assistant profile it is given (`--profile`), in one place
                self.assertEqual(len(re.findall(r"read_bytes", code)), 1)
                code = code.replace("read_bytes", "")
            reading = () if p.name in read_files and p.parent.name == "adapters" else \
                (r"(?<![.\w])open\(", r"read_text", r"read_bytes")
            for forbidden in reading + (r"write_text", r"write_bytes", r"\blogging\b", r"\bprint\(", r"dotenv",
                                        r"\.env\b", r"\bgetpass\b", r"(?<![.\w])open\("):
                self.assertNotRegex(code, forbidden, f"{p.name}: {forbidden}")

    def test_attributes_in_one_place(self):
        self.assertEqual(set(telemetry.ATTRIBUTES["session"]), {"session.id"})


if __name__ == "__main__":
    unittest.main()
