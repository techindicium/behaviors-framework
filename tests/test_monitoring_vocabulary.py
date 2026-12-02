"""The neutral vocabulary of the monitoring core (`platform/monitoring/vocabulary.py`): the same conversation, from two
assistants that name everything differently, reaches the same concepts.

The second assistant is fictitious (its tools, its surface, its events and its attributes are invented); its export
goes through the same file adapter (`otlp_file`) as the first one, with its own profile.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PLATFORM  # noqa: E402

sys.path.insert(0, str(PLATFORM))
from monitoring.usage import skill_calls  # noqa: E402
from monitoring.adapters import otlp_file  # noqa: E402
from monitoring.interface import fetch_conversation  # noqa: E402
from monitoring.vocabulary import CONCEPTS, VocabularyRejected, vocabulary  # noqa: E402
from test_monitoring_files import kv  # noqa: E402

CLAUDE = json.loads((PLATFORM / "people" / "profiles" / "assistant.json").read_text(encoding="utf-8"))

FICTITIOUS = {"schema": "assistant-profile/1", "telemetry": {
    "surfaces": {"estudio": {"service_names": ["ficticio-estudio"]}},
    "tools": {"skill_use": ["CarregarHabilidade"], "subagent": ["Delegar"], "question_to_person": ["Perguntar"],
              "external_tool": ["Externa"], "file_access": ["AbrirArquivo"], "file_search": ["Procurar"],
              "shell": ["Terminal"]},
    "generic_names": ["Externa"],
    "external_tool_name": "ext:{server}/{tool}",
    "inputs": {"skill_use": {"name": ["habilidade"]},
               "subagent": {"type": ["tipo"], "description": ["descricao"], "request": ["pedido"]},
               "question_to_person": {"questions": ["perguntas"], "question": ["texto"], "header": ["titulo"],
                                      "options": ["opcoes"], "label": ["rotulo"], "description": ["detalhe"],
                                      "multiple": ["varias"], "answers": ["respostas"]},
               "external_tool": {"server": ["servidor_externo"], "tool": ["ferramenta_externa"]},
               "file_access": {"file": ["caminho"]},
               "file_search": {"pattern": ["padrao"], "path": ["pasta"]},
               "shell": {"command": ["linha"]}},
    "events": {"fala_da_pessoa": "user_prompt", "fala_da_ia": "assistant_response", "uso_de_ferramenta": "tool_result",
               "pedido_ao_modelo": "api_request"},
    "attributes": {"fala": "prompt", "texto_ia": "response", "ferramenta": "tool_name", "entrada": "tool_input",
                   "saida": "output", "ok": "success", "agente.id": "agent_id", "agente.tipo": "agent_type",
                   "agente.pai": "parent_agent_id", "servico": "service.name", "conta": "user.account_uuid"}}}

S = "5b1d2c3e-0000-4000-8000-00000000f001"
PERSON = "pessoa-f@exemplo.invalid"
START, END = "2026-11-20T00:00:00Z", "2026-11-21T00:00:00Z"
QUESTION = "Qual formato?"


def otlp(event, minute, service, session=S, **attributes):
    attrs = {"event.name": event, "event.timestamp": f"2026-11-20T10:{minute:02d}:00.000Z", "session.id": session,
             "user.email": PERSON, "event.sequence": minute, **attributes}
    return {"resourceLogs": [{"resource": {"attributes": [kv("service.name", service)]},
                              "scopeLogs": [{"logRecords": [{"attributes": [kv(k, v) for k, v in attrs.items()]}]}]}]}


def conversation(names: dict, service: str) -> list:
    """One conversation, written with an assistant's names: `names` maps the meaning to that assistant's name."""
    n = names
    j = json.dumps

    def tool(minute, which, tool_input=None, output=None, **extra):
        a = {n["tool_name"]: n[which], n["success"]: "true", **extra}
        if tool_input is not None:
            a[n["tool_input"]] = j(tool_input)
        if output is not None:
            a[n["output"]] = output
        return otlp(n["tool_result"], minute, service, **a)

    return [
        otlp(n["user_prompt"], 1, service, **{n["prompt"]: "Monte o resumo semanal."}),
        tool(2, "skill", {n["skill_name"]: "time:resumo"}),
        tool(3, "file", {n["file_field"]: "/dados/vendas.csv"}, "linhas"),
        tool(4, "search", {n["pattern"]: "*.csv", n["path"]: "/dados"}, "vendas.csv"),
        tool(5, "shell", {n["command"]: "wc -l vendas.csv"}, "42"),
        tool(6, "widget", {n["questions"]: [{n["question"]: QUESTION, n["header"]: "Formato",
                                             n["options"]: [{n["label"]: "PDF", n["description"]: "arquivo"}],
                                             n["multiple"]: False}],
                           n["answers"]: {QUESTION: "PDF"}}),
        tool(7, "external", None, "planilha lida", **{n["server"]: "planilhas", n["tool"]: "ler"}),
        tool(8, "subagent", {n["type"]: "revisor", n["sub_description"]: "revisa", n["request"]: "Revise o resumo."},
             "Revisado."),
        otlp(n["assistant_response"], 8, service, **{n["response"]: "Revisei.", n["agent_id"]: "ag-1",
                                                     n["agent_type"]: "revisor", n["parent"]: "principal"}),
        otlp(n["assistant_response"], 9, service, **{n["response"]: "Pronto: o resumo está em PDF."}),
    ]


CLAUDE_NAMES = {"user_prompt": "user_prompt", "assistant_response": "assistant_response", "tool_result": "tool_result",
                "prompt": "prompt", "response": "response", "tool_name": "tool_name", "tool_input": "tool_input",
                "output": "output", "success": "success", "agent_id": "agent_id", "agent_type": "agent_type",
                "parent": "parent_agent_id",
                "skill": "Skill", "file": "Read", "search": "Grep", "shell": "Bash", "widget": "AskUserQuestion",
                "external": "mcp_tool", "subagent": "Agent",
                "skill_name": "skill", "file_field": "file_path", "pattern": "pattern", "path": "path",
                "command": "command", "questions": "questions", "question": "question", "header": "header",
                "options": "options", "label": "label", "description": "description", "multiple": "multiSelect",
                "answers": "answers", "server": "mcp_server_name", "tool": "mcp_tool_name", "type": "subagent_type",
                "sub_description": "description",
                "request": "prompt"}
FICTITIOUS_NAMES = {"user_prompt": "fala_da_pessoa", "assistant_response": "fala_da_ia",
                    "tool_result": "uso_de_ferramenta", "prompt": "fala", "response": "texto_ia",
                    "tool_name": "ferramenta", "tool_input": "entrada", "output": "saida", "success": "ok",
                    "agent_id": "agente.id", "agent_type": "agente.tipo", "parent": "agente.pai",
                    "skill": "CarregarHabilidade", "file": "AbrirArquivo", "search": "Procurar", "shell": "Terminal",
                    "widget": "Perguntar", "external": "Externa", "subagent": "Delegar",
                    "skill_name": "habilidade", "file_field": "caminho", "pattern": "padrao", "path": "pasta", "command": "linha",
                    "questions": "perguntas", "question": "texto", "header": "titulo", "options": "opcoes",
                    "label": "rotulo", "description": "detalhe", "multiple": "varias", "answers": "respostas",
                    "server": "servidor_externo", "tool": "ferramenta_externa", "type": "tipo",
                    "sub_description": "descricao", "request": "pedido"}


class SameConceptsFromTwoAssistants(unittest.TestCase):
    def fetch(self, names, service, profile):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        records = conversation(names, service)
        (folder / "export.jsonl").write_bytes(b"".join(json.dumps(r).encode("utf-8") + b"\n" for r in records))
        ad = otlp_file.Adapter(str(folder))
        (listed,) = ad.list_user_sessions(PERSON, START, END)
        surface = vocabulary(profile).listing_surface(listed["surface"])
        return fetch_conversation(ad, S, START, END, surface, profile=profile)

    def setUp(self):
        self.claude = self.fetch(CLAUDE_NAMES, "claude-code", CLAUDE)
        self.other = self.fetch(FICTITIOUS_NAMES, "ficticio-estudio", FICTITIOUS)

    def test_the_surface_comes_from_each_profile(self):
        self.assertEqual(self.claude["header"]["key"]["surface"], "code")
        self.assertEqual(self.other["header"]["key"]["surface"], "estudio")

    def test_the_same_events_except_the_tool_s_own_names(self):
        def neutral(result):
            # `tool` and `input` keep each assistant's own names, as it called them; the rest is the same
            return [{k: v for k, v in e.items() if k not in ("tool", "input", "source")} for e in result["events"]]
        self.assertEqual(neutral(self.claude), neutral(self.other))
        self.assertEqual(self.claude["missing"], self.other["missing"])
        self.assertEqual(self.claude["level"], self.other["level"])

    def test_each_concept_is_read(self):
        events = self.other["events"]
        by_type = {}
        for e in events:
            by_type.setdefault(e["type"], []).append(e)
        self.assertEqual([(e["tool"], e["name"]) for e in by_type["skill"]], [("CarregarHabilidade", "time:resumo")])
        calls = {e["tool"]: e["summary"] for e in by_type["tool_call"]}
        self.assertEqual(calls["AbrirArquivo"], "file: /dados/vendas.csv")
        self.assertEqual(calls["Procurar"], "pattern: *.csv in /dados")
        self.assertEqual(calls["Terminal"], "wc -l vendas.csv")
        self.assertIn("ext:planilhas/ler", calls)
        self.assertEqual(calls["Delegar"], "subagent_type: revisor; description: revisa; prompt: Revise o resumo.")
        self.assertEqual([e["agent"] for e in by_type["agent_start"]], ["revisor"])
        (widget,) = by_type["widget_question"]
        self.assertEqual(widget["questions"][0]["options"], [{"label": "PDF", "description": "arquivo"}])
        answer = [e for e in by_type["person_message"] if e.get("via") == "widget"]
        self.assertEqual(answer[0]["text"], f"{QUESTION} = PDF")
        self.assertEqual(self.other["header"]["subagents"][0]["agent_id"], "ag-1")

    def test_skill_calls_with_the_fictitious_profile(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        # three people, three sessions
        records = [otlp("uso_de_ferramenta", i + 1, "ficticio-estudio", session=f"{S[:-1]}{i}", **{
            "ferramenta": "CarregarHabilidade", "ok": "true", "entrada": json.dumps({"habilidade": "time:resumo"}),
            "conta": f"conta-{i}"}) for i in range(3)]
        (folder / "export.jsonl").write_bytes(b"".join(json.dumps(r).encode("utf-8") + b"\n" for r in records))
        r = skill_calls(otlp_file.Adapter(str(folder)), START, END, "time:", profile=FICTITIOUS)
        self.assertEqual([(c["skill"], c["sessions"], c["distinct_users"]) for c in r["counts"]],
                         [("time:resumo", 3, 3)])


class TheProfileIsRequiredAndChecked(unittest.TestCase):
    def test_without_the_telemetry_section_it_stops(self):
        with self.assertRaisesRegex(VocabularyRejected, "telemetry"):
            vocabulary({"schema": "assistant-profile/1"})
        with self.assertRaises(TypeError):  # no default profile
            fetch_conversation(None, S, START, END)

    def test_out_of_format(self):
        base = FICTITIOUS["telemetry"]
        bad = [
            {**base, "tools": {"teletransporte": ["X"]}},
            {**base, "tools": {**base["tools"], "shell": ["Terminal", "Delegar"]}},
            {**base, "inputs": {k: v for k, v in base["inputs"].items() if k != "shell"}},
            {**base, "surfaces": {"Estudio Grande": {"service_names": ["x"]}}},
            {**base, "external_tool_name": "sem-marcadores"},
            {**base, "events": {"x": "evento_que_nao_existe"}},
            {**base, "chave_nova": 1},
        ]
        for t in bad:
            with self.subTest(t=sorted(t)), self.assertRaises(VocabularyRejected):
                vocabulary({"telemetry": t})

    def test_the_claude_profile_maps_every_concept(self):
        v = vocabulary(CLAUDE)
        self.assertEqual(set(v.concept_of.values()), set(CONCEPTS))
        self.assertEqual(v.surfaces, ("code", "cowork", "chat"))  # chat: through the Compliance API


if __name__ == "__main__":
    unittest.main()
