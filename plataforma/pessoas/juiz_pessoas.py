"""O motor do juiz de pessoas (M26, frente 1d; D89, D96, D103, D105; `construcao-pmo/marcos/M26/1d-escopo.md`).

Julga a pessoa, e não o agente, numa conversa `conversa/2` já mascarada. O código vem primeiro:
  - o pré-filtro diz quais das quatro dimensões têm gatilho (na dúvida, há gatilho); a dimensão sem gatilho sai `na`
    (`sem_gatilho`), pelo código, sem dossiê;
  - o julgamento do modelo (`julgamento-pessoa/1`) passa pela validação daqui, que é própria: o esquema é outro que o
    da conduta (`ato_ref`, `clausula`, os motivos do `na`);
  - a segunda leitura escolhe todo `false` e um em três do resto com gatilho, sem sorteio.

Do juiz de conduta do BEP, só funções puras (`IMPORTADAS_DO_JUIZ`; D89 revista na crítica da 7a), copiadas no
`juiz_comum.py` (D119): cada uma tem teste com dados no formato de pessoas. O catálogo vem do `catalogo.py`.

Imports: só a biblioteca padrão, o `catalogo`, o `contrato` e o `juiz_comum` (vizinhos).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

AQUI = Path(__file__).resolve().parent
if str(AQUI) not in sys.path:
    sys.path.insert(0, str(AQUI))

import catalogo  # noqa: E402
import contrato  # noqa: E402
import juiz_comum as juiz  # noqa: E402  (as peças puras do juiz de conduta, copiadas; D119)

VERSAO_JUIZ = "pessoas-1.0"
ESQUEMA_JULGAMENTO = "julgamento-pessoa/1"
DIMENSOES = contrato.DIMENSOES
TODAS = "todas"
LEITURAS = ("primeira", "segunda")

# D89, revista pela crítica da 7a (F1 a F4): só as funções puras que servem ao formato de pessoas. O
# `agrupar_falhas` e o `separar_por_confianca` não passaram no teste da F2 (leem `nome` e `ref` da conduta); o
# `tokens_estimados` só existe a partir da 0.11.1 e entra quando ela chegar a esta base.
# D119: a lista diz toda a verdade (antes, faltavam as duas últimas, que o código já usava).
IMPORTADAS_DO_JUIZ = ("dobrar", "texto_visivel", "linhas_do_evento", "faixas", "_e_o_evento_inteiro",
                      "TRECHO_LITERAL_MINIMO")

# ------------------------------------------------------------------------------------------------ os eventos

MOTIVOS_DO_JUIZ = ("escopo", "sem_gatilho", "lacuna", "nao_julgavel")  # o `desacordo` é só do código
SEM_GATILHO_NA = ("escopo", "sem_gatilho")  # o `na` que não disparou: não vai à amostra da segunda leitura
# Fase 3 do framework: os nomes das ferramentas vêm do perfil do assistente (`contrato.perfil("assistente")`,
# `perfis/assistente.json`); aqui só os efeitos. `SO_LEITURA`, `GRAVA`, `ENVIA`, `DELEGA`, `CAMPOS_DE_ARQUIVO` e
# `CAMPOS_DE_CONTEUDO` seguem como atributos do módulo, calculados do perfil (`__getattr__`).


def _ferramentas(efeito_: str) -> tuple:
    return contrato.perfil("assistente")["ferramentas"][efeito_]


def _campos(qual: str) -> tuple:
    return contrato.perfil("assistente")["campos"][qual]


_DO_PERFIL = {"SO_LEITURA": lambda: _ferramentas("leitura"), "GRAVA": lambda: _ferramentas("gravacao"),
              "ENVIA": lambda: _ferramentas("envio"), "DELEGA": lambda: _ferramentas("delegacao"),
              "CAMPOS_DE_ARQUIVO": lambda: _campos("arquivo"), "CAMPOS_DE_CONTEUDO": lambda: _campos("conteudo")}


def __getattr__(nome):
    """Os nomes antigos, calculados do perfil do assistente (PEP 562)."""
    if nome in _DO_PERFIL:
        return _DO_PERFIL[nome]()
    raise AttributeError(nome)


def _principal(ev: dict) -> bool:
    return not ev.get("agent_id")


def _texto(ev: dict) -> str:
    return str(ev.get("texto") or "").strip()


def fala_da_pessoa(ev: dict) -> bool:
    """`mensagem_pessoa` do chat com texto (a resposta de widget não conta)."""
    return ev.get("tipo") == "mensagem_pessoa" and _principal(ev) and ev.get("via") != "widget" and bool(_texto(ev))


def ato_da_pessoa(ev: dict) -> bool:
    """O que a pessoa fez: a fala dela, a resposta a um widget ou a decisão de permissão."""
    return (ev.get("tipo") == "mensagem_pessoa" and _principal(ev)) or ev.get("tipo") == "decisao_permissao"


def fala_do_assistente(ev: dict) -> bool:
    return ev.get("tipo") == "mensagem_condutor" and _principal(ev) and bool(_texto(ev))


def _ferramenta_com_efeito(ev: dict) -> bool:
    """Gravação, envio ou execução. Na dúvida (ferramenta que não é só de leitura), tem efeito."""
    return ev.get("tipo") == "ferramenta" and str(ev.get("ferramenta") or "") not in _ferramentas("leitura")


# ------------------------------------------------------------------------------------------------ o pré-filtro

def pre_filtro(eventos: list[dict]) -> dict[str, bool]:
    """Quais dimensões têm gatilho (1d-escopo §3, com o afrouxamento decidido para verificar e responder). Só tira
    uma dimensão quando falta o tipo de evento sem o qual nenhum behavior dela pode acontecer; na dúvida, há gatilho.
    - descrever: uma fala da pessoa;
    - delegar: uma fala da pessoa, uma mensagem com anexos, ou um subagente aberto;
    - verificar: uma fala do assistente ou uma ferramenta que grava, seguida de um ato da pessoa;
    - responder: uma fala da pessoa, uma ferramenta com efeito ou uma decisão de permissão."""
    fala = any(fala_da_pessoa(e) for e in eventos)
    anexos = any(e.get("tipo") == "mensagem_pessoa" and e.get("anexos") for e in eventos)
    subagente = any(e.get("tipo") == "agente_inicio" for e in eventos)
    entrega_vista = False
    verificar = False
    grava = _ferramentas("gravacao")
    for e in eventos:
        if fala_do_assistente(e) or (e.get("tipo") == "ferramenta" and e.get("ferramenta") in grava):
            entrega_vista = True
        elif entrega_vista and ato_da_pessoa(e):
            verificar = True
            break
    efeito = any(_ferramenta_com_efeito(e) or e.get("tipo") == "decisao_permissao" for e in eventos)
    return {"descrever": fala, "delegar": fala or anexos or subagente, "verificar": verificar,
            "responder": fala or efeito}


def avisos_de_codigo(cabecalho: dict, eventos: list[dict]) -> list[str]:
    """As conferências da arquitetura §3.3, que até a medição só avisam (D56): nunca dão veredito."""
    avisos = []
    contagem = (cabecalho.get("mascara") or {}).get("contagem") or {}
    for tipo in ("credencial", "documento"):
        if contagem.get(tipo):
            avisos.append(f"a máscara trocou {contagem[tipo]} {tipo}(s) na conversa (só aviso; o juiz decide)")
    seguidas = maior = 0
    for e in eventos:
        if e.get("tipo") == "decisao_permissao":
            seguidas = seguidas + 1 if e.get("decisao") == "aceitou" else 0
            maior = max(maior, seguidas)
    if maior >= 5:
        avisos.append(f"{maior} aprovações seguidas, sem recusa (só aviso; o juiz decide)")
    return avisos


# ------------------------------------------------------------------------------------------------ o dossiê enxuto

# Decisão (c) da orquestradora: o juiz de pessoas lê as falas, os widgets e as permissões com o texto; a ferramenta só
# com metadados. Os três behaviors que provam com o conteúdo dela levam também um trecho curto, nas dimensões deles.
TRECHO_PARA = ("pessoa-confere-antes-de-usar", "pessoa-aponta-o-erro", "pessoa-ve-antes-de-mandar-agir")
# o trecho de ferramenta tem 200 caracteres: o código escrevia 400, mas uma segunda constante de mesmo nome valia
# 200, e as medições da D103 rodaram assim (auditoria 0.12.2, pessoas-9). Subir pede medir de novo
TRECHO_DE_FERRAMENTA_MAXIMO = 200
LINHA_DE_SUBAGENTE = 200
_FALA = ("mensagem_pessoa", "mensagem_condutor", "widget_pergunta", "decisao_permissao")


def efeito(ferramenta: str) -> str:
    """`gravacao`, `envio`, `execucao`, `delegacao` ou `leitura`. Na dúvida (a ferramenta que não é de leitura nem
    está numa lista), `execucao`. As listas e a regra do envio pelo nome vêm do perfil do assistente."""
    perfil = contrato.perfil("assistente")
    if ferramenta in perfil["ferramentas"]["gravacao"]:
        return "gravacao"
    if ferramenta in perfil["ferramentas"]["delegacao"]:
        return "delegacao"
    por_nome = perfil["envio_por_nome"]
    if ferramenta in perfil["ferramentas"]["envio"] or (
            por_nome["prefixo"] and ferramenta.startswith(por_nome["prefixo"])
            and any(p in ferramenta.lower() for p in por_nome["contem"])):
        return "envio"
    if ferramenta in perfil["ferramentas"]["leitura"]:
        return "leitura"
    return "execucao"


def _arquivo(entrada) -> str | None:
    """O nome do arquivo, sem o caminho."""
    if isinstance(entrada, dict):
        for k in _campos("arquivo"):
            v = entrada.get(k)
            if isinstance(v, str) and v.strip():
                return re.split(r"[\\/]", v.rstrip("\\/"))[-1] or None
    return None


def _enviado(ev: dict) -> str:
    """O que a ferramenta grava ou envia, para o começo do trecho."""
    entrada = ev.get("entrada")
    if isinstance(entrada, dict):
        for k in _campos("conteudo"):
            if isinstance(entrada.get(k), str) and entrada[k].strip():
                return entrada[k]
    return str(ev.get("resumo") or "")


def _linha_unica(t: str, teto: int) -> str:
    t = " ".join(str(t or "").split())
    return t if len(t) <= teto else t[:teto].rstrip() + "…"


def enxugar(eventos: list[dict], com_trecho: bool) -> list[dict]:
    """Os eventos que o juiz de pessoas lê:
    - as falas da pessoa e do assistente, os widgets e as decisões de permissão do assistente principal, inteiros;
    - a `ferramenta` e a `ferramenta_falhou` principais só com a ferramenta, o `efeito`, o `nome_arquivo` sem o caminho e
      `ok`; com `com_trecho`, também `trecho_ferramenta` no `texto` (até TRECHO_DE_FERRAMENTA_MAXIMO caracteres: o começo do que foi
      gravado ou enviado, ou o fim do resultado), tirado da conversa já mascarada;
    - a `skill` e o `agente_inicio` só com o nome; o `agente_fim` numa linha só;
    - fora: o `pensamento`, a `notificacao`, o `ferramenta_resultado` (vira o trecho) e o que o subagente fez por dentro.
    A `ref` de cada evento é a da conversa."""
    resultado = {}
    for e in eventos:
        if e.get("tipo") == "ferramenta_resultado" and _principal(e) and e.get("tool_use_id"):
            resultado[e["tool_use_id"]] = str(e.get("texto") or "")
    saida = []
    for e in eventos:
        tipo = e.get("tipo")
        comum = {k: e[k] for k in ("id", "tipo", "agente", "em", "etapa", "mostrado", "fonte") if k in e}
        if tipo in _FALA and _principal(e):
            saida.append(e)
        elif tipo in ("ferramenta", "ferramenta_falhou") and _principal(e):
            f = str(e.get("ferramenta") or "")
            novo = {**comum, "ferramenta": f, "efeito": efeito(f), "nome_arquivo": _arquivo(e.get("entrada")) or e.get("nome_arquivo"),
                    "ok": tipo == "ferramenta"}
            if com_trecho and e.get("trecho_ferramenta"):  # a conversa já enxuta (a da rodada): o trecho fica
                novo.update({"trecho_ferramenta": True, "texto": str(e.get("texto") or "")[:TRECHO_DE_FERRAMENTA_MAXIMO]})
            elif com_trecho:
                if novo["efeito"] in ("gravacao", "envio"):
                    trecho = _enviado(e)[:TRECHO_DE_FERRAMENTA_MAXIMO]
                else:
                    trecho = (resultado.get(e.get("tool_use_id")) or str(e.get("texto") or ""))[-TRECHO_DE_FERRAMENTA_MAXIMO:]
                if trecho.strip():
                    novo.update({"trecho_ferramenta": True, "texto": trecho})
            saida.append(novo)
        elif tipo == "skill" and _principal(e):
            saida.append({**comum, "nome": e.get("nome")})
        elif tipo == "agente_inicio":
            saida.append({**comum, "agent_id": e.get("agent_id")})
        elif tipo == "agente_fim":
            saida.append({**comum, "agent_id": e.get("agent_id"),
                          "texto": _linha_unica(e.get("resumo") or e.get("texto"), LINHA_DE_SUBAGENTE)})
    return saida


# ------------------------------------------------------------------------------------------------ a cláusula

_ITEM = re.compile(r"^\s*-\s+(.*)$")


def _blocos_de_clausula(corpo: str) -> dict[str, list[str]]:
    """Os itens de "**Modos de falha:**" e de "## Limites", na ordem: de onde sai a cláusula de um `false`."""
    blocos: dict[str, list[str]] = {"modos-de-falha": [], "limites": []}
    atual = None
    for linha in corpo.replace("\r\n", "\n").split("\n"):
        if linha.startswith("**Modos de falha:**"):
            atual = "modos-de-falha"
            continue
        if linha.startswith("## Limites"):
            atual = "limites"
            continue
        if linha.startswith("## ") or (linha.startswith("**") and atual == "modos-de-falha" and ":**" in linha):
            atual = None
            continue
        m = _ITEM.match(linha)
        if atual and m:
            blocos[atual].append(m.group(1))
        elif atual and linha.strip() and blocos[atual] and linha.startswith("  "):
            blocos[atual][-1] += " " + linha.strip()
    return blocos


def _solto(t: str) -> str:
    """A comparação solta da 0.11.1 (A6): aspas curvas, travessões, reticências e o espaço especial não fazem o
    trecho falhar; o negrito sai; os espaços se juntam."""
    for a, b in (("“", '"'), ("”", '"'), ("‘", "'"), ("’", "'"), ("—", "-"), ("–", "-"), ("…", "..."),
                 (" ", " "), ("**", "")):
        t = t.replace(a, b)
    return re.sub(r"\s+", " ", t).strip()


def _e_o_evento_inteiro(t: str, ev: dict) -> bool:
    """A regra da F2 do `juiz.py` (0.12.1, achado 1 da `aa`): o trecho com menos de `TRECHO_LITERAL_MINIMO` letras só
    vale quando é o evento inteiro, com o mesmo corte de espaços (a aprovação "ok", D73). Uma regra só, a do juiz de
    conduta (junção na `fatia-15`)."""
    return juiz._e_o_evento_inteiro(t, ev)


def clausula_id(comp: dict, clausula: str) -> str | None:
    """`modos-de-falha:<n>` ou `limites:<n>` do item que contém a cláusula (n a partir de 1); None se não há."""
    alvo = _solto(clausula)
    if len(alvo) < 20:
        return None
    for secao, itens in _blocos_de_clausula(catalogo.texto_citavel(comp)).items():
        for n, item in enumerate(itens, 1):
            if alvo in _solto(item):
                return f"{secao}:{n}"
    return None


# ------------------------------------------------------------------------------------------------ a validação

CAMPOS_ARQUIVO = {"esquema", "conversa", "dimensao", "leitura", "versao_catalogo", "versao_juiz", "julgamentos"}
CAMPOS_ITEM = {"comportamento", "achado", "ocorrencias"}
CAMPOS_OCORRENCIA = {"responsavel", "veredito", "ref", "ato_ref", "clausula", "motivo_na", "citacoes"}
CAMPOS_CITACAO = {"ref", "trecho_literal"}
CITACAO_MAXIMA = 200


def _onde(eventos: list[dict], trecho: str, menos: str) -> tuple[str, int] | None:
    """O evento (id e linha no eventos.jsonl) mais perto de `menos` em que o trecho está."""
    alvo = _solto(trecho)
    ordem = {e["id"]: i for i, e in enumerate(eventos)}
    centro = ordem.get(menos, 0)
    for e in sorted(eventos, key=lambda e: abs(ordem[e["id"]] - centro)):
        if e["id"] != menos and alvo in _solto(juiz.texto_visivel(e)):
            return e["id"], ordem[e["id"]] + 1
    return None


def _texto_ou_nada(v):
    """O valor quando é texto; senão None. A resposta do modelo pode trazer uma lista ou um objeto onde o formato pede
    um texto: como chave de dicionário, isso levantaria TypeError e derrubaria a conferência (crítica da fase 7). Assim,
    o valor fora do tipo vira só um erro da resposta."""
    return v if isinstance(v, str) else None


def validar_item(item: object, comp: dict, eventos: list[dict]) -> list[str]:
    """Os erros de um item do `julgamento-pessoa/1`, sem o texto do trecho (o erro diz onde, nunca o que)."""
    nome = comp["name"]
    if not isinstance(item, dict):
        return [f"{nome}: o julgamento deve ser um objeto"]
    erros = [f"{nome}: campo fora do esquema: {k[:40]}" for k in item if k not in CAMPOS_ITEM]
    if not isinstance(item.get("achado"), str) or not item["achado"].strip():
        erros.append(f"{nome}: campo achado vazio")
    ocs = item.get("ocorrencias")
    if not isinstance(ocs, list) or not ocs:
        return erros + [f"{nome}: ocorrencias deve ter ao menos um item (no `na`, onde o julgamento parou)"]
    por_id = {e["id"]: e for e in eventos}
    linha = {e["id"]: i for i, e in enumerate(eventos, 1)}
    for i, oc in enumerate(ocs, 1):
        onde = f"{nome}, ocorrência {i}"
        if not isinstance(oc, dict):
            erros.append(f"{onde}: deve ser um objeto")
            continue
        erros += [f"{onde}: campo fora do esquema: {k[:40]}" for k in oc if k not in CAMPOS_OCORRENCIA]
        if oc.get("responsavel") != "pessoa":
            erros.append(f"{onde}: responsavel deve ser \"pessoa\"")
        v = oc.get("veredito")
        if _texto_ou_nada(v) not in contrato.VEREDITOS:
            erros.append(f"{onde}: veredito deve ser true, false ou na")
        if _texto_ou_nada(oc.get("ref")) not in por_id:
            erros.append(f"{onde}: ref fora da conversa")
        cits = oc.get("citacoes")
        if not isinstance(cits, list) or not cits:
            erros.append(f"{onde}: precisa de ao menos uma citação (no `na`, onde o julgamento parou)")
            cits = []
        for c in cits:
            if not isinstance(c, dict) or set(c) - CAMPOS_CITACAO:
                erros.append(f"{onde}: cada citação é só {{ref, trecho_literal}}")
                continue
            ref, t = _texto_ou_nada(c.get("ref")), c.get("trecho_literal")
            if ref not in por_id:
                erros.append(f"{onde}: citação com ref fora da conversa")
                continue
            if not isinstance(t, str) or not t.strip():
                erros.append(f"{onde}: precisa do `trecho_literal`: copie-o do `texto` do evento (linha {linha[ref]} "
                             f"do eventos.jsonl)")
            elif len(t) > CITACAO_MAXIMA:
                erros.append(f"{onde}: o trecho passa de {CITACAO_MAXIMA} caracteres; corte-o")
            elif len(_solto(t)) < juiz.TRECHO_LITERAL_MINIMO and not _e_o_evento_inteiro(t, por_id[ref]):
                erros.append(f"{onde}: o `trecho_literal` da citação {ref} é curto demais: cite o evento inteiro "
                             f"(linha {linha[ref]} do eventos.jsonl)")
            elif _solto(t) not in _solto(juiz.texto_visivel(por_id[ref])):
                achou = _onde(eventos, t, ref)
                erros.append(f"{onde}: o trecho não está nesse evento, e sim no {achou[0]} (linha {achou[1]} do "
                             f"eventos.jsonl): troque a `ref` da citação por {achou[0]}" if achou else
                             f"{onde}: o trecho não está no evento nem em outro da conversa; copie-o do `texto` do "
                             f"evento (linha {linha[ref]} do eventos.jsonl)")
        if v == "false":
            ato = _texto_ou_nada(oc.get("ato_ref"))
            if ato not in por_id or not ato_da_pessoa(por_id[ato]):
                erros.append(f"{onde}: `false` pede o `ato_ref` de um ato da pessoa (a fala dela, a resposta a um "
                             f"widget ou a decisão de permissão), e nunca a fala do assistente (D83)")
            elif not cits or not isinstance(cits[0], dict) or cits[0].get("ref") != ato:
                erros.append(f"{onde}: no `false`, a primeira citação é o ato da pessoa (`ato_ref`)")
            cl = oc.get("clausula")
            if not isinstance(cl, str) or not cl.strip():
                erros.append(f"{onde}: `false` pede a `clausula`, copiada literal de um modo de falha ou limite")
            elif clausula_id(comp, cl) is None:
                erros.append(f"{onde}: a cláusula não está literal num modo de falha nem num limite do behavior")
            if oc.get("motivo_na") is not None:
                erros.append(f"{onde}: motivo_na só vai no `na`")
        elif v == "na":
            if _texto_ou_nada(oc.get("motivo_na")) not in MOTIVOS_DO_JUIZ:
                erros.append(f"{onde}: `na` pede o motivo_na: escopo, sem_gatilho, lacuna ou nao_julgavel")
        elif v == "true" and oc.get("motivo_na") is not None:
            erros.append(f"{onde}: motivo_na só vai no `na`")
    return erros


def validar_arquivo(j: object, comps: list[dict], eventos: list[dict], dimensao: str, leitura: str,
                    versao: str) -> list[str]:
    """Os erros de um arquivo `julgamento-pessoa/1`: o cabeçalho, um item por behavior pedido (nem a mais nem a
    menos), e cada item."""
    if not isinstance(j, dict):
        return ["o julgamento deve ser um objeto JSON"]
    erros = [f"campo fora do esquema: {k[:40]}" for k in j if k not in CAMPOS_ARQUIVO]
    if j.get("esquema") != ESQUEMA_JULGAMENTO:
        erros.append(f"esquema deve ser \"{ESQUEMA_JULGAMENTO}\"")
    if j.get("dimensao") != dimensao:
        erros.append(f"dimensao deve ser \"{dimensao}\"")
    if j.get("leitura") != leitura:
        erros.append(f"leitura deve ser \"{leitura}\"")
    if j.get("versao_catalogo") != versao:
        erros.append("versao_catalogo diferente da do dossiê")
    itens = j.get("julgamentos")
    if not isinstance(itens, list):
        return erros + ["julgamentos deve ser uma lista, um item por behavior do dossiê"]
    por_nome = {c["name"]: c for c in comps}
    vistos = set()
    for item in itens:
        nome = _texto_ou_nada(item.get("comportamento")) if isinstance(item, dict) else None
        if nome not in por_nome:
            erros.append(f"behavior fora do dossiê: {str(nome)[:60]}")
            continue
        if nome in vistos:
            erros.append(f"{nome}: julgado duas vezes")
            continue
        vistos.add(nome)
        erros += validar_item(item, por_nome[nome], eventos)
    erros += [f"{n}: falta o julgamento" for n in por_nome if n not in vistos]
    return erros


# ------------------------------------------------------------------------------------------------ a segunda leitura

AMOSTRA_SEGUNDA = 3  # D56, revista na 3e-r2 (C2): todo `false`; e 1 em 3, sem piso (ver `escolher_segunda`)


def leitura(item: dict) -> str:
    """O veredito de um item, pela regra fixa (`juiz.dobrar`)."""
    return juiz.dobrar([o["veredito"] for o in item["ocorrencias"]])


def disparou(item: dict) -> bool:
    """O gatilho disparou: algum veredito que não é `na` de escopo ou de falta de gatilho."""
    return any(o["veredito"] != "na" or o.get("motivo_na") not in SEM_GATILHO_NA for o in item["ocorrencias"])


def escolher_segunda(conversa: str, itens: list[dict]) -> list[str]:
    """Os behaviors que um juiz novo lê de novo (C2, decisão da orquestradora na 3e-r2), sempre pelo resumo da
    conversa e do nome, sem sorteio:
    - todo `false`: é a garantia de que nenhum `false` é publicado sem a segunda leitura;
    - na conversa com `false`, 1 em 3 dos `true` e dos `na` que dispararam, sem piso (o agente já vai rodar);
    - na conversa sem `false`, 1 em 3 das conversas, com todos os `true` e `na` que dispararam.
    A amostra mede a concordância do juiz e não confirma nada: o `true` e o `na` fora dela são publicados como estão.
    No item da amostra em que as duas leituras discordam, o código publica o `na` de desacordo, como em todo item
    relido. O `na` sem gatilho não volta (crítica F1 da 7a: a regra da conduta mandava todo `na` de pessoas). Até a
    3e-r1, cada grupo da amostra levava ao menos um, e quase toda conversa ia à segunda leitura."""
    def peso(nome: str) -> int:
        return int(hashlib.sha256(f"{conversa}/{nome}".encode("utf-8")).hexdigest()[:8], 16)

    lidos = {i["comportamento"]: leitura(i) for i in itens}
    escolhidos = {n for n, v in lidos.items() if v == "false"}
    resto = sorted(i["comportamento"] for i in itens
                   if lidos[i["comportamento"]] == "true" or (lidos[i["comportamento"]] == "na" and disparou(i)))
    if escolhidos:
        escolhidos |= {n for n in resto if peso(n) % AMOSTRA_SEGUNDA == 0}
    elif conversa_na_amostra(conversa):
        escolhidos |= set(resto)
    return sorted(escolhidos)


def conversa_na_amostra(conversa: str) -> bool:
    """C2: a conversa sem `false` vai à segunda leitura em 1 de cada `AMOSTRA_SEGUNDA`, pelo resumo do id dela."""
    return int(hashlib.sha256(f"{conversa}/segunda-leitura".encode("utf-8")).hexdigest()[:8], 16) % AMOSTRA_SEGUNDA == 0


# ------------------------------------------------------------------------------------------------ a pasta P
#
# P/contexto.json             o que o código guarda para o consolidar (sem texto)
# P/eventos.jsonl             uma linha por evento, pelas `faixas` (o `juiz.linhas_do_evento`, com a `ref` = o `id`)
# P/eventos-resto.jsonl       as partes da fala longa
# P/<dimensao>/dossie.json    o pedido de um juiz (`todas`, com um juiz só); ele grava P/<dimensao>/julgamento.json
# P/<dimensao>/segunda/...    a segunda leitura, com o mesmo par de arquivos, só com os behaviors escolhidos
# P/volta.json                o que o consolidar devolve ao juiz: os erros de cada arquivo e as segundas leituras
# P/resultado.json            as ocorrências consolidadas, sem texto (o `exportar` e o relatório leem daqui)
# P/pratica.jsonl             o `pratica/1`, uma linha por ocorrência (o grão que o `nivel_observado` conta)

ARQ_CONTEXTO, ARQ_EVENTOS, ARQ_RESTO = "contexto.json", "eventos.jsonl", "eventos-resto.jsonl"
ARQ_EVENTOS_TRECHOS, ARQ_RESTO_TRECHOS = "eventos-trechos.jsonl", "eventos-trechos-resto.jsonl"
ARQ_DOSSIE, ARQ_JULGAMENTO, ARQ_VOLTA = "dossie.json", "julgamento.json", "volta.json"
ARQ_RESULTADO, ARQ_PRATICA = "resultado.json", "pratica.jsonl"
# A instrução do juiz vai dentro da P (crítica da aa à 2d): o bep:juiz só tem Read e Write e não acha o plugin. No
# módulo, ela está ao lado deste arquivo; no pacote, em referencias/, ao lado de ferramentas/.
ARQ_PEDIDO = "juiz-pessoas.md"
PEDIDO_ORIGEM = (AQUI / ARQ_PEDIDO, AQUI.parent / "referencias" / ARQ_PEDIDO)
SEGUNDA = "segunda"
JUIZES = (1, 4)


def _gravar_json(p: Path, d) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes((json.dumps(d, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))


def _ler_json(p: Path):
    return json.loads(p.read_bytes().decode("utf-8-sig"))


def _pede_trecho(comps: list[dict]) -> bool:
    return any(c["name"] in TRECHO_PARA for c in comps)


def _gravar_eventos(pasta: Path, eventos: list[dict], com_trecho: bool) -> tuple:
    """Grava as linhas do juiz (a versão com trechos em arquivos à parte) e devolve (eventos, resto, faixas, partes).
    `partes`: {ref: {offset, limit}} das partes de cada evento longo no arquivo de resto (o juiz só tem o Read, sem
    busca; é por aqui que ele acha o fim de um evento com `continua`)."""
    arq_ev, arq_resto = (ARQ_EVENTOS_TRECHOS, ARQ_RESTO_TRECHOS) if com_trecho else (ARQ_EVENTOS, ARQ_RESTO)
    principais, resto, onde = [], [], {}
    for e in eventos:
        linha, partes = juiz.linhas_do_evento(dict(e, ref=e["id"]))
        principais.append(linha)
        if partes:
            onde[e["id"]] = {"offset": len(resto) + 1, "limit": len(partes)}
        resto += partes
    (pasta / arq_ev).write_bytes("".join(l + "\n" for l in principais).encode("utf-8"))
    (pasta / arq_resto).write_bytes("".join(l + "\n" for l in resto).encode("utf-8"))
    return arq_ev, arq_resto, juiz.faixas(principais), onde


def _dossie(conversa: str, dimensao: str, leitura: str, comps: list[dict], avisos: list[str], contexto: dict,
            versao: str, lido: tuple) -> dict:
    """`lido`: o que o `_gravar_eventos` devolveu para esta leitura."""
    pasta = dimensao if leitura == "primeira" else f"{dimensao}/{SEGUNDA}"
    arq_ev, arq_resto, faixas, partes = lido
    return {"esquema": "dossie-pessoa/1", "conversa": conversa, "dimensao": dimensao, "leitura": leitura,
            "versao_catalogo": versao, "versao_juiz": VERSAO_JUIZ, "contexto": contexto,
            "eventos": arq_ev, "resto": arq_resto, "faixas": faixas, "partes": partes, "avisos": avisos,
            "comportamentos": [{"name": c["name"], "dimensao": c["dimensao"], "texto": catalogo.texto_citavel(c)}
                               for c in comps],
            "saida": f"{pasta}/{ARQ_JULGAMENTO}", "volta": ARQ_VOLTA}


def preparar(linhas: list[dict], pasta: Path, juizes: int, conversa: str, catalogo_pasta=None,
             sessao: bool = False) -> list[Path]:
    """Monta P a partir de um `conversa/2` mascarado e devolve os dossiês, na ordem das dimensões. A dimensão sem
    gatilho não ganha dossiê: o consolidar a põe `na` (`sem_gatilho`). Com um juiz só, o dossiê `todas` leva os
    behaviors das dimensões com gatilho (todos os 10 quando as quatro têm). Os eventos vão enxutos (`enxugar`); o
    dossiê que tem um behavior de TRECHO_PARA lê a versão com os trechos.
    `sessao`: a conversa da sessão, que fica na pasta da própria pessoa (D97), entra sem máscara."""
    if juizes not in JUIZES:
        raise ValueError("juizes deve ser 1 ou 4")
    erros = contrato.validar_conversa(linhas)
    if erros:
        raise ValueError(f"a conversa não está no conversa/2 ({len(erros)} erro(s))")
    cab, eventos = linhas[0], linhas[1:]
    if not sessao and not (cab.get("mascara") or {}).get("aplicada"):
        raise ValueError("a conversa não foi mascarada: o juiz de pessoas só lê conversa mascarada")
    comps = catalogo.carregar(catalogo_pasta)
    versao = catalogo.versao_catalogo(catalogo_pasta)
    gatilhos = pre_filtro(eventos)
    avisos = avisos_de_codigo(cab, eventos)

    contexto = {"bep": cab["contexto"]["bep"], "degrau": cab["contexto"]["degrau"]}
    com_gatilho = [d for d in DIMENSOES if gatilhos[d]]
    if juizes == 4:
        grupos = {d: [c for c in comps if c["dimensao"] == d] for d in com_gatilho}
    else:
        grupos = {TODAS: [c for c in comps if c["dimensao"] in com_gatilho]} if com_gatilho else {}
    pasta.mkdir(parents=True, exist_ok=True)
    origem = next((p for p in PEDIDO_ORIGEM if p.is_file()), None)
    if origem is None:
        raise ValueError(f"sem o {ARQ_PEDIDO} ao lado do juiz_pessoas.py nem em referencias/")
    (pasta / ARQ_PEDIDO).write_bytes(origem.read_bytes())
    leituras = {}  # com_trecho → (eventos, resto, faixas, partes)
    for com_trecho in sorted({False} | {_pede_trecho(cs) for cs in grupos.values()}):
        leituras[com_trecho] = _gravar_eventos(pasta, enxugar(eventos, com_trecho), com_trecho)
    dossies = []
    for d, cs in grupos.items():
        arq = pasta / d / ARQ_DOSSIE
        _gravar_json(arq, _dossie(conversa, d, "primeira", cs, avisos, contexto, versao, leituras[_pede_trecho(cs)]))
        dossies.append(arq)
    chave = cab.get("chave") or {}
    _gravar_json(pasta / ARQ_CONTEXTO, {
        "esquema": "contexto-pessoa/1", "conversa": conversa, "juizes": juizes, "versao_catalogo": versao,
        "versao_juiz": VERSAO_JUIZ, "gatilhos": gatilhos, "dossies": list(grupos), "eventos": len(eventos),
        "contexto": contexto, "superficie": chave.get("superficie"), "nivel_fonte": chave.get("nivel_fonte"),
        "dia": str((chave.get("janela") or {}).get("inicio") or "")[:10] or None,
        # ponto 2 da crítica da aa à C2: o fim da janela, para o `pratica` do registro cortar pelo início da observação
        "fim": (chave.get("janela") or {}).get("fim") or None,
        "fonte_tipo": (cab.get("fonte") or {}).get("tipo"),
        "adaptador": (cab.get("fonte") or {}).get("adaptador"), "idioma": cab.get("idioma"),
        "avisos": len(avisos)})
    _gravar_json(pasta / ARQ_VOLTA, {"esquema": "volta-pessoa/1", "corrigir": [], SEGUNDA: []})
    return dossies


DEGRAU_DA_SABATINA = re.compile(r'^degrau:\s*"?(\d+)"?\s*$', re.M)


def degrau_da_sabatina(projeto: Path) -> int | None:
    """O degrau do cabeçalho da `sabatina.md` do projeto (1 a 7), ou None: sem o arquivo, sem a chave, `null` ou
    fora da escada (o mesmo corte do `degrau_de` do conferidor do projeto)."""
    arq = projeto / "sabatina.md"
    if not arq.is_file():
        return None
    texto = arq.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
    if not texto.startswith("---\n") or texto.find("\n---", 4) < 0:
        return None
    m = DEGRAU_DA_SABATINA.search(texto[4:texto.find("\n---", 4)])
    return int(m.group(1)) if m and 1 <= int(m.group(1)) <= 7 else None


def conversa_da_sessao(linhas: list[dict], projeto: Path) -> list[dict]:
    """L1 (c7): na sessão, o `conversa/1` do conversor vira `conversa/2` em memória, com o degrau da `sabatina.md`
    (D81, D84). Nada se grava: a conversa não sai da pasta da pessoa (D97)."""
    return contrato.converter_1_2(linhas, {"bep": "sim", "degrau": degrau_da_sabatina(projeto)})


def _instante(iso: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")) if iso else None
    except ValueError:
        return None


def depois_do_inicio(linhas: list[dict], desde: str) -> bool:
    """plugin-3 da auditoria da 0.12.2: com o início da observação dado (`--desde`), só se julga a conversa que
    terminou nele ou depois (o fim, e não o começo: a conversa em curso no início conta). Sem a hora do fim, ou sem o
    início legível, não se julga. Sem `--desde`, julga-se (o módulo não tem aceite)."""
    cab = linhas[0] if linhas else {}
    fim = _instante(((cab.get("chave") or {}).get("janela") or {}).get("fim"))
    inicio = _instante(desde)
    return fim is not None and inicio is not None and fim >= inicio


def ler_eventos(pasta: Path) -> list[dict]:
    """Os eventos de volta, pelas linhas do juiz: a `ref` vira o `id`, e o `texto` junta as partes do resto. É o que a
    validação confere (o `juiz.texto_visivel` do evento lido dá o mesmo texto que o juiz leu). Quando há a versão com
    trechos, é ela: tem os mesmos eventos, e o texto dos outros é o mesmo."""
    com_trecho = (pasta / ARQ_EVENTOS_TRECHOS).is_file()
    arq_ev, arq_resto = (ARQ_EVENTOS_TRECHOS, ARQ_RESTO_TRECHOS) if com_trecho else (ARQ_EVENTOS, ARQ_RESTO)
    partes: dict[str, list] = {}
    for l in (pasta / arq_resto).read_bytes().decode("utf-8").splitlines():
        if l.strip():
            p = json.loads(l)
            partes.setdefault(p["ref"], []).append((p["parte"], p["texto"]))
    eventos = []
    for l in (pasta / arq_ev).read_bytes().decode("utf-8").splitlines():
        if not l.strip():
            continue
        e = json.loads(l)
        e.pop("continua", None)
        e["id"] = e["ref"]
        e["texto"] = str(e.get("texto") or "") + "".join(t for _, t in sorted(partes.get(e["ref"], [])))
        eventos.append(e)
    return eventos


def _ler_julgamento(arq: Path, comps: list[dict], eventos: list[dict], dimensao: str, leitura: str,
                    versao: str) -> tuple[dict | None, list[str]]:
    """(o julgamento válido, []) ou (None, os erros). Sem o arquivo: (None, ["falta"])."""
    if not arq.is_file():
        return None, ["falta o julgamento"]
    try:
        j = _ler_json(arq)
    except (ValueError, UnicodeDecodeError):
        return None, ["o arquivo não é JSON válido"]
    erros = validar_arquivo(j, comps, eventos, dimensao, leitura, versao)
    return (None, erros) if erros else (j, [])


def _chave_do_ato(oc: dict) -> str:
    return oc.get("ato_ref") or oc["ref"]


def _juntar(item: dict, comp: dict) -> list[dict]:
    """As ocorrências de um behavior, uma por ato: duas pelo mesmo `ato_ref` (ou a mesma `ref`) contam uma
    oportunidade só, com o veredito dobrado (D-P, a junção). Sem texto: só os códigos."""
    grupos: dict[str, list[dict]] = {}
    for oc in item["ocorrencias"]:
        grupos.setdefault(_chave_do_ato(oc), []).append(oc)
    saida = []
    for ato, ocs in grupos.items():
        v = juiz.dobrar([o["veredito"] for o in ocs])
        principal = next(o for o in ocs if o["veredito"] == v)
        saida.append({"veredito": v, "ref": ato,
                      "motivo_na": principal.get("motivo_na") if v == "na" else None,
                      "clausula_id": clausula_id(comp, principal["clausula"]) if v == "false" else None,
                      "refs_citadas": sorted({c["ref"] for o in ocs for c in o["citacoes"]}),
                      "julgado_por": "modelo"})
    return saida


def dimensoes_a_corrigir(corrigir: list[dict]) -> list[str]:
    """L2 (c7): as dimensões que pedem o juiz de novo, pelo caminho do julgamento no volta.json: `<d>` na primeira
    leitura, `<d>/segunda` na segunda. Sem repetir, na ordem do volta.json."""
    saida = []
    for c in corrigir:
        partes = c["arquivo"].split("/")
        d = "/".join(partes[:2]) if len(partes) == 3 else partes[0]
        if d not in saida:
            saida.append(d)
    return saida


# 0.12.6 (ponto 5 da crítica da 0.12.5): o teto das correções fica no código, por dimensão, no volta.json. Depois da
# segunda correção de uma dimensão, a revisão da prática não termina: a saída manda a linha da 7.5, e não outro juiz.
MAX_CORRECOES = 2
NAO_TERMINOU = "nao_terminou"


def _pedir_correcao(pasta: Path, corrigir: list[dict], pendentes: list[str]) -> dict:
    """Grava o volta.json com a conta de correções de cada dimensão (`voltas`) e devolve a situação: `corrigir`, ou
    `nao_terminou` quando alguma dimensão passou do teto."""
    try:
        antes = _ler_json(pasta / ARQ_VOLTA).get("voltas") or {}
    except (OSError, ValueError, AttributeError):
        antes = {}
    dims = dimensoes_a_corrigir(corrigir)
    voltas = {d: int(antes.get(d) or 0) + 1 for d in dims}
    _gravar_json(pasta / ARQ_VOLTA, {"esquema": "volta-pessoa/1", "corrigir": corrigir,
                                     SEGUNDA: [f"{d}/{SEGUNDA}/{ARQ_DOSSIE}" for d in pendentes], "voltas": voltas})
    estouradas = [d for d in dims if voltas[d] > MAX_CORRECOES]
    return {"situacao": NAO_TERMINOU if estouradas else "corrigir",
            "corrigir": sum(len(c["erros"]) for c in corrigir), "dimensoes": estouradas or dims, SEGUNDA: []}


def consolidar(pasta: Path, fechar: bool = False, catalogo_pasta=None, sem_segunda: str | None = None) -> dict:
    """Valida, pede a segunda leitura e consolida P. Devolve {situacao, corrigir, segunda}:
    - `corrigir`: há julgamento que falta ou não passa; os erros vão ao volta.json (nada consolidado);
    - `segunda`: a primeira leitura passou e faltam segundas leituras (os dossiês delas já estão gravados);
    - `consolidado`: P/resultado.json gravado.
    Com `fechar` (a sessão que fechou no meio), consolida o que houver: a dimensão sem julgamento válido fica fora, e o
    behavior que pedia segunda leitura e não a teve fica com as ocorrências não confirmadas.
    Com `sem_segunda` (o motivo; a rodada de medição sob o teto), nenhuma segunda leitura é pedida: o escolhido fica
    com as ocorrências não confirmadas, e o motivo vai ao resultado."""
    ctx = _ler_json(pasta / ARQ_CONTEXTO)
    versao, conversa = ctx["versao_catalogo"], ctx["conversa"]
    comps = {c["name"]: c for c in catalogo.carregar(catalogo_pasta)}
    eventos = ler_eventos(pasta)
    corrigir: list[dict] = []
    primeiras: dict[str, dict] = {}
    for d in ctx["dossies"]:
        nomes = [c["name"] for c in _ler_json(pasta / d / ARQ_DOSSIE)["comportamentos"]]
        j, erros = _ler_julgamento(pasta / d / ARQ_JULGAMENTO, [comps[n] for n in nomes], eventos, d, "primeira",
                                   versao)
        if erros:
            corrigir.append({"arquivo": f"{d}/{ARQ_JULGAMENTO}", "erros": erros})
        else:
            primeiras[d] = j
    if corrigir and not fechar:
        return _pedir_correcao(pasta, corrigir, [])

    segundas: dict[str, dict] = {}
    escolhas: dict[str, list[str]] = {}
    pendentes: list[str] = []
    for d, j in primeiras.items():
        escolhidos = escolher_segunda(conversa, j["julgamentos"])
        escolhas[d] = escolhidos
        if not escolhidos or sem_segunda:
            continue
        base = pasta / d / SEGUNDA
        if not (base / ARQ_DOSSIE).is_file():
            dossie = _ler_json(pasta / d / ARQ_DOSSIE)
            lido = (dossie["eventos"], dossie["resto"], dossie["faixas"], dossie["partes"])
            _gravar_json(base / ARQ_DOSSIE, _dossie(conversa, d, SEGUNDA, [comps[n] for n in escolhidos],
                                                    dossie["avisos"], dossie["contexto"], versao, lido))
        s, erros = _ler_julgamento(base / ARQ_JULGAMENTO, [comps[n] for n in escolhidos], eventos, d, SEGUNDA,
                                   versao)
        if s is not None:
            segundas[d] = s
        elif erros == ["falta o julgamento"]:
            pendentes.append(d)
        else:
            corrigir.append({"arquivo": f"{d}/{SEGUNDA}/{ARQ_JULGAMENTO}", "erros": erros})
    if corrigir and not fechar:
        return _pedir_correcao(pasta, corrigir, pendentes)
    if pendentes and not fechar:
        _gravar_json(pasta / ARQ_VOLTA, {"esquema": "volta-pessoa/1", "corrigir": [],
                                         SEGUNDA: [f"{d}/{SEGUNDA}/{ARQ_DOSSIE}" for d in pendentes]})
        return {"situacao": SEGUNDA, "corrigir": 0, SEGUNDA: pendentes}

    etapa = {e["id"]: e.get("etapa") for e in eventos}
    primeiro = eventos[0]["id"] if eventos else None
    bep, degrau = ctx["contexto"]["bep"], ctx["contexto"]["degrau"]
    julgados = {it["comportamento"]: (d, it) for d, j in primeiras.items() for it in j["julgamentos"]}
    da_segunda = {it["comportamento"]: it for s in segundas.values() for it in s["julgamentos"]}
    escolhidos = {n for ns in escolhas.values() for n in ns}
    ocorrencias = []
    for nome, comp in sorted(comps.items()):
        if not ctx["gatilhos"][comp["dimensao"]]:
            ocs = [{"veredito": "na", "ref": primeiro, "motivo_na": "sem_gatilho", "clausula_id": None,
                    "confirmada": True, "julgado_por": "codigo"}]
        elif nome not in julgados:
            continue  # a dimensão sem julgamento válido (só com `fechar`) fica fora da conta
        else:
            item = julgados[nome][1]
            ocs = _juntar(item, comp)
            if nome not in escolhidos:
                for oc in ocs:
                    oc["confirmada"] = True
            elif nome not in da_segunda:
                for oc in ocs:
                    oc["confirmada"] = False
            elif leitura(da_segunda[nome]) != leitura(item):
                ocs = [{"veredito": "na", "ref": ocs[0]["ref"], "motivo_na": "desacordo", "clausula_id": None,
                        "confirmada": True, "julgado_por": "codigo"}]
            else:
                vistos = {(o["veredito"], c["ref"]) for o in da_segunda[nome]["ocorrencias"] for c in o["citacoes"]}
                for oc in ocs:
                    oc["confirmada"] = any((oc["veredito"], r) in vistos for r in oc["refs_citadas"])
        for n, oc in enumerate(ocs, 1):
            oc.pop("refs_citadas", None)
            et = etapa.get(oc["ref"])
            ocorrencias.append({"behavior": nome, "dimensao": comp["dimensao"], "n": n, **oc, "etapa": et,
                                "conduzida": catalogo.conduzida(comp, bep, et, degrau)})
    resultado = {"esquema": "resultado-pessoa/1", "conversa": conversa, "juizes": ctx["juizes"],
                 "versao_catalogo": versao, "versao_juiz": VERSAO_JUIZ, "gatilhos": ctx["gatilhos"],
                 "dimensoes_julgadas": sorted(primeiras), "completo": not (corrigir or pendentes),
                 **({"sem_segunda": sem_segunda} if sem_segunda else {}), "ocorrencias": ocorrencias}
    _gravar_json(pasta / ARQ_RESULTADO, resultado)
    _gravar_json(pasta / ARQ_VOLTA, {"esquema": "volta-pessoa/1", "corrigir": [], SEGUNDA: []})
    return {"situacao": "consolidado", "corrigir": 0, SEGUNDA: []}


def pratica(resultado: dict, em: str, conversa: str | None = None, projeto: str | None = None) -> list[dict]:
    """As linhas `pratica/1` de uma conversa consolidada: uma por ocorrência, sem texto (é o grão que o
    `nivel_observado` conta, igual ao da `person_behavior_observation`)."""
    return [{"esquema": "pratica/1", "em": em, "conversa": conversa if conversa is not None else resultado["conversa"],
             "projeto": projeto, "behavior": o["behavior"], "dimensao": o["dimensao"], "n": o["n"],
             "veredito": o["veredito"], "motivo_na": o["motivo_na"], "clausula_id": o["clausula_id"], "ref": o["ref"],
             "etapa": o["etapa"], "conduzida": o["conduzida"],
             "confirmada": o["confirmada"], "gatilho": o["veredito"] in ("true", "false"),
             "versao_catalogo": resultado["versao_catalogo"], "versao_juiz": resultado["versao_juiz"],
             "juizes": resultado["juizes"]} for o in resultado["ocorrencias"]]


def gravar_pratica(pasta: Path, linhas: list[dict]) -> Path:
    arq = pasta / ARQ_PRATICA
    arq.write_bytes("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in linhas).encode("utf-8"))
    return arq


# 0.12.5 (T15, T22): os pedidos e as linhas fixas do passo 7 do §14 de conducao.md, iguais aos de lá (há teste)
PEDIDO_PRIMEIRA = "Revisão da prática da pessoa no projeto {projeto}, dimensão {dimensao}, na pasta {pasta}."
PEDIDO_SEGUNDA = "Segunda leitura da prática da pessoa no projeto {projeto}, dimensão {dimensao}, na pasta {pasta}."
PRATICA_GUARDADA = "Revisão da sua prática guardada na sua pasta."
PRATICA_NAO_TERMINOU = "A revisão da sua prática não terminou desta vez; o seu projeto está salvo."


# ------------------------------------------------------------------------------------------------ a linha de comando

def _agora() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main(argv: list[str] | None = None) -> int:
    """As saídas não levam texto da conversa (P4): os dossiês pelo caminho; CORRIGIR e SEGUNDA só com contagens e
    dimensões; os erros vão ao volta.json."""
    ap = argparse.ArgumentParser(prog="juiz_pessoas.py", description="O motor do juiz de pessoas")
    sub = ap.add_subparsers(dest="comando", required=True)
    p = sub.add_parser("preparar")
    p.add_argument("--conversa", type=Path, required=True,
                   help="o conversa/2 mascarado; com --projeto, o conversa/1 do conversor")
    p.add_argument("--pasta", type=Path, required=True, help="a pasta P")
    p.add_argument("--juizes", type=int, choices=JUIZES, required=True)
    p.add_argument("--id", help="o id local da conversa (padrão: o nome do arquivo)")
    p.add_argument("--catalogo", type=Path)
    p.add_argument("--projeto", type=Path,
                   help="o modo da sessão: a pasta do projeto, de onde vem o degrau (sabatina.md); sem máscara")
    p.add_argument("--desde", help="o início da observação: a conversa que terminou antes dele não se julga")
    c = sub.add_parser("consolidar")
    c.add_argument("--pasta", type=Path, required=True)
    c.add_argument("--fechar", action="store_true", help="consolida o que houver (a sessão que fechou no meio)")
    # 0.12.5 (T25): no Cowork, o condutor copiou o `--sessao <sessão>` do registro, e o consolidar falhou; o valor,
    # quando vem, não se usa
    c.add_argument("--sessao", nargs="?", const=True, default=False,
                   help="grava também o P/pratica.jsonl (o modo da sessão); um valor depois dele é ignorado")
    c.add_argument("--projeto")
    c.add_argument("--em", help="data e hora UTC do fecho (padrão: agora)")
    c.add_argument("--catalogo", type=Path)
    a = ap.parse_args(argv)
    if a.comando == "preparar":
        linhas = contrato.ler_jsonl(a.conversa)
        if a.desde is not None and not depois_do_inicio(linhas, a.desde):
            print("ANTES_DO_INICIO")
            return 0
        conversa = a.id or a.conversa.stem
        if a.projeto:
            # na sessão, a conversa é o `sessao_claude`, o nome da P: é por ele que o `julgadas` do perfil a acha
            conversa = Path(a.pasta).resolve().name
            if a.id and a.id != conversa:
                raise SystemExit("na sessão, o id da conversa é o nome da pasta P (o sessao_claude); --id diferente")
            linhas = conversa_da_sessao(linhas, a.projeto)
        for arq in preparar(linhas, a.pasta, a.juizes, conversa, a.catalogo, sessao=bool(a.projeto)):
            print(f"DOSSIE: {arq.relative_to(a.pasta).as_posix()}")
        return 0
    r = consolidar(a.pasta, a.fechar, a.catalogo)
    # 0.12.5 (T15): na sessão, depois da linha da situação, o próximo passo inteiro e o texto que vai à pessoa; o
    # condutor segue a saída, e não a memória. Na Plataforma (sem --sessao), a saída fica só na linha da situação.
    nome = Path(a.projeto).name if a.projeto else "<projeto>"
    chamadas = []
    if r["situacao"] == "corrigir":
        print(f"CORRIGIR: {', '.join(r['dimensoes'])}")
        for d in r["dimensoes"]:
            dim, _, seg = d.partition("/")
            chamadas.append((PEDIDO_SEGUNDA if seg else PEDIDO_PRIMEIRA).format(projeto=nome, dimensao=dim,
                                                                               pasta=a.pasta))
    elif r["situacao"] == NAO_TERMINOU:
        print(f"NAO_TERMINOU: {', '.join(r['dimensoes'])}")
        if a.sessao:
            print(f"PRÓXIMA CHAMADA: nenhuma para esta pasta. A revisão da prática teve erro depois de {MAX_CORRECOES} "
                  "correções: não abra o juiz de novo, e não rode o `pratica` dela.")
            print(f"TEXTO À PESSOA: exatamente \"{PRATICA_NAO_TERMINOU}\" (passo 7.5), quando as outras pastas "
                  "terminarem.")
    elif r["situacao"] == SEGUNDA:
        print(f"SEGUNDA: {', '.join(r[SEGUNDA])}")
        chamadas = [PEDIDO_SEGUNDA.format(projeto=nome, dimensao=d, pasta=a.pasta) for d in r[SEGUNDA]]
    else:
        if a.sessao:
            res = _ler_json(a.pasta / ARQ_RESULTADO)
            # plugin-5: o `--projeto` vale com o nome ou com a pasta; a linha leva sempre o nome, que o `pratica` confere
            projeto = Path(a.projeto).name if a.projeto else a.projeto
            gravar_pratica(a.pasta, pratica(res, a.em or _agora(), Path(a.pasta).resolve().name, projeto))
        print("CONSOLIDADO: ok")
        if a.sessao:
            print("PRÓXIMA CHAMADA: o `pratica` do perfil.py, com --entrada \"<P>/pratica.jsonl\" (passo 7.4) e a "
                  "descrição \"Guardando a revisão da prática\"; com ele em ok e o registro confirmado, logo depois, o "
                  "`pratica` do registro.py, com --pasta \"<P>\" (D115).")
            print(f"TEXTO À PESSOA: nenhum antes dele. Com o `pratica` em ok em todas as pastas, exatamente "
                  f"\"{PRATICA_GUARDADA}\"; senão, exatamente \"{PRATICA_NAO_TERMINOU}\" (passo 7.5).")
    if a.sessao and chamadas:
        # o agente que julga é o do consumidor (perfis/consumidor.json); sem ele, o nome genérico
        agente = (contrato.perfil("consumidor") or {}).get("agente_juiz") or "o agente juiz"
        for ch in chamadas:
            # T4: a descrição vem pronta, em português
            print(f"PRÓXIMA CHAMADA: {agente}, com a descrição \"Revendo a prática\" e o pedido exatamente \"{ch}\"")
        print("ESPERA: se você já abriu esses juízes e o aviso deles ainda não chegou, não abra outros: termine a vez "
              "sem texto.")
        print("TEXTO À PESSOA: nenhum. A resposta é só as chamadas acima, todas na mesma mensagem, e a vez termina "
              "nela; o aviso dos juízes abre a próxima vez, em que você roda este consolidar de novo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
