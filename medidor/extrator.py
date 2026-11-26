"""Conversation extractor for the conduct judge (F1 of the new judge; contract in FORMATO.md, `conversation/1`).

Reads the `.jsonl` of a Code conversation (and the subagents' transcript, when present) or the `conversa.jsonl` of a
synthetic dataset case, and returns {"header": ..., "events": [...]} in the format the V1 functions of `juiz.py` read.
Development tool: outside the package, Python 3.9, standard library only.

Usage:
  python extrator.py code <conversa.jsonl> --saida <conversa-extraida.jsonl> [--estrito]
  python extrator.py sintetico <pasta do caso> --saida <conversa-extraida.jsonl> [--estrito]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

VERSAO = "1"
ESQUEMA = "conversation/1"
CONDUTOR = "condutor"

# Code lines that are not conversation (FORMATO.md, "O que não vira evento"). Only what was seen in the session 1
# conversations (m2 of the critique): a new type may carry the person's speech and fails loudly in strict mode. M26 (1d):
# the `queue-operation` (the queue of what the person typed while the assistant was busy) and the `pr-link` are added.
# Queued speech is not lost: it comes back in a `user` line or in the `queued_command` attachment (which becomes speech);
# speech that comes back in neither only goes to the warnings.
SOBRECARGA = {"attachment", "api-request", "api-request-blob", "api-request-shape", "file-history-snapshot",
              "file-history-delta", "mode", "permission-mode", "last-prompt", "ai-title", "tools-used", "system",
              "atis-latch", "cost-state", "queue-operation", "pr-link"}
FILA = "queue-operation"


def _junto(t: str) -> str:
    """The text with whitespace collapsed: the queue and the `user` line of the same speech may differ only in that."""
    return re.sub(r"\s+", " ", t).strip()


def _falas_do_arquivo(linhas: list[str]) -> str:
    """The texts of the file's `user` lines, joined into one (to find queued speech by substring: queued speech may
    come back stuck to another one)."""
    textos = []
    for linha in linhas:
        try:
            d = json.loads(linha)
        except ValueError:
            continue
        msg = d.get("message") if isinstance(d, dict) and d.get("type") == "user" else None
        if not isinstance(msg, dict):
            continue
        c = msg.get("content")
        blocos = c if isinstance(c, list) else [{"type": "text", "text": c}] if isinstance(c, str) else []
        textos += [str(b.get("text") or "") for b in blocos if isinstance(b, dict) and b.get("type") == "text"]
    return " ".join(_junto(t) for t in textos)
# Attachment subtypes seen (hooks, environment, lists, limit warnings; none with speech). The `queued_command` carries
# what the person wrote mid-turn: it becomes `mensagem_pessoa` when the text is not in a `user` line (M26, 1d).
# Any other subtype fails loudly in strict mode.
ANEXO_DA_FILA = "queued_command"
ANEXOS_CONHECIDOS = {"agent_listing_delta", "command_permissions", "credential_org", "date", "deferred_tools_delta",
                     "deferred_tools_record", "environment", "file", "hook_additional_context", "hook_success",
                     "invoked_skills", "mcp_instructions_delta", "model", "plan_mode_exit", "prompt_snapshot",
                     "remote_session_change", "session_context", "silent_turn_reminder", "skill_listing",
                     "auto_mode", "nested_memory", "read_truncation_notice", "hook_non_blocking_error",
                     "edited_text_file", "budget_usd", "max_turns_reached", "total_tokens_reminder", "instructions",
                     ANEXO_DA_FILA}
CONVERSA = {"user", "assistant"}
BLOCOS_ASSISTENTE = {"text", "thinking", "redacted_thinking", "tool_use", "server_tool_use", "web_search_tool_result"}
BLOCOS_PESSOA = {"text", "tool_result", "image", "document"}
WIDGET = "AskUserQuestion"
SKILL = "Skill"
SUBAGENTE = ("Agent", "Task")
DE_ARQUIVO = ("Read", "Write", "Edit", "MultiEdit", "NotebookEdit")
DE_BUSCA = ("Glob", "Grep")

TIPOS = ("mensagem_pessoa", "mensagem_condutor", "pensamento", "widget_pergunta", "ferramenta", "ferramenta_resultado",
         "ferramenta_falhou", "skill", "agente_inicio", "agente_fim", "notificacao")
MOSTRADOS = ("mensagem_pessoa", "widget_pergunta")  # plus the conductor's mensagem_condutor
NIVEIS = ("N0", "N1", "N2", "N3")
SUPERFICIES = ("code", "cowork", "sintetico")
CAMPOS_COMUNS = ("id", "type", "at", "agent", "agent_id", "shown", "source")
CAMPOS_POR_TIPO = {
    "mensagem_pessoa": ("text", "via"),
    "mensagem_condutor": ("text", "end_of_turn"),
    "pensamento": ("text",),
    "widget_pergunta": ("questions", "tool_use_id"),
    "ferramenta": ("tool", "summary", "input", "tool_use_id"),
    "ferramenta_resultado": ("tool", "tool_use_id", "text"),
    "ferramenta_falhou": ("tool", "summary", "tool_use_id", "text"),
    "skill": ("summary", "name"),
    "agente_inicio": ("request_tool_use_id",),
    "agente_fim": ("request_tool_use_id", "summary", "input_tokens", "output_tokens", "cache_read_tokens", "turns"),
    "notificacao": ("text",),
}

# User text that is not the person speaking: system notices and local command outputs.
NOTIFICACAO = re.compile(r"^\s*(?:<(task-notification|local-command-stdout|local-command-stderr|local-command-caveat|"
                         r"system-reminder|bash-stdout|bash-stderr|user-memory-input|cross-session-message)\b|"
                         r"\[Request interrupted by user)")
COMANDO = re.compile(r"<command-name>\s*(.*?)\s*</command-name>.*?(?:<command-args>(.*?)</command-args>)?", re.S)


# Content hidden by the source (tracing with redaction): never becomes speech; counts as missing.
# Only counts when the marker is the whole text (without surrounding whitespace), in any case; in the middle of a real
# sentence ("vi <REDACTED> no log"), the speech stays, with the text as it came (X1 of 4e, orchestrator's decision). The
# forms are those of F3 (`telemetria.REDACAO`) and are in the FORMATO.md list.
OCULTADO = re.compile(r"\s*(<\s*redacted\s*>|\[\s*redacted\s*\]|<\s*redacted_[a-z_]*\s*>|\[\s*conte[uú]do ocultado\s*\]|"
                      r"redacted)\s*", re.I)


def redigido(v) -> bool:
    """The source hid the content: the whole text is the marker."""
    return isinstance(v, str) and bool(OCULTADO.fullmatch(v))
# The closed list of `faltou` codes (FORMATO.md), the same as F3's. The level is the guaranteed minimum, never the best
# case: a missing speech drops it to N1; a missing subagent, to N2; the others only count.
FALTAS_DE_FALA = ("sem_conteudo", "falas_da_pessoa_sem_texto", "respostas_sem_texto", "conteudo_redigido",
                  "resposta_do_widget_ausente", "widget_sem_perguntas", "sem_falas_da_pessoa",
                  "sem_respostas_do_condutor")
FALTAS_DE_SUBAGENTE = ("sem_subagentes", "subagentes_ambiguos", "subagentes_sem_pedido",
                       "subagente_sem_pedido_ou_retorno", "agente_sem_pai")
FALTAS_QUE_SO_CONTAM = ("fala_cortada", "sem_entrada_de_ferramenta", "entrada_ilegivel", "sem_resultado_de_ferramenta",
                        "nome_generico", "conteudo_cortado", "entrada_de_subagente", "registros_sem_sessao",
                        "registros_de_outra_sessao", "superficie_desconhecida")
FALTAS_DE_FERRAMENTA = ("sem_entrada_de_ferramenta", "sem_resultado_de_ferramenta")
CODIGOS_FALTOU = FALTAS_DE_FALA + FALTAS_DE_SUBAGENTE + FALTAS_QUE_SO_CONTAM
# The gaps in the annotator's log (D60; FORMATO.md, "lacunas"): the closed list, the same as `bep/ferramentas/conversor.py`
# (a test checks it). The Code extractor yields no gap: the transcript does not lose pieces.
LACUNAS = ("fim_perdido", "vez_sem_inicio", "fala_da_pessoa_ausente", "pedaco_de_fala_ausente",
           "resposta_do_widget_ausente", "sem_falas", "sessao_sem_log", "marcada_pelo_anotador",
           "fala_do_stop")


def _codigos(faltou) -> set[str]:
    if isinstance(faltou, dict):
        return {k for k, v in faltou.items() if v}
    return {f.get("code") for f in faltou or [] if isinstance(f, dict) and f.get("count")}


def nivel_pelas_faltas(faltou) -> str:
    """N3 with no missing speech and no missing subagent; N2 with no missing speech; otherwise N1. Accepts the header's
    `faltou` (list) or the internal count (dictionary)."""
    cods = _codigos(faltou)
    if cods & set(FALTAS_DE_FALA):
        return "N1"
    if cods & set(FALTAS_DE_SUBAGENTE):
        return "N2"
    return "N3"


def _faltar(faltou: dict[str, int], chave: str, n: int = 1) -> None:
    assert chave in CODIGOS_FALTOU, chave
    faltou[chave] = faltou.get(chave, 0) + n


def lista_faltou(faltou: dict[str, int], totais: dict[str, int] | None = None) -> list[dict]:
    """The header's `faltou`: [{"codigo", "quantos", "de", "detalhe"}], in the order of the closed list."""
    saida = []
    for c in CODIGOS_FALTOU:
        n = faltou.get(c, 0)
        if not n:
            continue
        de = (totais or {}).get(c)
        saida.append({"code": c, "count": n, "of": de, "detail": f"{n} de {de}" if de is not None else str(n)})
    return saida


class FormatoMudou(Exception):
    """The file has something the extractor does not know: Code changed the format and the extractor must be revised."""


# ------------------------------------------------------------------------------------------------ common

def _hora(valor) -> str | None:
    """ISO-8601 in UTC, ending in Z; None if it cannot be parsed."""
    if not isinstance(valor, str) or not valor.strip():
        return None
    try:
        d = datetime.fromisoformat(valor.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{d.microsecond // 1000:03d}Z"


def _texto_de(conteudo) -> str:
    if isinstance(conteudo, str):
        return conteudo
    if isinstance(conteudo, list):
        partes = []
        for b in conteudo:
            if isinstance(b, dict) and b.get("type") == "text":
                partes.append(str(b.get("text", "")))
            elif isinstance(b, dict) and b.get("type") == "image":
                partes.append("[imagem]")
        return "\n".join(partes)
    return "" if conteudo is None else str(conteudo)


def resumo_da_ferramenta(nome: str, entrada) -> str:
    """The `resumo` in the V1 hook's pattern, which the juiz.py functions read."""
    e = entrada if isinstance(entrada, dict) else {}
    if nome in DE_ARQUIVO:
        return f"arquivo: {e.get('file_path') or e.get('notebook_path') or e.get('path') or ''}"
    if nome in DE_BUSCA:
        return f"padrão: {e.get('pattern', '')} em {e.get('path') or '.'}"
    if nome in SUBAGENTE:
        prompt = " ".join(str(e.get("prompt", "")).split())
        return f"subagent_type: {e.get('subagent_type') or 'general-purpose'}; descricao: {e.get('description', '')}; prompt: {prompt}"
    if "command" in e and isinstance(e.get("command"), str):
        return e["command"]
    if not isinstance(entrada, dict):
        return str(entrada)
    return json.dumps(entrada, ensure_ascii=False, separators=(",", ":"))


def _evento(tipo: str, at: str | None, line: int | None, uuid: str | None, agent: str, agent_id: str | None,
            **campos) -> dict:
    mostrado = tipo in MOSTRADOS or (tipo == "mensagem_condutor" and agent == CONDUTOR)
    if agent != CONDUTOR and tipo != "mensagem_pessoa":
        mostrado = False
    ev = {"id": None, "type": tipo, "at": at, "agent": agent, "agent_id": agent_id, "shown": mostrado,
          "source": {"line": line, "uuid": uuid}}
    ev.update(campos)
    return ev


def _widget_respondido(pergunta: dict, respostas, anotacoes) -> list[dict]:
    """The widget questions with each one's answer (format of juiz.perguntas_do_widget)."""
    saida = []
    for p in pergunta.get("questions") or []:
        texto = p.get("question") or ""
        if isinstance(respostas, dict):
            resp = respostas.get(texto)
        elif isinstance(respostas, list) and len(saida) < len(respostas):
            resp = respostas[len(saida)]
        else:
            resp = None
        if isinstance(resp, list):
            resp = ", ".join(str(r) for r in resp)
        resp = "" if resp is None else str(resp)
        rotulos = [o.get("label") for o in p.get("options") or []]
        escolhidas = [r.strip() for r in resp.split(",")] if p.get("multiple") else [resp.strip()]
        nota = None
        if isinstance(anotacoes, dict) and isinstance(anotacoes.get(texto), dict):
            nota = anotacoes[texto].get("notes") or anotacoes[texto].get("note")
        saida.append({"question": texto, "options": rotulos, "answer": resp,
                      "other": bool(resp) and not all(r in rotulos for r in escolhidas),
                      "multiple": bool(p.get("multiple")), "note": nota if isinstance(nota, str) else None})
    return saida


def _faltas_do_widget(perguntas: list[dict], faltou: dict[str, int]) -> str | None:
    """Counts the answer without text and the hidden one. Returns "ocultada" (the answer does not become speech, and
    nothing is emitted), "ausente" (no answer with text: the widget comes out as `ferramenta_falhou`) or None (the answer
    becomes `mensagem_pessoa`)."""
    ocultada = False
    for p in perguntas:
        if redigido(p["answer"]) or redigido(p["question"]):
            _faltar(faltou, "conteudo_redigido")
            ocultada = True
        elif not p["answer"].strip():
            _faltar(faltou, "resposta_do_widget_ausente")
    if ocultada:
        return "ocultada"
    if not any(p["answer"].strip() for p in perguntas):
        return "ausente"
    return None


def _base_de(ev: dict) -> dict:
    return dict(at=ev["at"], line=ev["source"]["line"], uuid=None, agent=ev["agent"], agent_id=ev["agent_id"])


def _widget_sem_resposta(widget: dict, base: dict, texto: str = "") -> dict:
    """The widget without the person's answer comes out as `ferramenta_falhou`, like the refused one (only this one
    counts as missing)."""
    return _evento("ferramenta_falhou", tool=WIDGET, summary="widget sem resposta",
                   tool_use_id=widget.get("tool_use_id"), text=texto, **base)


def _texto_do_widget(perguntas: list[dict]) -> str:
    return "\n".join(f"{p['question']} = {p['answer']}" for p in perguntas)


def _fechar(eventos: list[dict]) -> list[dict]:
    """Inherited time, stable ordering by time, contiguous ids and `fim_do_turno`."""
    ultima = None
    for ev in eventos:
        if ev["at"] is None:
            ev["_em"] = ultima
        else:
            ev["_em"] = ultima = ev["at"]
    eventos.sort(key=lambda e: e["_em"] or "")  # stable: with no time at all before, the file order stays
    for i, ev in enumerate(eventos, 1):
        ev["id"] = f"E{i:04d}"
        del ev["_em"]
    ultima_fala = None
    for ev in eventos:
        if ev["type"] == "mensagem_condutor" and ev["agent"] == CONDUTOR:
            ev["end_of_turn"] = False
            ultima_fala = ev
        elif ev["type"] == "mensagem_pessoa" and ev.get("via") == "chat":
            if ultima_fala is not None:
                ultima_fala["end_of_turn"] = True
            ultima_fala = None
    if ultima_fala is not None:
        ultima_fala["end_of_turn"] = True
    return eventos


def _fechar_faltas(eventos: list[dict], subagentes: list[dict], faltou: dict[str, int]) -> list[dict]:
    """The whole-conversation gaps (no speech from one of the sides) and the header's `faltou` with the totals."""
    do_condutor = [e for e in eventos if e["agent"] == CONDUTOR]
    if not any(e["type"] == "mensagem_pessoa" and e.get("via") == "chat" for e in do_condutor) \
            and not faltou.get("falas_da_pessoa_sem_texto"):
        _faltar(faltou, "sem_falas_da_pessoa")
    if not any(e["type"] == "mensagem_condutor" for e in do_condutor) and not faltou.get("respostas_sem_texto"):
        _faltar(faltou, "sem_respostas_do_condutor")
    chamadas = sum(1 for e in eventos if e["type"] in ("ferramenta", "ferramenta_falhou"))
    falas_p = sum(1 for e in do_condutor if e["type"] == "mensagem_pessoa" and e.get("via") == "chat")
    falas_c = sum(1 for e in do_condutor if e["type"] == "mensagem_condutor")
    totais = {"resposta_do_widget_ausente": sum(1 for e in eventos if e["type"] == "widget_pergunta"),
              "sem_subagentes": len(subagentes), "subagente_sem_pedido_ou_retorno": len(subagentes),
              "subagentes_ambiguos": len(subagentes),
              "sem_entrada_de_ferramenta": chamadas, "sem_resultado_de_ferramenta": chamadas,
              "falas_da_pessoa_sem_texto": falas_p + faltou.get("falas_da_pessoa_sem_texto", 0),
              "respostas_sem_texto": falas_c + faltou.get("respostas_sem_texto", 0)}
    return lista_faltou(faltou, totais)


def _janela(eventos: list[dict]) -> dict:
    horas = [e["at"] for e in eventos if e.get("at")]
    return {"start": min(horas) if horas else None, "end": max(horas) if horas else None}


# ------------------------------------------------------------------------------------------------ Code

class _LeitorCode:
    def __init__(self, estrito: bool):
        self.estrito = estrito
        self.avisos: dict[str, int] = {}
        self.subagentes: list[dict] = []
        self.faltou: dict[str, int] = {}

    def avisar(self, texto: str) -> None:
        self.avisos[texto] = self.avisos.get(texto, 0) + 1

    def mudou(self, texto: str) -> None:
        if self.estrito:
            raise FormatoMudou(texto)
        self.avisar(f"formato desconhecido: {texto}")

    def ler(self, arquivo: Path, agente: str = CONDUTOR, agent_id: str | None = None) -> tuple[list[dict], str | None]:
        eventos: list[dict] = []
        pendentes: dict[str, dict] = {}  # tool_use_id -> the call's event
        assincronos: dict[str, dict] = {}  # agent_id -> agente_inicio with no end
        vistos: set[str] = set()
        sessao = None
        linhas = arquivo.read_text(encoding="utf-8-sig").splitlines()
        ditas = _falas_do_arquivo(linhas)  # what the person said in `user` lines, so the queue does not duplicate the speech
        enfileiradas: list[str] = []
        da_fila: list[str] = []
        for n, linha in enumerate(linhas, 1):
            if not linha.strip():
                continue
            try:
                d = json.loads(linha)
            except json.JSONDecodeError:
                self.mudou(f"{arquivo.name}, linha {n}: não é JSON")
                continue
            if not isinstance(d, dict) or "type" not in d:
                self.mudou(f"{arquivo.name}, linha {n}: sem o campo type")
                continue
            t = d["type"]
            if t == FILA and d.get("operation") == "enqueue" and isinstance(d.get("content"), str):
                enfileiradas.append(_junto(d["content"]))
            if t == "attachment":
                sub = (d.get("attachment") or {}).get("type") if isinstance(d.get("attachment"), dict) else None
                if sub not in ANEXOS_CONHECIDOS:
                    self.mudou(f"{arquivo.name}, linha {n}: anexo de subtipo {sub!r}")
                    continue
                prompt = d["attachment"].get("prompt")
                if sub == ANEXO_DA_FILA and agente == CONDUTOR and isinstance(prompt, str) and prompt.strip():
                    da_fila.append(_junto(prompt))
                    if _junto(prompt) not in ditas:
                        base = dict(at=_hora(d.get("timestamp")), line=n, uuid=d.get("uuid"), agent=agente,
                                    agent_id=agent_id)
                        eventos.append(_evento("mensagem_pessoa", text=prompt.strip(), via="chat", **base))
                    continue
            if t in SOBRECARGA:
                self.avisar(f"linhas de sobrecarga do Code deixadas de fora ({t})")
                continue
            if t not in CONVERSA:
                self.mudou(f"{arquivo.name}, linha {n}: tipo de linha {t!r}")
                continue
            uuid = d.get("uuid")
            if uuid and uuid in vistos:
                continue  # the same line repeated (conversation resumed)
            if uuid:
                vistos.add(uuid)
            if d.get("isSidechain") and agente == CONDUTOR:
                self.avisar("linhas de subagente no arquivo principal deixadas de fora (formato antigo)")
                continue
            sessao = sessao or d.get("sessionId")
            msg = d.get("message")
            if not isinstance(msg, dict) or "content" not in msg:
                self.mudou(f"{arquivo.name}, linha {n}: {t} sem message.content")
                continue
            em = _hora(d.get("timestamp"))
            base = dict(at=em, line=n, uuid=uuid, agent=agente, agent_id=agent_id)
            if t == "assistant":
                self._assistente(msg["content"], base, eventos, pendentes, arquivo)
            else:
                self._pessoa(d, msg["content"], base, eventos, pendentes, assincronos, arquivo)
        voltaram = ditas + " " + " ".join(da_fila)
        sem_linha = sum(1 for e in enfileiradas if e and e not in voltaram)
        if sem_linha:
            self.avisar(f"fala enfileirada que não voltou como fala ({sem_linha}x)")
        for aid, ini in assincronos.items():
            self.avisar("subagente em segundo plano sem aviso de fim na conversa")
            _faltar(self.faltou, "subagente_sem_pedido_ou_retorno")
        for ev in list(pendentes.values()):  # calls with no result up to the end of the file
            if ev["type"] == "widget_pergunta":
                _faltar(self.faltou, "resposta_do_widget_ausente")
                eventos.append(_widget_sem_resposta(ev, _base_de(ev)))
            elif ev["type"] == "ferramenta" and ev.get("tool") in SUBAGENTE:
                _faltar(self.faltou, "subagente_sem_pedido_ou_retorno")
            elif ev["type"] == "ferramenta":
                _faltar(self.faltou, "sem_resultado_de_ferramenta")
        return eventos, sessao

    def _assistente(self, conteudo, base: dict, eventos: list, pendentes: dict, arquivo: Path) -> None:
        if isinstance(conteudo, str):
            conteudo = [{"type": "text", "text": conteudo}]
        if not isinstance(conteudo, list):
            self.mudou(f"{arquivo.name}, linha {base['line']}: content do assistant não é lista")
            return
        for b in conteudo:
            bt = b.get("type") if isinstance(b, dict) else None
            if bt not in BLOCOS_ASSISTENTE:
                self.mudou(f"{arquivo.name}, linha {base['line']}: bloco do assistant {bt!r}")
                continue
            if bt == "text":
                if redigido(str(b.get("text", ""))):
                    _faltar(self.faltou, "conteudo_redigido")
                elif str(b.get("text", "")).strip():
                    eventos.append(_evento("mensagem_condutor", text=b["text"], end_of_turn=False, **base))
            elif bt in ("thinking", "redacted_thinking"):
                eventos.append(_evento("pensamento", text=str(b.get("thinking") or ""), **base))
            elif bt in ("tool_use", "server_tool_use"):
                nome, entrada, tid = str(b.get("name", "")), b.get("input"), b.get("id")
                if nome == WIDGET:
                    perguntas = []
                    for q in (entrada or {}).get("questions") or []:
                        perguntas.append({"question": q.get("question", ""), "header": q.get("header"),
                                          "options": [{"label": o.get("label", ""), "description": o.get("description", "")}
                                                     for o in q.get("options") or []],
                                          "multiple": bool(q.get("multiSelect"))})
                    ev = _evento("widget_pergunta", questions=perguntas, tool_use_id=tid, **base)
                elif nome == SKILL:
                    skill = str((entrada or {}).get("skill") or (entrada or {}).get("command") or "")
                    ev = _evento("skill", summary=f"skill: {skill}", name=skill, tool_use_id=tid, **base)
                else:
                    ev = _evento("ferramenta", tool=nome, summary=resumo_da_ferramenta(nome, entrada),
                                 input=entrada, tool_use_id=tid, **base)
                    if entrada is None or redigido(entrada):
                        _faltar(self.faltou, "sem_entrada_de_ferramenta")
                eventos.append(ev)
                if tid:
                    pendentes[tid] = ev
            # web_search_tool_result: server tool result; left out

    def _pessoa(self, d: dict, conteudo, base: dict, eventos: list, pendentes: dict, assincronos: dict,
                arquivo: Path) -> None:
        if d.get("isCompactSummary"):
            self.avisar("resumo de compactação deixado de fora (a conversa antes dele está no arquivo)")
            return
        if d.get("isMeta"):
            self.avisar("corpo de skill ou contexto injetado deixado de fora")
            return
        blocos = [{"type": "text", "text": conteudo}] if isinstance(conteudo, str) else conteudo
        if not isinstance(blocos, list):
            self.mudou(f"{arquivo.name}, linha {base['line']}: content do user não é lista nem texto")
            return
        textos = []
        for b in blocos:
            bt = b.get("type") if isinstance(b, dict) else None
            if bt not in BLOCOS_PESSOA:
                self.mudou(f"{arquivo.name}, linha {base['line']}: bloco do user {bt!r}")
                continue
            if bt == "tool_result":
                self._resultado(d, b, base, eventos, pendentes, assincronos)
            elif bt == "text":
                textos.append(str(b.get("text", "")))
            else:
                textos.append(f"[{bt}]")
        # Block by block (m1 of the critique): a system notice in one block does not take along the person's speech in another.
        falas = []
        for t in textos:
            if not t.strip():
                continue
            if NOTIFICACAO.match(t):
                for aid in list(assincronos):
                    if aid in t:
                        ini = assincronos.pop(aid)
                        eventos.append(_evento("agente_fim", request_tool_use_id=ini["request_tool_use_id"], summary=t,
                                               input_tokens=None, output_tokens=None, cache_read_tokens=None,
                                               turns=None, **dict(base, agent=ini["agent"], agent_id=aid)))
                eventos.append(_evento("notificacao", text=t, **base))
            else:
                falas.append(t)
        texto = "\n".join(falas)
        if not texto.strip():
            return
        m = COMANDO.search(texto)
        if m and texto.lstrip().startswith("<command-"):
            texto = f"{m.group(1)} {m.group(2) or ''}".strip()
        if redigido(texto):
            _faltar(self.faltou, "conteudo_redigido")
            return
        if base["agent"] != CONDUTOR:
            # In the subagent, the "person" is the conductor's request: it is not the person's speech.
            eventos.append(_evento("notificacao", text=texto, **base))
            return
        eventos.append(_evento("mensagem_pessoa", text=texto, via="chat", **base))

    def _resultado(self, d: dict, b: dict, base: dict, eventos: list, pendentes: dict, assincronos: dict) -> None:
        tid = b.get("tool_use_id")
        chamada = pendentes.pop(tid, None)
        texto = _texto_de(b.get("content"))
        erro = b.get("is_error") is True
        tur = d.get("toolUseResult")
        if chamada is None:
            self.avisar("resultado de ferramenta sem a chamada na conversa")
            return
        if chamada["type"] == "widget_pergunta":
            if not erro and (not isinstance(tur, dict) or not isinstance(tur.get("answers"), dict)):
                # I1 of the critique: the widget answered without `toolUseResult.answers` means Code changed the field.
                self.mudou(f"linha {base['line']}: resultado do widget sem toolUseResult.answers")
            if erro or not isinstance(tur, dict) or not isinstance(tur.get("answers"), dict):
                if not erro:  # refusing the widget is the person's act; an answer that did not come is the source's gap
                    _faltar(self.faltou, "resposta_do_widget_ausente")
                eventos.append(_evento("ferramenta_falhou", tool=WIDGET, summary="widget sem resposta",
                                       tool_use_id=tid, text=texto, **base))
                return
            perguntas = _widget_respondido(chamada, tur.get("answers"), tur.get("annotations"))
            estado = _faltas_do_widget(perguntas, self.faltou)
            if estado == "ausente":
                eventos.append(_widget_sem_resposta(chamada, base, texto))
            if estado:
                return
            pessoa = dict(base, agent=CONDUTOR) if base["agent"] == CONDUTOR else base
            eventos.append(_evento("mensagem_pessoa", text=_texto_do_widget(perguntas), via="widget",
                                   questions=perguntas, widget=chamada, **pessoa))
            return
        if erro:  # the failed call becomes, instead, a ferramenta_falhou (also the skill and the Agent)
            if chamada["type"] == "skill":
                chamada["tool"] = SKILL
                chamada.pop("name", None)
            chamada["type"] = "ferramenta_falhou"
            chamada.setdefault("summary", "")
            chamada.pop("input", None)
            chamada["text"] = texto
            return
        if chamada["type"] == "skill":
            return
        if chamada.get("tool") in SUBAGENTE:
            tur_d = tur if isinstance(tur, dict) else {}
            if not (tur_d.get("agentId") or tur_d.get("agent_id")):
                self.mudou(f"linha {base['line']}: resultado de {chamada['tool']} sem o id do subagente")
            self._subagente(chamada, tur, texto, base, eventos, assincronos)
            return
        eventos.append(_evento("ferramenta_resultado", tool=chamada["tool"], tool_use_id=tid,
                               text=texto, **base))

    def _subagente(self, chamada: dict, tur, texto: str, base: dict, eventos: list, assincronos: dict) -> None:
        entrada = chamada.get("input") if isinstance(chamada.get("input"), dict) else {}
        tipo = str(entrada.get("subagent_type") or "general-purpose")
        tur = tur if isinstance(tur, dict) else {}
        aid = str(tur.get("agentId") or tur.get("agent_id") or "") or None
        tid = chamada["tool_use_id"]
        sub = dict(base, agent=tipo, agent_id=aid)
        eventos.append(_evento("agente_inicio", request_tool_use_id=tid,
                               **dict(sub, at=chamada["at"], line=chamada["source"]["line"])))
        transcricao = False
        pasta = getattr(self, "pasta_subagentes", None)
        if aid and pasta is not None:
            arq = pasta / f"agent-{aid}.jsonl"
            if arq.is_file():
                de_fora, self.faltou = self.faltou, {}
                internos, _ = self.ler(arq, agent=tipo, agent_id=aid)
                de_dentro, self.faltou = self.faltou, de_fora
                for ev in internos:
                    ev["source"]["file"] = f"subagents/{arq.name}"
                eventos.extend(internos)
                # Missing text inside the subagent is not missing speech from the person or the conductor: it is its
                # transcript that is incomplete (N3 drops to N2).
                transcricao = not any(de_dentro.get(k) for k in FALTAS_DE_FALA + FALTAS_DE_SUBAGENTE)
                for k in FALTAS_DE_FERRAMENTA:
                    if de_dentro.get(k):
                        _faltar(self.faltou, k, de_dentro[k])
        if not transcricao:
            _faltar(self.faltou, "sem_subagentes")
        self.subagentes.append({"agent_id": aid, "agent": tipo, "request_tool_use_id": tid,
                                "transcript": transcricao})
        status = str(tur.get("status") or "")
        if "async" in status or "launch" in status:
            assincronos[aid or tid] = {"agent": tipo, "request_tool_use_id": tid}
            return
        uso = tur.get("usage") if isinstance(tur.get("usage"), dict) else {}
        eventos.append(_evento("agente_fim", request_tool_use_id=tid, summary=texto,
                               input_tokens=uso.get("input_tokens"), output_tokens=uso.get("output_tokens"),
                               cache_read_tokens=uso.get("cache_read_input_tokens"),
                               turns=tur.get("totalToolUseCount"), **sub))


def ler_code(arquivo: Path, estrito: bool = False, superficie: str = "code") -> dict:
    """The conversation from a Code `.jsonl`. The subagents come from `<nome do arquivo>/subagents/agent-<id>.jsonl`."""
    arquivo = Path(arquivo)
    leitor = _LeitorCode(estrito)
    leitor.pasta_subagentes = arquivo.with_suffix("") / "subagents"
    eventos, sessao = leitor.ler(arquivo)
    eventos = _fechar(eventos)
    for ev in eventos:
        if isinstance(ev.get("widget"), dict):
            ev["widget"] = ev["widget"]["id"]
    faltou = _fechar_faltas(eventos, leitor.subagentes, leitor.faltou)
    cabecalho = {
        "schema": ESQUEMA, "type": "cabecalho",
        "key": {"claude_session": sessao or arquivo.stem, "surface": superficie, "window": _janela(eventos),
                  "source_level": nivel_pelas_faltas(faltou), "judge_version": None, "catalog_version": None},
        "origin": {"reader": "code-jsonl", "file": arquivo.name, "reader_version": VERSAO},
        "subagents": leitor.subagentes,
        "missing": faltou,
        "warnings": [f"{t} ({n}x)" if n > 1 else t for t, n in sorted(leitor.avisos.items())],
    }
    return {"header": cabecalho, "events": eventos}


# ----------------------------------------------------------------------------------------- synthetic dataset

TIPOS_SINTETICO = {"pessoa", "condutor", "pensamento", "widget", "resposta_widget", "ferramenta",
                   "resultado_ferramenta", "gravacao", "skill", "subagente_inicio", "subagente_fim"}


def ler_sintetico(pasta_caso: Path, estrito: bool = False, data: str = "2026-11-14") -> dict:
    """The `conversa.jsonl` of a synthetic dataset case (`estudo-juiz/dataset-sintetico/<caso>/`)."""
    pasta_caso = Path(pasta_caso)
    arq = pasta_caso / "conversa.jsonl"
    avisos: dict[str, int] = {}
    eventos: list[dict] = []
    widget = None
    pendentes: dict[str, list[dict]] = {}
    abertos: dict[str, list[dict]] = {}
    subagentes: list[dict] = []
    faltou: dict[str, int] = {}
    widget_aberto = False
    anterior = None
    for linha_n, linha in enumerate(arq.read_text(encoding="utf-8").splitlines(), 1):
        if not linha.strip():
            continue
        try:
            e = json.loads(linha)
        except json.JSONDecodeError:
            if estrito:
                raise FormatoMudou(f"{arq.name}, linha {linha_n}: não é JSON")
            continue
        t = e.get("tipo")
        if t not in TIPOS_SINTETICO:
            if estrito:
                raise FormatoMudou(f"{arq.name}, linha {linha_n}: tipo {t!r}")
            avisos[f"tipo desconhecido {t!r}"] = avisos.get(f"tipo desconhecido {t!r}", 0) + 1
            continue
        n = e.get("n", linha_n)
        em = None
        if isinstance(e.get("hora"), str) and re.fullmatch(r"\d{2}:\d{2}(:\d{2})?", e["hora"]):
            em = _hora(f"{data}T{e['hora'] if len(e['hora']) == 8 else e['hora'] + ':00'}+00:00")
        if em and anterior and em < anterior:
            em = anterior  # the case's time went backwards: the file order stays
            avisos["hora fora de ordem no caso (mantida a ordem do arquivo)"] = 1
        anterior = em or anterior
        base = dict(at=em, line=n, uuid=None, agent=CONDUTOR, agent_id=None)
        if t in ("pessoa", "condutor"):
            texto = str(e.get("texto") or "")
            if redigido(texto):
                _faltar(faltou, "conteudo_redigido")
            elif not texto.strip():
                _faltar(faltou, "falas_da_pessoa_sem_texto" if t == "pessoa" else "respostas_sem_texto")
            elif t == "pessoa":
                eventos.append(_evento("mensagem_pessoa", text=texto, via="chat", **base))
            else:
                eventos.append(_evento("mensagem_condutor", text=texto, end_of_turn=False, **base))
        elif t == "pensamento":
            eventos.append(_evento("pensamento", text=str(e.get("texto", "")), **base))
        elif t == "widget":
            perguntas = [{"question": str(p.get("pergunta", "")), "header": p.get("cabecalho"),
                          "options": [{"label": str(o.get("rotulo", "")), "description": str(o.get("descricao", ""))}
                                      if isinstance(o, dict) else {"label": str(o), "description": ""}
                                      for o in p.get("opcoes") or []],
                          "multiple": bool(p.get("multipla"))} for p in e.get("perguntas") or []]
            if widget_aberto:
                _faltar(faltou, "resposta_do_widget_ausente")
                eventos.append(_widget_sem_resposta(widget, _base_de(widget)))
            widget = _evento("widget_pergunta", questions=perguntas, tool_use_id=f"w{n}", **base)
            eventos.append(widget)
            widget_aberto = True
        elif t == "resposta_widget":
            if widget is None:
                avisos["resposta de widget sem widget antes"] = 1
                continue
            widget_aberto = False
            perguntas = _widget_respondido(widget, e.get("respostas"), None)
            estado = _faltas_do_widget(perguntas, faltou)
            if estado == "ausente":
                eventos.append(_widget_sem_resposta(widget, base))
            if estado:
                continue
            eventos.append(_evento("mensagem_pessoa", text=_texto_do_widget(perguntas), via="widget",
                                   questions=perguntas, widget=widget, **base))
        elif t in ("ferramenta", "gravacao"):
            nome = "Write" if t == "gravacao" else str(e.get("nome", ""))
            if t == "gravacao":
                entrada = {"file_path": e.get("caminho", ""), "content": e.get("conteudo", "")}
                resumo = resumo_da_ferramenta(nome, entrada)
            else:
                entrada = {"description": e.get("entrada", "")}
                bruto = str(e.get("entrada", ""))
                resumo = (f"arquivo: {bruto}" if nome in DE_ARQUIVO else f"padrão: {bruto}" if nome in DE_BUSCA
                          else bruto)
                if not bruto.strip() or redigido(bruto):
                    _faltar(faltou, "sem_entrada_de_ferramenta")
            ev = _evento("ferramenta", tool=nome, summary=resumo, input=entrada, tool_use_id=f"t{n}", **base)
            eventos.append(ev)
            if t == "ferramenta":  # the dataset recording carries no result: it is not a gap
                pendentes.setdefault(nome, []).append(ev)
        elif t == "resultado_ferramenta":
            nome = str(e.get("nome", ""))
            chamada = pendentes.get(nome, []).pop() if pendentes.get(nome) else None
            eventos.append(_evento("ferramenta_resultado", tool=nome,
                                   tool_use_id=chamada["tool_use_id"] if chamada else None,
                                   text=str(e.get("saida", "")), **base))
        elif t == "skill":
            nome = str(e.get("nome", ""))
            eventos.append(_evento("skill", summary=f"skill: {nome}", name=nome, tool_use_id=f"s{n}", **base))
        elif t == "subagente_inicio":
            tipo = str(e.get("tipo_agente", "general-purpose"))
            tid, aid = f"t{n}", f"sub{n}"
            pedido = " ".join(str(e.get("pedido", "")).split())
            eventos.append(_evento("ferramenta", tool="Agent",
                                   summary=f"subagent_type: {tipo}; descricao: ; prompt: {pedido}",
                                   input={"subagent_type": tipo, "prompt": e.get("pedido", "")},
                                   tool_use_id=tid, **base))
            ini = _evento("agente_inicio", request_tool_use_id=tid, **dict(base, agent=tipo, agent_id=aid))
            eventos.append(ini)
            abertos.setdefault(tipo, []).append(ini)
            subagentes.append({"agent_id": aid, "agent": tipo, "request_tool_use_id": tid, "transcript": False})
            _faltar(faltou, "sem_subagentes")  # the dataset only carries request and return
        elif t == "subagente_fim":
            tipo = str(e.get("tipo_agente", "general-purpose"))
            if len(abertos.get(tipo, [])) > 1:
                # Two of the same type open: the end is only matched by order, not by an id.
                _faltar(faltou, "subagentes_ambiguos")
            ini = abertos.get(tipo, []).pop() if abertos.get(tipo) else None
            if ini is None:
                avisos["fim de subagente sem início"] = 1
                continue
            eventos.append(_evento("agente_fim", request_tool_use_id=ini["request_tool_use_id"],
                                   summary=str(e.get("retorno", "")), input_tokens=None, output_tokens=None,
                                   cache_read_tokens=None, turns=None,
                                   **dict(base, agent=tipo, agent_id=ini["agent_id"])))
    if widget_aberto:
        _faltar(faltou, "resposta_do_widget_ausente")
        eventos.append(_widget_sem_resposta(widget, _base_de(widget)))
    _faltar(faltou, "subagente_sem_pedido_ou_retorno", sum(len(v) for v in abertos.values()))
    _faltar(faltou, "sem_resultado_de_ferramenta", sum(len(v) for v in pendentes.values()))
    eventos = _fechar(eventos)
    for ev in eventos:
        if isinstance(ev.get("widget"), dict):
            ev["widget"] = ev["widget"]["id"]
    faltou = _fechar_faltas(eventos, subagentes, faltou)
    cabecalho = {
        "schema": ESQUEMA, "type": "cabecalho",
        "key": {"claude_session": f"sintetico-{pasta_caso.name}", "surface": "sintetico",
                "window": _janela(eventos), "source_level": nivel_pelas_faltas(faltou),
                "judge_version": None, "catalog_version": None},
        "origin": {"reader": "dataset-sintetico", "file": f"{pasta_caso.name}/conversa.jsonl",
                   "reader_version": VERSAO},
        "subagents": subagentes,
        "missing": faltou,
        "warnings": sorted(avisos),
    }
    return {"header": cabecalho, "events": eventos}


# ----------------------------------------------------------------------------------------- check and save

def conferir(conversa: dict) -> list[str]:
    """Errors against the `conversation/1` contract (empty list: it is in the format). Also for F3 to check what it returns."""
    erros = []
    cab = conversa.get("header") if isinstance(conversa, dict) else None
    if not isinstance(cab, dict) or cab.get("schema") != ESQUEMA or cab.get("type") != "cabecalho":
        return ["cabeçalho ausente ou sem esquema conversation/1"]
    chave = cab.get("key") or {}
    for campo in ("claude_session", "surface", "window", "source_level", "judge_version", "catalog_version"):
        if campo not in chave:
            erros.append(f"chave sem {campo}")
    if chave.get("surface") not in SUPERFICIES:
        erros.append(f"superficie fora de {SUPERFICIES}")
    if chave.get("source_level") not in NIVEIS:
        erros.append(f"nivel_fonte fora de {NIVEIS}")
    for campo in ("origin", "subagents", "missing", "warnings"):
        if campo not in cab:
            erros.append(f"cabeçalho sem {campo}")
    faltou = cab.get("missing")
    if "missing" in cab and not isinstance(faltou, list):
        erros.append("faltou deve ser uma lista de {codigo, quantos, de, detalhe}")
    elif isinstance(faltou, list):
        for f in faltou:
            if not isinstance(f, dict) or f.get("code") not in CODIGOS_FALTOU:
                erros.append(f"faltou com código fora da lista fechada: {f!r:.80}")
            elif not isinstance(f.get("count"), int) or f["count"] < 1 or "of" not in f or "detail" not in f:
                erros.append(f"faltou {f['code']}: precisa de quantos (>= 1), de e detalhe")
        if chave.get("source_level") in NIVEIS:
            teto = nivel_pelas_faltas(faltou)
            if cab.get("gaps") and teto == "N3":
                teto = "N2"  # with a gap, the conversation is not whole (D60)
            if NIVEIS.index(chave["source_level"]) > NIVEIS.index(teto):
                erros.append(f"nivel_fonte {chave['source_level']} acima do que as faltas permitem ({teto}): o nível é "
                             "o mínimo garantido")
    lacunas = cab.get("gaps", [])
    if not isinstance(lacunas, list):
        erros.append("lacunas deve ser uma lista de {codigo, vez, seq_de, seq_ate, detalhe}")
    else:
        for l in lacunas:
            if not isinstance(l, dict) or l.get("code") not in LACUNAS:
                erros.append(f"lacuna com código fora da lista fechada: {l!r:.80}")
            elif not all(isinstance(l.get(k), int) for k in ("turn", "seq_from", "seq_to")) or "detail" not in l:
                erros.append(f"lacuna {l['code']}: precisa de vez, seq_de, seq_ate e detalhe")
    if not conversa.get("events"):
        erros.append("conversa sem eventos: não é conversation/1 (para o juiz, é não ter a conversa)")
    for i, ev in enumerate(conversa.get("events") or [], 1):
        onde = f"evento {i}"
        if not isinstance(ev, dict):
            erros.append(f"{onde}: não é objeto")
            continue
        if ev.get("id") != f"E{i:04d}":
            erros.append(f"{onde}: id {ev.get('id')!r}, esperado E{i:04d}")
        if ev.get("type") not in TIPOS:
            erros.append(f"{onde}: tipo {ev.get('type')!r}")
            continue
        for campo in CAMPOS_COMUNS + CAMPOS_POR_TIPO[ev["type"]]:
            if campo not in ev:
                erros.append(f"{onde} ({ev['type']}): sem {campo}")
        if ev["type"] == "pensamento" and ev.get("shown") is not False:
            erros.append(f"{onde}: pensamento com mostrado diferente de false")
        if "truncated" in ev and (ev["type"] not in ("mensagem_pessoa", "mensagem_condutor") or ev["truncated"] is not True):
            erros.append(f"{onde}: `cortado` só existe, e só como true, numa fala cortada")
        if ev["type"] == "mensagem_pessoa" and ev.get("via") == "widget" and not isinstance(ev.get("questions"), list):
            erros.append(f"{onde}: resposta do widget sem perguntas")
    return erros


def _linha_json(obj: dict) -> bytes:
    return (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")


def gravar(conversa: dict, arquivo: Path) -> Path:
    """The `conversation/1` file: header on line 1, one event per line, LF."""
    arquivo = Path(arquivo)
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_bytes(b"".join([_linha_json(conversa["header"])] + [_linha_json(e) for e in conversa["events"]]))
    return arquivo


def ler(arquivo: Path) -> dict:
    linhas = [json.loads(l) for l in Path(arquivo).read_text(encoding="utf-8").splitlines() if l.strip()]
    if not linhas or linhas[0].get("schema") != ESQUEMA:
        raise FormatoMudou(f"{Path(arquivo).name}: não é {ESQUEMA}")
    return {"header": linhas[0], "events": linhas[1:]}


def sessao_curta(conversa: dict) -> str:
    s = re.sub(r"[^a-z0-9]", "", str(conversa["header"]["key"]["claude_session"]).lower())
    return (s[:8] or "conversa")


def gravar_para_juiz(conversa: dict, pasta: Path) -> Path:
    """The events, without the header, in `<pasta>/<AAAA-MM-DD>-<sessao curta>.jsonl`, for `juiz.ler_registro` and
    `juiz.py preparar --registro <pasta>`. The citable ref is `<sessao curta>:E0001`."""
    inicio = conversa["header"]["key"]["window"]["start"] or "2000-01-01"
    destino = Path(pasta) / f"{inicio[:10]}-{sessao_curta(conversa)}.jsonl"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(b"".join(_linha_json(e) for e in conversa["events"]))
    return destino


# ------------------------------------------------------------------------- project files (N0 source)

def reconstruir_arquivos(conversa: dict, destino: Path) -> tuple[Path | None, list[str]]:
    """The project files as the conductor saved them, through the conversation's file writes and edits: the N0 source
    of a session with the registry off (session 1). The project is the folder where `estado.md` was saved; the last
    version of each file directly in it counts. Returns (rebuilt project folder, warnings)."""
    avisos: list[str] = []
    gravacoes = [e for e in conversa["events"] if e["type"] == "ferramenta" and e["agent"] == CONDUTOR
                 and e.get("tool") in ("Write", "Edit", "MultiEdit") and isinstance(e.get("input"), dict)]

    def caminho(e: dict) -> str:
        return str(e["input"].get("file_path") or "").replace("\\", "/")

    estados = [caminho(e) for e in gravacoes if caminho(e).endswith("/estado.md") or caminho(e) == "estado.md"]
    if not estados:
        return None, ["nenhum estado.md gravado na conversa: projeto não reconstruído"]
    raiz = estados[0].rsplit("/", 1)[0] if "/" in estados[0] else ""
    if len({s.rsplit("/", 1)[0] for s in estados}) > 1:
        avisos.append("estado.md gravado em mais de uma pasta: vale a primeira")
    nome = raiz.rsplit("/", 1)[-1] or "projeto"
    pasta = Path(destino) / nome
    pasta.mkdir(parents=True, exist_ok=True)
    conteudo: dict[str, str] = {}
    for e in gravacoes:
        c = caminho(e)
        if (c.rsplit("/", 1)[0] if "/" in c else "") != raiz:
            continue
        arq = c.rsplit("/", 1)[-1]
        ent = e["input"]
        if e["tool"] == "Write":
            conteudo[arq] = str(ent.get("content", ""))
            continue
        if arq not in conteudo:
            avisos.append(f"{e['id']}: Edit em {arq} sem o arquivo gravado antes na conversa")
            continue
        trocas = ent.get("edits") if e["tool"] == "MultiEdit" else [ent]
        for t in trocas or []:
            velho, novo = str(t.get("old_string", "")), str(t.get("new_string", ""))
            if velho not in conteudo[arq]:
                avisos.append(f"{e['id']}: Edit em {arq} com texto que não está no arquivo (ignorado)")
                continue
            conteudo[arq] = conteudo[arq].replace(velho, novo) if t.get("replace_all") else \
                conteudo[arq].replace(velho, novo, 1)
    for arq, texto in conteudo.items():
        (pasta / arq).write_bytes(texto.replace("\r\n", "\n").encode("utf-8"))
    return pasta, avisos


# ------------------------------------------------------------------------------------------------ CLI

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("leitor", choices=("code", "sintetico"))
    ap.add_argument("origem", type=Path)
    ap.add_argument("--saida", type=Path, required=True)
    ap.add_argument("--estrito", action="store_true")
    a = ap.parse_args(argv)
    try:
        conversa = ler_code(a.origem, a.estrito) if a.leitor == "code" else ler_sintetico(a.origem, a.estrito)
    except FormatoMudou as erro:
        print(f"FORMATO MUDOU: {erro}", file=sys.stderr)
        return 3
    erros = conferir(conversa)
    if erros:
        print("Fora do contrato conversation/1:\n" + "\n".join(erros[:20]), file=sys.stderr)
        return 2
    gravar(conversa, a.saida)
    cab = conversa["header"]
    print(f"{len(conversa['eventos'])} eventos; {cab['key']['source_level']}; avisos: {len(cab['warnings'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
