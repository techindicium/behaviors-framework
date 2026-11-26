"""Conversation extractor for the conduct judge (F1 of the new judge; contract in FORMATO.md, `conversa/1`).

Reads the `.jsonl` of a Code conversation (and the subagents' transcript, when present) or the `conversa.jsonl` of a
synthetic dataset case, and returns {"cabecalho": ..., "eventos": [...]} in the format the V1 functions of `juiz.py` read.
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
ESQUEMA = "conversa/1"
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
CAMPOS_COMUNS = ("id", "tipo", "em", "agente", "agent_id", "mostrado", "fonte")
CAMPOS_POR_TIPO = {
    "mensagem_pessoa": ("texto", "via"),
    "mensagem_condutor": ("texto", "fim_do_turno"),
    "pensamento": ("texto",),
    "widget_pergunta": ("perguntas", "tool_use_id"),
    "ferramenta": ("ferramenta", "resumo", "entrada", "tool_use_id"),
    "ferramenta_resultado": ("ferramenta", "tool_use_id", "texto"),
    "ferramenta_falhou": ("ferramenta", "resumo", "tool_use_id", "texto"),
    "skill": ("resumo", "nome"),
    "agente_inicio": ("pedido_tool_use_id",),
    "agente_fim": ("pedido_tool_use_id", "resumo", "tokens_entrada", "tokens_saida", "tokens_cache_lido", "turnos"),
    "notificacao": ("texto",),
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
    return {f.get("codigo") for f in faltou or [] if isinstance(f, dict) and f.get("quantos")}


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
        saida.append({"codigo": c, "quantos": n, "de": de, "detalhe": f"{n} de {de}" if de is not None else str(n)})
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


def _evento(tipo: str, em: str | None, linha: int | None, uuid: str | None, agente: str, agent_id: str | None,
            **campos) -> dict:
    mostrado = tipo in MOSTRADOS or (tipo == "mensagem_condutor" and agente == CONDUTOR)
    if agente != CONDUTOR and tipo != "mensagem_pessoa":
        mostrado = False
    ev = {"id": None, "tipo": tipo, "em": em, "agente": agente, "agent_id": agent_id, "mostrado": mostrado,
          "fonte": {"linha": linha, "uuid": uuid}}
    ev.update(campos)
    return ev


def _widget_respondido(pergunta: dict, respostas, anotacoes) -> list[dict]:
    """The widget questions with each one's answer (format of juiz.perguntas_do_widget)."""
    saida = []
    for p in pergunta.get("perguntas") or []:
        texto = p.get("pergunta") or ""
        if isinstance(respostas, dict):
            resp = respostas.get(texto)
        elif isinstance(respostas, list) and len(saida) < len(respostas):
            resp = respostas[len(saida)]
        else:
            resp = None
        if isinstance(resp, list):
            resp = ", ".join(str(r) for r in resp)
        resp = "" if resp is None else str(resp)
        rotulos = [o.get("rotulo") for o in p.get("opcoes") or []]
        escolhidas = [r.strip() for r in resp.split(",")] if p.get("multipla") else [resp.strip()]
        nota = None
        if isinstance(anotacoes, dict) and isinstance(anotacoes.get(texto), dict):
            nota = anotacoes[texto].get("notes") or anotacoes[texto].get("nota")
        saida.append({"pergunta": texto, "opcoes": rotulos, "resposta": resp,
                      "outro": bool(resp) and not all(r in rotulos for r in escolhidas),
                      "multipla": bool(p.get("multipla")), "nota": nota if isinstance(nota, str) else None})
    return saida


def _faltas_do_widget(perguntas: list[dict], faltou: dict[str, int]) -> str | None:
    """Counts the answer without text and the hidden one. Returns "ocultada" (the answer does not become speech, and
    nothing is emitted), "ausente" (no answer with text: the widget comes out as `ferramenta_falhou`) or None (the answer
    becomes `mensagem_pessoa`)."""
    ocultada = False
    for p in perguntas:
        if redigido(p["resposta"]) or redigido(p["pergunta"]):
            _faltar(faltou, "conteudo_redigido")
            ocultada = True
        elif not p["resposta"].strip():
            _faltar(faltou, "resposta_do_widget_ausente")
    if ocultada:
        return "ocultada"
    if not any(p["resposta"].strip() for p in perguntas):
        return "ausente"
    return None


def _base_de(ev: dict) -> dict:
    return dict(em=ev["em"], linha=ev["fonte"]["linha"], uuid=None, agente=ev["agente"], agent_id=ev["agent_id"])


def _widget_sem_resposta(widget: dict, base: dict, texto: str = "") -> dict:
    """The widget without the person's answer comes out as `ferramenta_falhou`, like the refused one (only this one
    counts as missing)."""
    return _evento("ferramenta_falhou", ferramenta=WIDGET, resumo="widget sem resposta",
                   tool_use_id=widget.get("tool_use_id"), texto=texto, **base)


def _texto_do_widget(perguntas: list[dict]) -> str:
    return "\n".join(f"{p['pergunta']} = {p['resposta']}" for p in perguntas)


def _fechar(eventos: list[dict]) -> list[dict]:
    """Inherited time, stable ordering by time, contiguous ids and `fim_do_turno`."""
    ultima = None
    for ev in eventos:
        if ev["em"] is None:
            ev["_em"] = ultima
        else:
            ev["_em"] = ultima = ev["em"]
    eventos.sort(key=lambda e: e["_em"] or "")  # stable: with no time at all before, the file order stays
    for i, ev in enumerate(eventos, 1):
        ev["id"] = f"E{i:04d}"
        del ev["_em"]
    ultima_fala = None
    for ev in eventos:
        if ev["tipo"] == "mensagem_condutor" and ev["agente"] == CONDUTOR:
            ev["fim_do_turno"] = False
            ultima_fala = ev
        elif ev["tipo"] == "mensagem_pessoa" and ev.get("via") == "chat":
            if ultima_fala is not None:
                ultima_fala["fim_do_turno"] = True
            ultima_fala = None
    if ultima_fala is not None:
        ultima_fala["fim_do_turno"] = True
    return eventos


def _fechar_faltas(eventos: list[dict], subagentes: list[dict], faltou: dict[str, int]) -> list[dict]:
    """The whole-conversation gaps (no speech from one of the sides) and the header's `faltou` with the totals."""
    do_condutor = [e for e in eventos if e["agente"] == CONDUTOR]
    if not any(e["tipo"] == "mensagem_pessoa" and e.get("via") == "chat" for e in do_condutor) \
            and not faltou.get("falas_da_pessoa_sem_texto"):
        _faltar(faltou, "sem_falas_da_pessoa")
    if not any(e["tipo"] == "mensagem_condutor" for e in do_condutor) and not faltou.get("respostas_sem_texto"):
        _faltar(faltou, "sem_respostas_do_condutor")
    chamadas = sum(1 for e in eventos if e["tipo"] in ("ferramenta", "ferramenta_falhou"))
    falas_p = sum(1 for e in do_condutor if e["tipo"] == "mensagem_pessoa" and e.get("via") == "chat")
    falas_c = sum(1 for e in do_condutor if e["tipo"] == "mensagem_condutor")
    totais = {"resposta_do_widget_ausente": sum(1 for e in eventos if e["tipo"] == "widget_pergunta"),
              "sem_subagentes": len(subagentes), "subagente_sem_pedido_ou_retorno": len(subagentes),
              "subagentes_ambiguos": len(subagentes),
              "sem_entrada_de_ferramenta": chamadas, "sem_resultado_de_ferramenta": chamadas,
              "falas_da_pessoa_sem_texto": falas_p + faltou.get("falas_da_pessoa_sem_texto", 0),
              "respostas_sem_texto": falas_c + faltou.get("respostas_sem_texto", 0)}
    return lista_faltou(faltou, totais)


def _janela(eventos: list[dict]) -> dict:
    horas = [e["em"] for e in eventos if e.get("em")]
    return {"inicio": min(horas) if horas else None, "fim": max(horas) if horas else None}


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
                        base = dict(em=_hora(d.get("timestamp")), linha=n, uuid=d.get("uuid"), agente=agente,
                                    agent_id=agent_id)
                        eventos.append(_evento("mensagem_pessoa", texto=prompt.strip(), via="chat", **base))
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
            base = dict(em=em, linha=n, uuid=uuid, agente=agente, agent_id=agent_id)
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
            if ev["tipo"] == "widget_pergunta":
                _faltar(self.faltou, "resposta_do_widget_ausente")
                eventos.append(_widget_sem_resposta(ev, _base_de(ev)))
            elif ev["tipo"] == "ferramenta" and ev.get("ferramenta") in SUBAGENTE:
                _faltar(self.faltou, "subagente_sem_pedido_ou_retorno")
            elif ev["tipo"] == "ferramenta":
                _faltar(self.faltou, "sem_resultado_de_ferramenta")
        return eventos, sessao

    def _assistente(self, conteudo, base: dict, eventos: list, pendentes: dict, arquivo: Path) -> None:
        if isinstance(conteudo, str):
            conteudo = [{"type": "text", "text": conteudo}]
        if not isinstance(conteudo, list):
            self.mudou(f"{arquivo.name}, linha {base['linha']}: content do assistant não é lista")
            return
        for b in conteudo:
            bt = b.get("type") if isinstance(b, dict) else None
            if bt not in BLOCOS_ASSISTENTE:
                self.mudou(f"{arquivo.name}, linha {base['linha']}: bloco do assistant {bt!r}")
                continue
            if bt == "text":
                if redigido(str(b.get("text", ""))):
                    _faltar(self.faltou, "conteudo_redigido")
                elif str(b.get("text", "")).strip():
                    eventos.append(_evento("mensagem_condutor", texto=b["text"], fim_do_turno=False, **base))
            elif bt in ("thinking", "redacted_thinking"):
                eventos.append(_evento("pensamento", texto=str(b.get("thinking") or ""), **base))
            elif bt in ("tool_use", "server_tool_use"):
                nome, entrada, tid = str(b.get("name", "")), b.get("input"), b.get("id")
                if nome == WIDGET:
                    perguntas = []
                    for q in (entrada or {}).get("questions") or []:
                        perguntas.append({"pergunta": q.get("question", ""), "cabecalho": q.get("header"),
                                          "opcoes": [{"rotulo": o.get("label", ""), "descricao": o.get("description", "")}
                                                     for o in q.get("options") or []],
                                          "multipla": bool(q.get("multiSelect"))})
                    ev = _evento("widget_pergunta", perguntas=perguntas, tool_use_id=tid, **base)
                elif nome == SKILL:
                    skill = str((entrada or {}).get("skill") or (entrada or {}).get("command") or "")
                    ev = _evento("skill", resumo=f"skill: {skill}", nome=skill, tool_use_id=tid, **base)
                else:
                    ev = _evento("ferramenta", ferramenta=nome, resumo=resumo_da_ferramenta(nome, entrada),
                                 entrada=entrada, tool_use_id=tid, **base)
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
            self.mudou(f"{arquivo.name}, linha {base['linha']}: content do user não é lista nem texto")
            return
        textos = []
        for b in blocos:
            bt = b.get("type") if isinstance(b, dict) else None
            if bt not in BLOCOS_PESSOA:
                self.mudou(f"{arquivo.name}, linha {base['linha']}: bloco do user {bt!r}")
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
                        eventos.append(_evento("agente_fim", pedido_tool_use_id=ini["pedido_tool_use_id"], resumo=t,
                                               tokens_entrada=None, tokens_saida=None, tokens_cache_lido=None,
                                               turnos=None, **dict(base, agente=ini["agente"], agent_id=aid)))
                eventos.append(_evento("notificacao", texto=t, **base))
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
        if base["agente"] != CONDUTOR:
            # In the subagent, the "person" is the conductor's request: it is not the person's speech.
            eventos.append(_evento("notificacao", texto=texto, **base))
            return
        eventos.append(_evento("mensagem_pessoa", texto=texto, via="chat", **base))

    def _resultado(self, d: dict, b: dict, base: dict, eventos: list, pendentes: dict, assincronos: dict) -> None:
        tid = b.get("tool_use_id")
        chamada = pendentes.pop(tid, None)
        texto = _texto_de(b.get("content"))
        erro = b.get("is_error") is True
        tur = d.get("toolUseResult")
        if chamada is None:
            self.avisar("resultado de ferramenta sem a chamada na conversa")
            return
        if chamada["tipo"] == "widget_pergunta":
            if not erro and (not isinstance(tur, dict) or not isinstance(tur.get("answers"), dict)):
                # I1 of the critique: the widget answered without `toolUseResult.answers` means Code changed the field.
                self.mudou(f"linha {base['linha']}: resultado do widget sem toolUseResult.answers")
            if erro or not isinstance(tur, dict) or not isinstance(tur.get("answers"), dict):
                if not erro:  # refusing the widget is the person's act; an answer that did not come is the source's gap
                    _faltar(self.faltou, "resposta_do_widget_ausente")
                eventos.append(_evento("ferramenta_falhou", ferramenta=WIDGET, resumo="widget sem resposta",
                                       tool_use_id=tid, texto=texto, **base))
                return
            perguntas = _widget_respondido(chamada, tur.get("answers"), tur.get("annotations"))
            estado = _faltas_do_widget(perguntas, self.faltou)
            if estado == "ausente":
                eventos.append(_widget_sem_resposta(chamada, base, texto))
            if estado:
                return
            pessoa = dict(base, agente=CONDUTOR) if base["agente"] == CONDUTOR else base
            eventos.append(_evento("mensagem_pessoa", texto=_texto_do_widget(perguntas), via="widget",
                                   perguntas=perguntas, widget=chamada, **pessoa))
            return
        if erro:  # the failed call becomes, instead, a ferramenta_falhou (also the skill and the Agent)
            if chamada["tipo"] == "skill":
                chamada["ferramenta"] = SKILL
                chamada.pop("nome", None)
            chamada["tipo"] = "ferramenta_falhou"
            chamada.setdefault("resumo", "")
            chamada.pop("entrada", None)
            chamada["texto"] = texto
            return
        if chamada["tipo"] == "skill":
            return
        if chamada.get("ferramenta") in SUBAGENTE:
            tur_d = tur if isinstance(tur, dict) else {}
            if not (tur_d.get("agentId") or tur_d.get("agent_id")):
                self.mudou(f"linha {base['linha']}: resultado de {chamada['ferramenta']} sem o id do subagente")
            self._subagente(chamada, tur, texto, base, eventos, assincronos)
            return
        eventos.append(_evento("ferramenta_resultado", ferramenta=chamada["ferramenta"], tool_use_id=tid,
                               texto=texto, **base))

    def _subagente(self, chamada: dict, tur, texto: str, base: dict, eventos: list, assincronos: dict) -> None:
        entrada = chamada.get("entrada") if isinstance(chamada.get("entrada"), dict) else {}
        tipo = str(entrada.get("subagent_type") or "general-purpose")
        tur = tur if isinstance(tur, dict) else {}
        aid = str(tur.get("agentId") or tur.get("agent_id") or "") or None
        tid = chamada["tool_use_id"]
        sub = dict(base, agente=tipo, agent_id=aid)
        eventos.append(_evento("agente_inicio", pedido_tool_use_id=tid,
                               **dict(sub, em=chamada["em"], linha=chamada["fonte"]["linha"])))
        transcricao = False
        pasta = getattr(self, "pasta_subagentes", None)
        if aid and pasta is not None:
            arq = pasta / f"agent-{aid}.jsonl"
            if arq.is_file():
                de_fora, self.faltou = self.faltou, {}
                internos, _ = self.ler(arq, agente=tipo, agent_id=aid)
                de_dentro, self.faltou = self.faltou, de_fora
                for ev in internos:
                    ev["fonte"]["arquivo"] = f"subagents/{arq.name}"
                eventos.extend(internos)
                # Missing text inside the subagent is not missing speech from the person or the conductor: it is its
                # transcript that is incomplete (N3 drops to N2).
                transcricao = not any(de_dentro.get(k) for k in FALTAS_DE_FALA + FALTAS_DE_SUBAGENTE)
                for k in FALTAS_DE_FERRAMENTA:
                    if de_dentro.get(k):
                        _faltar(self.faltou, k, de_dentro[k])
        if not transcricao:
            _faltar(self.faltou, "sem_subagentes")
        self.subagentes.append({"agent_id": aid, "agente": tipo, "pedido_tool_use_id": tid,
                                "transcricao": transcricao})
        status = str(tur.get("status") or "")
        if "async" in status or "launch" in status:
            assincronos[aid or tid] = {"agente": tipo, "pedido_tool_use_id": tid}
            return
        uso = tur.get("usage") if isinstance(tur.get("usage"), dict) else {}
        eventos.append(_evento("agente_fim", pedido_tool_use_id=tid, resumo=texto,
                               tokens_entrada=uso.get("input_tokens"), tokens_saida=uso.get("output_tokens"),
                               tokens_cache_lido=uso.get("cache_read_input_tokens"),
                               turnos=tur.get("totalToolUseCount"), **sub))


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
        "esquema": ESQUEMA, "tipo": "cabecalho",
        "chave": {"sessao_claude": sessao or arquivo.stem, "superficie": superficie, "janela": _janela(eventos),
                  "nivel_fonte": nivel_pelas_faltas(faltou), "versao_juiz": None, "versao_catalogo": None},
        "origem": {"leitor": "code-jsonl", "arquivo": arquivo.name, "versao_leitor": VERSAO},
        "subagentes": leitor.subagentes,
        "faltou": faltou,
        "avisos": [f"{t} ({n}x)" if n > 1 else t for t, n in sorted(leitor.avisos.items())],
    }
    return {"cabecalho": cabecalho, "eventos": eventos}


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
        base = dict(em=em, linha=n, uuid=None, agente=CONDUTOR, agent_id=None)
        if t in ("pessoa", "condutor"):
            texto = str(e.get("texto") or "")
            if redigido(texto):
                _faltar(faltou, "conteudo_redigido")
            elif not texto.strip():
                _faltar(faltou, "falas_da_pessoa_sem_texto" if t == "pessoa" else "respostas_sem_texto")
            elif t == "pessoa":
                eventos.append(_evento("mensagem_pessoa", texto=texto, via="chat", **base))
            else:
                eventos.append(_evento("mensagem_condutor", texto=texto, fim_do_turno=False, **base))
        elif t == "pensamento":
            eventos.append(_evento("pensamento", texto=str(e.get("texto", "")), **base))
        elif t == "widget":
            perguntas = [{"pergunta": str(p.get("pergunta", "")), "cabecalho": p.get("cabecalho"),
                          "opcoes": [{"rotulo": str(o.get("rotulo", "")), "descricao": str(o.get("descricao", ""))}
                                     if isinstance(o, dict) else {"rotulo": str(o), "descricao": ""}
                                     for o in p.get("opcoes") or []],
                          "multipla": bool(p.get("multipla"))} for p in e.get("perguntas") or []]
            if widget_aberto:
                _faltar(faltou, "resposta_do_widget_ausente")
                eventos.append(_widget_sem_resposta(widget, _base_de(widget)))
            widget = _evento("widget_pergunta", perguntas=perguntas, tool_use_id=f"w{n}", **base)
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
            eventos.append(_evento("mensagem_pessoa", texto=_texto_do_widget(perguntas), via="widget",
                                   perguntas=perguntas, widget=widget, **base))
        elif t in ("ferramenta", "gravacao"):
            nome = "Write" if t == "gravacao" else str(e.get("nome", ""))
            if t == "gravacao":
                entrada = {"file_path": e.get("caminho", ""), "content": e.get("conteudo", "")}
                resumo = resumo_da_ferramenta(nome, entrada)
            else:
                entrada = {"descricao": e.get("entrada", "")}
                bruto = str(e.get("entrada", ""))
                resumo = (f"arquivo: {bruto}" if nome in DE_ARQUIVO else f"padrão: {bruto}" if nome in DE_BUSCA
                          else bruto)
                if not bruto.strip() or redigido(bruto):
                    _faltar(faltou, "sem_entrada_de_ferramenta")
            ev = _evento("ferramenta", ferramenta=nome, resumo=resumo, entrada=entrada, tool_use_id=f"t{n}", **base)
            eventos.append(ev)
            if t == "ferramenta":  # the dataset recording carries no result: it is not a gap
                pendentes.setdefault(nome, []).append(ev)
        elif t == "resultado_ferramenta":
            nome = str(e.get("nome", ""))
            chamada = pendentes.get(nome, []).pop() if pendentes.get(nome) else None
            eventos.append(_evento("ferramenta_resultado", ferramenta=nome,
                                   tool_use_id=chamada["tool_use_id"] if chamada else None,
                                   texto=str(e.get("saida", "")), **base))
        elif t == "skill":
            nome = str(e.get("nome", ""))
            eventos.append(_evento("skill", resumo=f"skill: {nome}", nome=nome, tool_use_id=f"s{n}", **base))
        elif t == "subagente_inicio":
            tipo = str(e.get("tipo_agente", "general-purpose"))
            tid, aid = f"t{n}", f"sub{n}"
            pedido = " ".join(str(e.get("pedido", "")).split())
            eventos.append(_evento("ferramenta", ferramenta="Agent",
                                   resumo=f"subagent_type: {tipo}; descricao: ; prompt: {pedido}",
                                   entrada={"subagent_type": tipo, "prompt": e.get("pedido", "")},
                                   tool_use_id=tid, **base))
            ini = _evento("agente_inicio", pedido_tool_use_id=tid, **dict(base, agente=tipo, agent_id=aid))
            eventos.append(ini)
            abertos.setdefault(tipo, []).append(ini)
            subagentes.append({"agent_id": aid, "agente": tipo, "pedido_tool_use_id": tid, "transcricao": False})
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
            eventos.append(_evento("agente_fim", pedido_tool_use_id=ini["pedido_tool_use_id"],
                                   resumo=str(e.get("retorno", "")), tokens_entrada=None, tokens_saida=None,
                                   tokens_cache_lido=None, turnos=None,
                                   **dict(base, agente=tipo, agent_id=ini["agent_id"])))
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
        "esquema": ESQUEMA, "tipo": "cabecalho",
        "chave": {"sessao_claude": f"sintetico-{pasta_caso.name}", "superficie": "sintetico",
                  "janela": _janela(eventos), "nivel_fonte": nivel_pelas_faltas(faltou),
                  "versao_juiz": None, "versao_catalogo": None},
        "origem": {"leitor": "dataset-sintetico", "arquivo": f"{pasta_caso.name}/conversa.jsonl",
                   "versao_leitor": VERSAO},
        "subagentes": subagentes,
        "faltou": faltou,
        "avisos": sorted(avisos),
    }
    return {"cabecalho": cabecalho, "eventos": eventos}


# ----------------------------------------------------------------------------------------- check and save

def conferir(conversa: dict) -> list[str]:
    """Errors against the `conversa/1` contract (empty list: it is in the format). Also for F3 to check what it returns."""
    erros = []
    cab = conversa.get("cabecalho") if isinstance(conversa, dict) else None
    if not isinstance(cab, dict) or cab.get("esquema") != ESQUEMA or cab.get("tipo") != "cabecalho":
        return ["cabeçalho ausente ou sem esquema conversa/1"]
    chave = cab.get("chave") or {}
    for campo in ("sessao_claude", "superficie", "janela", "nivel_fonte", "versao_juiz", "versao_catalogo"):
        if campo not in chave:
            erros.append(f"chave sem {campo}")
    if chave.get("superficie") not in SUPERFICIES:
        erros.append(f"superficie fora de {SUPERFICIES}")
    if chave.get("nivel_fonte") not in NIVEIS:
        erros.append(f"nivel_fonte fora de {NIVEIS}")
    for campo in ("origem", "subagentes", "faltou", "avisos"):
        if campo not in cab:
            erros.append(f"cabeçalho sem {campo}")
    faltou = cab.get("faltou")
    if "faltou" in cab and not isinstance(faltou, list):
        erros.append("faltou deve ser uma lista de {codigo, quantos, de, detalhe}")
    elif isinstance(faltou, list):
        for f in faltou:
            if not isinstance(f, dict) or f.get("codigo") not in CODIGOS_FALTOU:
                erros.append(f"faltou com código fora da lista fechada: {f!r:.80}")
            elif not isinstance(f.get("quantos"), int) or f["quantos"] < 1 or "de" not in f or "detalhe" not in f:
                erros.append(f"faltou {f['codigo']}: precisa de quantos (>= 1), de e detalhe")
        if chave.get("nivel_fonte") in NIVEIS:
            teto = nivel_pelas_faltas(faltou)
            if cab.get("lacunas") and teto == "N3":
                teto = "N2"  # with a gap, the conversation is not whole (D60)
            if NIVEIS.index(chave["nivel_fonte"]) > NIVEIS.index(teto):
                erros.append(f"nivel_fonte {chave['nivel_fonte']} acima do que as faltas permitem ({teto}): o nível é "
                             "o mínimo garantido")
    lacunas = cab.get("lacunas", [])
    if not isinstance(lacunas, list):
        erros.append("lacunas deve ser uma lista de {codigo, vez, seq_de, seq_ate, detalhe}")
    else:
        for l in lacunas:
            if not isinstance(l, dict) or l.get("codigo") not in LACUNAS:
                erros.append(f"lacuna com código fora da lista fechada: {l!r:.80}")
            elif not all(isinstance(l.get(k), int) for k in ("vez", "seq_de", "seq_ate")) or "detalhe" not in l:
                erros.append(f"lacuna {l['codigo']}: precisa de vez, seq_de, seq_ate e detalhe")
    if not conversa.get("eventos"):
        erros.append("conversa sem eventos: não é conversa/1 (para o juiz, é não ter a conversa)")
    for i, ev in enumerate(conversa.get("eventos") or [], 1):
        onde = f"evento {i}"
        if not isinstance(ev, dict):
            erros.append(f"{onde}: não é objeto")
            continue
        if ev.get("id") != f"E{i:04d}":
            erros.append(f"{onde}: id {ev.get('id')!r}, esperado E{i:04d}")
        if ev.get("tipo") not in TIPOS:
            erros.append(f"{onde}: tipo {ev.get('tipo')!r}")
            continue
        for campo in CAMPOS_COMUNS + CAMPOS_POR_TIPO[ev["tipo"]]:
            if campo not in ev:
                erros.append(f"{onde} ({ev['tipo']}): sem {campo}")
        if ev["tipo"] == "pensamento" and ev.get("mostrado") is not False:
            erros.append(f"{onde}: pensamento com mostrado diferente de false")
        if "cortado" in ev and (ev["tipo"] not in ("mensagem_pessoa", "mensagem_condutor") or ev["cortado"] is not True):
            erros.append(f"{onde}: `cortado` só existe, e só como true, numa fala cortada")
        if ev["tipo"] == "mensagem_pessoa" and ev.get("via") == "widget" and not isinstance(ev.get("perguntas"), list):
            erros.append(f"{onde}: resposta do widget sem perguntas")
    return erros


def _linha_json(obj: dict) -> bytes:
    return (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")


def gravar(conversa: dict, arquivo: Path) -> Path:
    """The `conversa/1` file: header on line 1, one event per line, LF."""
    arquivo = Path(arquivo)
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_bytes(b"".join([_linha_json(conversa["cabecalho"])] + [_linha_json(e) for e in conversa["eventos"]]))
    return arquivo


def ler(arquivo: Path) -> dict:
    linhas = [json.loads(l) for l in Path(arquivo).read_text(encoding="utf-8").splitlines() if l.strip()]
    if not linhas or linhas[0].get("esquema") != ESQUEMA:
        raise FormatoMudou(f"{Path(arquivo).name}: não é {ESQUEMA}")
    return {"cabecalho": linhas[0], "eventos": linhas[1:]}


def sessao_curta(conversa: dict) -> str:
    s = re.sub(r"[^a-z0-9]", "", str(conversa["cabecalho"]["chave"]["sessao_claude"]).lower())
    return (s[:8] or "conversa")


def gravar_para_juiz(conversa: dict, pasta: Path) -> Path:
    """The events, without the header, in `<pasta>/<AAAA-MM-DD>-<sessao curta>.jsonl`, for `juiz.ler_registro` and
    `juiz.py preparar --registro <pasta>`. The citable ref is `<sessao curta>:E0001`."""
    inicio = conversa["cabecalho"]["chave"]["janela"]["inicio"] or "2000-01-01"
    destino = Path(pasta) / f"{inicio[:10]}-{sessao_curta(conversa)}.jsonl"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(b"".join(_linha_json(e) for e in conversa["eventos"]))
    return destino


# ------------------------------------------------------------------------- project files (N0 source)

def reconstruir_arquivos(conversa: dict, destino: Path) -> tuple[Path | None, list[str]]:
    """The project files as the conductor saved them, through the conversation's file writes and edits: the N0 source
    of a session with the registry off (session 1). The project is the folder where `estado.md` was saved; the last
    version of each file directly in it counts. Returns (rebuilt project folder, warnings)."""
    avisos: list[str] = []
    gravacoes = [e for e in conversa["eventos"] if e["tipo"] == "ferramenta" and e["agente"] == CONDUTOR
                 and e.get("ferramenta") in ("Write", "Edit", "MultiEdit") and isinstance(e.get("entrada"), dict)]

    def caminho(e: dict) -> str:
        return str(e["entrada"].get("file_path") or "").replace("\\", "/")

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
        ent = e["entrada"]
        if e["ferramenta"] == "Write":
            conteudo[arq] = str(ent.get("content", ""))
            continue
        if arq not in conteudo:
            avisos.append(f"{e['id']}: Edit em {arq} sem o arquivo gravado antes na conversa")
            continue
        trocas = ent.get("edits") if e["ferramenta"] == "MultiEdit" else [ent]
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
        print("Fora do contrato conversa/1:\n" + "\n".join(erros[:20]), file=sys.stderr)
        return 2
    gravar(conversa, a.saida)
    cab = conversa["cabecalho"]
    print(f"{len(conversa['eventos'])} eventos; {cab['chave']['nivel_fonte']}; avisos: {len(cab['avisos'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
