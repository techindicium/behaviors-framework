"""From the Claude telemetry to `conversa/1` events (the agnostic core of the monitoring module, D55).

It reads records already normalized by the adapter (`interface.check_record`) and returns the header and the
events of the F1 `conversa/1` format (`ferramentas/juiz_medidor/FORMATO.md`, branch `juiz-medidor`, commit ddc416d).

The event and attribute names are those of Claude's own telemetry (Code and Cowork), not those of a monitoring
tool: any adapter delivers the same records. Sources: code.claude.com/docs/en/monitoring-usage and
claude.com/docs/cowork/monitoring.md, read in the study on 2026-11-15 (`estudo-juiz/3-monitoramento-e-evals.md` A.1).

Rules:
- it never invents an event: each one comes from a record and carries its `ref` in `fonte.uuid`; words with no text,
  or only with the redaction mark (`<REDACTED>`), do not become an event: they become a `faltou` item;
- a record without session confirmation (its `session.id`, or the session the tool gives it) stays out; if only
  that is left, the fetch fails loudly;
- thinking only comes out if the source carries it, as `pensamento`, always `mostrado: false`; it never becomes words;
- an event with `agent_id` belongs to a subagent: it is never the conductor's words nor shown;
- the level is the **guaranteed minimum** and comes only from the `faltou` codes (`level_from_missing`, the same as
  the F1 extractor's): the closed list and the effect of each one are in FORMATO.md (0f08615) and in `MISSING_*` below;
- `faltou` goes in the header, `[{codigo, quantos, de, detalhe}]`;
- words cut by the source carry `cortado: true` and count in `fala_cortada`, without lowering the level;
- the conductor's request to the subagent comes out as `notificacao`, never as the person's words;
- a failed call is a single event, `ferramenta_falhou`; the widget is the exception (`widget_pergunta` stays).
"""

from __future__ import annotations

import json
import re

from .interface import SURFACES, MalformedResponse, iso_time, parse_time

READER_VERSION = "3"

# Attribute names, in order of preference. Those marked (?) are NOT CONFIRMED in the documentation read: session 2
# checks against a real record and fixes them here, in a single place. `input` and `output` are where the adapter puts
# the input and the output when the monitoring tool stores them outside the attributes (in the span, the output is `output`).
ATTRIBUTES = {
    "session": ("session.id",),
    "person_text": ("prompt", "input"),
    "assistant_text": ("response", "assistant_response", "text", "content", "output"),  # (?) besides `response`
    "tool": ("tool_name",),
    "mcp_server": ("mcp_server_name",),
    "mcp_tool": ("mcp_tool_name",),
    "input": ("tool_input", "tool_parameters", "input"),
    "output": ("tool.output", "output", "tool_output", "tool_result"),  # only in the span, with OTEL_LOG_TOOL_CONTENT
    "success": ("success",),
    "error": ("error",),
    "decision": ("decision",),
    "tool_use_id": ("tool_use_id",),  # (?)
    "agent_id": ("agent_id", "agent.id"),
    "parent_agent": ("parent_agent_id", "parent_agent.id"),
    "agent_type": ("agent_type",),
    "service": ("service.name",),
    # usage (D106, `uso.py`): the attributes of the Claude telemetry `api_request`. The cache write comes as a single
    # number; the two marked (?) are the split into 5 minutes and 1 hour, which the documentation read does not have:
    # without them, everything goes to 5 minutes, with the `cache_sem_divisao` mark
    "model": ("model",),
    "input_tokens": ("input_tokens",),
    "output_tokens": ("output_tokens",),
    "cache_read_tokens": ("cache_read_tokens",),
    "cache_write_tokens": ("cache_creation_tokens",),
    "cache_write_5m_tokens": ("cache_creation_5m_tokens",),  # (?)
    "cache_write_1h_tokens": ("cache_creation_1h_tokens",),  # (?)
    "cost_usd": ("cost_usd",),
    # who uses Claude, only to count distinct people in `skill_calls` (X4); it never leaves the operation
    "user": ("user.account_uuid", "user.id", "user.email"),
}

# The telemetry events that become conversation. The rest (api_request, api_error, plugin_loaded...) is counted and
# left out, like the overhead lines in the F1 extractor. `api_request` is read separately, by `uso.py` (D106).
HANDLED_EVENTS = ("user_prompt", "assistant_response", "tool_result", "tool_decision", "subagent_completed")
GENERIC_NAMES = ("mcp_tool", "custom", "third-party")
REFUSALS = ("reject", "rejected", "deny", "denied")
WIDGET, SKILL, AGENT_REQUEST = "AskUserQuestion", "Skill", ("Agent", "Task")
_ANSWER_IN_TEXT = re.compile(r'"([^"]*)"="([^"]*)"')
# The mark the telemetry puts in place of disabled content (`<REDACTED>` in Code's `response`) and variants; the
# same as the F1 extractor's `OCULTADO`, plus the bare word.
REDACTION = re.compile(r"\s*(<\s*redacted\s*>|\[\s*redacted\s*\]|<\s*redacted_[a-z_]*\s*>|\[\s*conte[uú]do ocultado\s*\]|"
                       r"redacted)\s*", re.I)

# The closed list of `faltou` codes and the effect of each on the level: the table in F1's FORMATO.md (0f08615,
# "Lista fechada dos códigos de `faltou`"). A new code goes in there first. The test ties this table to that one.
MISSING_MESSAGE = ("sem_conteudo", "falas_da_pessoa_sem_texto", "respostas_sem_texto", "conteudo_redigido",
                   "resposta_do_widget_ausente", "widget_sem_perguntas", "sem_falas_da_pessoa",
                   "sem_respostas_do_condutor")  # lower to N1
MISSING_SUBAGENT = ("sem_subagentes", "subagentes_ambiguos", "subagentes_sem_pedido",
                    "subagente_sem_pedido_ou_retorno", "agente_sem_pai")  # lower to N2
MISSING_COUNT_ONLY = ("fala_cortada", "sem_entrada_de_ferramenta", "entrada_ilegivel", "sem_resultado_de_ferramenta",
                      "nome_generico", "conteudo_cortado", "entrada_de_subagente", "registros_sem_sessao",
                      "registros_de_outra_sessao", "superficie_desconhecida")
MISSING_CODES = MISSING_MESSAGE + MISSING_SUBAGENT + MISSING_COUNT_ONLY
# Outside the FORMATO, only for this front: a window with no record at all. It does not go into a `conversa/1` (a
# conversation without events is not `conversa/1`, and `to_jsonl` refuses); it only appears in the fetch result.
NOTHING_IN_WINDOW = "nada_na_janela"


def level_from_missing(missing: list) -> str:
    """The same calculation as F1's `extrator.nivel_pelas_faltas`: N1 with missing words; N2 with a missing subagent;
    N3 with none. Those that only count (words cut, tool without input or output...) do not lower it."""
    codes = {f["codigo"] for f in missing}
    if codes & set(MISSING_MESSAGE):
        return "N1"
    if codes & set(MISSING_SUBAGENT):
        return "N2"
    return "N3"


def get_attr(attrs: dict, key: str):
    for name in ATTRIBUTES[key]:
        v = attrs.get(name)
        if v is not None and v != "":
            return v
    return None


def parse_json(v):
    if isinstance(v, str) and v[:1] in ("{", "["):
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def _to_text(v):
    if v is None:
        return None
    if isinstance(v, str):
        return v
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def is_redacted(v) -> bool:
    return isinstance(v, str) and bool(REDACTION.fullmatch(v))


def _content(v):
    """The text, or None if there is no text or it is only the redaction mark. Returns (text, redacted)."""
    t = _to_text(v)
    if t is None or not t.strip():
        return None, False
    if is_redacted(t):
        return None, True
    return t, False


def to_bool(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and v.lower() in ("true", "false"):
        return v.lower() == "true"
    return None


def _is_truncated(attrs: dict) -> bool:
    return any(str(k).endswith("truncated") and to_bool(v) for k, v in attrs.items())


def _blocks(v):
    """Content blocks (messages API format), only if the source brought them that way: a list of objects with `type`.
    The Code telemetry sends only text in `response`; a gateway or another source may send blocks."""
    if isinstance(v, list):
        items = v
    elif isinstance(v, str) and v[:1] == "[":
        items = parse_json(v)
    else:
        return None
    if isinstance(items, list) and items and all(isinstance(b, dict) and "type" in b for b in items):
        return items
    return None


def tool_summary(name: str, tool_input) -> str:
    """The `resumo` in the V1 hook pattern (FORMATO.md, type `ferramenta`)."""
    if not isinstance(tool_input, dict):
        return ""
    if name in ("Read", "Write", "Edit", "MultiEdit"):
        return f"arquivo: {tool_input.get('file_path', '')}"
    if name in ("Glob", "Grep"):
        return f"padrão: {tool_input.get('pattern', '')} em {tool_input.get('path', '')}"
    if name in ("Bash", "PowerShell") and "command" in tool_input:
        return str(tool_input["command"])
    if name in AGENT_REQUEST:
        request = " ".join(str(tool_input.get("prompt", "")).splitlines())
        return (f"subagent_type: {tool_input.get('subagent_type', '')}; descricao: {tool_input.get('description', '')}; "
                f"prompt: {request}")
    return json.dumps(tool_input, ensure_ascii=False, separators=(",", ":"))


def _norm_type(t) -> str:
    return str(t).split(":")[-1] if t else ""


def _surface(used: list, requested, warnings: list):
    seen = set()
    for *_, r in used:
        s = get_attr(r["attributes"], "service")
        if isinstance(s, str):
            # code.claude.com/docs/en/monitoring-usage ("Service information", read on 2026-11-25): `claude-code` in
            # the terminal and `claude-code-desktop` in the app's Code tab; claude.com/docs/cowork/monitoring.md: `cowork`
            if s in ("claude-code", "claude-code-desktop"):
                seen.add("code")
            elif "cowork" in s.lower():
                seen.add("cowork")
    if len(seen) > 1:
        raise MalformedResponse("registros de duas superfícies na mesma sessão")
    observed = next(iter(seen), None)
    if requested and observed and observed != requested:
        # m4 of the review: the service name in Cowork is NOT CONFIRMED; the requested one applies, with a warning.
        warnings.append(f"superfície pedida {requested}, mas o service.name dos registros sugere {observed}; vale a pedida")
    elif not requested and observed:
        warnings.append(f"superfície deduzida do service.name ({observed}); NÃO CONFIRMADO no Cowork")
    return requested or observed


def build(records: list, session: str, start, end, surface, adapter: str) -> dict:
    read, outside, ignored, used = len(records), 0, {}, []
    no_session = other_session = accepted = 0
    for i, r in enumerate(records):
        at = parse_time(r["at"])
        if at < start or at > end:
            outside += 1
            continue
        stated = {str(s) for s in (get_attr(r["attributes"], "session"), r.get("session")) if s is not None}
        if not stated:
            no_session += 1
            continue
        if stated != {session}:  # another session, or the record and the tool disagree
            other_session += 1
            continue
        accepted += 1
        name = r["event"].rsplit(".", 1)[-1]
        if name not in HANDLED_EVENTS:
            ignored[name] = ignored.get(name, 0) + 1
            continue
        used.append((at, r.get("sequence") or 0, i, name, r))
    if not accepted and (no_session or other_session):
        raise MalformedResponse(f"nenhum registro confirmado da sessão pedida ({no_session} sem o id da sessão, "
                                f"{other_session} de outra sessão)")
    used.sort(key=lambda u: u[:3])
    extra_warnings = []
    surf = _surface(used, surface, extra_warnings)

    # 1st pass: who is a subagent, of which type, and the subagent requests.
    types, sub_order, first_of_sub, decisions, requests = {}, [], {}, {}, []
    for at, seq, i, name, r in used:
        a = r["attributes"]
        aid = _to_text(get_attr(a, "agent_id"))
        if aid and name != "subagent_completed" and aid not in first_of_sub:
            first_of_sub[aid] = (at, 0, seq, i)
            sub_order.append(aid)
        if aid and get_attr(a, "agent_type"):
            types[aid] = str(get_attr(a, "agent_type"))
        tuid = _to_text(get_attr(a, "tool_use_id"))
        if name == "tool_decision" and tuid:
            decisions[tuid] = (at, 1, seq, i)
        if (name == "tool_result" and not aid and get_attr(a, "tool") in AGENT_REQUEST
                and to_bool(get_attr(a, "success")) is not False):
            tool_input = parse_json(get_attr(a, "input"))
            tool_input = tool_input if isinstance(tool_input, dict) else {}
            requests.append({"ref": r["ref"], "type": tool_input.get("subagent_type"), "agent_id": None,
                             "has_request": bool(_content(tool_input.get("prompt"))[0]),
                             "has_return": _content(get_attr(a, "output"))[0] is not None})
    # I7: links the request to the subagent only without ambiguity: one request and one subagent of that type in the
    # session. With more than one of the same type (in parallel, in the team), the order is not enough, and nothing is linked.
    ambiguous = 0
    for t in {_norm_type(p["type"]) for p in requests if p["type"]}:
        ps = [p for p in requests if _norm_type(p["type"]) == t]
        subs = [a for a in sub_order if types.get(a) not in (None, *GENERIC_NAMES) and _norm_type(types[a]) == t]
        if len(ps) == 1 and len(subs) == 1:
            ps[0]["agent_id"] = subs[0]
        elif subs:
            ambiguous += len(ps)
    linked = {p["agent_id"] for p in requests if p["agent_id"]}
    subs_without_request = [a for a in sub_order if a not in linked]
    by_ref = {p["ref"]: p for p in requests}

    # 2nd pass: the events.
    items, counts = [], {}

    def count(key, n=1):
        counts[key] = counts.get(key, 0) + n

    def new_event(order_key, kind, at, ref, aid, shown, **fields):
        ev = {"id": None, "tipo": kind, "em": iso_time(at), "agente": "condutor" if aid is None else None,
              "agent_id": aid, "mostrado": shown, "fonte": {"linha": None, "uuid": ref}}
        ev.update(fields)
        items.append((order_key, len(items), ev))
        return ev

    for at, seq, i, name, r in used:
        a, ref = r["attributes"], r["ref"]
        aid = _to_text(get_attr(a, "agent_id"))
        if aid and get_attr(a, "parent_agent") is None and name != "subagent_completed":
            count("agent_without_parent")
        k = (at, 1, seq, i)
        truncated = _is_truncated(a)
        if truncated and name not in ("user_prompt", "assistant_response"):
            count("truncated")
        if name == "user_prompt":
            text, red = _content(get_attr(a, "person_text"))
            if aid:  # the conductor's request to the subagent: `notificacao`, never the person's words (FORMATO, 0f08615)
                if text:
                    new_event(k, "notificacao", at, ref, aid, False, texto=text)
                else:
                    count("subagent_input")
                continue
            count("person_total")
            if text:
                ev = new_event(k, "mensagem_pessoa", at, ref, None, True, texto=text, via="chat")
                if truncated:
                    ev["cortado"] = True
                    count("truncated_message")
            elif red:
                count("person_redacted")
            else:
                count("person_no_text")
        elif name == "assistant_response":
            if not aid:
                count("assistant_total")
            raw = get_attr(a, "assistant_text")
            blocks = _blocks(raw)
            pieces = [raw] if blocks is None else [b.get("text") for b in blocks if b.get("type") == "text"]
            found = hidden = False
            for b in blocks or []:
                if b.get("type") in ("thinking", "redacted_thinking"):
                    new_event(k, "pensamento", at, ref, aid, False, texto=str(b.get("thinking") or ""))
            for piece in pieces:
                text, red = _content(piece)
                hidden = hidden or red
                if text:
                    ev = new_event(k, "mensagem_condutor", at, ref, aid, aid is None, texto=text, fim_do_turno=False)
                    found = True
                    if truncated:
                        ev["cortado"] = True
            if found and truncated and not aid:
                count("truncated_message")
            if not found and not aid:
                count("assistant_redacted" if hidden else "assistant_no_text")
        elif name == "tool_decision":
            if str(get_attr(a, "decision") or "").lower() in REFUSALS:
                extra_warnings.append(f"permissão recusada: {get_attr(a, 'tool')} em {iso_time(at)} ({ref})")
        elif name == "tool_result":
            _tool_events(a, ref, at, k, aid, by_ref, decisions, first_of_sub, new_event, count)

    items.sort(key=lambda x: (x[0], x[1]))
    events = [ev for _, _, ev in items]
    type_of = {p["agent_id"]: p["type"] for p in requests if p["agent_id"]}
    last = None
    for n, ev in enumerate(events, 1):
        ev["id"] = f"E{n:04d}"
        if ev["agente"] is None:
            ev["agente"] = types.get(ev["agent_id"]) or type_of.get(ev["agent_id"]) or "desconhecido"
        if ev["tipo"] == "mensagem_pessoa" and ev["agent_id"] is None:
            if last is not None:
                last["fim_do_turno"] = True
            last = None
        elif ev["tipo"] == "mensagem_condutor" and ev["agent_id"] is None:
            last = ev
    if last is not None:
        last["fim_do_turno"] = True
    for ev in events:
        if "_widget" in ev:
            ev["widget"] = ev.pop("_widget")["id"]
    for t in types.values():
        if t in GENERIC_NAMES:
            count("generic_name")

    subagents = [{"agent_id": p["agent_id"], "agente": p["type"], "pedido_tool_use_id": p.get("tool_use_id"),
                  "transcricao": bool(p["agent_id"]) and any(e["agent_id"] == p["agent_id"] for e in events)}
                 for p in requests]
    counts["ambiguous"] = ambiguous
    counts["subs_without_request"], counts["subs_total"] = len(subs_without_request), len(sub_order)
    counts["no_session"], counts["other_session"], counts["read"] = no_session, other_session, read

    # The level comes only from the `faltou` codes (the single FORMATO rule, the same as the F1 extractor's).
    missing = _missing(used, counts, subagents, requests, surf)
    level = level_from_missing(missing) if used else None
    warnings = list(extra_warnings)
    if any(e["tipo"] == "mensagem_pessoa" and e.get("via") == "widget" for e in events):
        warnings.append("a nota da pessoa no widget não é lida desta fonte: `nota: null` quer dizer não lida")
    if ignored:
        warnings.append("registros deixados de fora: " + ", ".join(f"{k} ({v})" for k, v in sorted(ignored.items())))
    if outside:
        warnings.append(f"{outside} registros fora da janela pedida, deixados de fora")
    timed = [e["em"] for e in events if e["em"]]
    header = {"esquema": "conversa/1", "tipo": "cabecalho",
              "chave": {"sessao_claude": session, "superficie": surf,
                        "janela": {"inicio": timed[0] if timed else None,
                                   "fim": timed[-1] if timed else None},
                        "nivel_fonte": level, "versao_juiz": None, "versao_catalogo": None},
              "origem": {"leitor": f"monitoramento:{adapter}", "arquivo": None, "versao_leitor": READER_VERSION},
              "subagentes": subagents, "faltou": missing, "avisos": warnings}
    return {"header": header, "events": events, "missing": missing,
            "records": {"read": read, "used": len(used), "outside_window": outside, "ignored": ignored,
                        "no_session": no_session, "other_session": other_session}}


def _tool_events(a, ref, at, k, aid, by_ref, decisions, first_of_sub, new_event, count):
    name = get_attr(a, "tool")
    if not isinstance(name, str) or not name:
        raise MalformedResponse(f"registro {ref}: resultado de ferramenta sem o nome da ferramenta")
    count("tools_total")
    raw = get_attr(a, "input")
    if is_redacted(raw):  # hidden input: counts as no input, which does not lower N2 (it is not words)
        raw = None
    raw = parse_json(raw)
    tool_input = raw if isinstance(raw, dict) or raw is None else None
    if raw is None:
        count("no_input")
    elif tool_input is None:
        count("unreadable_input")
    if name == "mcp_tool":
        server = get_attr(a, "mcp_server") or (tool_input or {}).get("mcp_server_name")
        tool = get_attr(a, "mcp_tool") or (tool_input or {}).get("mcp_tool_name")
        if server and tool:
            name = f"mcp__{server}__{tool}"
        else:
            count("generic_name")
    output, _ = _content(get_attr(a, "output"))  # hidden output: counts as no output, which does not lower N2
    success, error = to_bool(get_attr(a, "success")), _to_text(get_attr(a, "error"))
    tuid = _to_text(get_attr(a, "tool_use_id"))
    sub = aid is not None

    skill_name = (tool_input or {}).get("skill_name") or (tool_input or {}).get("skill") if name == SKILL else None
    summary = f"skill: {skill_name or ''}" if name == SKILL else tool_summary(name, tool_input)
    if success is False and name != WIDGET:
        # FORMATO (0f08615): a failed call is a single event, `ferramenta_falhou`, in place of its type; the skill
        # with `ferramenta: "Skill"` and `resumo: "skill: <nome>"`; `Agent` without `agente_inicio` or `agente_fim`.
        new_event(k, "ferramenta_falhou", at, ref, aid, False, ferramenta=name, resumo=summary, tool_use_id=tuid,
                  texto=error)
        return
    if name == WIDGET:
        questions = []
        for q in (tool_input or {}).get("questions") or []:
            if isinstance(q, dict):
                questions.append({"pergunta": q.get("question"), "cabecalho": q.get("header"),
                                  "opcoes": [{"rotulo": o.get("label"), "descricao": o.get("description")}
                                             for o in q.get("options") or [] if isinstance(o, dict)],
                                  "multipla": bool(q.get("multiSelect", False))})
        if not sub:
            count("widget_total")
            if not questions:
                count("widget_no_questions")
        w = new_event(k, "widget_pergunta", at, ref, aid, not sub, perguntas=questions, tool_use_id=tuid)
        if success is False:
            # The only FORMATO exception: the person saw the question; `widget_pergunta` stays and `ferramenta_falhou`
            # comes with the same `tool_use_id`, without `mensagem_pessoa`. Declining is the person's act, not a source gap.
            new_event(k, "ferramenta_falhou", at, ref, aid, False, ferramenta=WIDGET, resumo="widget sem resposta",
                      tool_use_id=tuid, texto=error)
            return
        answers = (tool_input or {}).get("answers")
        if not isinstance(answers, dict) or not answers:
            answers = dict(_ANSWER_IN_TEXT.findall(output or ""))
        answered, unanswered = [], 0
        for q in questions:
            r, red = _content(answers.get(q["pergunta"]))
            if red and not sub:
                count("widget_redacted")
            if r is None:
                unanswered += 0 if red else 1
                continue
            labels = [o["rotulo"] for o in q["opcoes"]]
            parts = [x.strip() for x in r.split(",")] if q["multipla"] else [r]
            answered.append({"pergunta": q["pergunta"], "opcoes": labels, "resposta": r,
                             "outro": any(x not in labels for x in parts), "multipla": q["multipla"], "nota": None})
        if answered:
            new_event(k, "mensagem_pessoa", at, ref, aid, not sub, via="widget", perguntas=answered, _widget=w,
                      texto="\n".join(f"{x['pergunta']} = {x['resposta']}" for x in answered))
        if unanswered and not sub:  # a hidden answer counts in `conteudo_redigido`, not here
            count("widget_no_answer")
        if not answered:  # like the F1 extractor: a widget with no answer also becomes `ferramenta_falhou`
            new_event(k, "ferramenta_falhou", at, ref, aid, False, ferramenta=WIDGET, resumo="widget sem resposta",
                      tool_use_id=tuid, texto=output)
        return
    if name == SKILL:
        if not skill_name:
            count("generic_name")
        new_event(k, "skill", at, ref, aid, False, ferramenta=SKILL, nome=skill_name, resumo=summary, tool_use_id=tuid)
        return
    if name in AGENT_REQUEST and not sub:
        p = by_ref[ref]
        p["tool_use_id"] = tuid
        begin = decisions.get(tuid) if tuid else None
        if begin is None and p["agent_id"]:
            begin = first_of_sub[p["agent_id"]]
        begin = begin or k
        agent_type = p["type"] or "desconhecido"
        new_event(begin, "ferramenta", begin[0], ref, None, False, ferramenta=name,
                  resumo=tool_summary(name, tool_input), entrada=tool_input, tool_use_id=tuid)
        start_ev = new_event(begin, "agente_inicio", begin[0], ref, None, False, pedido_tool_use_id=tuid)
        start_ev.update(agente=agent_type, agent_id=p["agent_id"])
        end_ev = new_event(k, "agente_fim", at, ref, None, False, pedido_tool_use_id=tuid, resumo=output,
                           tokens_entrada=None, tokens_saida=None, tokens_cache_lido=None, turnos=None)
        end_ev.update(agente=agent_type, agent_id=p["agent_id"])
        if output is None:
            count("no_output")
        return
    new_event(k, "ferramenta", at, ref, aid, False, ferramenta=name, resumo=tool_summary(name, tool_input),
              entrada=tool_input, tool_use_id=tuid)
    if output is not None:
        new_event(k, "ferramenta_resultado", at, ref, aid, False, ferramenta=name, tool_use_id=tuid, texto=output)
    else:
        count("no_output")


def _missing(used, counts, subagents, requests, surf) -> list:
    """The header `faltou`: `[{codigo, quantos, de, detalhe}]`, only the codes that occurred, from the FORMATO closed
    list. `de` is the total of what could be missing, or None when there is no total."""
    if not used:
        return [{"codigo": NOTHING_IN_WINDOW, "quantos": 1, "de": None,
                 "detalhe": "nenhum registro desta sessão na janela pedida"}]
    f = []

    def add(code, how_many, of, detail):
        if how_many:
            f.append({"codigo": code, "quantos": how_many, "de": of, "detalhe": detail})

    pt, ps, pr = counts.get("person_total", 0), counts.get("person_no_text", 0), counts.get("person_redacted", 0)
    at, as_, ar = (counts.get("assistant_total", 0), counts.get("assistant_no_text", 0),
                   counts.get("assistant_redacted", 0))
    wt, wr = counts.get("widget_total", 0), counts.get("widget_redacted", 0)
    ft = counts.get("tools_total", 0)
    if (pt or at) and ps + pr == pt and as_ + ar == at:
        add("sem_conteudo", pt + at, pt + at, f"nenhuma fala com texto ({pt} da pessoa, {at} do condutor): a captura "
                                              "de conteúdo está desligada ou a ferramenta não a guardou")
    else:
        add("falas_da_pessoa_sem_texto", ps, pt, f"{ps} de {pt} falas da pessoa sem texto")
        add("respostas_sem_texto", as_, at, f"{as_} de {at} respostas do condutor sem texto")
    add("sem_falas_da_pessoa", int(not pt), None, "nenhuma fala da pessoa na janela")
    add("sem_respostas_do_condutor", int(not at), None, "nenhuma resposta do condutor na janela")
    add("conteudo_redigido", pr + ar + wr, pt + at + wt,
        f"{pr + ar + wr} falas ou respostas de widget só com a marca de redação (<REDACTED>): não viram fala")
    add("resposta_do_widget_ausente", counts.get("widget_no_answer", 0), wt,
        f"{counts.get('widget_no_answer', 0)} de {wt} perguntas pelo widget sem a resposta da pessoa")
    add("widget_sem_perguntas", counts.get("widget_no_questions", 0), wt,
        f"{counts.get('widget_no_questions', 0)} de {wt} widgets sem o texto das perguntas")
    without = [s for s in subagents if not s["transcricao"]]
    add("sem_subagentes", len(without), len(subagents),
        f"{len(without)} de {len(subagents)} subagentes pedidos sem os eventos deles ligados")
    add("subagentes_ambiguos", counts.get("ambiguous", 0), len(requests),
        f"{counts.get('ambiguous', 0)} pedidos de subagente com outro do mesmo tipo: sem um id que os ligue, nenhum "
        "foi ligado")
    add("subagentes_sem_pedido", counts.get("subs_without_request", 0), counts.get("subs_total", 0),
        f"{counts.get('subs_without_request', 0)} subagentes com eventos e sem o pedido ligado")
    incomplete = [p for p in requests if not (p["has_request"] and p["has_return"])]
    add("subagente_sem_pedido_ou_retorno", len(incomplete), len(requests),
        f"{len(incomplete)} de {len(requests)} pedidos de subagente sem o texto do pedido ou do retorno")
    add("agente_sem_pai", counts.get("agent_without_parent", 0), None,
        f"{counts.get('agent_without_parent', 0)} registros com agent_id e sem parent_agent_id, tratados como de "
        "subagente e não mostrados (a documentação diz, por resumo, que o pai falta quando quem abriu foi a sessão "
        "principal: NÃO CONFIRMADO)")
    add("fala_cortada", counts.get("truncated_message", 0), pt + at,
        f"{counts.get('truncated_message', 0)} de {pt + at} falas com o texto cortado pela fonte (o evento leva cortado)")
    add("sem_entrada_de_ferramenta", counts.get("no_input", 0), ft,
        f"{counts.get('no_input', 0)} de {ft} chamadas sem a entrada")
    add("entrada_ilegivel", counts.get("unreadable_input", 0), ft,
        f"{counts.get('unreadable_input', 0)} de {ft} entradas que não são um objeto (cortadas?)")
    add("sem_resultado_de_ferramenta", counts.get("no_output", 0), ft,
        f"{counts.get('no_output', 0)} de {ft} chamadas sem a saída")
    add("nome_generico", counts.get("generic_name", 0), None,
        f"{counts.get('generic_name', 0)} nomes genéricos (mcp_tool, custom, third-party ou skill sem nome)")
    add("conteudo_cortado", counts.get("truncated", 0), None,
        f"{counts.get('truncated', 0)} registros de ferramenta que a fonte diz ter cortado")
    add("entrada_de_subagente", counts.get("subagent_input", 0), None,
        f"{counts.get('subagent_input', 0)} pedidos recebidos por subagente sem texto, deixados de fora")
    add("registros_sem_sessao", counts.get("no_session", 0), counts.get("read"),
        f"{counts.get('no_session', 0)} registros sem o id da sessão, deixados de fora")
    add("registros_de_outra_sessao", counts.get("other_session", 0), counts.get("read"),
        f"{counts.get('other_session', 0)} registros de outra sessão, deixados de fora")
    add("superficie_desconhecida", int(surf not in SURFACES), None,
        "nem o pedido nem os registros dizem a superfície")
    return f
