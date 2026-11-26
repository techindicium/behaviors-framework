"""From the Claude telemetry to `conversa/1` events (the agnostic core of the monitoring module, D55).

It reads records already normalized by the adapter (`interface.conferir_registro`) and returns the header and the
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
- the level is the **guaranteed minimum** and comes only from the `faltou` codes (`nivel_pelas_faltas`, the same as
  the F1 extractor's): the closed list and the effect of each one are in FORMATO.md (0f08615) and in `FALTAS_*` below;
- `faltou` goes in the header, `[{codigo, quantos, de, detalhe}]`;
- words cut by the source carry `cortado: true` and count in `fala_cortada`, without lowering the level;
- the conductor's request to the subagent comes out as `notificacao`, never as the person's words;
- a failed call is a single event, `ferramenta_falhou`; the widget is the exception (`widget_pergunta` stays).
"""

from __future__ import annotations

import json
import re

from .interface import SUPERFICIES, RespostaForaDoFormato, hora_iso, ler_hora

VERSAO_LEITOR = "3"

# Attribute names, in order of preference. Those marked (?) are NOT CONFIRMED in the documentation read: session 2
# checks against a real record and fixes them here, in a single place. `input` and `output` are where the adapter puts
# the input and the output when the monitoring tool stores them outside the attributes (in the span, the output is `output`).
ATRIBUTOS = {
    "sessao": ("session.id",),
    "fala_pessoa": ("prompt", "input"),
    "fala_assistente": ("response", "assistant_response", "text", "content", "output"),  # (?) besides `response`
    "ferramenta": ("tool_name",),
    "mcp_servidor": ("mcp_server_name",),
    "mcp_ferramenta": ("mcp_tool_name",),
    "entrada": ("tool_input", "tool_parameters", "input"),
    "saida": ("tool.output", "output", "tool_output", "tool_result"),  # only in the span, with OTEL_LOG_TOOL_CONTENT
    "sucesso": ("success",),
    "erro": ("error",),
    "decisao": ("decision",),
    "tool_use_id": ("tool_use_id",),  # (?)
    "agente_id": ("agent_id", "agent.id"),
    "agente_pai": ("parent_agent_id", "parent_agent.id"),
    "agente_tipo": ("agent_type",),
    "servico": ("service.name",),
    # usage (D106, `uso.py`): the attributes of the Claude telemetry `api_request`. The cache write comes as a single
    # number; the two marked (?) are the split into 5 minutes and 1 hour, which the documentation read does not have:
    # without them, everything goes to 5 minutes, with the `cache_sem_divisao` mark
    "modelo": ("model",),
    "tokens_entrada": ("input_tokens",),
    "tokens_saida": ("output_tokens",),
    "tokens_cache_lido": ("cache_read_tokens",),
    "tokens_cache_gravado": ("cache_creation_tokens",),
    "tokens_cache_gravado_5m": ("cache_creation_5m_tokens",),  # (?)
    "tokens_cache_gravado_1h": ("cache_creation_1h_tokens",),  # (?)
    "custo_usd": ("cost_usd",),
    # who uses Claude, only to count distinct people in `chamadas_de_skill` (X4); it never leaves the operation
    "usuario": ("user.account_uuid", "user.id", "user.email"),
}

# The telemetry events that become conversation. The rest (api_request, api_error, plugin_loaded...) is counted and
# left out, like the overhead lines in the F1 extractor. `api_request` is read separately, by `uso.py` (D106).
TRATADOS = ("user_prompt", "assistant_response", "tool_result", "tool_decision", "subagent_completed")
GENERICOS = ("mcp_tool", "custom", "third-party")
RECUSAS = ("reject", "rejected", "deny", "denied")
WIDGET, SKILL, PEDIDO_DE_AGENTE = "AskUserQuestion", "Skill", ("Agent", "Task")
_RESPOSTA_NO_TEXTO = re.compile(r'"([^"]*)"="([^"]*)"')
# The mark the telemetry puts in place of disabled content (`<REDACTED>` in Code's `response`) and variants; the
# same as the F1 extractor's `OCULTADO`, plus the bare word.
REDACAO = re.compile(r"\s*(<\s*redacted\s*>|\[\s*redacted\s*\]|<\s*redacted_[a-z_]*\s*>|\[\s*conte[uú]do ocultado\s*\]|"
                     r"redacted)\s*", re.I)

# The closed list of `faltou` codes and the effect of each on the level: the table in F1's FORMATO.md (0f08615,
# "Lista fechada dos códigos de `faltou`"). A new code goes in there first. The test ties this table to that one.
FALTAS_DE_FALA = ("sem_conteudo", "falas_da_pessoa_sem_texto", "respostas_sem_texto", "conteudo_redigido",
                  "resposta_do_widget_ausente", "widget_sem_perguntas", "sem_falas_da_pessoa",
                  "sem_respostas_do_condutor")  # lower to N1
FALTAS_DE_SUBAGENTE = ("sem_subagentes", "subagentes_ambiguos", "subagentes_sem_pedido",
                       "subagente_sem_pedido_ou_retorno", "agente_sem_pai")  # lower to N2
FALTAS_QUE_SO_CONTAM = ("fala_cortada", "sem_entrada_de_ferramenta", "entrada_ilegivel", "sem_resultado_de_ferramenta",
                        "nome_generico", "conteudo_cortado", "entrada_de_subagente", "registros_sem_sessao",
                        "registros_de_outra_sessao", "superficie_desconhecida")
CODIGOS = FALTAS_DE_FALA + FALTAS_DE_SUBAGENTE + FALTAS_QUE_SO_CONTAM
# Outside the FORMATO, only for this front: a window with no record at all. It does not go into a `conversa/1` (a
# conversation without events is not `conversa/1`, and `para_jsonl` refuses); it only appears in the fetch result.
NADA_NA_JANELA = "nada_na_janela"


def nivel_pelas_faltas(faltou: list) -> str:
    """The same calculation as F1's `extrator.nivel_pelas_faltas`: N1 with missing words; N2 with a missing subagent;
    N3 with none. Those that only count (words cut, tool without input or output...) do not lower it."""
    codigos = {f["codigo"] for f in faltou}
    if codigos & set(FALTAS_DE_FALA):
        return "N1"
    if codigos & set(FALTAS_DE_SUBAGENTE):
        return "N2"
    return "N3"


def _attr(atrs: dict, chave: str):
    for nome in ATRIBUTOS[chave]:
        v = atrs.get(nome)
        if v is not None and v != "":
            return v
    return None


def _json(v):
    if isinstance(v, str) and v[:1] in ("{", "["):
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def _texto(v):
    if v is None:
        return None
    if isinstance(v, str):
        return v
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def redigido(v) -> bool:
    return isinstance(v, str) and bool(REDACAO.fullmatch(v))


def _conteudo(v):
    """The text, or None if there is no text or it is only the redaction mark. Returns (texto, redigido)."""
    t = _texto(v)
    if t is None or not t.strip():
        return None, False
    if redigido(t):
        return None, True
    return t, False


def _bool(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and v.lower() in ("true", "false"):
        return v.lower() == "true"
    return None


def _cortado(atrs: dict) -> bool:
    return any(str(k).endswith("truncated") and _bool(v) for k, v in atrs.items())


def _blocos(v):
    """Content blocks (messages API format), only if the source brought them that way: a list of objects with `type`.
    The Code telemetry sends only text in `response`; a gateway or another source may send blocks."""
    if isinstance(v, list):
        lista = v
    elif isinstance(v, str) and v[:1] == "[":
        lista = _json(v)
    else:
        return None
    if isinstance(lista, list) and lista and all(isinstance(b, dict) and "type" in b for b in lista):
        return lista
    return None


def resumo_da_ferramenta(nome: str, entrada) -> str:
    """The `resumo` in the V1 hook pattern (FORMATO.md, type `ferramenta`)."""
    if not isinstance(entrada, dict):
        return ""
    if nome in ("Read", "Write", "Edit", "MultiEdit"):
        return f"arquivo: {entrada.get('file_path', '')}"
    if nome in ("Glob", "Grep"):
        return f"padrão: {entrada.get('pattern', '')} em {entrada.get('path', '')}"
    if nome in ("Bash", "PowerShell") and "command" in entrada:
        return str(entrada["command"])
    if nome in PEDIDO_DE_AGENTE:
        pedido = " ".join(str(entrada.get("prompt", "")).splitlines())
        return (f"subagent_type: {entrada.get('subagent_type', '')}; descricao: {entrada.get('description', '')}; "
                f"prompt: {pedido}")
    return json.dumps(entrada, ensure_ascii=False, separators=(",", ":"))


def _tipo_norm(t) -> str:
    return str(t).split(":")[-1] if t else ""


def _superficie(usados: list, pedida, avisos: list):
    vistas = set()
    for *_, r in usados:
        s = _attr(r["atributos"], "servico")
        if isinstance(s, str):
            # code.claude.com/docs/en/monitoring-usage ("Service information", read on 2026-11-25): `claude-code` in
            # the terminal and `claude-code-desktop` in the app's Code tab; claude.com/docs/cowork/monitoring.md: `cowork`
            if s in ("claude-code", "claude-code-desktop"):
                vistas.add("code")
            elif "cowork" in s.lower():
                vistas.add("cowork")
    if len(vistas) > 1:
        raise RespostaForaDoFormato("registros de duas superfícies na mesma sessão")
    vista = next(iter(vistas), None)
    if pedida and vista and vista != pedida:
        # m4 of the review: the service name in Cowork is NOT CONFIRMED; the requested one applies, with a warning.
        avisos.append(f"superfície pedida {pedida}, mas o service.name dos registros sugere {vista}; vale a pedida")
    elif not pedida and vista:
        avisos.append(f"superfície deduzida do service.name ({vista}); NÃO CONFIRMADO no Cowork")
    return pedida or vista


def montar(registros: list, sessao: str, ini, fim, superficie, adaptador: str) -> dict:
    lidos, fora, ignorados, usados = len(registros), 0, {}, []
    sem_sessao = outra_sessao = aceitos = 0
    for i, r in enumerate(registros):
        em = ler_hora(r["em"])
        if em < ini or em > fim:
            fora += 1
            continue
        ditas = {str(s) for s in (_attr(r["atributos"], "sessao"), r.get("sessao")) if s is not None}
        if not ditas:
            sem_sessao += 1
            continue
        if ditas != {sessao}:  # another session, or the record and the tool disagree
            outra_sessao += 1
            continue
        aceitos += 1
        nome = r["evento"].rsplit(".", 1)[-1]
        if nome not in TRATADOS:
            ignorados[nome] = ignorados.get(nome, 0) + 1
            continue
        usados.append((em, r.get("sequencia") or 0, i, nome, r))
    if not aceitos and (sem_sessao or outra_sessao):
        raise RespostaForaDoFormato(f"nenhum registro confirmado da sessão pedida ({sem_sessao} sem o id da sessão, "
                                    f"{outra_sessao} de outra sessão)")
    usados.sort(key=lambda u: u[:3])
    avisos_extra = []
    sup = _superficie(usados, superficie, avisos_extra)

    # 1st pass: who is a subagent, of which type, and the subagent requests.
    tipos, ordem_sub, primeiro_do_sub, decisoes, pedidos = {}, [], {}, {}, []
    for em, seq, i, nome, r in usados:
        a = r["atributos"]
        aid = _texto(_attr(a, "agente_id"))
        if aid and nome != "subagent_completed" and aid not in primeiro_do_sub:
            primeiro_do_sub[aid] = (em, 0, seq, i)
            ordem_sub.append(aid)
        if aid and _attr(a, "agente_tipo"):
            tipos[aid] = str(_attr(a, "agente_tipo"))
        tuid = _texto(_attr(a, "tool_use_id"))
        if nome == "tool_decision" and tuid:
            decisoes[tuid] = (em, 1, seq, i)
        if (nome == "tool_result" and not aid and _attr(a, "ferramenta") in PEDIDO_DE_AGENTE
                and _bool(_attr(a, "sucesso")) is not False):
            entrada = _json(_attr(a, "entrada"))
            entrada = entrada if isinstance(entrada, dict) else {}
            pedidos.append({"ref": r["ref"], "tipo": entrada.get("subagent_type"), "agent_id": None,
                            "tem_pedido": bool(_conteudo(entrada.get("prompt"))[0]),
                            "tem_retorno": _conteudo(_attr(a, "saida"))[0] is not None})
    # I7: links the request to the subagent only without ambiguity: one request and one subagent of that type in the
    # session. With more than one of the same type (in parallel, in the team), the order is not enough, and nothing is linked.
    ambiguos = 0
    for t in {_tipo_norm(p["tipo"]) for p in pedidos if p["tipo"]}:
        ps = [p for p in pedidos if _tipo_norm(p["tipo"]) == t]
        subs = [a for a in ordem_sub if tipos.get(a) not in (None, *GENERICOS) and _tipo_norm(tipos[a]) == t]
        if len(ps) == 1 and len(subs) == 1:
            ps[0]["agent_id"] = subs[0]
        elif subs:
            ambiguos += len(ps)
    ligados = {p["agent_id"] for p in pedidos if p["agent_id"]}
    subs_sem_pedido = [a for a in ordem_sub if a not in ligados]
    por_ref = {p["ref"]: p for p in pedidos}

    # 2nd pass: the events.
    itens, cont = [], {}

    def conta(chave, n=1):
        cont[chave] = cont.get(chave, 0) + n

    def novo(chave_ordem, tipo, em, ref, aid, mostrado, **campos):
        ev = {"id": None, "tipo": tipo, "em": hora_iso(em), "agente": "condutor" if aid is None else None,
              "agent_id": aid, "mostrado": mostrado, "fonte": {"linha": None, "uuid": ref}}
        ev.update(campos)
        itens.append((chave_ordem, len(itens), ev))
        return ev

    for em, seq, i, nome, r in usados:
        a, ref = r["atributos"], r["ref"]
        aid = _texto(_attr(a, "agente_id"))
        if aid and _attr(a, "agente_pai") is None and nome != "subagent_completed":
            conta("agente_sem_pai")
        k = (em, 1, seq, i)
        cortado = _cortado(a)
        if cortado and nome not in ("user_prompt", "assistant_response"):
            conta("cortado")
        if nome == "user_prompt":
            texto, red = _conteudo(_attr(a, "fala_pessoa"))
            if aid:  # the conductor's request to the subagent: `notificacao`, never the person's words (FORMATO, 0f08615)
                if texto:
                    novo(k, "notificacao", em, ref, aid, False, texto=texto)
                else:
                    conta("entrada_de_subagente")
                continue
            conta("pessoa_total")
            if texto:
                ev = novo(k, "mensagem_pessoa", em, ref, None, True, texto=texto, via="chat")
                if cortado:
                    ev["cortado"] = True
                    conta("fala_cortada")
            elif red:
                conta("pessoa_redigida")
            else:
                conta("pessoa_sem_texto")
        elif nome == "assistant_response":
            if not aid:
                conta("assistente_total")
            bruto = _attr(a, "fala_assistente")
            blocos = _blocos(bruto)
            trechos = [bruto] if blocos is None else [b.get("text") for b in blocos if b.get("type") == "text"]
            achou = ocultou = False
            for b in blocos or []:
                if b.get("type") in ("thinking", "redacted_thinking"):
                    novo(k, "pensamento", em, ref, aid, False, texto=str(b.get("thinking") or ""))
            for trecho in trechos:
                texto, red = _conteudo(trecho)
                ocultou = ocultou or red
                if texto:
                    ev = novo(k, "mensagem_condutor", em, ref, aid, aid is None, texto=texto, fim_do_turno=False)
                    achou = True
                    if cortado:
                        ev["cortado"] = True
            if achou and cortado and not aid:
                conta("fala_cortada")
            if not achou and not aid:
                conta("assistente_redigido" if ocultou else "assistente_sem_texto")
        elif nome == "tool_decision":
            if str(_attr(a, "decisao") or "").lower() in RECUSAS:
                avisos_extra.append(f"permissão recusada: {_attr(a, 'ferramenta')} em {hora_iso(em)} ({ref})")
        elif nome == "tool_result":
            _ferramenta(a, ref, em, k, aid, por_ref, decisoes, primeiro_do_sub, novo, conta)

    itens.sort(key=lambda x: (x[0], x[1]))
    eventos = [ev for _, _, ev in itens]
    tipo_do = {p["agent_id"]: p["tipo"] for p in pedidos if p["agent_id"]}
    ultimo = None
    for n, ev in enumerate(eventos, 1):
        ev["id"] = f"E{n:04d}"
        if ev["agente"] is None:
            ev["agente"] = tipos.get(ev["agent_id"]) or tipo_do.get(ev["agent_id"]) or "desconhecido"
        if ev["tipo"] == "mensagem_pessoa" and ev["agent_id"] is None:
            if ultimo is not None:
                ultimo["fim_do_turno"] = True
            ultimo = None
        elif ev["tipo"] == "mensagem_condutor" and ev["agent_id"] is None:
            ultimo = ev
    if ultimo is not None:
        ultimo["fim_do_turno"] = True
    for ev in eventos:
        if "_widget" in ev:
            ev["widget"] = ev.pop("_widget")["id"]
    for t in tipos.values():
        if t in GENERICOS:
            conta("nome_generico")

    subagentes = [{"agent_id": p["agent_id"], "agente": p["tipo"], "pedido_tool_use_id": p.get("tool_use_id"),
                   "transcricao": bool(p["agent_id"]) and any(e["agent_id"] == p["agent_id"] for e in eventos)}
                  for p in pedidos]
    cont["ambiguos"] = ambiguos
    cont["subs_sem_pedido"], cont["subs_total"] = len(subs_sem_pedido), len(ordem_sub)
    cont["sem_sessao"], cont["outra_sessao"], cont["lidos"] = sem_sessao, outra_sessao, lidos

    # The level comes only from the `faltou` codes (the single FORMATO rule, the same as the F1 extractor's).
    faltou = _faltou(usados, cont, subagentes, pedidos, sup)
    nivel = nivel_pelas_faltas(faltou) if usados else None
    avisos = list(avisos_extra)
    if any(e["tipo"] == "mensagem_pessoa" and e.get("via") == "widget" for e in eventos):
        avisos.append("a nota da pessoa no widget não é lida desta fonte: `nota: null` quer dizer não lida")
    if ignorados:
        avisos.append("registros deixados de fora: " + ", ".join(f"{k} ({v})" for k, v in sorted(ignorados.items())))
    if fora:
        avisos.append(f"{fora} registros fora da janela pedida, deixados de fora")
    com_hora = [e["em"] for e in eventos if e["em"]]
    cabecalho = {"esquema": "conversa/1", "tipo": "cabecalho",
                 "chave": {"sessao_claude": sessao, "superficie": sup,
                           "janela": {"inicio": com_hora[0] if com_hora else None,
                                      "fim": com_hora[-1] if com_hora else None},
                           "nivel_fonte": nivel, "versao_juiz": None, "versao_catalogo": None},
                 "origem": {"leitor": f"monitoramento:{adaptador}", "arquivo": None, "versao_leitor": VERSAO_LEITOR},
                 "subagentes": subagentes, "faltou": faltou, "avisos": avisos}
    return {"cabecalho": cabecalho, "eventos": eventos, "faltou": faltou,
            "registros": {"lidos": lidos, "usados": len(usados), "fora_da_janela": fora, "ignorados": ignorados,
                          "sem_sessao": sem_sessao, "de_outra_sessao": outra_sessao}}


def _ferramenta(a, ref, em, k, aid, por_ref, decisoes, primeiro_do_sub, novo, conta):
    nome = _attr(a, "ferramenta")
    if not isinstance(nome, str) or not nome:
        raise RespostaForaDoFormato(f"registro {ref}: resultado de ferramenta sem o nome da ferramenta")
    conta("ferramentas_total")
    bruto = _attr(a, "entrada")
    if redigido(bruto):  # hidden input: counts as no input, which does not lower N2 (it is not words)
        bruto = None
    bruto = _json(bruto)
    entrada = bruto if isinstance(bruto, dict) or bruto is None else None
    if bruto is None:
        conta("sem_entrada")
    elif entrada is None:
        conta("entrada_ilegivel")
    if nome == "mcp_tool":
        srv = _attr(a, "mcp_servidor") or (entrada or {}).get("mcp_server_name")
        fer = _attr(a, "mcp_ferramenta") or (entrada or {}).get("mcp_tool_name")
        if srv and fer:
            nome = f"mcp__{srv}__{fer}"
        else:
            conta("nome_generico")
    saida, _ = _conteudo(_attr(a, "saida"))  # hidden output: counts as no output, which does not lower N2
    sucesso, erro = _bool(_attr(a, "sucesso")), _texto(_attr(a, "erro"))
    tuid = _texto(_attr(a, "tool_use_id"))
    sub = aid is not None

    nome_skill = (entrada or {}).get("skill_name") or (entrada or {}).get("skill") if nome == SKILL else None
    resumo = f"skill: {nome_skill or ''}" if nome == SKILL else resumo_da_ferramenta(nome, entrada)
    if sucesso is False and nome != WIDGET:
        # FORMATO (0f08615): a failed call is a single event, `ferramenta_falhou`, in place of its type; the skill
        # with `ferramenta: "Skill"` and `resumo: "skill: <nome>"`; `Agent` without `agente_inicio` or `agente_fim`.
        novo(k, "ferramenta_falhou", em, ref, aid, False, ferramenta=nome, resumo=resumo, tool_use_id=tuid, texto=erro)
        return
    if nome == WIDGET:
        perguntas = []
        for q in (entrada or {}).get("questions") or []:
            if isinstance(q, dict):
                perguntas.append({"pergunta": q.get("question"), "cabecalho": q.get("header"),
                                  "opcoes": [{"rotulo": o.get("label"), "descricao": o.get("description")}
                                             for o in q.get("options") or [] if isinstance(o, dict)],
                                  "multipla": bool(q.get("multiSelect", False))})
        if not sub:
            conta("widget_total")
            if not perguntas:
                conta("widget_sem_perguntas")
        w = novo(k, "widget_pergunta", em, ref, aid, not sub, perguntas=perguntas, tool_use_id=tuid)
        if sucesso is False:
            # The only FORMATO exception: the person saw the question; `widget_pergunta` stays and `ferramenta_falhou`
            # comes with the same `tool_use_id`, without `mensagem_pessoa`. Declining is the person's act, not a source gap.
            novo(k, "ferramenta_falhou", em, ref, aid, False, ferramenta=WIDGET, resumo="widget sem resposta",
                 tool_use_id=tuid, texto=erro)
            return
        respostas = (entrada or {}).get("answers")
        if not isinstance(respostas, dict) or not respostas:
            respostas = dict(_RESPOSTA_NO_TEXTO.findall(saida or ""))
        itens, faltam = [], 0
        for q in perguntas:
            r, red = _conteudo(respostas.get(q["pergunta"]))
            if red and not sub:
                conta("widget_redigido")
            if r is None:
                faltam += 0 if red else 1
                continue
            rotulos = [o["rotulo"] for o in q["opcoes"]]
            partes = [x.strip() for x in r.split(",")] if q["multipla"] else [r]
            itens.append({"pergunta": q["pergunta"], "opcoes": rotulos, "resposta": r,
                          "outro": any(x not in rotulos for x in partes), "multipla": q["multipla"], "nota": None})
        if itens:
            novo(k, "mensagem_pessoa", em, ref, aid, not sub, via="widget", perguntas=itens, _widget=w,
                 texto="\n".join(f"{x['pergunta']} = {x['resposta']}" for x in itens))
        if faltam and not sub:  # a hidden answer counts in `conteudo_redigido`, not here
            conta("widget_sem_resposta")
        if not itens:  # like the F1 extractor: a widget with no answer also becomes `ferramenta_falhou`
            novo(k, "ferramenta_falhou", em, ref, aid, False, ferramenta=WIDGET, resumo="widget sem resposta",
                 tool_use_id=tuid, texto=saida)
        return
    if nome == SKILL:
        if not nome_skill:
            conta("nome_generico")
        novo(k, "skill", em, ref, aid, False, ferramenta=SKILL, nome=nome_skill, resumo=resumo, tool_use_id=tuid)
        return
    if nome in PEDIDO_DE_AGENTE and not sub:
        p = por_ref[ref]
        p["tool_use_id"] = tuid
        inicio = decisoes.get(tuid) if tuid else None
        if inicio is None and p["agent_id"]:
            inicio = primeiro_do_sub[p["agent_id"]]
        inicio = inicio or k
        tipo = p["tipo"] or "desconhecido"
        novo(inicio, "ferramenta", inicio[0], ref, None, False, ferramenta=nome,
             resumo=resumo_da_ferramenta(nome, entrada), entrada=entrada, tool_use_id=tuid)
        ini = novo(inicio, "agente_inicio", inicio[0], ref, None, False, pedido_tool_use_id=tuid)
        ini.update(agente=tipo, agent_id=p["agent_id"])
        fim = novo(k, "agente_fim", em, ref, None, False, pedido_tool_use_id=tuid, resumo=saida,
                   tokens_entrada=None, tokens_saida=None, tokens_cache_lido=None, turnos=None)
        fim.update(agente=tipo, agent_id=p["agent_id"])
        if saida is None:
            conta("sem_saida")
        return
    novo(k, "ferramenta", em, ref, aid, False, ferramenta=nome, resumo=resumo_da_ferramenta(nome, entrada),
         entrada=entrada, tool_use_id=tuid)
    if saida is not None:
        novo(k, "ferramenta_resultado", em, ref, aid, False, ferramenta=nome, tool_use_id=tuid, texto=saida)
    else:
        conta("sem_saida")


def _faltou(usados, cont, subagentes, pedidos, sup) -> list:
    """The header `faltou`: `[{codigo, quantos, de, detalhe}]`, only the codes that occurred, from the FORMATO closed
    list. `de` is the total of what could be missing, or None when there is no total."""
    if not usados:
        return [{"codigo": NADA_NA_JANELA, "quantos": 1, "de": None,
                 "detalhe": "nenhum registro desta sessão na janela pedida"}]
    f = []

    def falta(codigo, quantos, de, detalhe):
        if quantos:
            f.append({"codigo": codigo, "quantos": quantos, "de": de, "detalhe": detalhe})

    pt, ps, pr = cont.get("pessoa_total", 0), cont.get("pessoa_sem_texto", 0), cont.get("pessoa_redigida", 0)
    at, as_, ar = cont.get("assistente_total", 0), cont.get("assistente_sem_texto", 0), cont.get("assistente_redigido", 0)
    wt, wr = cont.get("widget_total", 0), cont.get("widget_redigido", 0)
    ft = cont.get("ferramentas_total", 0)
    if (pt or at) and ps + pr == pt and as_ + ar == at:
        falta("sem_conteudo", pt + at, pt + at, f"nenhuma fala com texto ({pt} da pessoa, {at} do condutor): a captura "
                                                 "de conteúdo está desligada ou a ferramenta não a guardou")
    else:
        falta("falas_da_pessoa_sem_texto", ps, pt, f"{ps} de {pt} falas da pessoa sem texto")
        falta("respostas_sem_texto", as_, at, f"{as_} de {at} respostas do condutor sem texto")
    falta("sem_falas_da_pessoa", int(not pt), None, "nenhuma fala da pessoa na janela")
    falta("sem_respostas_do_condutor", int(not at), None, "nenhuma resposta do condutor na janela")
    falta("conteudo_redigido", pr + ar + wr, pt + at + wt,
          f"{pr + ar + wr} falas ou respostas de widget só com a marca de redação (<REDACTED>): não viram fala")
    falta("resposta_do_widget_ausente", cont.get("widget_sem_resposta", 0), wt,
          f"{cont.get('widget_sem_resposta', 0)} de {wt} perguntas pelo widget sem a resposta da pessoa")
    falta("widget_sem_perguntas", cont.get("widget_sem_perguntas", 0), wt,
          f"{cont.get('widget_sem_perguntas', 0)} de {wt} widgets sem o texto das perguntas")
    sem = [s for s in subagentes if not s["transcricao"]]
    falta("sem_subagentes", len(sem), len(subagentes),
          f"{len(sem)} de {len(subagentes)} subagentes pedidos sem os eventos deles ligados")
    falta("subagentes_ambiguos", cont.get("ambiguos", 0), len(pedidos),
          f"{cont.get('ambiguos', 0)} pedidos de subagente com outro do mesmo tipo: sem um id que os ligue, nenhum "
          "foi ligado")
    falta("subagentes_sem_pedido", cont.get("subs_sem_pedido", 0), cont.get("subs_total", 0),
          f"{cont.get('subs_sem_pedido', 0)} subagentes com eventos e sem o pedido ligado")
    incompletos = [p for p in pedidos if not (p["tem_pedido"] and p["tem_retorno"])]
    falta("subagente_sem_pedido_ou_retorno", len(incompletos), len(pedidos),
          f"{len(incompletos)} de {len(pedidos)} pedidos de subagente sem o texto do pedido ou do retorno")
    falta("agente_sem_pai", cont.get("agente_sem_pai", 0), None,
          f"{cont.get('agente_sem_pai', 0)} registros com agent_id e sem parent_agent_id, tratados como de subagente e "
          "não mostrados (a documentação diz, por resumo, que o pai falta quando quem abriu foi a sessão principal: "
          "NÃO CONFIRMADO)")
    falta("fala_cortada", cont.get("fala_cortada", 0), pt + at,
          f"{cont.get('fala_cortada', 0)} de {pt + at} falas com o texto cortado pela fonte (o evento leva cortado)")
    falta("sem_entrada_de_ferramenta", cont.get("sem_entrada", 0), ft,
          f"{cont.get('sem_entrada', 0)} de {ft} chamadas sem a entrada")
    falta("entrada_ilegivel", cont.get("entrada_ilegivel", 0), ft,
          f"{cont.get('entrada_ilegivel', 0)} de {ft} entradas que não são um objeto (cortadas?)")
    falta("sem_resultado_de_ferramenta", cont.get("sem_saida", 0), ft,
          f"{cont.get('sem_saida', 0)} de {ft} chamadas sem a saída")
    falta("nome_generico", cont.get("nome_generico", 0), None,
          f"{cont.get('nome_generico', 0)} nomes genéricos (mcp_tool, custom, third-party ou skill sem nome)")
    falta("conteudo_cortado", cont.get("cortado", 0), None,
          f"{cont.get('cortado', 0)} registros de ferramenta que a fonte diz ter cortado")
    falta("entrada_de_subagente", cont.get("entrada_de_subagente", 0), None,
          f"{cont.get('entrada_de_subagente', 0)} pedidos recebidos por subagente sem texto, deixados de fora")
    falta("registros_sem_sessao", cont.get("sem_sessao", 0), cont.get("lidos"),
          f"{cont.get('sem_sessao', 0)} registros sem o id da sessão, deixados de fora")
    falta("registros_de_outra_sessao", cont.get("outra_sessao", 0), cont.get("lidos"),
          f"{cont.get('outra_sessao', 0)} registros de outra sessão, deixados de fora")
    falta("superficie_desconhecida", int(sup not in SUPERFICIES), None,
          "nem o pedido nem os registros dizem a superfície")
    return f
