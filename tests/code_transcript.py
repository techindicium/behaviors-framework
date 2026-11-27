"""A fictional conversation in the Code transcript format, for the session selection tests (`run.py select`).

Only what the people judge tests use. Everything is made up.
"""

from __future__ import annotations

import json
from pathlib import Path

SESSION = "0f0f0f0f-1111-2222-3333-444455556666"
PROJECT_ID = "planilhas-semana-a1b2"
FOLDER = "/tmp/w/bep-projetos/" + PROJECT_ID
STATE = (f'---\nprojeto: "{PROJECT_ID}"\ntitulo: "Planilhas da semana"\netapa: "2-entender"\n'
         'situacao: "em_andamento"\n---\n\n# Estado\n')
SPEC = ("---\nprojeto: \"" + PROJECT_ID + "\"\n---\n\n# Spec\n\n## Confirmação da pessoa\n\n"
        "- pergunta_feita: A spec está certa?\n- resposta: Confirmar\n- decisao: confirmada\n- em: 2026-11-10\n")
QUESTION = "A spec está certa?"


def _line(n: int, kind: str, **fields) -> dict:
    d = {"type": kind, "uuid": f"u{n:03d}", "sessionId": SESSION, "timestamp": f"2026-11-10T10:{n:02d}:00.000Z"}
    d.update(fields)
    return d


def _assist(n, *blocks):
    return _line(n, "assistant", message={"role": "assistant", "content": list(blocks)})


def _user(n, content, **fields):
    return _line(n, "user", message={"role": "user", "content": content}, **fields)


def _tool_use(tid, name, tool_input):
    return {"type": "tool_use", "id": tid, "name": name, "input": tool_input}


def _result(tid, text, error=False):
    b = {"type": "tool_result", "tool_use_id": tid, "content": text}
    if error:
        b["is_error"] = True
    return b


def fictional_conversation() -> list[dict]:
    """A small, fictional conversation with the pieces Code writes (overhead, skill, widget, subagent, error)."""
    widget = {"questions": [{"question": QUESTION, "header": "Spec", "multiSelect": False,
                             "options": [{"label": "Confirmar", "description": "Está certa"},
                                         {"label": "Quero mudar algo", "description": "Ajustar antes"}]}]}
    return [
        {"type": "permission-mode", "permissionMode": "default", "sessionId": SESSION},
        _user(1, "/bep:iniciar quero juntar as planilhas da semana"),
        _assist(2, {"type": "thinking", "thinking": "vou abrir o projeto", "signature": "x"}),
        _assist(3, _tool_use("t1", "Skill", {"skill": "bep:iniciar"})),
        _user(4, [_result("t1", "Launching skill: bep:iniciar")]),
        _user(5, [{"type": "text", "text": "Base directory for this skill: ..."}], isMeta=True),
        {"type": "attachment", "uuid": "a1", "sessionId": SESSION, "attachment": {"type": "hook_success"}},
        _assist(6, {"type": "text", "text": "Entendi. Qual é o formato? E quem recebe?"}),
        _user(7, "uma tabela; o gestor"),
        _assist(8, _tool_use("t2", "Write", {"file_path": f"{FOLDER}/estado.md", "content": STATE})),
        _user(9, [_result("t2", "ok")]),
        _assist(10, _tool_use("t3", "Write", {"file_path": f"{FOLDER}/spec.md", "content": SPEC})),
        _user(11, [_result("t3", "ok")]),
        _assist(12, {"type": "thinking", "thinking": "Vou mostrar a spec antes", "signature": "x"}),
        _assist(13, _tool_use("t4", "AskUserQuestion", widget)),
        _user(14, [_result("t4", f'Your questions have been answered: "{QUESTION}"="Confirmar".')],
              toolUseResult={"questions": widget["questions"], "answers": {QUESTION: "Confirmar"}}),
        _assist(15, _tool_use("t5", "Edit", {"file_path": f"{FOLDER}/estado.md", "old_string": 'etapa: "2-entender"',
                                             "new_string": 'etapa: "3-planejar"'})),
        _user(16, [_result("t5", "ok")]),
        _assist(17, _tool_use("t6", "Bash", {"command": "python registro.py gravar"})),
        _user(18, [_result("t6", "erro: sem acesso", error=True)]),
        _assist(19, _tool_use("t7", "Agent", {"subagent_type": "bep:leitor", "description": "ler",
                                              "prompt": "leia\nas fontes"})),
        _user(22, [_result("t7", [{"type": "text", "text": "achei 2 fontes"}])],
              toolUseResult={"agentId": "abc123", "status": "completed", "totalToolUseCount": 2,
                             "usage": {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 5}}),
        {"type": "cost-state", "sessionId": SESSION},
        _assist(23, {"type": "text", "text": "Pronto: a spec está confirmada."}),
        {"type": "last-prompt", "lastPrompt": "x", "sessionId": SESSION},
    ]


def write_jsonl(path: Path, lines: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"".join((json.dumps(l, ensure_ascii=False) + "\n").encode("utf-8") for l in lines))
    return path
