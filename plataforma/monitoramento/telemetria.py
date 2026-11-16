"""Da telemetria do Claude para os eventos `conversa/1` (o núcleo agnóstico do módulo de monitoramento, D55).

Lê registros já normalizados pelo adaptador (`interface.conferir_registro`) e devolve o cabeçalho e os eventos do
formato `conversa/1` da F1 (`ferramentas/juiz_medidor/FORMATO.md`, branch `juiz-medidor`, commit ddc416d).

Os nomes de evento e de atributo são os da telemetria do próprio Claude (Code e Cowork), não os de uma ferramenta de
monitoramento: qualquer adaptador entrega os mesmos registros. Fontes: code.claude.com/docs/en/monitoring-usage e
claude.com/docs/cowork/monitoring.md, lidas no estudo em 2026-11-15 (`estudo-juiz/3-monitoramento-e-evals.md` A.1).

Regras:
- nunca inventa evento: cada um sai de um registro e leva o `ref` dele em `fonte.uuid`; fala sem texto, ou só com a
  marca de redação (`<REDACTED>`), não vira evento: vira um item de `faltou`;
- registro sem a confirmação da sessão (o `session.id` dele, ou a sessão que a ferramenta lhe dá) fica de fora; se
  só sobrar isso, a busca falha alto;
- o pensamento só sai se a fonte o trouxer, como `pensamento`, sempre `mostrado: false`; nunca vira fala;
- evento com `agent_id` é de subagente: nunca é fala do condutor nem é mostrado;
- o nível é o **mínimo garantido** (regra da orquestradora no ciclo 1 da F3, a mesma do extrator da F1):
  - N1: há registros, mas falta texto em alguma fala ou resposta de widget;
  - N2: toda fala da pessoa e do condutor e toda resposta de widget têm texto;
  - N3: o N2 e, além disso, todo subagente tem o pedido e o retorno ligados sem ambiguidade;
  - ferramenta sem entrada ou sem saída não derruba o N2, mas entra em `faltou` com a contagem.
"""

from __future__ import annotations

import json
import re

from .interface import SUPERFICIES, RespostaForaDoFormato, hora_iso, ler_hora

VERSAO_LEITOR = "2"

# Nomes dos atributos, por ordem de preferência. Os marcados (?) são NÃO CONFIRMADOS na documentação lida: a sessão 2
# confere contra um registro real e corrige aqui, num lugar só. `input` e `output` são onde o adaptador põe a entrada
# e a saída quando a ferramenta de monitoramento as guarda fora dos atributos (no span, a saída é `output`).
ATRIBUTOS = {
    "sessao": ("session.id",),
    "fala_pessoa": ("prompt", "input"),
    "fala_assistente": ("response", "assistant_response", "text", "content", "output"),  # (?) além de `response`
    "ferramenta": ("tool_name",),
    "mcp_servidor": ("mcp_server_name",),
    "mcp_ferramenta": ("mcp_tool_name",),
    "entrada": ("tool_input", "tool_parameters", "input"),
    "saida": ("tool.output", "output", "tool_output", "tool_result"),  # só no span, com OTEL_LOG_TOOL_CONTENT
    "sucesso": ("success",),
    "erro": ("error",),
    "decisao": ("decision",),
    "tool_use_id": ("tool_use_id",),  # (?)
    "agente_id": ("agent_id", "agent.id"),
    "agente_pai": ("parent_agent_id", "parent_agent.id"),
    "agente_tipo": ("agent_type",),
    "servico": ("service.name",),
}

# Os eventos da telemetria que viram conversa. O resto (api_request, api_error, plugin_loaded...) é contado e fica
# de fora, como as linhas de sobrecarga no extrator da F1.
TRATADOS = ("user_prompt", "assistant_response", "tool_result", "tool_decision", "subagent_completed")
GENERICOS = ("mcp_tool", "custom", "third-party")
RECUSAS = ("reject", "rejected", "deny", "denied")
WIDGET, SKILL, PEDIDO_DE_AGENTE = "AskUserQuestion", "Skill", ("Agent", "Task")
_RESPOSTA_NO_TEXTO = re.compile(r'"([^"]*)"="([^"]*)"')
# A marca que a telemetria põe no lugar do conteúdo desligado (`<REDACTED>` no `response` do Code) e variantes.
REDACAO = re.compile(r"\s*(<\s*redacted\s*>|\[\s*redacted\s*\]|redacted)\s*", re.I)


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
    """O texto, ou None se não há texto ou se é só a marca de redação. Devolve (texto, redigido)."""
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
    """Blocos de conteúdo (formato da API de mensagens), só se a fonte os trouxe assim: lista de objetos com `type`.
    A telemetria do Code manda só texto no `response`; um gateway ou outra fonte pode mandar blocos."""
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
    """O `resumo` no padrão do hook da V1 (FORMATO.md, tipo `ferramenta`)."""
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
            if s == "claude-code":
                vistas.add("code")
            elif "cowork" in s.lower():  # (?) o nome do serviço no Cowork não está na documentação lida
                vistas.add("cowork")
    if len(vistas) > 1:
        raise RespostaForaDoFormato("registros de duas superfícies na mesma sessão")
    vista = next(iter(vistas), None)
    if pedida and vista and vista != pedida:
        # m4 da crítica: o nome do serviço no Cowork é NÃO CONFIRMADO; vale a pedida, com aviso.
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
        if ditas != {sessao}:  # outra sessão, ou o registro e a ferramenta discordam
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

    # 1ª passada: quem é subagente, de que tipo, e os pedidos de subagente.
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
    # I7: liga o pedido ao subagente só sem ambiguidade: um pedido e um subagente daquele tipo na sessão. Com mais de
    # um do mesmo tipo (em paralelo, no time), a ordem não basta, e nada se liga.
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

    # 2ª passada: os eventos.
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
        if _cortado(a):
            conta("cortado")
        if nome == "user_prompt":
            if aid:  # m2: a entrada de um subagente é o pedido do condutor, não fala da pessoa
                conta("entrada_de_subagente")
                continue
            conta("pessoa_total")
            texto, red = _conteudo(_attr(a, "fala_pessoa"))
            if texto:
                novo(k, "mensagem_pessoa", em, ref, None, True, texto=texto, via="chat")
            else:
                conta("pessoa_sem_texto")
                if red:
                    conta("redigido")
        elif nome == "assistant_response":
            if not aid:
                conta("assistente_total")
            bruto = _attr(a, "fala_assistente")
            blocos = _blocos(bruto)
            achou = False
            if blocos is None:
                texto, red = _conteudo(bruto)
                if texto:
                    novo(k, "mensagem_condutor", em, ref, aid, aid is None, texto=texto, fim_do_turno=False)
                    achou = True
                elif red:
                    conta("redigido")
            else:
                for b in blocos:
                    if b.get("type") == "text":
                        texto, red = _conteudo(b.get("text"))
                        if texto:
                            novo(k, "mensagem_condutor", em, ref, aid, aid is None, texto=texto, fim_do_turno=False)
                            achou = True
                        elif red:
                            conta("redigido")
                    elif b.get("type") in ("thinking", "redacted_thinking"):
                        novo(k, "pensamento", em, ref, aid, False, texto=str(b.get("thinking") or ""))
            if not achou and not aid:
                conta("assistente_sem_texto")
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
    cont["subs_sem_pedido"] = len(subs_sem_pedido)
    cont["sem_sessao"], cont["outra_sessao"] = sem_sessao, outra_sessao

    completa = (cont.get("pessoa_total", 0) > 0 and cont.get("assistente_total", 0) > 0
                and not cont.get("pessoa_sem_texto") and not cont.get("assistente_sem_texto")
                and not cont.get("widget_sem_resposta") and not cont.get("widget_sem_perguntas"))
    subs_ok = (not subs_sem_pedido and not ambiguos
               and all(s["transcricao"] for s in subagentes)
               and all(p["tem_pedido"] and p["tem_retorno"] for p in pedidos))
    if not usados:
        nivel = None
    elif not completa:
        nivel = "N1"
    elif subs_ok:
        nivel = "N3"
    else:
        nivel = "N2"

    faltou = _faltou(usados, cont, subagentes, pedidos, sup)
    avisos = [f"{f['codigo']}: {f['detalhe']}" for f in faltou] + avisos_extra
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
                 "subagentes": subagentes, "avisos": avisos}
    return {"cabecalho": cabecalho, "eventos": eventos, "faltou": faltou,
            "registros": {"lidos": lidos, "usados": len(usados), "fora_da_janela": fora, "ignorados": ignorados,
                          "sem_sessao": sem_sessao, "de_outra_sessao": outra_sessao}}


def _ferramenta(a, ref, em, k, aid, por_ref, decisoes, primeiro_do_sub, novo, conta):
    nome = _attr(a, "ferramenta")
    if not isinstance(nome, str) or not nome:
        raise RespostaForaDoFormato(f"registro {ref}: resultado de ferramenta sem o nome da ferramenta")
    bruto = _attr(a, "entrada")
    if redigido(bruto):
        conta("redigido")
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
    saida, red = _conteudo(_attr(a, "saida"))
    if red:
        conta("redigido")
    sucesso, erro = _bool(_attr(a, "sucesso")), _texto(_attr(a, "erro"))
    tuid = _texto(_attr(a, "tool_use_id"))
    sub = aid is not None

    if sucesso is False:  # m1: a chamada que falhou sai como ferramenta_falhou, no lugar do tipo dela
        novo(k, "ferramenta_falhou", em, ref, aid, False, ferramenta=nome, resumo=resumo_da_ferramenta(nome, entrada),
             tool_use_id=tuid, texto=erro)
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
        respostas = (entrada or {}).get("answers")
        if not isinstance(respostas, dict) or not respostas:
            respostas = dict(_RESPOSTA_NO_TEXTO.findall(saida or ""))
        itens = []
        for q in perguntas:
            r, red = _conteudo(respostas.get(q["pergunta"]))
            if red:
                conta("redigido")
            if r is None:
                continue
            rotulos = [o["rotulo"] for o in q["opcoes"]]
            partes = [x.strip() for x in r.split(",")] if q["multipla"] else [r]
            itens.append({"pergunta": q["pergunta"], "opcoes": rotulos, "resposta": r,
                          "outro": any(x not in rotulos for x in partes), "multipla": q["multipla"], "nota": None})
        if itens:
            novo(k, "mensagem_pessoa", em, ref, aid, not sub, via="widget", perguntas=itens, _widget=w,
                 texto="\n".join(f"{x['pergunta']} = {x['resposta']}" for x in itens))
        if perguntas and len(itens) < len(perguntas) and not sub:
            conta("widget_sem_resposta")
        return
    if nome == SKILL:
        nome_skill = (entrada or {}).get("skill_name") or (entrada or {}).get("skill")
        if not nome_skill:
            conta("nome_generico")
        novo(k, "skill", em, ref, aid, False, ferramenta=SKILL, nome=nome_skill, resumo=f"skill: {nome_skill or ''}",
             tool_use_id=tuid)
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
    if not usados:
        return [{"codigo": "nada_na_janela", "detalhe": "nenhum registro desta sessão na janela pedida"}]
    f = []
    pt, ps = cont.get("pessoa_total", 0), cont.get("pessoa_sem_texto", 0)
    at, as_ = cont.get("assistente_total", 0), cont.get("assistente_sem_texto", 0)
    if (pt or at) and ps == pt and as_ == at:
        f.append({"codigo": "sem_conteudo", "detalhe": f"nenhuma fala com texto ({pt} da pessoa, {at} do condutor): a "
                                                      "captura de conteúdo está desligada ou a ferramenta não a "
                                                      "guardou"})
    else:
        if ps:
            f.append({"codigo": "falas_da_pessoa_sem_texto", "detalhe": f"{ps} de {pt} falas da pessoa sem texto"})
        if as_:
            f.append({"codigo": "respostas_sem_texto", "detalhe": f"{as_} de {at} respostas do condutor sem texto"})
    if not pt:
        f.append({"codigo": "sem_falas_da_pessoa", "detalhe": "nenhuma fala da pessoa na janela"})
    if not at:
        f.append({"codigo": "sem_respostas_do_condutor", "detalhe": "nenhuma resposta do condutor na janela"})
    if cont.get("redigido"):
        f.append({"codigo": "conteudo_redigido",
                  "detalhe": f"{cont['redigido']} campos só com a marca de redação (<REDACTED>), contados como sem "
                             "texto"})
    wt = cont.get("widget_total", 0)
    if cont.get("widget_sem_resposta"):
        f.append({"codigo": "resposta_do_widget_ausente",
                  "detalhe": f"{cont['widget_sem_resposta']} de {wt} perguntas pelo widget sem a resposta da pessoa"})
    if cont.get("widget_sem_perguntas"):
        f.append({"codigo": "widget_sem_perguntas",
                  "detalhe": f"{cont['widget_sem_perguntas']} de {wt} widgets sem o texto das perguntas"})
    sem = [s for s in subagentes if not s["transcricao"]]
    if sem:
        f.append({"codigo": "sem_subagentes",
                  "detalhe": f"{len(sem)} de {len(subagentes)} subagentes pedidos sem os eventos deles ligados"})
    if cont.get("ambiguos"):
        f.append({"codigo": "subagentes_ambiguos",
                  "detalhe": f"{cont['ambiguos']} pedidos de subagente com outro do mesmo tipo: sem um id que os "
                             "ligue, nenhum foi ligado"})
    if cont.get("subs_sem_pedido"):
        f.append({"codigo": "subagentes_sem_pedido",
                  "detalhe": f"{cont['subs_sem_pedido']} subagentes com eventos e sem o pedido ligado"})
    incompletos = [p for p in pedidos if not (p["tem_pedido"] and p["tem_retorno"])]
    if incompletos:
        f.append({"codigo": "subagente_sem_pedido_ou_retorno",
                  "detalhe": f"{len(incompletos)} de {len(pedidos)} pedidos de subagente sem o texto do pedido ou do "
                             "retorno"})
    if cont.get("agente_sem_pai"):
        f.append({"codigo": "agente_sem_pai",
                  "detalhe": f"{cont['agente_sem_pai']} registros com agent_id e sem parent_agent_id, tratados como "
                             "de subagente e não mostrados (a documentação diz, por resumo, que o pai falta quando "
                             "quem abriu foi a sessão principal: NÃO CONFIRMADO)"})
    if cont.get("entrada_de_subagente"):
        f.append({"codigo": "entrada_de_subagente",
                  "detalhe": f"{cont['entrada_de_subagente']} pedidos recebidos por subagente deixados de fora (não "
                             "são fala da pessoa)"})
    for chave, codigo, texto in (("sem_entrada", "sem_entrada_de_ferramenta", "chamadas sem a entrada"),
                                 ("entrada_ilegivel", "entrada_ilegivel", "entradas que não são um objeto (cortadas?)"),
                                 ("sem_saida", "sem_resultado_de_ferramenta", "chamadas sem a saída"),
                                 ("nome_generico", "nome_generico", "nomes genéricos (mcp_tool, custom, third-party "
                                                                   "ou skill sem nome)"),
                                 ("cortado", "conteudo_cortado", "registros que a fonte diz ter cortado"),
                                 ("sem_sessao", "registros_sem_sessao", "registros sem o id da sessão, deixados de "
                                                                        "fora"),
                                 ("outra_sessao", "registros_de_outra_sessao", "registros de outra sessão, deixados "
                                                                               "de fora")):
        if cont.get(chave):
            f.append({"codigo": codigo, "detalhe": f"{cont[chave]} {texto}"})
    if sup not in SUPERFICIES:
        f.append({"codigo": "superficie_desconhecida", "detalhe": "nem o pedido nem os registros dizem a superfície"})
    return f
