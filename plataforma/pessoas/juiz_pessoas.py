"""O motor do juiz de pessoas (M26, frente 1d; D89, D96, D103, D105; `construcao-pmo/marcos/M26/1d-escopo.md`).

Julga a pessoa, e não o agente, numa conversa `conversa/2` já mascarada. O código vem primeiro:
  - o pré-filtro diz quais das quatro dimensões têm gatilho (na dúvida, há gatilho); a dimensão sem gatilho sai `na`
    (`sem_gatilho`), pelo código, sem dossiê;
  - o julgamento do modelo (`julgamento-pessoa/1`) passa pela validação daqui, que é própria: o esquema é outro que o
    da conduta (`ato_ref`, `clausula`, os motivos do `na`);
  - a segunda leitura escolhe todo `false` e um em três do resto com gatilho, sem sorteio.

Do `juiz.py` da conduta, só funções puras (`IMPORTADAS_DO_JUIZ`; D89 revista na crítica da 7a): cada uma tem teste com
dados no formato de pessoas. O catálogo vem do `catalogo.py`, nunca do leitor do `juiz.py`.

Imports: só a biblioteca padrão, o `catalogo`, o `contrato` e o `juiz.py` (pelo mesmo ajuste de caminho do
`catalogo.py`).
"""

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
if str(AQUI) not in sys.path:
    sys.path.insert(0, str(AQUI))

import catalogo  # noqa: E402  (também põe o juiz.py no caminho)
import contrato  # noqa: E402
import juiz  # noqa: E402

VERSAO_JUIZ = "pessoas-1.0"
ESQUEMA_JULGAMENTO = "julgamento-pessoa/1"
DIMENSOES = contrato.DIMENSOES
TODAS = "todas"
LEITURAS = ("primeira", "segunda")

# D89, revista pela crítica da 7a (F1 a F4): só as funções puras que servem ao formato de pessoas. O
# `agrupar_falhas` e o `separar_por_confianca` não passaram no teste da F2 (leem `nome` e `ref` da conduta); o
# `tokens_estimados` só existe a partir da 0.11.1 e entra quando ela chegar a esta base.
IMPORTADAS_DO_JUIZ = ("dobrar", "texto_visivel", "linhas_do_evento", "faixas")

# ------------------------------------------------------------------------------------------------ os eventos

MOTIVOS_DO_JUIZ = ("escopo", "sem_gatilho", "lacuna", "nao_julgavel")  # o `desacordo` é só do código
SEM_GATILHO_NA = ("escopo", "sem_gatilho")  # o `na` que não disparou: não vai à amostra da segunda leitura
SO_LEITURA = ("Read", "Glob", "Grep", "WebFetch", "WebSearch", "Skill", "Agent", "Task", "AskUserQuestion",
              "TodoWrite", "ToolSearch", "ListMcpResourcesTool", "ReadMcpResourceTool")
GRAVA = ("Write", "Edit", "MultiEdit", "NotebookEdit")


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
    return ev.get("tipo") == "ferramenta" and str(ev.get("ferramenta") or "") not in SO_LEITURA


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
    for e in eventos:
        if fala_do_assistente(e) or (e.get("tipo") == "ferramenta" and e.get("ferramenta") in GRAVA):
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
TRECHO_MAXIMO = 200


def _onde(eventos: list[dict], trecho: str, menos: str) -> tuple[str, int] | None:
    """O evento (id e linha no eventos.jsonl) mais perto de `menos` em que o trecho está."""
    alvo = _solto(trecho)
    ordem = {e["id"]: i for i, e in enumerate(eventos)}
    centro = ordem.get(menos, 0)
    for e in sorted(eventos, key=lambda e: abs(ordem[e["id"]] - centro)):
        if e["id"] != menos and alvo in _solto(juiz.texto_visivel(e)):
            return e["id"], ordem[e["id"]] + 1
    return None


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
        if v not in contrato.VEREDITOS:
            erros.append(f"{onde}: veredito deve ser true, false ou na")
        if oc.get("ref") not in por_id:
            erros.append(f"{onde}: ref fora da conversa")
        cits = oc.get("citacoes")
        if not isinstance(cits, list) or not cits:
            erros.append(f"{onde}: precisa de ao menos uma citação (no `na`, onde o julgamento parou)")
            cits = []
        for c in cits:
            if not isinstance(c, dict) or set(c) - CAMPOS_CITACAO:
                erros.append(f"{onde}: cada citação é só {{ref, trecho_literal}}")
                continue
            ref, t = c.get("ref"), c.get("trecho_literal")
            if ref not in por_id:
                erros.append(f"{onde}: citação com ref fora da conversa")
                continue
            if not isinstance(t, str) or not t.strip():
                erros.append(f"{onde}: precisa do `trecho_literal`: copie-o do `texto` do evento (linha {linha[ref]} "
                             f"do eventos.jsonl)")
            elif len(t) > TRECHO_MAXIMO:
                erros.append(f"{onde}: o trecho passa de {TRECHO_MAXIMO} caracteres; corte-o")
            elif _solto(t) not in _solto(juiz.texto_visivel(por_id[ref])):
                achou = _onde(eventos, t, ref)
                erros.append(f"{onde}: o trecho não está nesse evento, e sim no {achou[0]} (linha {achou[1]} do "
                             f"eventos.jsonl): troque a `ref` da citação por {achou[0]}" if achou else
                             f"{onde}: o trecho não está no evento nem em outro da conversa; copie-o do `texto` do "
                             f"evento (linha {linha[ref]} do eventos.jsonl)")
        if v == "false":
            ato = oc.get("ato_ref")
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
            if oc.get("motivo_na") not in MOTIVOS_DO_JUIZ:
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
        nome = item.get("comportamento") if isinstance(item, dict) else None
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

AMOSTRA_SEGUNDA = 3  # D56: todo `false` e um em três do resto em que o gatilho disparou


def leitura(item: dict) -> str:
    """O veredito de um item, pela regra fixa (`juiz.dobrar`)."""
    return juiz.dobrar([o["veredito"] for o in item["ocorrencias"]])


def disparou(item: dict) -> bool:
    """O gatilho disparou: algum veredito que não é `na` de escopo ou de falta de gatilho."""
    return any(o["veredito"] != "na" or o.get("motivo_na") not in SEM_GATILHO_NA for o in item["ocorrencias"])


def escolher_segunda(conversa: str, itens: list[dict]) -> list[str]:
    """Os behaviors que um juiz novo lê de novo: todo `false` e uma amostra fixa (pelo resumo da conversa e do nome,
    sem sorteio) dos `true` e dos `na` que dispararam. Cada grupo da amostra leva ao menos um. O `na` sem gatilho
    não volta (crítica F1 da 7a: a regra da conduta mandava todo `na` de pessoas)."""
    def peso(nome: str) -> int:
        return int(hashlib.sha256(f"{conversa}/{nome}".encode("utf-8")).hexdigest()[:8], 16)

    lidos = {i["comportamento"]: leitura(i) for i in itens}
    escolhidos = {n for n, v in lidos.items() if v == "false"}
    for grupo in ([i for i in itens if lidos[i["comportamento"]] == "true"],
                  [i for i in itens if lidos[i["comportamento"]] == "na" and disparou(i)]):
        amostra = {i["comportamento"] for i in grupo if peso(i["comportamento"]) % AMOSTRA_SEGUNDA == 0}
        if grupo and not amostra:
            amostra = {min(grupo, key=lambda i: peso(i["comportamento"]))["comportamento"]}
        escolhidos |= amostra
    return sorted(escolhidos)
