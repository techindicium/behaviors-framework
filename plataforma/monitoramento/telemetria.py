"""Da telemetria do Claude para os eventos `conversa/1` (o núcleo agnóstico do módulo de monitoramento, D55).

Lê registros já normalizados pelo adaptador (`interface.conferir_registro`) e devolve o cabeçalho e os eventos do
formato `conversa/1` da F1 (`ferramentas/juiz_medidor/FORMATO.md`, branch `juiz-medidor`, commit ddc416d).

Os nomes de evento e de atributo são os da telemetria do próprio Claude (Code e Cowork), não os de uma ferramenta de
monitoramento: qualquer adaptador entrega os mesmos registros. Fontes: code.claude.com/docs/en/monitoring-usage e
claude.com/docs/cowork/monitoring.md, lidas no estudo em 2026-11-15 (`estudo-juiz/3-monitoramento-e-evals.md` A.1).

Regras:
- nunca inventa evento: cada um sai de um registro e leva o `ref` dele em `fonte.uuid`; fala sem texto não vira
  evento, vira um item de `faltou`;
- o pensamento sai como `pensamento`, sempre `mostrado: false`; nunca vira `mensagem_condutor`;
- o nível é o que se achou, nunca o que se queria (FORMATO.md, `nivel_fonte`).
"""

from __future__ import annotations

import json
import re

from .interface import SUPERFICIES, RespostaForaDoFormato, hora_iso, ler_hora

VERSAO_LEITOR = "1"

# Nomes dos atributos, por ordem de preferência. Os marcados (?) são NÃO CONFIRMADOS na documentação lida: a sessão 2
# confere contra um registro real e corrige aqui, num lugar só. `input` e `output` são onde o adaptador põe a entrada
# e a saída quando a ferramenta de monitoramento as guarda fora dos atributos.
ATRIBUTOS = {
    "sessao": ("session.id",),
    "fala_pessoa": ("prompt", "input"),
    "fala_assistente": ("response", "assistant_response", "text", "content", "output"),  # (?)
    "ferramenta": ("tool_name",),
    "mcp_servidor": ("mcp_server_name",),
    "mcp_ferramenta": ("mcp_tool_name",),
    "entrada": ("tool_input", "tool_parameters", "input"),
    "saida": ("tool_output", "tool_result", "output"),  # (?) só nos traces, com OTEL_LOG_TOOL_CONTENT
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


def _bool(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and v.lower() in ("true", "false"):
        return v.lower() == "true"
    return None


def _cortado(atrs: dict) -> bool:
    return any(str(k).endswith("truncated") and _bool(v) for k, v in atrs.items())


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


def _mesmo_tipo(a: str, b: str) -> bool:
    return a == b or a.split(":")[-1] == b.split(":")[-1]


def _superficie(usados: list, pedida):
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
        raise RespostaForaDoFormato(f"pedida a superfície {pedida}, mas os registros são de {vista}")
    return pedida or vista


def montar(registros: list, sessao: str, ini, fim, superficie, adaptador: str) -> dict:
    lidos, fora, ignorados, usados = len(registros), 0, {}, []
    for i, r in enumerate(registros):
        em = ler_hora(r["em"])
        if em < ini or em > fim:
            fora += 1
            continue
        s = _attr(r["atributos"], "sessao")
        if s is not None and str(s) != sessao:
            raise RespostaForaDoFormato(f"registro {r['ref']}: é de outra sessão")
        nome = r["evento"].rsplit(".", 1)[-1]
        if nome not in TRATADOS:
            ignorados[nome] = ignorados.get(nome, 0) + 1
            continue
        usados.append((em, r.get("sequencia") or 0, i, nome, r))
    usados.sort(key=lambda u: u[:3])
    sup = _superficie(usados, superficie)

    # 1ª passada: quem é subagente, de que tipo, e os pedidos de subagente.
    tipos, ordem_sub, primeiro_do_sub, decisoes, pedidos = {}, [], {}, {}, []
    for em, seq, i, nome, r in usados:
        a = r["atributos"]
        aid, pai = _texto(_attr(a, "agente_id")), _attr(a, "agente_pai")
        if aid and pai is not None:
            if aid not in primeiro_do_sub:
                primeiro_do_sub[aid] = (em, 0, seq, i, 0)
                ordem_sub.append(aid)
            if _attr(a, "agente_tipo"):
                tipos.setdefault(aid, str(_attr(a, "agente_tipo")))
        if nome == "subagent_completed" and aid and _attr(a, "agente_tipo"):
            tipos[aid] = str(_attr(a, "agente_tipo"))
        tuid = _texto(_attr(a, "tool_use_id"))
        if nome == "tool_decision" and tuid:
            decisoes[tuid] = (em, 1, seq, i, 0)
        if nome == "tool_result" and _attr(a, "ferramenta") in PEDIDO_DE_AGENTE and not (aid and pai is not None):
            entrada = _json(_attr(a, "entrada"))
            tipo = entrada.get("subagent_type") if isinstance(entrada, dict) else None
            pedidos.append({"ref": r["ref"], "tipo": tipo, "agent_id": None})
    livres = list(ordem_sub)
    for p in pedidos:  # liga o pedido ao subagente pelo tipo e pela ordem; tipo desconhecido não liga
        for aid in livres:
            t = tipos.get(aid)
            if p["tipo"] and t and t not in GENERICOS and _mesmo_tipo(t, str(p["tipo"])):
                p["agent_id"] = aid
                livres.remove(aid)
                break
    por_ref = {p["ref"]: p for p in pedidos}

    # 2ª passada: os eventos.
    itens, cont, avisos_extra = [], {}, []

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
        aid0, pai = _texto(_attr(a, "agente_id")), _attr(a, "agente_pai")
        aid = aid0 if (aid0 and pai is not None) else None
        k = (em, 1, seq, i)
        if _cortado(a):
            conta("cortado")
        if nome == "user_prompt":
            texto = _texto(_attr(a, "fala_pessoa"))
            if texto:
                novo(k, "mensagem_pessoa", em, ref, aid, aid is None, texto=texto, via="chat")
            else:
                conta("pessoa_sem_texto")
        elif nome == "assistant_response":
            v = _json(_attr(a, "fala_assistente"))
            blocos = v if isinstance(v, list) else ([{"type": "text", "text": v}] if isinstance(v, str) else [])
            achou = False
            for b in blocos:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "text" and b.get("text"):
                    novo(k, "mensagem_condutor", em, ref, aid, aid is None, texto=str(b["text"]),
                         fim_do_turno=False)
                    achou = True
                elif b.get("type") in ("thinking", "redacted_thinking"):
                    novo(k, "pensamento", em, ref, aid, False, texto=str(b.get("thinking") or ""))
            if not achou:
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
    falas_p = any(e["tipo"] == "mensagem_pessoa" and e["agent_id"] is None for e in eventos)
    falas_c = any(e["tipo"] == "mensagem_condutor" and e["agent_id"] is None for e in eventos)
    if not usados:
        nivel = None
    elif not (falas_p and falas_c):
        nivel = "N1"
    elif all(s["transcricao"] for s in subagentes):
        nivel = "N3"
    else:
        nivel = "N2"

    faltou = _faltou(usados, cont, falas_p, falas_c, subagentes, sup)
    avisos = [f"{f['codigo']}: {f['detalhe']}" for f in faltou] + avisos_extra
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
            "registros": {"lidos": lidos, "usados": len(usados), "fora_da_janela": fora, "ignorados": ignorados}}


def _ferramenta(a, ref, em, k, aid, por_ref, decisoes, primeiro_do_sub, novo, conta):
    nome = _attr(a, "ferramenta")
    if not isinstance(nome, str) or not nome:
        raise RespostaForaDoFormato(f"registro {ref}: resultado de ferramenta sem o nome da ferramenta")
    bruto = _json(_attr(a, "entrada"))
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
    saida = _texto(_attr(a, "saida"))
    sucesso, erro = _bool(_attr(a, "sucesso")), _texto(_attr(a, "erro"))
    tuid = _texto(_attr(a, "tool_use_id"))
    sub = aid is not None

    if nome == WIDGET:
        perguntas = []
        for q in (entrada or {}).get("questions") or []:
            if isinstance(q, dict):
                perguntas.append({"pergunta": q.get("question"), "cabecalho": q.get("header"),
                                  "opcoes": [{"rotulo": o.get("label"), "descricao": o.get("description")}
                                             for o in q.get("options") or [] if isinstance(o, dict)],
                                  "multipla": bool(q.get("multiSelect", False))})
        w = novo(k, "widget_pergunta", em, ref, aid, not sub, perguntas=perguntas, tool_use_id=tuid)
        respostas = (entrada or {}).get("answers")
        if not isinstance(respostas, dict) or not respostas:
            respostas = dict(_RESPOSTA_NO_TEXTO.findall(saida or ""))
        itens = []
        for q in perguntas:
            r = respostas.get(q["pergunta"])
            if r is None:
                continue
            rotulos = [o["rotulo"] for o in q["opcoes"]]
            partes = [x.strip() for x in str(r).split(",")] if q["multipla"] else [str(r)]
            itens.append({"pergunta": q["pergunta"], "opcoes": rotulos, "resposta": str(r),
                          "outro": any(x not in rotulos for x in partes), "multipla": q["multipla"], "nota": None})
        if itens:
            novo(k, "mensagem_pessoa", em, ref, aid, True, via="widget", perguntas=itens, _widget=w,
                 texto="\n".join(f"{x['pergunta']} = {x['resposta']}" for x in itens))
        else:
            conta("widget_sem_resposta")
        return
    if nome == SKILL:
        nome_skill = (entrada or {}).get("skill") or (entrada or {}).get("skill_name")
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
        inicio = inicio[:4] if inicio else k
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
        if sucesso is False:
            novo(k, "ferramenta_falhou", em, ref, None, False, ferramenta=nome,
                 resumo=resumo_da_ferramenta(nome, entrada), tool_use_id=tuid, texto=erro)
        return
    if sucesso is False:
        novo(k, "ferramenta_falhou", em, ref, aid, False, ferramenta=nome, resumo=resumo_da_ferramenta(nome, entrada),
             tool_use_id=tuid, texto=erro)
        return
    novo(k, "ferramenta", em, ref, aid, False, ferramenta=nome, resumo=resumo_da_ferramenta(nome, entrada),
         entrada=entrada, tool_use_id=tuid)
    if saida is not None:
        novo(k, "ferramenta_resultado", em, ref, aid, False, ferramenta=nome, tool_use_id=tuid, texto=saida)
    else:
        conta("sem_saida")


def _faltou(usados, cont, falas_p, falas_c, subagentes, sup) -> list:
    f = []
    if not usados:
        return [{"codigo": "nada_na_janela", "detalhe": "nenhum registro desta sessão na janela pedida"}]
    if not falas_p and not falas_c:
        f.append({"codigo": "sem_conteudo", "detalhe": "nenhuma fala com texto: a captura de conteúdo está desligada "
                                                      "ou a ferramenta não guardou o texto"})
    elif not falas_p:
        f.append({"codigo": "sem_texto_da_pessoa", "detalhe": "nenhuma fala da pessoa com texto"})
    elif not falas_c:
        f.append({"codigo": "sem_texto_do_assistente", "detalhe": "nenhuma resposta do condutor com texto"})
    if falas_p and cont.get("pessoa_sem_texto"):
        f.append({"codigo": "falas_da_pessoa_sem_texto", "detalhe": f"{cont['pessoa_sem_texto']} falas sem texto"})
    if falas_c and cont.get("assistente_sem_texto"):
        f.append({"codigo": "respostas_sem_texto", "detalhe": f"{cont['assistente_sem_texto']} respostas sem texto"})
    sem = [s for s in subagentes if not s["transcricao"]]
    if sem:
        f.append({"codigo": "sem_subagentes",
                  "detalhe": f"{len(sem)} de {len(subagentes)} subagentes pedidos sem os eventos deles na fonte"})
    if cont.get("widget_sem_resposta"):
        f.append({"codigo": "resposta_do_widget_ausente",
                  "detalhe": f"{cont['widget_sem_resposta']} perguntas pelo widget sem a resposta da pessoa"})
    for chave, codigo, texto in (("sem_entrada", "sem_entrada_de_ferramenta", "chamadas sem a entrada"),
                                 ("entrada_ilegivel", "entrada_ilegivel", "entradas que não são um objeto (cortadas?)"),
                                 ("sem_saida", "sem_resultado_de_ferramenta", "chamadas sem a saída"),
                                 ("nome_generico", "nome_generico", "nomes genéricos (mcp_tool, custom, third-party "
                                                                   "ou skill sem nome)"),
                                 ("cortado", "conteudo_cortado", "registros que a fonte diz ter cortado")):
        if cont.get(chave):
            f.append({"codigo": codigo, "detalhe": f"{cont[chave]} {texto}"})
    if sup not in SUPERFICIES:
        f.append({"codigo": "superficie_desconhecida", "detalhe": "nem o pedido nem os registros dizem a superfície"})
    return f
