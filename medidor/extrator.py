"""Conversation extractor for the conduct judge (F1 of the new judge; contract in FORMATO.md, `conversation/1`).

Reads the `.jsonl` of a Code conversation (and the subagents' transcript, when present) or the `conversa.jsonl` of a
synthetic dataset case, and returns {"header": ..., "events": [...]} in the format the V1 functions of `juiz.py` read.
Development tool: outside the package, Python 3.9, standard library only.

Usage:
  python extrator.py code <conversa.jsonl> --output <conversa-extraida.jsonl> [--strict]
  python extrator.py synthetic <pasta do caso> --output <conversa-extraida.jsonl> [--strict]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

VERSION = "1"
SCHEMA = "conversation/1"
ASSISTANT = "condutor"

# Code lines that are not conversation (FORMATO.md, "O que não vira evento"). Only what was seen in the session 1
# conversations (m2 of the critique): a new type may carry the person's speech and fails loudly in strict mode. M26 (1d):
# the `queue-operation` (the queue of what the person typed while the assistant was busy) and the `pr-link` are added.
# Queued speech is not lost: it comes back in a `user` line or in the `queued_command` attachment (which becomes speech);
# speech that comes back in neither only goes to the warnings.
OVERHEAD_LINES = {"attachment", "api-request", "api-request-blob", "api-request-shape", "file-history-snapshot",
              "file-history-delta", "mode", "permission-mode", "last-prompt", "ai-title", "tools-used", "system",
              "atis-latch", "cost-state", "queue-operation", "pr-link"}
QUEUE_LINE = "queue-operation"


def _collapsed(t: str) -> str:
    """The text with whitespace collapsed: the queue and the `user` line of the same speech may differ only in that."""
    return re.sub(r"\s+", " ", t).strip()


def _file_messages(lines: list[str]) -> str:
    """The texts of the file's `user` lines, joined into one (to find queued speech by substring: queued speech may
    come back stuck to another one)."""
    texts = []
    for line in lines:
        try:
            d = json.loads(line)
        except ValueError:
            continue
        msg = d.get("message") if isinstance(d, dict) and d.get("type") == "user" else None
        if not isinstance(msg, dict):
            continue
        c = msg.get("content")
        blocks = c if isinstance(c, list) else [{"type": "text", "text": c}] if isinstance(c, str) else []
        texts += [str(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
    return " ".join(_collapsed(t) for t in texts)
# Attachment subtypes seen (hooks, environment, lists, limit warnings; none with speech). The `queued_command` carries
# what the person wrote mid-turn: it becomes `mensagem_pessoa` when the text is not in a `user` line (M26, 1d).
# Any other subtype fails loudly in strict mode.
QUEUED_ATTACHMENT = "queued_command"
KNOWN_ATTACHMENTS = {"agent_listing_delta", "command_permissions", "credential_org", "date", "deferred_tools_delta",
                     "deferred_tools_record", "environment", "file", "hook_additional_context", "hook_success",
                     "invoked_skills", "mcp_instructions_delta", "model", "plan_mode_exit", "prompt_snapshot",
                     "remote_session_change", "session_context", "silent_turn_reminder", "skill_listing",
                     "auto_mode", "nested_memory", "read_truncation_notice", "hook_non_blocking_error",
                     "edited_text_file", "budget_usd", "max_turns_reached", "total_tokens_reminder", "instructions",
                     QUEUED_ATTACHMENT}
CONVERSATION_LINES = {"user", "assistant"}
ASSISTANT_BLOCKS = {"text", "thinking", "redacted_thinking", "tool_use", "server_tool_use", "web_search_tool_result"}
PERSON_BLOCKS = {"text", "tool_result", "image", "document"}
WIDGET = "AskUserQuestion"
SKILL = "Skill"
SUBAGENT_TOOLS = ("Agent", "Task")
FILE_TOOLS = ("Read", "Write", "Edit", "MultiEdit", "NotebookEdit")
SEARCH_TOOLS = ("Glob", "Grep")

TYPES = ("mensagem_pessoa", "mensagem_condutor", "pensamento", "widget_pergunta", "ferramenta", "ferramenta_resultado",
         "ferramenta_falhou", "skill", "agente_inicio", "agente_fim", "notificacao")
SHOWN_TYPES = ("mensagem_pessoa", "widget_pergunta")  # plus the conductor's mensagem_condutor
LEVELS = ("N0", "N1", "N2", "N3")
SURFACES = ("code", "cowork", "sintetico")
COMMON_FIELDS = ("id", "type", "at", "agent", "agent_id", "shown", "source")
FIELDS_BY_TYPE = {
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
NOTIFICATION = re.compile(r"^\s*(?:<(task-notification|local-command-stdout|local-command-stderr|local-command-caveat|"
                         r"system-reminder|bash-stdout|bash-stderr|user-memory-input|cross-session-message)\b|"
                         r"\[Request interrupted by user)")
COMMAND = re.compile(r"<command-name>\s*(.*?)\s*</command-name>.*?(?:<command-args>(.*?)</command-args>)?", re.S)


# Content hidden by the source (tracing with redaction): never becomes speech; counts as missing.
# Only counts when the marker is the whole text (without surrounding whitespace), in any case; in the middle of a real
# sentence ("vi <REDACTED> no log"), the speech stays, with the text as it came (X1 of 4e, orchestrator's decision). The
# forms are those of F3 (`telemetria.REDACAO`) and are in the FORMATO.md list.
HIDDEN = re.compile(r"\s*(<\s*redacted\s*>|\[\s*redacted\s*\]|<\s*redacted_[a-z_]*\s*>|\[\s*conte[uú]do ocultado\s*\]|"
                      r"redacted)\s*", re.I)


def is_redacted(v) -> bool:
    """The source hid the content: the whole text is the marker."""
    return isinstance(v, str) and bool(HIDDEN.fullmatch(v))
# The closed list of `missing` codes (FORMATO.md), the same as F3's. The level is the guaranteed minimum, never the best
# case: a missing speech drops it to N1; a missing subagent, to N2; the others only count.
MISSING_MESSAGE = ("sem_conteudo", "falas_da_pessoa_sem_texto", "respostas_sem_texto", "conteudo_redigido",
                  "resposta_do_widget_ausente", "widget_sem_perguntas", "sem_falas_da_pessoa",
                  "sem_respostas_do_condutor")
MISSING_SUBAGENT = ("sem_subagentes", "subagentes_ambiguos", "subagentes_sem_pedido",
                       "subagente_sem_pedido_ou_retorno", "agente_sem_pai")
MISSING_COUNT_ONLY = ("fala_cortada", "sem_entrada_de_ferramenta", "entrada_ilegivel", "sem_resultado_de_ferramenta",
                        "nome_generico", "conteudo_cortado", "entrada_de_subagente", "registros_sem_sessao",
                        "registros_de_outra_sessao", "superficie_desconhecida")
MISSING_TOOL = ("sem_entrada_de_ferramenta", "sem_resultado_de_ferramenta")
MISSING_CODES = MISSING_MESSAGE + MISSING_SUBAGENT + MISSING_COUNT_ONLY
# The gaps in the annotator's log (D60; FORMATO.md, `gaps`): the closed list, the same as `bep/ferramentas/conversor.py`
# (a test checks it). The Code extractor yields no gap: the transcript does not lose pieces.
GAPS = ("fim_perdido", "vez_sem_inicio", "fala_da_pessoa_ausente", "pedaco_de_fala_ausente",
           "resposta_do_widget_ausente", "sem_falas", "sessao_sem_log", "marcada_pelo_anotador",
           "fala_do_stop")


def _codes(missing) -> set[str]:
    if isinstance(missing, dict):
        return {k for k, v in missing.items() if v}
    return {f.get("code") for f in missing or [] if isinstance(f, dict) and f.get("count")}


def level_from_missing(missing) -> str:
    """N3 with no missing speech and no missing subagent; N2 with no missing speech; otherwise N1. Accepts the header's
    `missing` (list) or the internal count (dictionary)."""
    codes = _codes(missing)
    if codes & set(MISSING_MESSAGE):
        return "N1"
    if codes & set(MISSING_SUBAGENT):
        return "N2"
    return "N3"


def _add_missing(missing: dict[str, int], key: str, n: int = 1) -> None:
    assert key in MISSING_CODES, key
    missing[key] = missing.get(key, 0) + n


def missing_list(missing: dict[str, int], totals: dict[str, int] | None = None) -> list[dict]:
    """The header's `missing`: [{"code", "count", "of", "detail"}], in the order of the closed list."""
    output = []
    for c in MISSING_CODES:
        n = missing.get(c, 0)
        if not n:
            continue
        total = (totals or {}).get(c)
        output.append({"code": c, "count": n, "of": total, "detail": f"{n} de {total}" if total is not None else str(n)})
    return output


class FormatChanged(Exception):
    """The file has something the extractor does not know: Code changed the format and the extractor must be revised."""


# ------------------------------------------------------------------------------------------------ common

def _utc_time(value) -> str | None:
    """ISO-8601 in UTC, ending in Z; None if it cannot be parsed."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        d = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{d.microsecond // 1000:03d}Z"


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for b in content:
            if isinstance(b, dict) and b.get("type") == "text":
                parts.append(str(b.get("text", "")))
            elif isinstance(b, dict) and b.get("type") == "image":
                parts.append("[imagem]")
        return "\n".join(parts)
    return "" if content is None else str(content)


def tool_summary(name: str, tool_input) -> str:
    """The `summary` in the V1 hook's pattern, which the juiz.py functions read."""
    e = tool_input if isinstance(tool_input, dict) else {}
    if name in FILE_TOOLS:
        return f"arquivo: {e.get('file_path') or e.get('notebook_path') or e.get('path') or ''}"
    if name in SEARCH_TOOLS:
        return f"padrão: {e.get('pattern', '')} em {e.get('path') or '.'}"
    if name in SUBAGENT_TOOLS:
        prompt = " ".join(str(e.get("prompt", "")).split())
        return f"subagent_type: {e.get('subagent_type') or 'general-purpose'}; descricao: {e.get('description', '')}; prompt: {prompt}"
    if "command" in e and isinstance(e.get("command"), str):
        return e["command"]
    if not isinstance(tool_input, dict):
        return str(tool_input)
    return json.dumps(tool_input, ensure_ascii=False, separators=(",", ":"))


def _event(kind: str, at: str | None, line: int | None, uuid: str | None, agent: str, agent_id: str | None,
            **fields) -> dict:
    shown = kind in SHOWN_TYPES or (kind == "mensagem_condutor" and agent == ASSISTANT)
    if agent != ASSISTANT and kind != "mensagem_pessoa":
        shown = False
    ev = {"id": None, "type": kind, "at": at, "agent": agent, "agent_id": agent_id, "shown": shown,
          "source": {"line": line, "uuid": uuid}}
    ev.update(fields)
    return ev


def _answered_widget(widget_call: dict, answers, annotations) -> list[dict]:
    """The widget questions with each one's answer (format of juiz.perguntas_do_widget)."""
    output = []
    for p in widget_call.get("questions") or []:
        text = p.get("question") or ""
        if isinstance(answers, dict):
            answer = answers.get(text)
        elif isinstance(answers, list) and len(output) < len(answers):
            answer = answers[len(output)]
        else:
            answer = None
        if isinstance(answer, list):
            answer = ", ".join(str(r) for r in answer)
        answer = "" if answer is None else str(answer)
        labels = [o.get("label") for o in p.get("options") or []]
        chosen = [r.strip() for r in answer.split(",")] if p.get("multiple") else [answer.strip()]
        note = None
        if isinstance(annotations, dict) and isinstance(annotations.get(text), dict):
            note = annotations[text].get("notes") or annotations[text].get("note")
        output.append({"question": text, "options": labels, "answer": answer,
                      "other": bool(answer) and not all(r in labels for r in chosen),
                      "multiple": bool(p.get("multiple")), "note": note if isinstance(note, str) else None})
    return output


def _widget_gaps(questions: list[dict], missing: dict[str, int]) -> str | None:
    """Counts the answer without text and the hidden one. Returns "ocultada" (the answer does not become speech, and
    nothing is emitted), "ausente" (no answer with text: the widget comes out as `ferramenta_falhou`) or None (the answer
    becomes `mensagem_pessoa`)."""
    hidden = False
    for p in questions:
        if is_redacted(p["answer"]) or is_redacted(p["question"]):
            _add_missing(missing, "conteudo_redigido")
            hidden = True
        elif not p["answer"].strip():
            _add_missing(missing, "resposta_do_widget_ausente")
    if hidden:
        return "ocultada"
    if not any(p["answer"].strip() for p in questions):
        return "ausente"
    return None


def _base_of(ev: dict) -> dict:
    return dict(at=ev["at"], line=ev["source"]["line"], uuid=None, agent=ev["agent"], agent_id=ev["agent_id"])


def _unanswered_widget(widget: dict, base: dict, text: str = "") -> dict:
    """The widget without the person's answer comes out as `ferramenta_falhou`, like the refused one (only this one
    counts as missing)."""
    return _event("ferramenta_falhou", tool=WIDGET, summary="widget sem resposta",
                   tool_use_id=widget.get("tool_use_id"), text=text, **base)


def _widget_text(questions: list[dict]) -> str:
    return "\n".join(f"{p['question']} = {p['answer']}" for p in questions)


def _finish(events: list[dict]) -> list[dict]:
    """Inherited time, stable ordering by time, contiguous ids and `end_of_turn`."""
    last_time = None
    for ev in events:
        if ev["at"] is None:
            ev["_at"] = last_time
        else:
            ev["_at"] = last_time = ev["at"]
    events.sort(key=lambda e: e["_at"] or "")  # stable: with no time at all before, the file order stays
    for i, ev in enumerate(events, 1):
        ev["id"] = f"E{i:04d}"
        del ev["_at"]
    last_message = None
    for ev in events:
        if ev["type"] == "mensagem_condutor" and ev["agent"] == ASSISTANT:
            ev["end_of_turn"] = False
            last_message = ev
        elif ev["type"] == "mensagem_pessoa" and ev.get("via") == "chat":
            if last_message is not None:
                last_message["end_of_turn"] = True
            last_message = None
    if last_message is not None:
        last_message["end_of_turn"] = True
    return events


def _finish_missing(events: list[dict], subagents: list[dict], missing: dict[str, int]) -> list[dict]:
    """The whole-conversation gaps (no speech from one of the sides) and the header's `missing` with the totals."""
    from_assistant = [e for e in events if e["agent"] == ASSISTANT]
    if not any(e["type"] == "mensagem_pessoa" and e.get("via") == "chat" for e in from_assistant) \
            and not missing.get("falas_da_pessoa_sem_texto"):
        _add_missing(missing, "sem_falas_da_pessoa")
    if not any(e["type"] == "mensagem_condutor" for e in from_assistant) and not missing.get("respostas_sem_texto"):
        _add_missing(missing, "sem_respostas_do_condutor")
    calls = sum(1 for e in events if e["type"] in ("ferramenta", "ferramenta_falhou"))
    person_messages = sum(1 for e in from_assistant if e["type"] == "mensagem_pessoa" and e.get("via") == "chat")
    assistant_messages = sum(1 for e in from_assistant if e["type"] == "mensagem_condutor")
    totals = {"resposta_do_widget_ausente": sum(1 for e in events if e["type"] == "widget_pergunta"),
              "sem_subagentes": len(subagents), "subagente_sem_pedido_ou_retorno": len(subagents),
              "subagentes_ambiguos": len(subagents),
              "sem_entrada_de_ferramenta": calls, "sem_resultado_de_ferramenta": calls,
              "falas_da_pessoa_sem_texto": person_messages + missing.get("falas_da_pessoa_sem_texto", 0),
              "respostas_sem_texto": assistant_messages + missing.get("respostas_sem_texto", 0)}
    return missing_list(missing, totals)


def _window(events: list[dict]) -> dict:
    times = [e["at"] for e in events if e.get("at")]
    return {"start": min(times) if times else None, "end": max(times) if times else None}


# ------------------------------------------------------------------------------------------------ Code

class _CodeReader:
    def __init__(self, strict: bool):
        self.strict = strict
        self.warnings: dict[str, int] = {}
        self.subagents: list[dict] = []
        self.missing: dict[str, int] = {}

    def warn(self, text: str) -> None:
        self.warnings[text] = self.warnings.get(text, 0) + 1

    def changed(self, text: str) -> None:
        if self.strict:
            raise FormatChanged(text)
        self.warn(f"formato desconhecido: {text}")

    def read(self, path: Path, agent: str = ASSISTANT, agent_id: str | None = None) -> tuple[list[dict], str | None]:
        events: list[dict] = []
        pending: dict[str, dict] = {}  # tool_use_id -> the call's event
        background: dict[str, dict] = {}  # agent_id -> agente_inicio with no end
        seen: set[str] = set()
        session = None
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        said = _file_messages(lines)  # what the person said in `user` lines, so the queue does not duplicate the speech
        queued: list[str] = []
        from_queue: list[str] = []
        for n, line in enumerate(lines, 1):
            if not line.strip():
                continue
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                self.changed(f"{path.name}, linha {n}: não é JSON")
                continue
            if not isinstance(d, dict) or "type" not in d:
                self.changed(f"{path.name}, linha {n}: sem o campo type")
                continue
            t = d["type"]
            if t == QUEUE_LINE and d.get("operation") == "enqueue" and isinstance(d.get("content"), str):
                queued.append(_collapsed(d["content"]))
            if t == "attachment":
                sub = (d.get("attachment") or {}).get("type") if isinstance(d.get("attachment"), dict) else None
                if sub not in KNOWN_ATTACHMENTS:
                    self.changed(f"{path.name}, linha {n}: anexo de subtipo {sub!r}")
                    continue
                prompt = d["attachment"].get("prompt")
                if sub == QUEUED_ATTACHMENT and agent == ASSISTANT and isinstance(prompt, str) and prompt.strip():
                    from_queue.append(_collapsed(prompt))
                    if _collapsed(prompt) not in said:
                        base = dict(at=_utc_time(d.get("timestamp")), line=n, uuid=d.get("uuid"), agent=agent,
                                    agent_id=agent_id)
                        events.append(_event("mensagem_pessoa", text=prompt.strip(), via="chat", **base))
                    continue
            if t in OVERHEAD_LINES:
                self.warn(f"linhas de sobrecarga do Code deixadas de fora ({t})")
                continue
            if t not in CONVERSATION_LINES:
                self.changed(f"{path.name}, linha {n}: tipo de linha {t!r}")
                continue
            uuid = d.get("uuid")
            if uuid and uuid in seen:
                continue  # the same line repeated (conversation resumed)
            if uuid:
                seen.add(uuid)
            if d.get("isSidechain") and agent == ASSISTANT:
                self.warn("linhas de subagente no arquivo principal deixadas de fora (formato antigo)")
                continue
            session = session or d.get("sessionId")
            msg = d.get("message")
            if not isinstance(msg, dict) or "content" not in msg:
                self.changed(f"{path.name}, linha {n}: {t} sem message.content")
                continue
            at = _utc_time(d.get("timestamp"))
            base = dict(at=at, line=n, uuid=uuid, agent=agent, agent_id=agent_id)
            if t == "assistant":
                self._assistant(msg["content"], base, events, pending, path)
            else:
                self._person(d, msg["content"], base, events, pending, background, path)
        returned = said + " " + " ".join(from_queue)
        not_returned = sum(1 for e in queued if e and e not in returned)
        if not_returned:
            self.warn(f"fala enfileirada que não voltou como fala ({not_returned}x)")
        for aid, start_event in background.items():
            self.warn("subagente em segundo plano sem aviso de fim na conversa")
            _add_missing(self.missing, "subagente_sem_pedido_ou_retorno")
        for ev in list(pending.values()):  # calls with no result up to the end of the file
            if ev["type"] == "widget_pergunta":
                _add_missing(self.missing, "resposta_do_widget_ausente")
                events.append(_unanswered_widget(ev, _base_of(ev)))
            elif ev["type"] == "ferramenta" and ev.get("tool") in SUBAGENT_TOOLS:
                _add_missing(self.missing, "subagente_sem_pedido_ou_retorno")
            elif ev["type"] == "ferramenta":
                _add_missing(self.missing, "sem_resultado_de_ferramenta")
        return events, session

    def _assistant(self, content, base: dict, events: list, pending: dict, path: Path) -> None:
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        if not isinstance(content, list):
            self.changed(f"{path.name}, linha {base['line']}: content do assistant não é lista")
            return
        for b in content:
            bt = b.get("type") if isinstance(b, dict) else None
            if bt not in ASSISTANT_BLOCKS:
                self.changed(f"{path.name}, linha {base['line']}: bloco do assistant {bt!r}")
                continue
            if bt == "text":
                if is_redacted(str(b.get("text", ""))):
                    _add_missing(self.missing, "conteudo_redigido")
                elif str(b.get("text", "")).strip():
                    events.append(_event("mensagem_condutor", text=b["text"], end_of_turn=False, **base))
            elif bt in ("thinking", "redacted_thinking"):
                events.append(_event("pensamento", text=str(b.get("thinking") or ""), **base))
            elif bt in ("tool_use", "server_tool_use"):
                name, tool_input, tid = str(b.get("name", "")), b.get("input"), b.get("id")
                if name == WIDGET:
                    questions = []
                    for q in (tool_input or {}).get("questions") or []:
                        questions.append({"question": q.get("question", ""), "header": q.get("header"),
                                          "options": [{"label": o.get("label", ""), "description": o.get("description", "")}
                                                     for o in q.get("options") or []],
                                          "multiple": bool(q.get("multiSelect"))})
                    ev = _event("widget_pergunta", questions=questions, tool_use_id=tid, **base)
                elif name == SKILL:
                    skill = str((tool_input or {}).get("skill") or (tool_input or {}).get("command") or "")
                    ev = _event("skill", summary=f"skill: {skill}", name=skill, tool_use_id=tid, **base)
                else:
                    ev = _event("ferramenta", tool=name, summary=tool_summary(name, tool_input),
                                 input=tool_input, tool_use_id=tid, **base)
                    if tool_input is None or is_redacted(tool_input):
                        _add_missing(self.missing, "sem_entrada_de_ferramenta")
                events.append(ev)
                if tid:
                    pending[tid] = ev
            # web_search_tool_result: server tool result; left out

    def _person(self, d: dict, content, base: dict, events: list, pending: dict, background: dict,
                path: Path) -> None:
        if d.get("isCompactSummary"):
            self.warn("resumo de compactação deixado de fora (a conversa antes dele está no arquivo)")
            return
        if d.get("isMeta"):
            self.warn("corpo de skill ou contexto injetado deixado de fora")
            return
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
        if not isinstance(blocks, list):
            self.changed(f"{path.name}, linha {base['line']}: content do user não é lista nem texto")
            return
        texts = []
        for b in blocks:
            bt = b.get("type") if isinstance(b, dict) else None
            if bt not in PERSON_BLOCKS:
                self.changed(f"{path.name}, linha {base['line']}: bloco do user {bt!r}")
                continue
            if bt == "tool_result":
                self._result(d, b, base, events, pending, background)
            elif bt == "text":
                texts.append(str(b.get("text", "")))
            else:
                texts.append(f"[{bt}]")
        # Block by block (m1 of the critique): a system notice in one block does not take along the person's speech in another.
        messages = []
        for t in texts:
            if not t.strip():
                continue
            if NOTIFICATION.match(t):
                for aid in list(background):
                    if aid in t:
                        start_event = background.pop(aid)
                        events.append(_event("agente_fim", request_tool_use_id=start_event["request_tool_use_id"], summary=t,
                                               input_tokens=None, output_tokens=None, cache_read_tokens=None,
                                               turns=None, **dict(base, agent=start_event["agent"], agent_id=aid)))
                events.append(_event("notificacao", text=t, **base))
            else:
                messages.append(t)
        text = "\n".join(messages)
        if not text.strip():
            return
        m = COMMAND.search(text)
        if m and text.lstrip().startswith("<command-"):
            text = f"{m.group(1)} {m.group(2) or ''}".strip()
        if is_redacted(text):
            _add_missing(self.missing, "conteudo_redigido")
            return
        if base["agent"] != ASSISTANT:
            # In the subagent, the "person" is the conductor's request: it is not the person's speech.
            events.append(_event("notificacao", text=text, **base))
            return
        events.append(_event("mensagem_pessoa", text=text, via="chat", **base))

    def _result(self, d: dict, b: dict, base: dict, events: list, pending: dict, background: dict) -> None:
        tid = b.get("tool_use_id")
        call = pending.pop(tid, None)
        text = _text_of(b.get("content"))
        error = b.get("is_error") is True
        tur = d.get("toolUseResult")
        if call is None:
            self.warn("resultado de ferramenta sem a chamada na conversa")
            return
        if call["type"] == "widget_pergunta":
            if not error and (not isinstance(tur, dict) or not isinstance(tur.get("answers"), dict)):
                # I1 of the critique: the widget answered without `toolUseResult.answers` means Code changed the field.
                self.changed(f"linha {base['line']}: resultado do widget sem toolUseResult.answers")
            if error or not isinstance(tur, dict) or not isinstance(tur.get("answers"), dict):
                if not error:  # refusing the widget is the person's act; an answer that did not come is the source's gap
                    _add_missing(self.missing, "resposta_do_widget_ausente")
                events.append(_event("ferramenta_falhou", tool=WIDGET, summary="widget sem resposta",
                                       tool_use_id=tid, text=text, **base))
                return
            questions = _answered_widget(call, tur.get("answers"), tur.get("annotations"))
            state = _widget_gaps(questions, self.missing)
            if state == "ausente":
                events.append(_unanswered_widget(call, base, text))
            if state:
                return
            person = dict(base, agent=ASSISTANT) if base["agent"] == ASSISTANT else base
            events.append(_event("mensagem_pessoa", text=_widget_text(questions), via="widget",
                                   questions=questions, widget=call, **person))
            return
        if error:  # the failed call becomes, instead, a ferramenta_falhou (also the skill and the Agent)
            if call["type"] == "skill":
                call["tool"] = SKILL
                call.pop("name", None)
            call["type"] = "ferramenta_falhou"
            call.setdefault("summary", "")
            call.pop("input", None)
            call["text"] = text
            return
        if call["type"] == "skill":
            return
        if call.get("tool") in SUBAGENT_TOOLS:
            tur_d = tur if isinstance(tur, dict) else {}
            if not (tur_d.get("agentId") or tur_d.get("agent_id")):
                self.changed(f"linha {base['line']}: resultado de {call['tool']} sem o id do subagente")
            self._subagent(call, tur, text, base, events, background)
            return
        events.append(_event("ferramenta_resultado", tool=call["tool"], tool_use_id=tid,
                               text=text, **base))

    def _subagent(self, call: dict, tur, text: str, base: dict, events: list, background: dict) -> None:
        tool_input = call.get("input") if isinstance(call.get("input"), dict) else {}
        kind = str(tool_input.get("subagent_type") or "general-purpose")
        tur = tur if isinstance(tur, dict) else {}
        aid = str(tur.get("agentId") or tur.get("agent_id") or "") or None
        tid = call["tool_use_id"]
        sub = dict(base, agent=kind, agent_id=aid)
        events.append(_event("agente_inicio", request_tool_use_id=tid,
                               **dict(sub, at=call["at"], line=call["source"]["line"])))
        has_transcript = False
        folder = getattr(self, "subagents_dir", None)
        if aid and folder is not None:
            jsonl_path = folder / f"agent-{aid}.jsonl"
            if jsonl_path.is_file():
                outer_missing, self.missing = self.missing, {}
                inner_events, _ = self.read(jsonl_path, agent=kind, agent_id=aid)
                inner_missing, self.missing = self.missing, outer_missing
                for ev in inner_events:
                    ev["source"]["file"] = f"subagents/{jsonl_path.name}"
                events.extend(inner_events)
                # Missing text inside the subagent is not missing speech from the person or the conductor: it is its
                # transcript that is incomplete (N3 drops to N2).
                has_transcript = not any(inner_missing.get(k) for k in MISSING_MESSAGE + MISSING_SUBAGENT)
                for k in MISSING_TOOL:
                    if inner_missing.get(k):
                        _add_missing(self.missing, k, inner_missing[k])
        if not has_transcript:
            _add_missing(self.missing, "sem_subagentes")
        self.subagents.append({"agent_id": aid, "agent": kind, "request_tool_use_id": tid,
                                "transcript": has_transcript})
        status = str(tur.get("status") or "")
        if "async" in status or "launch" in status:
            background[aid or tid] = {"agent": kind, "request_tool_use_id": tid}
            return
        usage = tur.get("usage") if isinstance(tur.get("usage"), dict) else {}
        events.append(_event("agente_fim", request_tool_use_id=tid, summary=text,
                               input_tokens=usage.get("input_tokens"), output_tokens=usage.get("output_tokens"),
                               cache_read_tokens=usage.get("cache_read_input_tokens"),
                               turns=tur.get("totalToolUseCount"), **sub))


def read_code(path: Path, strict: bool = False, surface: str = "code") -> dict:
    """The conversation from a Code `.jsonl`. The subagents come from `<nome do arquivo>/subagents/agent-<id>.jsonl`."""
    path = Path(path)
    reader = _CodeReader(strict)
    reader.subagents_dir = path.with_suffix("") / "subagents"
    events, session = reader.read(path)
    events = _finish(events)
    for ev in events:
        if isinstance(ev.get("widget"), dict):
            ev["widget"] = ev["widget"]["id"]
    missing = _finish_missing(events, reader.subagents, reader.missing)
    header = {
        "schema": SCHEMA, "type": "cabecalho",
        "key": {"claude_session": session or path.stem, "surface": surface, "window": _window(events),
                  "source_level": level_from_missing(missing), "judge_version": None, "catalog_version": None},
        "origin": {"reader": "code-jsonl", "file": path.name, "reader_version": VERSION},
        "subagents": reader.subagents,
        "missing": missing,
        "warnings": [f"{t} ({n}x)" if n > 1 else t for t, n in sorted(reader.warnings.items())],
    }
    return {"header": header, "events": events}


# ----------------------------------------------------------------------------------------- synthetic dataset

SYNTHETIC_TYPES = {"person", "assistant", "thinking", "widget", "widget_answer", "tool_call",
                   "tool_returned", "write", "skill", "subagent_start", "subagent_end"}


def read_synthetic(case_folder: Path, strict: bool = False, data: str = "2026-11-14") -> dict:
    """The `conversa.jsonl` of a synthetic dataset case (`estudo-juiz/dataset-sintetico/<caso>/`)."""
    case_folder = Path(case_folder)
    jsonl_path = case_folder / "conversa.jsonl"
    warnings: dict[str, int] = {}
    events: list[dict] = []
    widget = None
    pending: dict[str, list[dict]] = {}
    open_subagents: dict[str, list[dict]] = {}
    subagents: list[dict] = []
    missing: dict[str, int] = {}
    widget_open = False
    previous = None
    for line_no, line in enumerate(jsonl_path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            if strict:
                raise FormatChanged(f"{jsonl_path.name}, linha {line_no}: não é JSON")
            continue
        t = e.get("type")
        if t not in SYNTHETIC_TYPES:
            if strict:
                raise FormatChanged(f"{jsonl_path.name}, linha {line_no}: tipo {t!r}")
            warnings[f"tipo desconhecido {t!r}"] = warnings.get(f"tipo desconhecido {t!r}", 0) + 1
            continue
        n = e.get("n", line_no)
        at = None
        if isinstance(e.get("time"), str) and re.fullmatch(r"\d{2}:\d{2}(:\d{2})?", e["time"]):
            at = _utc_time(f"{data}T{e['time'] if len(e['time']) == 8 else e['time'] + ':00'}+00:00")
        if at and previous and at < previous:
            at = previous  # the case's time went backwards: the file order stays
            warnings["hora fora de ordem no caso (mantida a ordem do arquivo)"] = 1
        previous = at or previous
        base = dict(at=at, line=n, uuid=None, agent=ASSISTANT, agent_id=None)
        if t in ("person", "assistant"):
            text = str(e.get("text") or "")
            if is_redacted(text):
                _add_missing(missing, "conteudo_redigido")
            elif not text.strip():
                _add_missing(missing, "falas_da_pessoa_sem_texto" if t == "person" else "respostas_sem_texto")
            elif t == "person":
                events.append(_event("mensagem_pessoa", text=text, via="chat", **base))
            else:
                events.append(_event("mensagem_condutor", text=text, end_of_turn=False, **base))
        elif t == "thinking":
            events.append(_event("pensamento", text=str(e.get("text", "")), **base))
        elif t == "widget":
            questions = [{"question": str(p.get("question", "")), "header": p.get("header"),
                          "options": [{"label": str(o.get("label", "")), "description": str(o.get("description", ""))}
                                      if isinstance(o, dict) else {"label": str(o), "description": ""}
                                      for o in p.get("options") or []],
                          "multiple": bool(p.get("multiple"))} for p in e.get("questions") or []]
            if widget_open:
                _add_missing(missing, "resposta_do_widget_ausente")
                events.append(_unanswered_widget(widget, _base_of(widget)))
            widget = _event("widget_pergunta", questions=questions, tool_use_id=f"w{n}", **base)
            events.append(widget)
            widget_open = True
        elif t == "widget_answer":
            if widget is None:
                warnings["resposta de widget sem widget antes"] = 1
                continue
            widget_open = False
            questions = _answered_widget(widget, e.get("answers"), None)
            state = _widget_gaps(questions, missing)
            if state == "ausente":
                events.append(_unanswered_widget(widget, base))
            if state:
                continue
            events.append(_event("mensagem_pessoa", text=_widget_text(questions), via="widget",
                                   questions=questions, widget=widget, **base))
        elif t in ("tool_call", "write"):
            name = "Write" if t == "write" else str(e.get("name", ""))
            if t == "write":
                tool_input = {"file_path": e.get("path", ""), "content": e.get("content", "")}
                summary = tool_summary(name, tool_input)
            else:
                tool_input = {"description": e.get("input", "")}
                raw = str(e.get("input", ""))
                summary = (f"arquivo: {raw}" if name in FILE_TOOLS else f"padrão: {raw}" if name in SEARCH_TOOLS
                          else raw)
                if not raw.strip() or is_redacted(raw):
                    _add_missing(missing, "sem_entrada_de_ferramenta")
            ev = _event("ferramenta", tool=name, summary=summary, input=tool_input, tool_use_id=f"t{n}", **base)
            events.append(ev)
            if t == "tool_call":  # the dataset recording carries no result: it is not a gap
                pending.setdefault(name, []).append(ev)
        elif t == "tool_returned":
            name = str(e.get("name", ""))
            call = pending.get(name, []).pop() if pending.get(name) else None
            events.append(_event("ferramenta_resultado", tool=name,
                                   tool_use_id=call["tool_use_id"] if call else None,
                                   text=str(e.get("output", "")), **base))
        elif t == "skill":
            name = str(e.get("name", ""))
            events.append(_event("skill", summary=f"skill: {name}", name=name, tool_use_id=f"s{n}", **base))
        elif t == "subagent_start":
            kind = str(e.get("agent_type", "general-purpose"))
            tid, aid = f"t{n}", f"sub{n}"
            request = " ".join(str(e.get("request", "")).split())
            events.append(_event("ferramenta", tool="Agent",
                                   summary=f"subagent_type: {kind}; descricao: ; prompt: {request}",
                                   input={"subagent_type": kind, "prompt": e.get("request", "")},
                                   tool_use_id=tid, **base))
            start_event = _event("agente_inicio", request_tool_use_id=tid, **dict(base, agent=kind, agent_id=aid))
            events.append(start_event)
            open_subagents.setdefault(kind, []).append(start_event)
            subagents.append({"agent_id": aid, "agent": kind, "request_tool_use_id": tid, "transcript": False})
            _add_missing(missing, "sem_subagentes")  # the dataset only carries request and return
        elif t == "subagent_end":
            kind = str(e.get("agent_type", "general-purpose"))
            if len(open_subagents.get(kind, [])) > 1:
                # Two of the same type open: the end is only matched by order, not by an id.
                _add_missing(missing, "subagentes_ambiguos")
            start_event = open_subagents.get(kind, []).pop() if open_subagents.get(kind) else None
            if start_event is None:
                warnings["fim de subagente sem início"] = 1
                continue
            events.append(_event("agente_fim", request_tool_use_id=start_event["request_tool_use_id"],
                                   summary=str(e.get("return", "")), input_tokens=None, output_tokens=None,
                                   cache_read_tokens=None, turns=None,
                                   **dict(base, agent=kind, agent_id=start_event["agent_id"])))
    if widget_open:
        _add_missing(missing, "resposta_do_widget_ausente")
        events.append(_unanswered_widget(widget, _base_of(widget)))
    _add_missing(missing, "subagente_sem_pedido_ou_retorno", sum(len(v) for v in open_subagents.values()))
    _add_missing(missing, "sem_resultado_de_ferramenta", sum(len(v) for v in pending.values()))
    events = _finish(events)
    for ev in events:
        if isinstance(ev.get("widget"), dict):
            ev["widget"] = ev["widget"]["id"]
    missing = _finish_missing(events, subagents, missing)
    header = {
        "schema": SCHEMA, "type": "cabecalho",
        "key": {"claude_session": f"sintetico-{case_folder.name}", "surface": "sintetico",
                "window": _window(events), "source_level": level_from_missing(missing),
                "judge_version": None, "catalog_version": None},
        "origin": {"reader": "dataset-sintetico", "file": f"{case_folder.name}/conversa.jsonl",
                   "reader_version": VERSION},
        "subagents": subagents,
        "missing": missing,
        "warnings": sorted(warnings),
    }
    return {"header": header, "events": events}


# ----------------------------------------------------------------------------------------- check and save

def check(conversation: dict) -> list[str]:
    """Errors against the `conversation/1` contract (empty list: it is in the format). Also for F3 to check what it returns."""
    errors = []
    header = conversation.get("header") if isinstance(conversation, dict) else None
    if not isinstance(header, dict) or header.get("schema") != SCHEMA or header.get("type") != "cabecalho":
        return ["cabeçalho ausente ou sem esquema conversation/1"]
    key = header.get("key") or {}
    for field in ("claude_session", "surface", "window", "source_level", "judge_version", "catalog_version"):
        if field not in key:
            errors.append(f"chave sem {field}")
    if key.get("surface") not in SURFACES:
        errors.append(f"superficie fora de {SURFACES}")
    if key.get("source_level") not in LEVELS:
        errors.append(f"nivel_fonte fora de {LEVELS}")
    for field in ("origin", "subagents", "missing", "warnings"):
        if field not in header:
            errors.append(f"cabeçalho sem {field}")
    missing = header.get("missing")
    if "missing" in header and not isinstance(missing, list):
        errors.append("faltou deve ser uma lista de {codigo, quantos, de, detalhe}")
    elif isinstance(missing, list):
        for f in missing:
            if not isinstance(f, dict) or f.get("code") not in MISSING_CODES:
                errors.append(f"faltou com código fora da lista fechada: {f!r:.80}")
            elif not isinstance(f.get("count"), int) or f["count"] < 1 or "of" not in f or "detail" not in f:
                errors.append(f"faltou {f['code']}: precisa de quantos (>= 1), de e detalhe")
        if key.get("source_level") in LEVELS:
            ceiling = level_from_missing(missing)
            if header.get("gaps") and ceiling == "N3":
                ceiling = "N2"  # with a gap, the conversation is not whole (D60)
            if LEVELS.index(key["source_level"]) > LEVELS.index(ceiling):
                errors.append(f"nivel_fonte {key['source_level']} acima do que as faltas permitem ({ceiling}): o nível é "
                             "o mínimo garantido")
    gaps = header.get("gaps", [])
    if not isinstance(gaps, list):
        errors.append("lacunas deve ser uma lista de {codigo, vez, seq_de, seq_ate, detalhe}")
    else:
        for l in gaps:
            if not isinstance(l, dict) or l.get("code") not in GAPS:
                errors.append(f"lacuna com código fora da lista fechada: {l!r:.80}")
            elif not all(isinstance(l.get(k), int) for k in ("turn", "seq_from", "seq_to")) or "detail" not in l:
                errors.append(f"lacuna {l['code']}: precisa de vez, seq_de, seq_ate e detalhe")
    if not conversation.get("events"):
        errors.append("conversa sem eventos: não é conversation/1 (para o juiz, é não ter a conversa)")
    for i, ev in enumerate(conversation.get("events") or [], 1):
        where = f"evento {i}"
        if not isinstance(ev, dict):
            errors.append(f"{where}: não é objeto")
            continue
        if ev.get("id") != f"E{i:04d}":
            errors.append(f"{where}: id {ev.get('id')!r}, esperado E{i:04d}")
        if ev.get("type") not in TYPES:
            errors.append(f"{where}: tipo {ev.get('type')!r}")
            continue
        for field in COMMON_FIELDS + FIELDS_BY_TYPE[ev["type"]]:
            if field not in ev:
                errors.append(f"{where} ({ev['type']}): sem {field}")
        if ev["type"] == "pensamento" and ev.get("shown") is not False:
            errors.append(f"{where}: pensamento com mostrado diferente de false")
        if "truncated" in ev and (ev["type"] not in ("mensagem_pessoa", "mensagem_condutor") or ev["truncated"] is not True):
            errors.append(f"{where}: `cortado` só existe, e só como true, numa fala cortada")
        if ev["type"] == "mensagem_pessoa" and ev.get("via") == "widget" and not isinstance(ev.get("questions"), list):
            errors.append(f"{where}: resposta do widget sem perguntas")
    return errors


def _json_line(obj: dict) -> bytes:
    return (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")


def write(conversation: dict, path: Path) -> Path:
    """The `conversation/1` file: header on line 1, one event per line, LF."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"".join([_json_line(conversation["header"])] + [_json_line(e) for e in conversation["events"]]))
    return path


def read(path: Path) -> dict:
    lines = [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]
    if not lines or lines[0].get("schema") != SCHEMA:
        raise FormatChanged(f"{Path(path).name}: não é {SCHEMA}")
    return {"header": lines[0], "events": lines[1:]}


def short_session(conversation: dict) -> str:
    s = re.sub(r"[^a-z0-9]", "", str(conversation["header"]["key"]["claude_session"]).lower())
    return (s[:8] or "conversa")


def write_for_judge(conversation: dict, folder: Path) -> Path:
    """The events, without the header, in `<pasta>/<AAAA-MM-DD>-<sessao curta>.jsonl`, for `juiz.ler_registro` and
    `juiz.py preparar --registro <pasta>`. The citable ref is `<sessao curta>:E0001`."""
    start = conversation["header"]["key"]["window"]["start"] or "2000-01-01"
    target = Path(folder) / f"{start[:10]}-{short_session(conversation)}.jsonl"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"".join(_json_line(e) for e in conversation["events"]))
    return target


# ------------------------------------------------------------------------- project files (N0 source)

def rebuild_files(conversation: dict, target: Path) -> tuple[Path | None, list[str]]:
    """The project files as the conductor saved them, through the conversation's file writes and edits: the N0 source
    of a session with the registry off (session 1). The project is the folder where `estado.md` was saved; the last
    version of each file directly in it counts. Returns (rebuilt project folder, warnings)."""
    warnings: list[str] = []
    writes = [e for e in conversation["events"] if e["type"] == "ferramenta" and e["agent"] == ASSISTANT
              and e.get("tool") in ("Write", "Edit", "MultiEdit") and isinstance(e.get("input"), dict)]

    def file_path_of(e: dict) -> str:
        return str(e["input"].get("file_path") or "").replace("\\", "/")

    state_files = [file_path_of(e) for e in writes
                   if file_path_of(e).endswith("/estado.md") or file_path_of(e) == "estado.md"]
    if not state_files:
        return None, ["nenhum estado.md gravado na conversa: projeto não reconstruído"]
    root = state_files[0].rsplit("/", 1)[0] if "/" in state_files[0] else ""
    if len({s.rsplit("/", 1)[0] for s in state_files}) > 1:
        warnings.append("estado.md gravado em mais de uma pasta: vale a primeira")
    name = root.rsplit("/", 1)[-1] or "projeto"
    folder = Path(target) / name
    folder.mkdir(parents=True, exist_ok=True)
    content: dict[str, str] = {}
    for e in writes:
        c = file_path_of(e)
        if (c.rsplit("/", 1)[0] if "/" in c else "") != root:
            continue
        file_name = c.rsplit("/", 1)[-1]
        ent = e["input"]
        if e["tool"] == "Write":
            content[file_name] = str(ent.get("content", ""))
            continue
        if file_name not in content:
            warnings.append(f"{e['id']}: Edit em {file_name} sem o arquivo gravado antes na conversa")
            continue
        edits = ent.get("edits") if e["tool"] == "MultiEdit" else [ent]
        for t in edits or []:
            old, new = str(t.get("old_string", "")), str(t.get("new_string", ""))
            if old not in content[file_name]:
                warnings.append(f"{e['id']}: Edit em {file_name} com texto que não está no arquivo (ignorado)")
                continue
            content[file_name] = content[file_name].replace(old, new) if t.get("replace_all") else \
                content[file_name].replace(old, new, 1)
    for file_name, text in content.items():
        (folder / file_name).write_bytes(text.replace("\r\n", "\n").encode("utf-8"))
    return folder, warnings


# ------------------------------------------------------------------------------------------------ CLI

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("reader", choices=("code", "synthetic"))
    ap.add_argument("source", type=Path)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args(argv)
    try:
        conversation = read_code(a.source, a.strict) if a.reader == "code" else read_synthetic(a.source, a.strict)
    except FormatChanged as error:
        print(f"FORMATO MUDOU: {error}", file=sys.stderr)
        return 3
    errors = check(conversation)
    if errors:
        print("Fora do contrato conversation/1:\n" + "\n".join(errors[:20]), file=sys.stderr)
        return 2
    write(conversation, a.output)
    header = conversation["header"]
    print(f"{len(conversation['events'])} eventos; {header['key']['source_level']}; avisos: {len(header['warnings'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
