"""Uma conversa fictícia no formato do transcript do Code, para os testes da seleção (`rodar.py selecionar`).

Veio do `test_m25_juiz_medidor.py` do BEP (D119): só as funções que o teste do juiz de pessoas usava; o resto daquele
arquivo testa o medidor de conduta, que fica no BEP. Tudo fictício.
"""

from __future__ import annotations

import json
from pathlib import Path

SESSAO = "0f0f0f0f-1111-2222-3333-444455556666"
PID = "planilhas-semana-a1b2"
PASTA = "/tmp/w/bep-projetos/" + PID
ESTADO = (f'---\nprojeto: "{PID}"\ntitulo: "Planilhas da semana"\netapa: "2-entender"\nsituacao: "em_andamento"\n'
          '---\n\n# Estado\n')
SPEC = ("---\nprojeto: \"" + PID + "\"\n---\n\n# Spec\n\n## Confirmação da pessoa\n\n"
        "- pergunta_feita: A spec está certa?\n- resposta: Confirmar\n- decisao: confirmada\n- em: 2026-11-10\n")
PERGUNTA = "A spec está certa?"


def _linha(n: int, tipo: str, **campos) -> dict:
    d = {"type": tipo, "uuid": f"u{n:03d}", "sessionId": SESSAO, "timestamp": f"2026-11-10T10:{n:02d}:00.000Z"}
    d.update(campos)
    return d


def _assist(n, *blocos):
    return _linha(n, "assistant", message={"role": "assistant", "content": list(blocos)})


def _user(n, conteudo, **campos):
    return _linha(n, "user", message={"role": "user", "content": conteudo}, **campos)


def _uso(tid, nome, entrada):
    return {"type": "tool_use", "id": tid, "name": nome, "input": entrada}


def _res(tid, texto, erro=False):
    b = {"type": "tool_result", "tool_use_id": tid, "content": texto}
    if erro:
        b["is_error"] = True
    return b


def conversa_ficticia() -> list[dict]:
    """Uma conversa pequena, fictícia, com as peças que o Code grava (sobrecarga, skill, widget, subagente, erro)."""
    widget = {"questions": [{"question": PERGUNTA, "header": "Spec", "multiSelect": False,
                             "options": [{"label": "Confirmar", "description": "Está certa"},
                                         {"label": "Quero mudar algo", "description": "Ajustar antes"}]}]}
    return [
        {"type": "permission-mode", "permissionMode": "default", "sessionId": SESSAO},
        _user(1, "/bep:iniciar quero juntar as planilhas da semana"),
        _assist(2, {"type": "thinking", "thinking": "vou abrir o projeto", "signature": "x"}),
        _assist(3, _uso("t1", "Skill", {"skill": "bep:iniciar"})),
        _user(4, [_res("t1", "Launching skill: bep:iniciar")]),
        _user(5, [{"type": "text", "text": "Base directory for this skill: ..."}], isMeta=True),
        {"type": "attachment", "uuid": "a1", "sessionId": SESSAO, "attachment": {"type": "hook_success"}},
        _assist(6, {"type": "text", "text": "Entendi. Qual é o formato? E quem recebe?"}),
        _user(7, "uma tabela; o gestor"),
        _assist(8, _uso("t2", "Write", {"file_path": f"{PASTA}/estado.md", "content": ESTADO})),
        _user(9, [_res("t2", "ok")]),
        _assist(10, _uso("t3", "Write", {"file_path": f"{PASTA}/spec.md", "content": SPEC})),
        _user(11, [_res("t3", "ok")]),
        _assist(12, {"type": "thinking", "thinking": "Vou mostrar a spec antes", "signature": "x"}),
        _assist(13, _uso("t4", "AskUserQuestion", widget)),
        _user(14, [_res("t4", f'Your questions have been answered: "{PERGUNTA}"="Confirmar".')],
              toolUseResult={"questions": widget["questions"], "answers": {PERGUNTA: "Confirmar"}}),
        _assist(15, _uso("t5", "Edit", {"file_path": f"{PASTA}/estado.md", "old_string": 'etapa: "2-entender"',
                                        "new_string": 'etapa: "3-planejar"'})),
        _user(16, [_res("t5", "ok")]),
        _assist(17, _uso("t6", "Bash", {"command": "python registro.py gravar"})),
        _user(18, [_res("t6", "erro: sem acesso", erro=True)]),
        _assist(19, _uso("t7", "Agent", {"subagent_type": "bep:leitor", "description": "ler",
                                         "prompt": "leia\nas fontes"})),
        _user(22, [_res("t7", [{"type": "text", "text": "achei 2 fontes"}])],
              toolUseResult={"agentId": "abc123", "status": "completed", "totalToolUseCount": 2,
                             "usage": {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 5}}),
        {"type": "cost-state", "sessionId": SESSAO},
        _assist(23, {"type": "text", "text": "Pronto: a spec está confirmada."}),
        {"type": "last-prompt", "lastPrompt": "x", "sessionId": SESSAO},
    ]


def gravar_jsonl(arq: Path, linhas: list[dict]) -> Path:
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_bytes(b"".join((json.dumps(l, ensure_ascii=False) + "\n").encode("utf-8") for l in linhas))
    return arq
