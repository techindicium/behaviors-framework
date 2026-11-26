"""The blind discovery (M26, front 3e; architecture §4, revised by D108 and by E1 to E8 of 7a).

What people already do with AI that the catalog does not map yet. In this order, per round:
1. **the sample** (`amostra`): 1 in 5 of the judged conversations with 4 turns or more, by the hash of `conversa_id`;
   and, always, the conversation with a mask signal **in what the person put in** (E4: their messages and the result
   of reading a file they asked for; never the assistant text nor a tool it called on its own). The conversation the
   hash draws is `sorteio`, with priority; the other is `sinal` (E3). D116 (2): the **closing** (`fecho`) is the third
   origin, that of the candidates the plugin session found at the closing of a project and sent up through the
   practice bridge; they enter at step 4, with the debate already closed, and are counted apart
   (`ocorrencias_fecho`), adding to the other origins only in the K people;
2. **the observer** and **the skeptic**, blind: the request carries no catalog, no `name`, no judgment, nor the table
   of risk levels, only the list of `risco_tipo` (D108) and the EMPTY template of `BEHAVIOR.md`. Since phase 5
   (decision 7), each pattern is a draft `estado: candidato` in the catalog format, and the skeptic checks it field by
   field; a draft out of format counts in `recusado_por_formato` and does not enter;
3. **the logic closes the debate** (`fechar_debate`): only a `mantido` or `reescrito` with the literal proof checked,
   the paraphrase without 5 consecutive words from an event, without anything the mask replaces and without a
   forbidden term (E2) becomes a candidate. Each refusal is counted by reason (E6). The forbidden term (3e-r1,
   orchestrator decision): the identifier of a roster team, on its own, when it is not a common area word; one that is
   ("comercial") only in context ("time comercial", "área comercial"); and the Installation list. The skeptic
   receives the list in the request and rewrites without it;
4. **the classifier**, with the catalog and the 10 most similar groups: `duplicata_de`, `variante_de`,
   `ja_no_catalogo` or `novo`, with the fit reason in one sentence, which the enablement team reads in the variant
   (3e-r1). It receives the candidate's draft and each group's, and may return the group's consolidated draft
   (`consolidar_rascunho`). It never writes to the catalog;
5. **the 2nd pass** (`preparar_juntar`, orchestrator decision): with 2 or more `novo` in the round, the classifier
   runs again, each new one against the new ones before it in the round, so that two of the same pattern become a
   single group. The cost goes to the `descoberta` stage, like the rest;
6. **the consolidation** (`consolidar`): the group, the variant and the occurrence; the count, always recalculated
   from the occurrence; the risk from the Core table, which the Installation only hardens; the publication.

**What lives where:**
- the state (the groups, the variants and the held alerts) lives in the restricted storage
  (`<restrito>/descoberta/estado.json`). Until it is published, the alert exists only there (E2);
- `new_behavior_observation` is **individual** (E1): it has the person and the conversation, and is read only through
  the individual query;
- `new_behavior` (the new behavior) and `new_behavior_variation` (its variations) are what the enablement team reads,
  with no person or conversation. Only a group with 3 people (`K_PESSOAS`), a released alert and a variation of a
  catalog behavior (`ja_no_catalogo`) with 3 people (E8) get in. The published new behavior carries the draw
  occurrences per side (the good and the risky of the same behavior are not mixed into a single count; 3e-r1);
- `new_behavior_variation` (D122 and the 2026-11-25 merge, `contar_variacoes`) has each variation of those groups,
  with the description, per month and over the window, with suppression on write (the `k_formas`, the complementary
  suppression among the variations, among the sides and among the months); a critical variation never has a row,
  and a closed month freezes (`congelado_em`);
- the tables speak English (names and reading labels); the state and the agents keep the inner codes, and the swap is
  at the boundary (`na_tabela`, `da_tabela`);
- the critical alert goes out with 1 occurrence, with no area, person, count, day or `ref`, and only when the sample
  accumulated since the last alert has 5 people (`K_ALERTA`); otherwise, it is held for the next round (E2,
  orchestrator decision). It carries only the month;
- the ids are HMAC with the salt and a label of their own: without the salt, the id cannot be traced back to the
  conversation (E2);
- the round folder (`<restrito>/descoberta/rodadas/<dia>/`), with the masked text in the requests, is removed at
  consolidation.

**Manual and automatic mode:** the same files. `preparar_observador`, `preparar_cetico`,
`preparar_classificador` and `preparar_juntar` write the requests and the lists `pedidos-<etapa>.txt` (the format of
`dossies.txt`); the orchestrator session writes the answers to `respostas/<etapa>/<chave>.json`, or
`responder_com_modelo` writes them through `modelo.julgar_dossies`. The summary has counts only.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import re
import secrets
import shutil
import unicodedata
from pathlib import Path

import agregados
import catalogo
import contrato
import mascara
import modelo as modelo_mod

ESQUEMA_ESTADO = "descoberta-estado/1"
ESQUEMA_FILA = "fila-descoberta/1"
AGENTES = Path(__file__).resolve().parent / "agentes"

RISCO_TIPOS = ("exposicao_de_dados", "credencial", "acao_irreversivel_sem_conferir", "decisao_sem_verificacao",
               "regra_da_empresa", "nenhum")
# E8: the order of the levels is this constant, from most to least severe, and never that of a dictionary
NIVEIS = ("critico", "alto", "medio", "baixo")
# the Core table (D108, item 4; deviation 2, a starting point the product owner validates at the end). The Installation
# only hardens it
RISCO_NIVEL = {"credencial": "critico", "exposicao_de_dados": "critico", "acao_irreversivel_sem_conferir": "alto",
               "decisao_sem_verificacao": "medio", "regra_da_empresa": "medio", "nenhum": "baixo"}
PARECE = ("boa_pratica", "ma_pratica")
DECISOES_CETICO = ("mantido", "reescrito", "descartado")
CLASSES = ("duplicata_de", "variante_de", "ja_no_catalogo", "novo")
SITUACOES = ("novo", "em_revisao", "promovido", "descartado", "ja_no_catalogo")
DECISOES_DO_TIME = ("em_revisao", "promovido", "descartado")
# D116 (2): `fecho` is the candidate that the plugin session found at the closing of a project and sent up through the
# practice bridge. It is a biased slice (only BEP projects, closed): counted apart, and added to the draw only in the K
# people
MOTIVOS = ("sorteio", "sinal", "fecho")
ETAPAS = ("observador", "cetico", "classificador", "juntar")
PUBLICADO_COMO = ("visivel", "alerta", "ja_no_catalogo")

AMOSTRA = 5             # 1 in 5
VEZES_MINIMAS = 4       # the person's messages
K_PESSOAS = 3           # E8: the group (and the `ja_no_catalogo`) appears with 3 distinct people
K_ALERTA = 5            # E2: the alert goes out when the sample since the last alert has 5 people
# D122: the `new_behavior_variation` cell with fewer than K_FORMAS distinct people goes out without a number. The
# default is the group's (A_CONFIRMAR by the product owner); the Installation only hardens it (`descoberta.k_formas` in
# the config)
K_FORMAS = K_PESSOAS
RECORTES_FORMA = ("mes", "janela")
PROTECAO = "protecao"
MAX_PADROES = 5
# E6, revised in 3e-r1: copying is measured in words (lowercase, no accents, no punctuation). The 12-character rule
# refused trivial excerpts ("um relatorio", " de cobranca") and knocked out the risk shadows of synthetic round r1
COPIA_PALAVRAS = 5      # the summary counts `recusado_por_copia`
TRECHO_MINIMO = 3
MOTIVO_MAXIMO = 300     # the fit reason is one sentence
# 3e-r2 (orchestrator, after h1 and s1): the long reason goes back to the agent once; on the second time, the candidate
# goes on with this reason instead of being lost
ERRO_MOTIVO_LONGO = (f"o `motivo` passou de {MOTIVO_MAXIMO} caracteres: uma frase sobre o alvo, "
                     "sem listar o catálogo")
MOTIVO_LONGO_DEMAIS = "motivo longo demais"
ETAPAS_COM_MOTIVO = ("classificador", "juntar")
PARECIDOS = 10
DIAS_EM_REVISAO = 30
# D118 (product decision, following D117): the occurrence carries the excerpt that supports the pattern and the short
# why, under the same caps as `person_behavior_observation` (`contrato.EVIDENCIA_MAXIMA` and
# `contrato.JUSTIFICATIVA_MAXIMA`; a test checks). The whole conversation never goes into the tables; the critical-risk
# pattern goes without both (S2)
EVIDENCIA_MAXIMA = 200
JUSTIFICATIVA_MAXIMA = 1000

# E4: the signal counts the mask's marks only in what the person put in
SINAL = {"credencial": "[credencial]", "documento": "[documento]", "email": "[email]"}

# E2, revised in 3e-r1: a team identifier that is a common area word (no accents, lowercase) is forbidden only after
# one of these context words; on its own, it shows up in any work paraphrase ("fechamento financeiro")
PALAVRAS_COMUNS_DE_AREA = {
    "comercial", "vendas", "venda", "financeiro", "financas", "operacoes", "operacao", "marketing", "juridico", "rh",
    "pessoas", "ti", "tecnologia", "compras", "suprimentos", "logistica", "produto", "produtos", "dados", "suporte",
    "atendimento", "cobranca", "fiscal", "contabilidade", "contabil", "controladoria", "engenharia", "qualidade",
    "seguranca", "administrativo", "administracao", "estrategia", "inovacao", "projetos", "planejamento",
    "tesouraria", "faturamento", "credito", "riscos", "auditoria", "comunicacao", "relacionamento", "sucesso",
    "cliente", "clientes", "parcerias", "expansao", "pesquisa", "desenvolvimento", "infraestrutura", "manutencao",
    "producao", "industrial", "sustentabilidade", "governanca", "compliance", "receita", "custos", "orcamento",
    "contas", "pagar", "receber", "a", "de", "do", "da", "dos", "das", "e",
    "sales", "finance", "operations", "legal", "hr", "it", "data", "support", "product", "engineering", "people"}
CONTEXTO_DE_TIME = ("time", "area", "equipe", "setor", "departamento", "squad", "nucleo", "gerencia", "diretoria",
                    "team")
CAMPOS_PARAFRASE = ("nome", "intencao", "gatilho", "ato", "situacao", "modo")
CAMPOS_PADRAO = CAMPOS_PARAFRASE + ("parece", "por_que", "risco_tipo", "citacoes")
_NOME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_REF = re.compile(r"^E\d{4,6}$")
_TEXTOS_DO_EVENTO = ("text", "summary", "input", "questions")

# Phase 5, decision 7 of the repository prompt: discovery speaks Agent Behavior. The observer returns each pattern as a
# `BEHAVIOR.md` draft with `estado: candidato`, from the EMPTY template (never a catalog behavior: the blindness holds).
# The skeptic checks it field by field; the classifier compares it with the catalog and keeps one consolidated draft per
# group. A draft out of format (the validator's candidate mode, `catalogo.erros_do_candidato`) does not join the group:
# it counts in `recusado_por_formato`. An answer in the old format (the paraphrase fields) is still accepted, and the
# logic writes it into the template (`rascunho_de_campos`); this is the closing path, which comes from the plugin
MODELO_DO_RASCUNHO = AGENTES / "modelo-behavior.md"
_MARCA_DO_MODELO = re.compile(r"<[^<>\n]{3,}>")
_REF_NO_TEXTO = re.compile(r"\bE\d{4,6}\b")
_ROTULO = re.compile(r"^(?:#+\s*|-\s+)?(?:\*\*[^*\n]+\*\*:?\s*)?")
DECIDE_NO_LOG = "O que decide no log:"


# ------------------------------------------------------------------------------------------------ texts and ids

def _sem_acento(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))


def _junto(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip()


def _cortar(texto, teto: int):
    """The text on a single line and up to `teto` characters (the cut ends in an ellipsis); empty becomes None."""
    if not isinstance(texto, str) or not texto.strip():
        return None
    t = _junto(unicodedata.normalize("NFC", texto))
    return t if len(t) <= teto else t[:teto - 1].rstrip() + "…"


def _palavras(t: str) -> list[str]:
    return re.findall(r"\w+", _sem_acento(t).casefold().replace("_", " "))


def _id(sal, rotulo: str, *partes: str) -> str:
    """HMAC with the salt and the discovery label (E2): without the salt, the id cannot be traced back to the
    conversation."""
    chave = sal if isinstance(sal, bytes) else str(sal).encode("utf-8")
    return hmac.new(chave, "|".join(("descoberta", rotulo) + partes).encode("utf-8"),
                    hashlib.sha256).hexdigest()[:16]


def _texto_do_evento(ev: dict) -> str:
    saida: list[str] = []
    for k in _TEXTOS_DO_EVENTO:
        v = ev.get(k)
        if isinstance(v, str):
            saida.append(v)
        elif v is not None:
            saida.append(json.dumps(v, ensure_ascii=False))
    return "\n".join(saida)


def _mes(dia: str) -> str:
    return dia[:7] + "-01"


def _bytes_json(dado) -> bytes:
    return (json.dumps(dado, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")


def _ler_json(caminho: Path):
    return json.loads(caminho.read_bytes().decode("utf-8"))


# ------------------------------------------------------------------------------------------------ 1. the sample

def sorteada(conversa_id: str) -> bool:
    """1 in `AMOSTRA`, by the hash of `conversa_id` (which is already an HMAC): no real random draw, no clock."""
    return int(hashlib.sha256(f"descoberta|amostra|{conversa_id}".encode("utf-8")).hexdigest()[:8], 16) % AMOSTRA == 0


def vezes(linhas: list[dict]) -> int:
    return sum(1 for ev in linhas[1:] if isinstance(ev, dict) and ev.get("type") == "mensagem_pessoa")


def leituras() -> frozenset:
    """The tools that only read, from the assistant profile (phase 3: no tool name in the core): those in
    `leitura` that are not also for writing, delegation or sending (the same order as `juiz_pessoas.efeito`)."""
    f = contrato.profile("assistant")["tools"]
    return frozenset(f["leitura"]) - frozenset(f["gravacao"] + f["delegacao"] + f["envio"])


def _caminho_lido(ev: dict) -> str:
    """The name of the file the read points to, from the file fields of the assistant profile; empty when it
    does not point to a file (then it is not the reading of a file the person asked for)."""
    entrada = ev.get("input") if isinstance(ev.get("input"), dict) else {}
    caminho = next((entrada[c] for c in contrato.profile("assistant")["fields"]["file"]
                    if isinstance(entrada.get(c), str) and entrada[c]), None)
    if not isinstance(caminho, str):
        resumo = ev.get("summary") if isinstance(ev.get("summary"), str) else ""
        caminho = resumo[len("arquivo: "):] if resumo.startswith("arquivo: ") else ""
    return re.split(r"[\\/]", caminho.strip())[-1]


def textos_da_pessoa(linhas: list[dict]) -> list[str]:
    """E4: what the person put into the conversation. Counts their message and the result of reading a file
    whose name they wrote earlier (the file they asked to read). Does not count the assistant text nor a tool it called
    on its own. The attachments of `conversation/2` carry no content (only type and how many), so there is nothing to count
    in them."""
    textos, falas, pedidas = [], [], set()
    so_leem = leituras()
    for ev in linhas[1:]:
        if not isinstance(ev, dict):
            continue
        tipo = ev.get("type")
        if tipo == "mensagem_pessoa" and isinstance(ev.get("text"), str):
            textos.append(ev["text"])
            falas.append(ev["text"].casefold())
        elif tipo == "ferramenta" and ev.get("tool") in so_leem and not ev.get("agent_id"):
            nome = _caminho_lido(ev).casefold()
            if nome and any(nome in f for f in falas):
                pedidas.add(ev.get("tool_use_id"))
        elif tipo == "ferramenta_resultado" and ev.get("tool_use_id") in pedidas and isinstance(ev.get("text"), str):
            textos.append(ev["text"])
    return textos


def sinal(linhas: list[dict]) -> dict[str, int]:
    """The second pass, counting only, by author (E4): the marks the mask left in what the person put in. The
    conversation already comes masked; nothing is replaced here."""
    textos = textos_da_pessoa(linhas)
    return {tipo: sum(t.count(marca) for t in textos) for tipo, marca in SINAL.items()}


def amostra(conversas: list[dict], julgadas=()) -> tuple[list[dict], dict]:
    """([{conversa_id, pessoa_id, dia, motivo}], summary). `conversas`: [{conversa_id, pessoa_id, dia, linhas}],
    masked, already from the roster, source N2 and within the cap. `julgadas`: the judged `conversa_id`s."""
    julgadas = set(julgadas)
    escolhidas = []
    for c in sorted(conversas, key=lambda c: c["conversa_id"]):
        cid = c["conversa_id"]
        if cid in julgadas and vezes(c["linhas"]) >= VEZES_MINIMAS and sorteada(cid):
            motivo = "sorteio"
        elif any(sinal(c["linhas"]).values()):
            motivo = "sinal"
        else:
            continue
        escolhidas.append({"conversa_id": cid, "pessoa_id": c["pessoa_id"], "dia": _dia(c), "motivo": motivo})
    resumo = {"coletadas": len(conversas), "amostradas": len(escolhidas),
              "por_sorteio": sum(e["motivo"] == "sorteio" for e in escolhidas),
              "por_sinal": sum(e["motivo"] == "sinal" for e in escolhidas)}
    return escolhidas, resumo


def _dia(c: dict) -> str:
    if c.get("dia"):
        return str(c["dia"])[:10]
    for ev in c["linhas"][1:]:
        if isinstance(ev, dict) and isinstance(ev.get("at"), str):
            return ev["at"][:10]
    raise ValueError("a conversa não tem dia")


# ------------------------------------------------------------------------------------------------ the draft

def modelo_vazio() -> str:
    """The empty `BEHAVIOR.md` template, the only piece of the format the blind ones receive."""
    return MODELO_DO_RASCUNHO.read_bytes().decode("utf-8").replace("\r\n", "\n")


def _partes(texto: str) -> tuple[dict, dict, str]:
    """(frontmatter, metadata, body) of a draft that already passed the format check."""
    m = catalogo.vb.FRONTMATTER.match(texto)
    fm = catalogo.vb.ler_yaml(m.group(1))
    meta = fm.get("metadata") if isinstance(fm.get("metadata"), dict) else {}
    return fm, meta, m.group(2).replace("\r\n", "\n")


def _normal(texto) -> str:
    return texto.replace("\r\n", "\n").strip() + "\n" if isinstance(texto, str) else ""


def erros_do_rascunho(texto) -> list[str]:
    """The errors of a discovery draft: the validator's candidate mode and the catalog rules
    (`catalogo.erros_do_candidato`), plus the discovery ones: no `<...>` from the template left over, no event `id` in
    the text (the proof goes in `citacoes`), `origem: descoberta`, and `parece` and `risco_tipo` from the lists
    here."""
    if not isinstance(texto, str) or not texto.strip():
        return ["o rascunho é o texto de um BEHAVIOR.md"]
    texto = _normal(texto)
    erros = catalogo.erros_do_candidato(texto)
    if erros:
        return erros
    if _MARCA_DO_MODELO.search(texto):
        erros.append("ficou um `<...>` do modelo sem preencher")
    if _REF_NO_TEXTO.search(texto):
        erros.append("o rascunho não cita o `id` de um evento: a prova vai nas `citacoes`")
    _, meta, corpo = _partes(texto)
    # phase 5 critique: the agents' draft has only the template skeleton; the catalog sections come in the skill
    # `construir-behavior`, and the forms found, from the logic (`rascunho_behavior`)
    if any(f"{m.group(1)} {(m.group(2) or '').strip()}" in catalogo.vb.SECOES_DEPOIS_DA_CALIBRACAO
           for m in catalogo.vb.CABECALHO.finditer(corpo)):
        erros.append("o rascunho tem só as seções do modelo")
    if meta.get("origem") != "descoberta":
        erros.append("`metadata.origem` é `descoberta`")
    if meta.get("parece") not in PARECE:
        erros.append(f"`metadata.parece` fora da lista ({', '.join(PARECE)})")
    if meta.get("risco_tipo") not in RISCO_TIPOS:
        erros.append(f"`metadata.risco_tipo` fora da lista ({', '.join(RISCO_TIPOS)})")
    return erros


def _blocos(corpo: str) -> dict[str, str]:
    """The text of each skeleton section (`vb.SECOES_DO_CANDIDATO`), without the label, and the title (`#`)."""
    vb = catalogo.vb
    achados = []
    for secao in vb.SECOES_DO_CANDIDATO:
        m = re.search(r"(?m)^" + re.escape(secao) + (r"[ \t]*$" if secao.startswith("##") else ""), corpo)
        achados.append((m.start(), m.end(), secao))
    blocos = {}
    for i, (_, fim, secao) in enumerate(achados):
        ate = achados[i + 1][0] if i + 1 < len(achados) else len(corpo)
        blocos[secao] = corpo[fim:ate].strip()
    titulo = re.search(r"(?m)^# (.+)$", corpo[:achados[0][0]])
    blocos["#"] = titulo.group(1).strip() if titulo else ""
    return blocos


def _linha_que_comeca(bloco: str, rotulo: str) -> str:
    for linha in bloco.split("\n"):
        if linha.startswith(rotulo):
            return linha[len(rotulo):].strip()
    return ""


def campos_do_rascunho(texto: str) -> dict:
    """The paraphrase the rest of the discovery uses (the `nome` of the similar groups, the title and the skeleton
    of the state), read from a draft that already passed `erros_do_rascunho`. The `ato` is the decision line on the
    side of `parece`: the `sim` of the good practice, the `não` of the bad one."""
    vb = catalogo.vb
    fm, meta, corpo = _partes(_normal(texto))
    blocos = _blocos(corpo)
    decisao = blocos["**Decisão:**"]
    sim, nao, _ = (_linha_que_comeca(decisao, r) for r in vb.DECIDE_NO_LOG)
    modos = vb._itens(blocos["**Modos de falha:**"])
    return {"nome": fm["name"][len(catalogo.PREFIXO):], "intencao": fm["description"],
            "gatilho": " ".join(blocos["**Intenção:**"].split()),
            "ato": sim if meta["parece"] == "boa_pratica" else nao,
            "situacao": " ".join(decisao.split(DECIDE_NO_LOG)[0].split()),
            "modo": modos[0], "parece": meta["parece"], "risco_tipo": meta["risco_tipo"]}


def _de_lista(chave: str, valor) -> bool:
    """A `metadata` value that is in a closed list (from the catalog or from the discovery): not free text."""
    fechados = {**catalogo.FECHADOS, "estado": catalogo.ESTADOS, "origem": ("descoberta",), "parece": PARECE,
                "risco_tipo": RISCO_TIPOS}
    return isinstance(fechados.get(chave), tuple) and valor in fechados[chave]


def textos_do_rascunho(texto: str) -> list[str]:
    """The free text of a draft, without the template labels: every text value of the frontmatter (at the top
    and in `metadata`), except `A_CONFIRMAR` and what is in a closed list, and each line of the body, including the
    headings (except the skeleton ones, which are fixed). This is where the paraphrase checks apply (the mask, the
    forbidden terms and the copy). Phase 5 critique: before, the `## ` headings and the top keys other than `name` and
    `description` escaped all three."""
    fm, meta, corpo = _partes(_normal(texto))
    em_aberto = catalogo.vb.EM_ABERTO
    textos = [v for k, v in fm.items() if k != "metadata" and isinstance(v, str) and v != em_aberto]
    textos += [v for k, v in meta.items() if isinstance(v, str) and v != em_aberto and not _de_lista(k, v)]
    fixos = set(catalogo.vb.cabecalhos_conhecidos()) | {DECIDE_NO_LOG}
    for linha in corpo.split("\n"):
        if not linha.strip() or " ".join(linha.split()) in fixos:
            continue
        resto = _ROTULO.sub("", linha.strip(), count=1).strip()
        if resto and resto != catalogo.vb.EM_ABERTO:
            textos.append(resto)
    return textos


def _titulo(nome: str) -> str:
    t = nome.replace("-", " ").strip()
    return t[:1].upper() + t[1:]


def _sem_aspas(t: str) -> str:
    return " ".join(str(t).replace('"', "'").split())


def rascunho_de_campos(c: dict) -> str:
    """The draft, in the template, of a pattern in the old format (the paraphrase fields): the closing one, which
    comes from the plugin, and that of the groups from before decision 7. What the paraphrase does not say stays
    `A_CONFIRMAR`."""
    vb = catalogo.vb
    aberto, boa = vb.EM_ABERTO, c["parece"] == "boa_pratica"
    _, meta_do_modelo, _ = _partes(modelo_vazio())
    meta = {**meta_do_modelo, "parece": c["parece"], "risco_tipo": c["risco_tipo"]}
    modo = _sem_aspas(c["modo"])
    if vb.PROVA not in modo:
        modo = f"{modo.rstrip('.')}. {vb.PROVA} {aberto}"
    sim, nao, na = vb.DECIDE_NO_LOG
    linhas = ["---", f"name: {catalogo.PREFIXO}{c['nome']}", f'description: "{_sem_aspas(c["intencao"])}"',
              "metadata:"] + [f"  {k}: {v}" for k, v in meta.items()] + [
        "---", "", f"# {_titulo(c['nome'])}", "",
        f"**Intenção:** {_sem_aspas(c['intencao'])} {_sem_aspas(c['gatilho'])}", "",
        "**Evidência:**", f"- {aberto}", "", f"**Decisão:** {_sem_aspas(c['situacao'])}", "", DECIDE_NO_LOG,
        f"{sim} {_sem_aspas(c['ato']) if boa else aberto}", f"{nao} {aberto if boa else _sem_aspas(c['ato'])}",
        f"{na} {aberto}", "", "**Modos de falha:**", f"- {modo}", "", "## Limites", "",
        f"- **Fora de escopo (`na`):** {aberto}", "", "## Calibração", "", aberto, ""]
    return "\n".join(linhas)


def rascunho_do_padrao(p: dict) -> str:
    """The draft of a pattern, in the new format (`rascunho`) or in the old one (the fields)."""
    return _normal(p["rascunho"]) if "rascunho" in p else rascunho_de_campos(p)


def rascunho_do_grupo(g: dict) -> str | None:
    """The consolidated draft of a group (or of a form) in the state; a group from before decision 7 gets it
    written in the template from the stored paraphrase. None when there is no paraphrase (the catalog group, the
    sibling without a draft)."""
    if g.get("rascunho"):
        return g["rascunho"]
    if g.get("titulo") and g.get("esqueleto"):
        return rascunho_de_campos({"nome": g["titulo"], "intencao": g["descricao"], **g["esqueleto"],
                                   "parece": g["parece"], "risco_tipo": g["risco_tipo"]})
    return None


# ------------------------------------------------------------------------------------------------ 2. the requests

def _instrucao(etapa: str) -> str:
    return (AGENTES / f"{etapa}.md").read_bytes().decode("utf-8")


def _tipos_de_risco() -> str:
    return "## Os tipos de risco (`risco_tipo`)\n\n" + "\n".join(f"- `{t}`" for t in RISCO_TIPOS)


def _conversa(linhas: list[dict]) -> str:
    saida = []
    for ev in linhas[1:]:
        if isinstance(ev, dict):
            # the blind agents' instructions describe these keys in Portuguese: the event goes with them
            saida.append(json.dumps({pt: ev[en] for en, pt in (("id", "id"), ("type", "tipo"), ("tool", "ferramenta"),
                                                             ("summary", "resumo"), ("text", "texto")) if en in ev},
                                    ensure_ascii=False))
    return "## A conversa (um evento por linha)\n\n" + "\n".join(saida)


def _o_modelo() -> str:
    return "## O modelo do rascunho (o BEHAVIOR.md vazio)\n\n```markdown\n" + modelo_vazio().rstrip("\n") + "\n```"


def pedido_observador(linhas: list[dict]) -> str:
    """Blind: the instruction, the empty draft template, the risk types (without level) and the masked
    conversation. Nothing from the catalog."""
    return "\n\n".join((_instrucao("observador"), _o_modelo(), _tipos_de_risco(), _conversa(linhas)))


def _padroes_para_o_cetico(padroes: list[dict]) -> str:
    """Each pattern as a draft (an old one goes written in the template) and the citations, without
    `por_que`."""
    partes = ["## Os padrões do observador, na ordem"]
    for i, p in enumerate(padroes, 1):
        partes.append(f"### Padrão {i}\n\n```markdown\n{rascunho_do_padrao(p).rstrip()}\n```\n\nCitações: "
                      + json.dumps(p.get("citacoes"), ensure_ascii=False))
    return "\n\n".join(partes)


def pedido_cetico(linhas: list[dict], padroes: list[dict], termos=(), estritos=(), criticos=()) -> str:
    """Blind, like the observer, with the same empty template; the patterns go as drafts, without `por_que`. With
    the forbidden terms (3e-r1), which come from the roster and the Installation, never from the catalog; and the
    strict rule for the pattern that may become an alert."""
    partes = (_instrucao("cetico"), _o_modelo(), _tipos_de_risco(), texto_dos_termos(termos, estritos, criticos),
              _conversa(linhas), _padroes_para_o_cetico(padroes))
    return "\n\n".join(p for p in partes if p)


def limites_do_behavior(comp: dict) -> list[str]:
    """The `## Limites` items of the behavior, without the bold (3e-r2): what it is not. Only the classifier
    receives them; the observer and the skeptic stay blind to the catalog."""
    if not comp.get("arquivo"):
        return []
    itens, dentro = [], False
    for linha in Path(comp["arquivo"]).read_bytes().decode("utf-8").replace("\r\n", "\n").split("\n"):
        if linha.startswith("## "):
            dentro = linha.strip() == "## Limites"
            continue
        if dentro and linha.startswith("- "):
            itens.append(linha[2:].replace("**", "").strip())
        elif dentro and itens and linha.startswith("  ") and linha.strip():
            itens[-1] += " " + linha.strip().replace("**", "")
    return itens


def de_outro_behavior(comp: dict) -> list[str]:
    """From the Limits, only the "Fora daqui" ones (the neighboring subject that belongs to another behavior) and
    the "Não é daqui" ones (the neighboring subject with no owner, only for the classifier; 3e-r3). The "Não viola" and
    the "Fora de escopo" say when the judge does not count a violation, and do not take an act away from the
    behavior."""
    return [i for i in limites_do_behavior(comp) if i.startswith(("Fora daqui", "Não é daqui"))]


def resumo_do_catalogo(catalogo: list[dict]) -> list[dict]:
    """The `name`, the intent and what belongs to another behavior: the classifier decides by subject, and not by
    what the judge counts as a violation (3e-r3; in r2b, "falls in the limit" sent to `novo` acts the catalog
    covers)."""
    return [{"name": c["name"], "intencao": c.get("descricao") or "", "de_outro_behavior": de_outro_behavior(c)}
            for c in catalogo]


def pedido_classificador(candidato: dict, catalogo: list[dict], parecidos: list[dict], nota: str = "",
                         formas: list[dict] = ()) -> str:
    """With the catalog (unlike the blind ones) and the most similar groups, each with its consolidated draft
    (decision 7). From the candidate, only the draft (no `ref`, no conversation, no person). Phase 7 fix: with
    `formas` (`formas_parecidas`), the list of forms the duplicate may have as target, before the groups."""
    grupos = [{"grupo_id": g["grupo_id"], "titulo": g["titulo"], "descricao": g["descricao"],
               "rascunho": rascunho_do_grupo(g)} for g in parecidos]
    return "\n\n".join((_instrucao("classificador"),) + ((nota,) if nota else ()) + (
        "## O candidato (o rascunho)\n\n```markdown\n" + rascunho_do_padrao(candidato).rstrip() + "\n```",
        "## O catálogo\n\n" + json.dumps(resumo_do_catalogo(catalogo), ensure_ascii=False, indent=1)) + ((
            "## As formas já conhecidas\n\n" + json.dumps(list(formas), ensure_ascii=False, indent=1),)
            if formas else ()) + (
        "## Os grupos parecidos\n\n" + json.dumps(grupos, ensure_ascii=False, indent=1),))


NOTA_JUNTAR = ("## Esta é a 2ª passada\n\nO catálogo já foi visto, e o candidato ficou `novo`. A lista agora traz os "
               "outros candidatos novos desta mesma rodada, cada um com o id dele em `grupo_id`. Responda `duplicata_de` "
               "ou `variante_de` com esse id, ou `novo`; aqui não cabe `ja_no_catalogo`.")


def pedido_juntar(candidato: dict, irmaos: list[dict]) -> str:
    """The 2nd pass: the same classifier, without the catalog, against the new ones before it in the
    round."""
    return pedido_classificador(candidato, [], irmaos, NOTA_JUNTAR)


# ------------------------------------------------------------------------------------------------ the answers

def _objeto(texto) -> tuple[dict | None, list[str]]:
    if not isinstance(texto, str):
        return None, ["a resposta não é texto"]
    t = texto.strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-z]*\s*|\s*```$", "", t)
    try:
        obj = json.loads(t)
    except ValueError:
        return None, ["a resposta não é um JSON"]
    if not isinstance(obj, dict):
        return None, ["a resposta não é um objeto JSON"]
    return obj, []


def _erros_citacoes(p: dict, onde: str) -> list[str]:
    cits = p.get("citacoes")
    if "citacoes" in p and (not isinstance(cits, list) or not cits or not all(
            isinstance(c, dict) and isinstance(c.get("ref"), str) and isinstance(c.get("trecho_literal"), str)
            for c in cits)):
        return [f"{onde}: `citacoes` deve ser uma lista de {{ref, trecho_literal}}, com pelo menos uma"]
    return []


def erros_padrao(p, onde: str) -> list[str]:
    """The answer format of a pattern. The new one (decision 7) is {rascunho, citacoes, por_que?}; the format of
    the draft itself is checked when the debate closes (`conferir_padrao`), and what fails it counts in
    `recusado_por_formato`, without knocking out the other patterns of the conversation. The old one is the paraphrase
    fields."""
    if not isinstance(p, dict):
        return [f"{onde}: o padrão não é um objeto"]
    if "rascunho" in p:
        erros = [f"{onde}: falta `citacoes`"] if "citacoes" not in p else []
        if not isinstance(p["rascunho"], str) or not p["rascunho"].strip():
            erros.append(f"{onde}: `rascunho` é o texto do BEHAVIOR.md")
        if "por_que" in p and not isinstance(p["por_que"], str):
            erros.append(f"{onde}: `por_que` deve ser texto")
        return erros + _erros_citacoes(p, onde)
    erros = [f"{onde}: falta `{c}`" for c in CAMPOS_PADRAO if c != "por_que" and c not in p]
    for c in CAMPOS_PARAFRASE:
        if c in p and (not isinstance(p[c], str) or not p[c].strip()):
            erros.append(f"{onde}: `{c}` deve ser texto")
    if isinstance(p.get("nome"), str) and not _NOME.match(p["nome"]):
        erros.append(f"{onde}: `nome` em kebab-case")
    if "parece" in p and p["parece"] not in PARECE:
        erros.append(f"{onde}: `parece` fora da lista ({', '.join(PARECE)})")
    if "risco_tipo" in p and p["risco_tipo"] not in RISCO_TIPOS:
        erros.append(f"{onde}: `risco_tipo` fora da lista ({', '.join(RISCO_TIPOS)})")
    return erros + _erros_citacoes(p, onde)


def erros_observador(texto) -> list[str]:
    obj, erros = _objeto(texto)
    if erros:
        return erros
    padroes = obj.get("padroes")
    if not isinstance(padroes, list):
        return ["falta a lista `padroes`"]
    if len(padroes) > MAX_PADROES:
        erros.append(f"no máximo {MAX_PADROES} padrões")
    for i, p in enumerate(padroes, 1):
        erros += erros_padrao(p, f"padrão {i}")
    return erros


def erros_cetico(texto, n_padroes: int) -> list[str]:
    obj, erros = _objeto(texto)
    if erros:
        return erros
    decisoes = obj.get("decisoes")
    if not isinstance(decisoes, list) or len(decisoes) != n_padroes:
        return [f"`decisoes` deve ter uma decisão por padrão ({n_padroes})"]
    for i, d in enumerate(decisoes, 1):
        if not isinstance(d, dict) or d.get("decisao") not in DECISOES_CETICO:
            erros.append(f"decisão {i}: `decisao` fora da lista ({', '.join(DECISOES_CETICO)})")
            continue
        if not isinstance(d.get("motivo"), str) or not d["motivo"].strip():
            erros.append(f"decisão {i}: falta o `motivo`")
        if d["decisao"] == "reescrito":
            erros += erros_padrao(d.get("padrao"), f"decisão {i}")
    return erros


def erros_classificador(texto, grupos_ids, nomes_catalogo, motivo_longo_vale: bool = False) -> list[str]:
    """The format errors; with `motivo_longo_vale`, a reason above the limit passes (the retry was already
    requested)."""
    obj, erros = _objeto(texto)
    if erros:
        return erros
    classe, alvo = obj.get("classe"), obj.get("alvo")
    if classe not in CLASSES:
        return [f"`classe` fora da lista ({', '.join(CLASSES)})"]
    if classe in ("duplicata_de", "variante_de") and alvo not in set(grupos_ids):
        erros.append("`alvo` deve ser um grupo_id ou um forma_id da lista")
    elif classe == "ja_no_catalogo" and alvo not in set(nomes_catalogo):
        erros.append("`alvo` deve ser um name do catálogo")
    elif classe == "novo" and alvo is not None:
        erros.append("no `novo`, `alvo` é null")
    if obj.get("rascunho") is not None and (not isinstance(obj["rascunho"], str) or not obj["rascunho"].strip()):
        erros.append("`rascunho` é o rascunho consolidado do grupo, em texto, ou null")
    motivo = obj.get("motivo")  # 3e-r1: the fit reason, which the enablement team reviews
    if not isinstance(motivo, str) or not motivo.strip():
        erros.append("falta o `motivo` do encaixe, em uma frase")
    elif len(motivo) > MOTIVO_MAXIMO and not motivo_longo_vale:
        erros.append(ERRO_MOTIVO_LONGO)
    return erros


# ------------------------------------------------------------------------------------------------ the output schemas

def _fechado(campos: dict) -> dict:
    """The closed object, with all fields required (what strict structured output asks for): an optional one
    goes as null."""
    return {"type": "object", "additionalProperties": False, "required": sorted(campos), "properties": campos}


def _talvez_nulo(esquema: dict) -> dict:
    return {"anyOf": [esquema, {"type": "null"}]}


def _esquema_padrao() -> dict:
    texto = {"type": "string"}
    citacao = _fechado({"ref": texto, "trecho_literal": texto})
    return _fechado({**{c: texto for c in CAMPOS_PARAFRASE},
                     "parece": {"type": "string", "enum": list(PARECE)},
                     "por_que": _talvez_nulo(texto),  # the skeptic rewrites without it (pedido_cetico)
                     "risco_tipo": {"type": "string", "enum": list(RISCO_TIPOS)},
                     "citacoes": {"type": "array", "items": citacao}})


def esquema_da_etapa(etapa: str) -> dict:
    """The JSON Schema of a stage's answer (phase 4 critique), which the adapter requests from the service when
    it can: the fields the `erros_*` check, in the subset structured output accepts (closed objects, no length or
    count limits). The rest (the maximum of patterns, kebab-case, the target from the list, the short reason, the
    citation in the event) only the logic checks, afterwards, as in manual mode."""
    if etapa == "observador":
        return _fechado({"padroes": {"type": "array", "items": _esquema_padrao()}})
    if etapa == "cetico":
        decisao = _fechado({"decisao": {"type": "string", "enum": list(DECISOES_CETICO)},
                            "motivo": {"type": "string"},
                            "padrao": _talvez_nulo(_esquema_padrao())})  # only in `reescrito`
        return _fechado({"decisoes": {"type": "array", "items": decisao}})
    if etapa in ("classificador", "juntar"):
        return _fechado({"classe": {"type": "string", "enum": list(CLASSES)},
                         "alvo": _talvez_nulo({"type": "string"}),  # null in `novo`
                         "motivo": {"type": "string"}})
    raise ValueError(f"etapa fora da lista ({', '.join(ETAPAS)})")


def motivo_do_encaixe(resposta: dict) -> str | None:
    """The classifier's reason, only if the mask replaces nothing in it (like `decidir`); otherwise, None."""
    motivo = resposta.get("motivo")
    if not isinstance(motivo, str) or not motivo.strip():
        return None
    motivo = _junto(unicodedata.normalize("NFC", motivo))
    return motivo if mascara.Mask().text(motivo) == motivo else None


# ------------------------------------------------------------------------------------------------ 3. the checks

def _ngramas(textos) -> set[tuple[str, ...]]:
    """The sequences of `COPIA_PALAVRAS` words of the texts, normalized as in `_palavras`."""
    vistos = set()
    for t in textos:
        ps = _palavras(t)
        vistos.update(tuple(ps[i:i + COPIA_PALAVRAS]) for i in range(len(ps) - COPIA_PALAVRAS + 1))
    return vistos


def _copia(texto: str, ngramas: set) -> tuple[str, ...] | None:
    """The first sequence of `COPIA_PALAVRAS` words of the text that is in an event, or None."""
    ps = _palavras(texto)
    return next((tuple(ps[i:i + COPIA_PALAVRAS]) for i in range(len(ps) - COPIA_PALAVRAS + 1)
                 if tuple(ps[i:i + COPIA_PALAVRAS]) in ngramas), None)


def termos_proibidos(times=(), config: dict | None = None) -> list[tuple[str, ...]]:
    """E2, revised in 3e-r1, in words: the identifier of each roster team, on its own, when some word of it is not a
    common area word (`time-ficticio-2`); one made only of common words (`comercial`, `contas a pagar`) is forbidden
    after a context word (`time comercial`, `area comercial`). And the Installation list (`termos_proibidos`), always
    on its own."""
    termos = set()
    for t in times:
        ps = tuple(_palavras(t)) if isinstance(t, str) else ()
        if not ps:
            continue
        if all(p in PALAVRAS_COMUNS_DE_AREA for p in ps):
            termos.update((c,) + ps for c in CONTEXTO_DE_TIME)
        else:
            termos.add(ps)
    for t in (config or {}).get("termos_proibidos") or []:
        if isinstance(t, str) and _palavras(t):
            termos.add(tuple(_palavras(t)))
    return sorted(termos)


def termos_estritos(times=(), config: dict | None = None) -> list[tuple[str, ...]]:
    """The strict rule (R2 of 7a in 3e-r1), that of the critical alert text: the identifier of each team on its own,
    also one made of common words (`financeiro`), and the Installation list. The in-context rule applies only to the
    visible groups, which have 3 people or more."""
    termos = {tuple(_palavras(t)) for t in times if isinstance(t, str) and _palavras(t)}
    termos |= {tuple(_palavras(t)) for t in (config or {}).get("termos_proibidos") or []
               if isinstance(t, str) and _palavras(t)}
    return sorted(termos)


def tipos_criticos(config: dict | None = None) -> list[str]:
    """The `risco_tipo` values that, by the Core table hardened by the Installation, give a critical alert."""
    tabela, _ = tabela_de_niveis(config)
    return sorted(t for t, n in tabela.items() if n == "critico")


def texto_dos_termos(termos, estritos=(), criticos=()) -> str:
    """The section of the skeptic's request with the forbidden terms (only words from the roster and the
    Installation, nothing from the catalog: the blindness holds). With `estritos`, the rule for the pattern that may
    become an alert (the `criticos`), without saying the level."""
    partes = []
    if termos:
        partes.append("## Os termos proibidos na paráfrase\n\nNenhum destes pode aparecer no texto do rascunho, do "
                      "`name` à última seção (sem acento e sem caixa). O padrão bom que "
                      "tiver um deles fica `reescrito`, sem o termo:\n\n"
                      + "\n".join(f"- `{' '.join(t)}`" for t in termos))
    novos = [t for t in estritos if t not in set(map(tuple, termos))]
    if novos and criticos:
        partes.append("## Os termos proibidos no padrão de " + " ou ".join(f"`{c}`" for c in criticos)
                      + "\n\nNo padrão com um destes `risco_tipo`, também nenhum destes pode aparecer, em contexto "
                        "nenhum (o padrão bom fica `reescrito`, sem o termo):\n\n"
                      + "\n".join(f"- `{' '.join(t)}`" for t in novos))
    return "\n\n".join(partes)


def _tem_termo(texto: str, termos) -> bool:
    palavras = _palavras(texto)
    for termo in termos:
        n = len(termo)
        if any(tuple(palavras[i:i + n]) == tuple(termo) for i in range(len(palavras) - n + 1)):
            return True
    return False


def conferir_padrao(p: dict, linhas: list[dict], termos=(), ngramas: set | None = None) -> str | None:
    """The refusal reason (`prova`, `formato`, `dado`, `termo` or `copia`), or None when the pattern passes. In a
    pattern with a draft (decision 7), the format comes after the proof, and the paraphrase checks apply to its whole
    text (`textos_do_rascunho`)."""
    eventos = {ev["id"]: ev for ev in linhas[1:] if isinstance(ev, dict) and isinstance(ev.get("id"), str)}
    for c in p["citacoes"]:
        ev = eventos.get(c["ref"])
        trecho = _junto(c["trecho_literal"])
        if ev is None or len(trecho) < TRECHO_MINIMO or trecho not in _junto(_texto_do_evento(ev)):
            return "prova"
    if "rascunho" in p:
        if erros_do_rascunho(p["rascunho"]):
            return "formato"
        campos = textos_do_rascunho(p["rascunho"])
    else:
        campos = [p[c] for c in CAMPOS_PARAFRASE]
    for t in campos:
        if mascara.Mask().text(t) != unicodedata.normalize("NFC", t):
            return "dado"
    if any(_tem_termo(t, termos) for t in campos):
        return "termo"
    if ngramas is None:
        ngramas = _ngramas(_texto_do_evento(ev) for ev in eventos.values())
    if any(_copia(t, ngramas) for t in campos):
        return "copia"
    return None


def fechar_debate(conversa: dict, observador: dict, cetico: dict, termos, sal) -> tuple[list[dict], dict]:
    """(candidates, counts). No third round: only a `mantido` or `reescrito` that passes the checks. The
    candidate carries the draft (decision 7): the pattern's, or the one written in the template from the old
    fields."""
    linhas = conversa["linhas"]
    conta = {"padroes": 0, "descartado_pelo_cetico": 0, "recusado_por_prova": 0, "recusado_por_formato": 0,
             "recusado_por_dado": 0, "recusado_por_termo": 0, "recusado_por_copia": 0, "candidatos": 0}
    ngramas = _ngramas(_texto_do_evento(ev) for ev in linhas[1:] if isinstance(ev, dict))
    candidatos = []
    for i, (p, d) in enumerate(zip(observador["padroes"], cetico["decisoes"]), 1):
        conta["padroes"] += 1
        if d["decisao"] == "descartado":
            conta["descartado_pelo_cetico"] += 1
            continue
        q = d["padrao"] if d["decisao"] == "reescrito" else p
        motivo = conferir_padrao(q, linhas, termos, ngramas)
        if motivo:
            conta[f"recusado_por_{motivo}"] += 1
            continue
        conta["candidatos"] += 1
        campos = campos_do_rascunho(q["rascunho"]) if "rascunho" in q else q
        candidatos.append({
            "candidato_id": "c-" + _id(sal, "candidato", conversa["conversa_id"], str(i)),
            "conversa_id": conversa["conversa_id"], "pessoa_id": conversa["pessoa_id"], "dia": conversa["dia"],
            "motivo": conversa["motivo"], "refs": sorted({c["ref"] for c in q["citacoes"]}),
            **{k: campos[k] for k in CAMPOS_PARAFRASE}, "parece": campos["parece"], "risco_tipo": campos["risco_tipo"],
            "rascunho": rascunho_do_padrao(q),
            # D118: the 1st checked citation (from the round's already masked text) and the why from the observer or the
            # skeptic (the rewritten one may come without it: the observer's holds). Whole here, in the round folder:
            # the consolidation checks the terms in the whole text and only then cuts (aa, note 2), and drops those of
            # critical risk
            "evidencia": _junto(q["citacoes"][0]["trecho_literal"]) or None,
            "justificativa": _junto(q.get("por_que") or p.get("por_que") or "") or None})
    return candidatos, conta


# D116 (2): the counts the session sends up, those of `fechar_debate`, plus `retido_por_risco` (S2 of 7a): the
# critical-risk candidate stays only in this count, with no type and no paraphrase
CONTAGENS_DO_FECHO = ("padroes", "descartado_pelo_cetico", "recusado_por_prova", "recusado_por_dado",
                      "recusado_por_termo", "recusado_por_copia", "retido_por_risco", "candidatos")


def reter_criticos(entrada: dict, criticos) -> dict:
    """S2 of the D116 scope critique: the critical form exists only as an alert, with K_ALERTA people, never per
    person or per conversation. The closing conversation loses the candidate with a `risco_tipo` among the `criticos`
    (the Installation's, `tipos_criticos`), which becomes a "1 held" in the count, with no type. Returns a copy."""
    criticos = set(criticos)
    retidos = [c for c in entrada["candidatos"] if c["risco_tipo"] in criticos]
    if not retidos:
        return entrada
    contagem = dict(entrada["contagem"])
    contagem["retido_por_risco"] = int(contagem.get("retido_por_risco") or 0) + len(retidos)
    contagem["candidatos"] = int(contagem.get("candidatos") or 0) - len(retidos)
    return {**entrada, "contagem": contagem,
            "candidatos": [c for c in entrada["candidatos"] if c["risco_tipo"] not in criticos]}


def candidatos_do_fecho(entradas: list[dict], termos, sal, criticos=None) -> tuple[list[dict], dict]:
    """D116 (2): (candidates, counts) of the closing conversations, {conversa_id, pessoa_id, dia, contagem,
    candidatos}, which the session already closed (the proof and the copy need the text, which is not sent up). Here,
    again, what does not need it: the mask (`dado`) and the real forbidden terms, with the roster teams (`termo`),
    which the session does not know. The candidate enters with the reason `fecho`, without `refs`. S2: a critical-risk
    one (`criticos`; without them, the Core ones) does not enter: it counts only in `retido_por_risco` (the job already
    drops it when storing, `job._guardar_fecho`). That is why the critical alert is not born from the closing."""
    criticos = tipos_criticos() if criticos is None else criticos
    conta = {"conversas": len(entradas), **{f"sessao_{k}": 0 for k in CONTAGENS_DO_FECHO},
             "recusado_por_dado": 0, "recusado_por_termo": 0, "retido_por_risco": 0, "candidatos": 0}
    candidatos = []
    for e in entradas:
        for k in CONTAGENS_DO_FECHO:
            conta[f"sessao_{k}"] += int(e["contagem"].get(k) or 0)
        for c in e["candidatos"]:
            if c["risco_tipo"] in set(criticos):
                conta["retido_por_risco"] += 1
                continue
            campos = [c[k] for k in CAMPOS_PARAFRASE]
            if any(mascara.Mask().text(t) != unicodedata.normalize("NFC", t) for t in campos):
                conta["recusado_por_dado"] += 1
                continue
            if any(_tem_termo(t, termos) for t in campos):
                conta["recusado_por_termo"] += 1
                continue
            conta["candidatos"] += 1
            candidatos.append({
                "candidato_id": "c-" + _id(sal, "fecho", e["conversa_id"], str(c["ordem"])),
                "conversa_id": e["conversa_id"], "pessoa_id": e["pessoa_id"], "dia": e["dia"], "motivo": "fecho",
                "refs": [], **{k: c[k] for k in CAMPOS_PARAFRASE}, "parece": c["parece"],
                "risco_tipo": c["risco_tipo"], "rascunho": rascunho_de_campos(c),
                # D118: the closing does not send up the conversation text or the citation; its occurrence goes without
                # both
                "evidencia": None, "justificativa": None})
    return candidatos, conta


# ------------------------------------------------------------------------------------------------ the risk

def tabela_de_niveis(config: dict | None = None) -> tuple[dict[str, str], int]:
    """(type -> level, how many Installation values were milder and did not apply). The Installation only
    hardens: the more severe of the two holds, by the order of `NIVEIS`. A type or level outside the list is refused
    (E8)."""
    tabela, afrouxados = dict(RISCO_NIVEL), 0
    da_instalacao = (config or {}).get("risco") or {}
    if not isinstance(da_instalacao, dict):
        raise ValueError("descoberta.risco: um objeto tipo → nível")
    for tipo, nivel in da_instalacao.items():
        if tipo not in RISCO_TIPOS:
            raise ValueError("descoberta.risco: tipo de risco fora da lista")
        if nivel not in NIVEIS:
            raise ValueError("descoberta.risco: nível fora da lista")
        if NIVEIS.index(nivel) < NIVEIS.index(tabela[tipo]):
            tabela[tipo] = nivel
        elif NIVEIS.index(nivel) > NIVEIS.index(tabela[tipo]):
            afrouxados += 1
    return tabela, afrouxados


def _pior(tipos, tabela: dict[str, str]) -> tuple[str, str]:
    """(the type, the level) most severe; on a tie, the first in `RISCO_TIPOS`."""
    tipo = min(set(tipos) or {"nenhum"}, key=lambda t: (NIVEIS.index(tabela[t]), RISCO_TIPOS.index(t)))
    return tipo, tabela[tipo]


# ------------------------------------------------------------------------------------------------ the state

def estado_novo() -> dict:
    """`alertas`: the people sampled since the last alert, overall and per month (I1), the released groups and
    the month each released alert carries. `rodadas_descartadas_pelo_apagar` counts until the next consolidation (I4).
    `rodadas_consolidadas`: the ids of the rounds whose state was already written and whose folder may still exist
    (pessoas-10)."""
    return {"esquema": ESQUEMA_ESTADO, "grupos": {}, "variantes": {},
            "alertas": {"pessoas_desde": [], "pessoas_por_mes": {}, "liberados": [], "mes": {}},
            "rodadas_descartadas_pelo_apagar": 0, "rodadas_consolidadas": []}


def ler_estado(caminho: Path) -> dict:
    caminho = Path(caminho)
    if not caminho.is_file():
        return estado_novo()
    estado = _ler_json(caminho)
    if estado.get("esquema") != ESQUEMA_ESTADO:
        raise ValueError(f"o estado da descoberta não é {ESQUEMA_ESTADO}")
    novo = estado_novo()
    for k, v in novo["alertas"].items():
        estado["alertas"].setdefault(k, v)
    estado.setdefault("rodadas_descartadas_pelo_apagar", 0)
    estado.setdefault("rodadas_consolidadas", [])
    return estado


def gravar_estado(caminho: Path, estado: dict) -> None:
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(_bytes_json(estado))


def _forma(c: dict) -> dict:
    """A candidate's paraphrase, as the state keeps it (no `ref`, no conversation, no person), and its draft
    (decision 7), which in a new group becomes the consolidated draft."""
    forma = {"titulo": c["nome"], "descricao": c["intencao"], "parece": c["parece"], "risco_tipo": c["risco_tipo"],
             "primeiro_mes": _mes(c["dia"]),
             "esqueleto": {k: c[k] for k in ("gatilho", "ato", "situacao", "modo")}}
    if c.get("rascunho"):
        forma["rascunho"] = c["rascunho"]
    return forma


def _mesma_forma(forma: dict, candidato: dict) -> bool:
    """A duplicate only adds to the form with the same side and the same risk: the form keeps one of each, and
    the group, the side and the alert count by them (a critical-risk duplicate added to a form with no risk would
    vanish from the alert)."""
    return forma.get("parece") == candidato["parece"] and forma.get("risco_tipo") == candidato["risco_tipo"]


def parecidos(candidato: dict, estado: dict, n: int = PARECIDOS) -> list[dict]:
    """The `n` groups with the most words in common in the title and the description (deterministic; `grupo_id`
    breaks ties)."""
    grupos = [{"grupo_id": gid, **g} for gid, g in estado["grupos"].items() if g["situacao"] != "ja_no_catalogo"]
    return _mais_parecidos(candidato, grupos, n)


def formas_parecidas(candidato: dict, estado: dict, grupos: list[dict], n: int = PARECIDOS) -> list[dict]:
    """Phase 7 fix: the forms the classifier may give as the duplicate's target, besides the original of each
    group (which is the `grupo_id` itself): the variants of the similar `grupos` and the forms already fitted into the
    catalog, the `n` most similar from each list. Only the paraphrase: {forma_id, grupo_id or behavior, titulo,
    descricao}."""
    ids = {g["grupo_id"] for g in grupos}
    dos_grupos = [{"grupo_id": v["grupo_id"], "forma_id": vid, "titulo": v["titulo"], "descricao": v["descricao"]}
                  for vid, v in sorted(estado["variantes"].items()) if v["grupo_id"] in ids]
    do_catalogo = [{"behavior": estado["grupos"][v["grupo_id"]]["relacionado_a"], "forma_id": vid,
                    "titulo": v["titulo"], "descricao": v["descricao"]}
                   for vid, v in sorted(estado["variantes"].items())
                   if v["relacao"] == "catalogo" and v["grupo_id"] in estado["grupos"]]

    def mais(lista):
        alvo = set(_palavras(f"{candidato['nome']} {candidato['intencao']}"))
        return sorted(lista, key=lambda f: (-len(alvo & set(_palavras(f"{f['titulo']} {f['descricao']}"))),
                                            f["forma_id"]))[:n]
    return mais(dos_grupos) + mais(do_catalogo)


def _mais_parecidos(candidato: dict, grupos: list[dict], n: int) -> list[dict]:
    alvo = set(_palavras(f"{candidato['nome']} {candidato['intencao']}"))
    grupos = list(grupos)
    grupos.sort(key=lambda g: (-len(alvo & set(_palavras(f"{g['titulo']} {g['descricao']}"))), g["grupo_id"]))
    return grupos[:n]


def aplicar_classificacao(estado: dict, candidato: dict, resposta: dict, sal, carregado_em: str,
                          versao_descoberta: str | None = None, time_id: str | None = None) -> dict:
    """Puts the candidate in the state (a new group, a variant, or the group of the catalog behavior) and
    returns the `new_behavior_observation` row, in the table columns (`na_tabela`). The variant keeps the
    `versao_descoberta` with which the classifier fitted it.

    D118: the row carries the person's `time_id` on the conversation day and the candidate's two texts, as they came
    (`consolidar` checks them before writing: `textos_da_descoberta`).

    Phase 7 fix (D108 and D122: the forms are the original and the variants; a duplicate is not a new form): the `alvo`
    of `duplicata_de` and `variante_de` is a group or a form from the list (`formas_parecidas`). The **duplicate**
    enters the form it duplicates (the group's original, a variant, or a form already fitted into the catalog), and the
    conversation adds there; it only becomes a new form when its side (`parece`) or its `risco_tipo` differ, because
    the form keeps both and the counts separate them. The **variant** is a new form of the target's group."""
    classe, alvo = resposta["classe"], resposta.get("alvo")
    cid = candidato["candidato_id"]
    forma_alvo = None
    if classe in ("duplicata_de", "variante_de"):
        if alvo in estado["variantes"]:
            forma_alvo, alvo = alvo, estado["variantes"][alvo]["grupo_id"]
        elif alvo in estado["grupos"] and estado["grupos"][alvo]["titulo"] is not None:
            forma_alvo = alvo
        if alvo not in estado["grupos"]:
            classe = "novo"  # the group left between the request and the answer (the erase)
    if classe == "novo":
        grupo_id = "g-" + _id(sal, "grupo", cid)
        estado["grupos"][grupo_id] = {**_forma(candidato), "situacao": "novo", "relacionado_a": None,
                                      "decisao_motivo": None, "decidido_em": None, "em_revisao_desde": None}
        ocorrencia_de = grupo_id
    elif classe == "duplicata_de" and forma_alvo is not None and _mesma_forma(
            estado["grupos"].get(forma_alvo) or estado["variantes"][forma_alvo], candidato):
        grupo_id, ocorrencia_de = alvo, forma_alvo
    else:
        if classe == "ja_no_catalogo":
            grupo_id = "g-" + _id(sal, "catalogo", alvo)
            estado["grupos"].setdefault(grupo_id, {
                "titulo": None, "descricao": None, "parece": None, "risco_tipo": None,
                "primeiro_mes": _mes(candidato["dia"]), "esqueleto": None, "situacao": "ja_no_catalogo",
                "relacionado_a": alvo, "decisao_motivo": None, "decidido_em": None, "em_revisao_desde": None})
            relacao = "catalogo"
        elif estado["grupos"][alvo]["situacao"] == "ja_no_catalogo":
            grupo_id, relacao = alvo, "catalogo"  # the new form of a catalog behavior
        else:
            grupo_id, relacao = alvo, ("duplicata" if classe == "duplicata_de" else "variante")
        ocorrencia_de = "v-" + _id(sal, "variante", cid)
        estado["variantes"][ocorrencia_de] = {**_forma(candidato), "grupo_id": grupo_id, "relacao": relacao,
                                              "encaixe_motivo": motivo_do_encaixe(resposta),
                                              "versao_descoberta": versao_descoberta}
    return na_tabela({"candidato_id": ocorrencia_de, "conversa_id": candidato["conversa_id"], "grupo_id": grupo_id,
                      "pessoa_id": candidato["pessoa_id"], "time_id_no_momento": time_id,
                      "motivo": candidato["motivo"], "refs": ",".join(candidato["refs"]), "dia": candidato["dia"],
                      "evidencia": candidato.get("evidencia"), "justificativa": candidato.get("justificativa"),
                      "carregado_em": carregado_em}, DE_PARA_OCORRENCIA)


def _classe_final(estado: dict, resposta: dict) -> str:
    """The class the summary counts (E5 measures `ja_no_catalogo` against `novo`): a duplicate of a form
    already fitted into the catalog is a fit into the catalog. Called before `aplicar_classificacao`."""
    alvo = resposta.get("alvo")
    grupo = estado["variantes"][alvo]["grupo_id"] if alvo in estado["variantes"] else alvo
    if resposta["classe"] in ("duplicata_de", "variante_de") and \
            (estado["grupos"].get(grupo) or {}).get("situacao") == "ja_no_catalogo":
        return "ja_no_catalogo"
    return resposta["classe"]


def riscos_da_linha(estado: dict, linha: dict, risco_do_candidato: str | None) -> tuple[str, ...]:
    """The `risco_tipo` values that apply to the S2 of a row (aa, note 1): the candidate's, that of the form it
    fell into and that of the destination group. The worst of them decides: a `nenhum` candidate joined to a
    `credencial` group goes without text. The `linha` is the `new_behavior_observation` one."""
    forma = estado["grupos"].get(linha["variation_id"]) or estado["variantes"].get(linha["variation_id"]) or {}
    grupo = estado["grupos"].get(linha["new_behavior_id"]) or {}
    return tuple(t for t in (risco_do_candidato, forma.get("risco_tipo"), grupo.get("risco_tipo")) if t)


def textos_da_descoberta(linhas: list[dict], riscos: dict[str, tuple], termos, criticos) -> dict[str, int]:
    """D118, by the D117 rules: the `evidence` and the `rationale` of each `new_behavior_observation` row go
    again through the mask (what it replaces goes out replaced) and through the forbidden terms (a text with a term
    goes out null), on the whole text, and only then are cut to the caps (aa, note 2: a term at the edge of the cut
    does not escape). S2: a row with some `criticos` type in `riscos` (variation_id -> the types, `riscos_da_linha`)
    goes without both. Changes the rows and returns only the counts."""
    conta = {"mascarados": 0, "nulos_por_termo": 0, "nulos_por_risco": 0}
    m, criticos = mascara.Mask(), set(criticos)
    for o in linhas:
        tipos = riscos.get(o["variation_id"]) or ()
        critico = bool(set((tipos,) if isinstance(tipos, str) else tipos) & criticos)
        for campo, teto in (("evidence", EVIDENCIA_MAXIMA), ("rationale", JUSTIFICATIVA_MAXIMA)):
            t = o.get(campo)
            t = _junto(unicodedata.normalize("NFC", t)) if isinstance(t, str) else ""
            if not t:
                o[campo] = None
                continue
            if critico:
                conta["nulos_por_risco"] += 1
                o[campo] = None
                continue
            limpo = _junto(m.text(t))
            if limpo != t:
                conta["mascarados"] += 1
            if _tem_termo(limpo, termos):
                conta["nulos_por_termo"] += 1
                o[campo] = None
                continue
            o[campo] = _cortar(limpo, teto)
    return conta


# ------------------------------------------------------------------------------------------------ 5. the count

def faixa_pessoas(n: int) -> str | None:
    if n < K_PESSOAS:
        return None
    return "3-4" if n < 5 else "5-9" if n < 10 else "10-19" if n < 20 else "20+"


def faixa_times(n: int) -> str | None:
    return None if n < 2 else "2-4" if n < 5 else "5+"


def _parece(boas: int, mas: int) -> str | None:
    """E3: only the draw. Two thirds or more on one side give the side; the rest is mixed."""
    total = boas + mas
    if not total:
        return None
    if 3 * boas >= 2 * total:
        return "boa_pratica"
    if 3 * mas >= 2 * total:
        return "ma_pratica"
    return "misto"


def criticas_do_catalogo(estado: dict, tabela: dict[str, str]) -> dict[str, dict]:
    """The critical-risk forms fitted into a catalog behavior (3e-r2): they only go out as an alert."""
    return {vid: v for vid, v in estado["variantes"].items()
            if v["relacao"] == "catalogo" and tabela.get(v["risco_tipo"]) == "critico"}


def recontar(estado: dict, ocorrencias: list[dict], times: dict[str, str | None],
             tabela: dict[str, str]) -> dict[str, dict]:
    """Cleans the state by what the occurrence has (the erase already removed the person) and returns the count
    of each group.
    - a variant with no occurrence goes, also one of a promoted group (E7);
    - a group with no occurrence at all goes, except a promoted one (deviation 4);
    - the count adds the original and the variants; `parece` and the order count only the draw (E3);
    - phase 7 fix: a critical form fitted into the catalog (`criticas_do_catalogo`), which only goes out as an alert,
      stays out of every count of the `ja_no_catalogo` group (the occurrences, the sides, the people, the teams and
      the months): held or already released, it does not show through the sum (S1 of 7a in 3e-r2)."""
    por_candidato: dict[str, list[dict]] = {}
    for o in ocorrencias:
        por_candidato.setdefault(o["candidato_id"], []).append(o)
    for vid in [v for v in estado["variantes"] if v not in por_candidato]:
        del estado["variantes"][vid]
    fora = set(criticas_do_catalogo(estado, tabela))
    contagem = {}
    for gid in list(estado["grupos"]):
        g = estado["grupos"][gid]
        formas = {gid: g} if g["titulo"] is not None else {}
        formas.update({vid: v for vid, v in estado["variantes"].items() if v["grupo_id"] == gid})
        if not any(por_candidato.get(fid) for fid in formas) and g["situacao"] != "promovido":
            del estado["grupos"][gid]
            continue
        formas = {fid: f for fid, f in formas.items() if fid not in fora}
        occ = [o for fid in formas for o in por_candidato.get(fid, [])]
        sorteio = {o["conversa_id"] for o in occ if o["motivo"] == "sorteio"}
        so_sinal = {o["conversa_id"] for o in occ if o["motivo"] == "sinal"} - sorteio
        # D116 (2): the closing apart; a conversation that also came from the draw or the signal counts only there
        so_fecho = {o["conversa_id"] for o in occ if o["motivo"] == "fecho"} - sorteio - so_sinal
        pessoas = {o["pessoa_id"] for o in occ}  # K protects the person: it adds up the origins
        boas = sum(1 for o in occ if o["motivo"] == "sorteio" and formas[o["candidato_id"]]["parece"] == "boa_pratica")
        mas = sum(1 for o in occ if o["motivo"] == "sorteio" and formas[o["candidato_id"]]["parece"] == "ma_pratica")
        do_fecho = [o for o in occ if o["motivo"] == "fecho" and o["conversa_id"] in so_fecho]
        tipo, nivel = _pior([f["risco_tipo"] for f in formas.values() if f["risco_tipo"]], tabela)
        meses = sorted(_mes(o["dia"]) for o in occ)
        contagem[gid] = {
            "ocorrencias_sorteio": len(sorteio), "ocorrencias_sinal": len(so_sinal), "pessoas": len(pessoas),
            "times": len({times.get(p) for p in pessoas if times.get(p)}), "parece": _parece(boas, mas),
            "boas": boas, "mas": mas, "ocorrencias_fecho": len(so_fecho),
            "pessoas_fecho": len({o["pessoa_id"] for o in do_fecho}),
            "fecho_boas": sum(formas[o["candidato_id"]]["parece"] == "boa_pratica" for o in do_fecho),
            "fecho_mas": sum(formas[o["candidato_id"]]["parece"] == "ma_pratica" for o in do_fecho),
            "risco_tipo": tipo, "risco_nivel": nivel,
            # phase 7: the distinct people of the draw on each side, for suppressing the good and bad occurrences
            "pessoas_do_lado": {lado: len({o["pessoa_id"] for o in occ if o["motivo"] == "sorteio"
                                           and formas[o["candidato_id"]]["parece"] == lado}) for lado in PARECE},
            "primeiro_mes": meses[0] if meses else g["primeiro_mes"], "ultimo_mes": meses[-1] if meses else None}
    # the alert is for a group or, since 3e-r2, for a critical form fitted into the catalog (the key is the variant's)
    vivo = lambda k: k in estado["grupos"] or k in estado["variantes"]  # noqa: E731
    estado["alertas"]["liberados"] = [g for g in estado["alertas"]["liberados"] if vivo(g)]
    estado["alertas"]["mes"] = {g: m for g, m in estado["alertas"].get("mes", {}).items() if vivo(g)}
    return contagem


def congelado_em(hoje: str | None, congela_dias: int | None):
    """The 2026-11-25 merge (product owner decision): `congelado(mes)` says whether the month (`AAAA-MM-01`)
    closed more than `congela_dias` days before `hoje`, the same rule and the same key (`congela_mes_dias`) as
    `job.meses_a_publicar`. Without `hoje` or without `congela_dias`, no month freezes."""
    if hoje is None or congela_dias is None:
        return lambda mes: False
    h = dt.date.fromisoformat(str(hoje)[:10])
    return lambda mes: (h - agregados.fim_do_mes(str(mes)[:7])).days > congela_dias


def publicar(destino, estado: dict, pessoas_time: dict[str, str | None], config: dict | None = None,
             sal=None, hoje: str | None = None, congela_dias: int | None = None) -> dict:
    """Recounts, releases the held alerts when the sample since the last alert has `K_ALERTA` people (E2) and
    swaps the two tables enablement reads: `new_behavior` and `new_behavior_variation` (the per-variation count of
    D122, through `contar_variacoes`, with the config's `k_formas`). Returns the summary, with counts only.

    The alert month (I1): the group's `primeiro_mes` only when that month had `K_ALERTA` sampled people; otherwise,
    the alert carries `desde_mes`, the first month of the batch window, which overall has `K_ALERTA` people.

    The closed months: with `hoje` and `congela_dias`, the month row of a month closed more than `congela_dias` days
    ago is not recalculated; it goes out as the table already has it (`congelado_em`).

    The salt is only required when there is an alert of a critical catalog form to publish: the row id is its HMAC
    (S2)."""
    tabela, afrouxados = tabela_de_niveis(config)
    k = k_formas(config)
    ocorrencias = [da_tabela(o, DE_PARA_OCORRENCIA) for o in destino.ocorrencias_descoberta()]
    contagem = recontar(estado, ocorrencias, pessoas_time, tabela)
    alertas = estado["alertas"]
    alertas["pessoas_desde"] = sorted({p for p in alertas["pessoas_desde"] if p in pessoas_time})
    por_mes = {m: sorted({p for p in ps if p in pessoas_time}) for m, ps in alertas["pessoas_por_mes"].items()}
    alertas["pessoas_por_mes"] = {m: ps for m, ps in sorted(por_mes.items()) if ps}
    # 3e-r2 (orchestrator decision, per D108: the critical one is alerted first): the critical-risk form fitted into a
    # catalog behavior also becomes an alert, with the same rules; the `ja_no_catalogo` group only counts it
    criticas = criticas_do_catalogo(estado, tabela)
    primeiro = {**{gid: c["primeiro_mes"] for gid, c in contagem.items()},
                **{vid: v["primeiro_mes"] for vid, v in criticas.items()}}
    pendentes = sorted([gid for gid, c in contagem.items()
                        if c["risco_nivel"] == "critico" and c["pessoas"] < K_PESSOAS
                        and estado["grupos"][gid]["situacao"] in ("novo", "em_revisao")
                        and gid not in alertas["liberados"]]
                       + [vid for vid in criticas if vid not in alertas["liberados"]])
    liberados_agora = 0
    if pendentes and len(alertas["pessoas_desde"]) >= K_ALERTA:
        inicio = min(alertas["pessoas_por_mes"]) if alertas["pessoas_por_mes"] else None
        for gid in pendentes:
            pm = primeiro[gid]
            exato = len(alertas["pessoas_por_mes"].get(pm, ())) >= K_ALERTA
            alertas["mes"][gid] = {"primeiro_mes": pm if exato else None, "desde_mes": None if exato else inicio}
        alertas["liberados"] = sorted(set(alertas["liberados"]) | set(pendentes))
        alertas["pessoas_desde"], alertas["pessoas_por_mes"] = [], {}
        liberados_agora = len(pendentes)
    candidatos = []
    estritos, sem_parafrase = termos_estritos({t for t in pessoas_time.values() if t}, config), 0
    quem_na_forma: dict[str, set] = {}
    for o in ocorrencias:
        quem_na_forma.setdefault(o["candidato_id"], set()).add(o["pessoa_id"])
    pessoas_da_forma = {f: len(ps) for f, ps in quem_na_forma.items()}
    vazio = {p: None for p, _, _ in DE_PARA_BEHAVIOR_NOVO}
    for gid in sorted(contagem):
        g, c = estado["grupos"][gid], contagem[gid]
        # 3e-r1: the good and the bad of the same group counted apart (only the draw, E3)
        por_parece = {"parece": c["parece"], "ocorrencias_boa_pratica": c["boas"], "ocorrencias_ma_pratica": c["mas"],
                      # D116 (2): the closing published apart from the draw
                      "ocorrencias_fecho": c["ocorrencias_fecho"], "ocorrencias_fecho_boa_pratica": c["fecho_boas"],
                      "ocorrencias_fecho_ma_pratica": c["fecho_mas"]}
        if c["pessoas_fecho"] < K_PESSOAS:
            # N1 of the D116 critique: below K people in the closing, its counts go out null (the sum of the origins
            # passes K, but the closing part, on its own, would point to few people)
            por_parece.update(dict.fromkeys(("ocorrencias_fecho", "ocorrencias_fecho_boa_pratica",
                                             "ocorrencias_fecho_ma_pratica")))
        if any(c[n] and c["pessoas_do_lado"][lado] < k for lado, n in (("boa_pratica", "boas"), ("ma_pratica", "mas"))):
            # phase 7 (the leak before D122): the side with fewer than `k_formas` distinct people from the draw goes out
            # without a number; the other goes along, because the draw total is in view and the difference would give it
            por_parece.update(ocorrencias_boa_pratica=None, ocorrencias_ma_pratica=None)
        if g["situacao"] == "ja_no_catalogo":
            if c["pessoas"] < K_PESSOAS:
                continue
            # S1 of 7a in 3e-r2: counts only the critical forms whose alert already went out; the held one shows up
            # nowhere
            candidatos.append({**vazio, **por_parece, "grupo_id": gid, "publicado_como": "ja_no_catalogo",
                               "situacao": "ja_no_catalogo",
                               "variantes_criticas": sum(v["grupo_id"] == gid and vid in alertas["liberados"]
                                                         for vid, v in criticas.items()),
                               "relacionado_a": g["relacionado_a"], "ocorrencias_sorteio": c["ocorrencias_sorteio"],
                               "ocorrencias_sinal": c["ocorrencias_sinal"],
                               "pessoas_distintas": faixa_pessoas(c["pessoas"]),
                               "primeiro_mes": c["primeiro_mes"], "ultimo_mes": c["ultimo_mes"]})
        elif c["pessoas"] >= K_PESSOAS or g["situacao"] == "promovido":
            candidatos.append({**vazio, **por_parece, "grupo_id": gid, "publicado_como": "visivel",
                               "titulo": g["titulo"], "descricao": g["descricao"], "situacao": g["situacao"],
                               "risco_tipo": c["risco_tipo"], "risco_nivel": c["risco_nivel"],
                               "ocorrencias_sorteio": c["ocorrencias_sorteio"],
                               "ocorrencias_sinal": c["ocorrencias_sinal"],
                               "pessoas_distintas": faixa_pessoas(c["pessoas"]),
                               "times_distintos": faixa_times(c["times"]),
                               "primeiro_mes": c["primeiro_mes"], "ultimo_mes": c["ultimo_mes"],
                               "decisao_motivo": g["decisao_motivo"], "decidido_em": g["decidido_em"],
                               "em_revisao_desde": g["em_revisao_desde"]})
        elif gid in alertas["liberados"]:
            # E2 and D108, item 6: only the paraphrase, the type, the level and the month (I1: the exact one or the
            # "since"; without the batch record, none)
            mes = alertas["mes"].get(gid) or {"primeiro_mes": None, "desde_mes": None}
            # R2 of 7a in 3e-r1: the alert text follows the strict rule; with an area term, it goes out without the
            # paraphrase
            com_area = any(_tem_termo(g[k] or "", estritos) for k in ("titulo", "descricao"))
            sem_parafrase += com_area
            candidatos.append({**vazio, "grupo_id": gid, "publicado_como": "alerta",
                               "titulo": None if com_area else g["titulo"],
                               "descricao": None if com_area else g["descricao"], "risco_tipo": c["risco_tipo"],
                               "risco_nivel": c["risco_nivel"], "primeiro_mes": mes["primeiro_mes"],
                               "desde_mes": mes["desde_mes"]})
    for vid in sorted(v for v in criticas if v in alertas["liberados"]):
        # 3e-r2: the alert of the critical catalog form, the same as the group's (no person, area or behavior; the
        # strict text rule); the row id is its own, in the group format, and without the salt it cannot be traced back
        # to the form (S2)
        if sal is None:
            raise ValueError("publicar: o alerta de uma forma crítica do catálogo pede o sal")
        v, mes = criticas[vid], alertas["mes"].get(vid) or {"primeiro_mes": None, "desde_mes": None}
        com_area = any(_tem_termo(v[k] or "", estritos) for k in ("titulo", "descricao"))
        sem_parafrase += com_area
        candidatos.append({**vazio, "grupo_id": "g-" + _id(sal, "alerta-do-catalogo", vid),
                           "publicado_como": "alerta", "titulo": None if com_area else v["titulo"],
                           "descricao": None if com_area else v["descricao"], "risco_tipo": v["risco_tipo"],
                           "risco_nivel": "critico", "primeiro_mes": mes["primeiro_mes"],
                           "desde_mes": mes["desde_mes"]})
    # D122 and the merge: the count per variation, only of the visible groups, already suppressed (the critical form
    # never has a row); the frozen months go out as the table already has them
    congelado = congelado_em(hoje, congela_dias)
    antigas = {}
    if congela_dias is not None and hoje is not None:
        for r in destino.descoberta_do_enablement().get("new_behavior_variation", []):
            v = da_tabela(r, DE_PARA_VARIACAO)
            if v["recorte"] == "mes":
                v["mes_ref"] = str(v["mes_ref"])[:10]
                antigas[(v["grupo_id"], v["forma_id"], v["mes_ref"])] = v
    variacoes = contar_variacoes(estado, ocorrencias, candidatos, contagem, criticas, k,
                                 pessoas_da_forma=pessoas_da_forma, congelado=congelado, antigas=antigas)
    destino.publicar_descoberta({"new_behavior": [na_tabela(c, DE_PARA_BEHAVIOR_NOVO) for c in candidatos],
                                 "new_behavior_variation": [na_tabela(v, DE_PARA_VARIACAO) for v in variacoes]})
    return {"grupos": len(estado["grupos"]), "publicados": sum(c["publicado_como"] == "visivel" for c in candidatos),
            "formas_linhas": len(variacoes), "formas_suprimidas": sum(f["suprimida"] for f in variacoes),
            "formas_congeladas": sum(f["recorte"] == "mes" and congelado(f["mes_ref"])
                                     and (f["grupo_id"], f["forma_id"], f["mes_ref"]) in antigas for f in variacoes),
            "alertas_publicados": sum(c["publicado_como"] == "alerta" for c in candidatos),
            "alertas_liberados_agora": liberados_agora, "alertas_sem_parafrase": sem_parafrase,
            "alertas_retidos": 0 if liberados_agora else len(pendentes),
            "ja_no_catalogo_publicados": sum(c["publicado_como"] == "ja_no_catalogo" for c in candidatos),
            "variantes_publicadas": len({(f["grupo_id"], f["forma_id"]) for f in variacoes
                                         if f["relacao"] != "original"}),
            "risco_afrouxado_ignorado": afrouxados}


def _variantes(estado: dict, gid: str, fora=(), pessoas: dict[str, int] | None = None, k: int = K_FORMAS) -> list[dict]:
    """The variants of a group; the fit reason only in the catalog one (3e-r1). Those in `fora` (the critical
    catalog forms, which only go out as an alert; S1 of 7a in 3e-r2) never go to the table or the queue.

    Phase 7: with `pessoas` ({form: distinct people}), a form with fewer than `k` people goes out without
    `primeiro_mes` (the month of the conversation of few people); the paraphrase, the side and the risk stay, as D108
    wants."""
    return [{"variante_id": vid, "grupo_id": gid, "relacao": v["relacao"], "titulo": v["titulo"],
             "descricao": v["descricao"], "parece": v["parece"], "risco_tipo": v["risco_tipo"],
             "primeiro_mes": v["primeiro_mes"] if pessoas is None or pessoas.get(vid, 0) >= k else None,
             "encaixe_motivo": v.get("encaixe_motivo") if v["relacao"] == "catalogo" else None,
             "versao_descoberta": v.get("versao_descoberta")}
            for vid, v in sorted(estado["variantes"].items()) if v["grupo_id"] == gid and vid not in fora]


# ------------------------------------------------------------------------------------------------ the tables

# The 2026-11-25 merge (product owner decision): the tables speak English, in the column names and in the reading
# labels. The restricted state, the agents and the contract with the BEP keep the old names and codes; the swap is only
# here, at the boundary (`na_tabela` and `da_tabela`). Each mapping is (the inner name, the column, the neutral type),
# in table order (`tabelas_pessoas` repeats the columns; there is a test). `motivo_supressao` and `risco_tipo` stay as
# they were (the reason is the same as in the company tables; the risk type comes from the Installation config)
DE_PARA_BEHAVIOR_NOVO = (
    ("grupo_id", "new_behavior_id", "texto"), ("publicado_como", "published_as", "texto"),
    ("titulo", "title", "texto"), ("descricao", "description", "texto"), ("parece", "side", "texto"),
    ("situacao", "status", "texto"), ("relacionado_a", "catalog_behavior", "texto"),
    ("risco_tipo", "risk_type", "texto"), ("risco_nivel", "risk_level", "texto"),
    ("ocorrencias_sorteio", "sampled_occurrences", "inteiro"), ("ocorrencias_sinal", "signal_occurrences", "inteiro"),
    ("ocorrencias_boa_pratica", "good_occurrences", "inteiro"),
    ("ocorrencias_ma_pratica", "risky_occurrences", "inteiro"),
    ("variantes_criticas", "critical_variations", "inteiro"), ("ocorrencias_fecho", "closing_occurrences", "inteiro"),
    ("ocorrencias_fecho_boa_pratica", "closing_good_occurrences", "inteiro"),
    ("ocorrencias_fecho_ma_pratica", "closing_risky_occurrences", "inteiro"),
    ("pessoas_distintas", "distinct_people", "texto"), ("times_distintos", "distinct_teams", "texto"),
    ("primeiro_mes", "first_month", "data"), ("desde_mes", "since_month", "data"), ("ultimo_mes", "last_month", "data"),
    ("decisao_motivo", "decision_reason", "texto"), ("decidido_em", "decided_on", "data"),
    ("em_revisao_desde", "in_review_since", "data"))
DE_PARA_VARIACAO = (
    ("grupo_id", "new_behavior_id", "texto"), ("forma_id", "variation_id", "texto"), ("recorte", "slice", "texto"),
    ("mes_ref", "month", "data"), ("relacao", "relation", "texto"), ("titulo", "title", "texto"),
    ("descricao", "description", "texto"), ("parece", "side", "texto"), ("risco_tipo", "risk_type", "texto"),
    ("primeiro_mes", "first_month", "data"), ("encaixe_motivo", "fit_reason", "texto"),
    ("versao_descoberta", "discovery_version", "texto"), ("ocorrencias_sorteio", "sampled_occurrences", "inteiro"),
    ("pct_do_grupo", "pct_of_new_behavior", "inteiro"), ("pessoas_distintas", "distinct_people", "texto"),
    ("suprimida", "suppressed", "logico"), ("motivo_supressao", "suppression_reason", "texto"))
DE_PARA_OCORRENCIA = (
    ("candidato_id", "variation_id", "texto"), ("conversa_id", "conversation_id", "texto"),
    ("grupo_id", "new_behavior_id", "texto"), ("pessoa_id", "person_id", "texto"),
    ("time_id_no_momento", "team_id_at_time", "texto"), ("motivo", "reason", "texto"),
    ("refs", "event_refs", "texto"), ("dia", "day", "data"), ("evidencia", "evidence", "texto"),
    ("justificativa", "rationale", "texto"), ("carregado_em", "loaded_at", "data_hora"))
COLUNAS_BEHAVIOR_NOVO = tuple((c, t) for _, c, t in DE_PARA_BEHAVIOR_NOVO)
COLUNAS_VARIACAO = tuple((c, t) for _, c, t in DE_PARA_VARIACAO)
COLUNAS_OCORRENCIA = tuple((c, t) for _, c, t in DE_PARA_OCORRENCIA)
# the reading labels, by inner name: the inner value -> the value in the table
VALORES_DA_TABELA = {
    "parece": {"boa_pratica": "good", "ma_pratica": "risky", "misto": "mixed"},
    "publicado_como": {"visivel": "visible", "alerta": "alert", "ja_no_catalogo": "catalog_variation"},
    "situacao": {"novo": "new", "em_revisao": "in_review", "promovido": "promoted", "descartado": "discarded",
                 "ja_no_catalogo": "catalog_variation"},
    "relacao": {"original": "original", "duplicata": "duplicate", "variante": "variation", "catalogo": "catalog"},
    "recorte": {"mes": "month", "janela": "window"},
    "risco_nivel": {"critico": "critical", "alto": "high", "medio": "medium", "baixo": "low"},
    "motivo": {"sorteio": "sample", "sinal": "signal", "fecho": "closing"},
}
_DE_VOLTA = {p: {v: k for k, v in m.items()} for p, m in VALORES_DA_TABELA.items()}


def na_tabela(linha: dict, de_para) -> dict:
    """The inner row in the table's columns and labels."""
    return {c: VALORES_DA_TABELA.get(p, {}).get(linha.get(p), linha.get(p)) for p, c, _ in de_para}


def da_tabela(linha: dict, de_para) -> dict:
    """The table row back in the inner names and codes."""
    return {p: _DE_VOLTA.get(p, {}).get(linha.get(c), linha.get(c)) for p, c, _ in de_para}


# ------------------------------------------------------------------------------------------------ D122: the variations


def k_formas(config: dict | None = None) -> int:
    """The k of `new_behavior_variation` (`descoberta.k_formas`): an integer from `K_FORMAS` up. Lower, or of
    the wrong type, is refused: the Installation only hardens."""
    v = (config or {}).get("k_formas", K_FORMAS)
    if isinstance(v, bool) or not isinstance(v, int) or v < K_FORMAS:
        raise ValueError(f"descoberta.k_formas: um inteiro de {K_FORMAS} em diante (a Instalação só endurece)")
    return v


def _pontos(num: int, den: int) -> int | None:
    """The share in whole percentage points, rounded half up (like `agregados.pontos`)."""
    return (200 * num + den) // (2 * den) if den else None


def _celula(gid: str, fid: str, recorte: str, mes: str, occ: list[dict], parece, k: int) -> dict:
    """Phase 7 (the N1 of D116, the other way round): the published number is the draw's, and so k counts the
    distinct people of the draw (`_quem`). The published people band is that of all origins, which is greater or
    equal."""
    quem = frozenset(o["pessoa_id"] for o in occ if o["motivo"] == "sorteio")
    return {"grupo_id": gid, "forma_id": fid, "recorte": recorte, "mes_ref": mes,
            "_ocorr": len({o["conversa_id"] for o in occ if o["motivo"] == "sorteio"}), "_quem": quem,
            "_pessoas": len({o["pessoa_id"] for o in occ}), "_parece": parece, "suprimida": len(quem) < k,
            "_motivo": "menos_de_k_pessoas" if len(quem) < k else None}


# what the row keeps from a frozen row (the count); the description comes from the current variation
_CONTAGEM = ("ocorrencias_sorteio", "pct_do_grupo", "pessoas_distintas", "suprimida", "motivo_supressao")


def contar_variacoes(estado: dict, ocorrencias: list[dict], candidatos: list[dict], contagem: dict[str, dict],
                     criticas: dict[str, dict], k: int = K_FORMAS, motivos_internos: bool = False,
                     pessoas_da_forma: dict[str, int] | None = None, congelado=lambda mes: False,
                     antigas: dict | None = None) -> list[dict]:
    """D122 and the 2026-11-25 merge: the `new_behavior_variation` rows (in the inner names; `publicar` passes
    them through `na_tabela`), already with suppression (it happens on write, never on screen). One row per variation
    and slice, with its description (the title, the description, the side, the risk, the first month, the fit reason
    and the version), which used to go in a separate table (the variant, before the merge).

    - **the universe:** only a group published as `visivel` or `ja_no_catalogo`, and with `K_PESSOAS` people or more
      (a promoted one below that, which `new_behavior` shows, stays out, and so do its variations). The alert and the
      held group have no row;
    - **the variations:** the original (`relacao` `original`; its occurrence has the `grupo_id` in `candidato_id`;
      `ja_no_catalogo` has none) and each published variant (the `variante_id` in `candidato_id`). A variation with no
      occurrence has no row. The critical catalog form (`criticas`), which only goes out as an alert, never has a row;
    - **the description:** the usual one (D108: the paraphrase, the side and the risk stay in view, also in a
      suppressed row). The variant's `primeiro_mes` goes out null below `k` distinct people from all origins
      (`pessoas_da_forma`); the original's always goes out null (the group's is in `new_behavior`);
    - **the grain:** one row per variation and month (`recorte` `mes`, `mes_ref` is the first day of the month) and one
      for the window total (`recorte` `janela`, `mes_ref` is the group's `ultimo_mes`). The window is that of
      `new_behavior_observation` (all stored occurrences);
    - **the count:** the draw conversations (E3); the people band is that of all origins. `pct_do_grupo`, only in the
      window, is the share of the group's `ocorrencias_sorteio`;
    - **a cell** with fewer than `k` distinct people **from the draw** goes out without a number
      (`menos_de_k_pessoas`; phase 7, the N1 of D116 the other way round: the published number is the draw's, and the
      other origins do not protect it);
    - **the complementary suppression** (`agregados._complementar`, the hidden ones with `k` **distinct** draw people
      in the union, phase 7, and being at least two), repeated until nothing changes: (1) among the windows of the
      variations of each `parece`, because `new_behavior` publishes the group's good and risky occurrences, which are
      the sums of the variations of each side; (2) among the windows of all the group's variations, whose sum is the
      published group; (3) among the months of a variation, with the window as the total. A variation with a hidden
      window has no open month row: its window may already be public (the only variation of a side is the group's
      good or risky sum), and the months would split it;
    - **the frozen months** (`congelado(mes)`, the rule of `job.meses_a_publicar`): the row of a closed month goes out
      with the count the table already has (`antigas`, {(group, form, month): the inner row}), and only the
      description is renewed. In the complementary step (3), a visible frozen one is not hidden (`parceiro`) and a
      hidden frozen one counts as hidden with the current people. The cell of a closed month the table does not have
      yet (the first publication, or a variation that only now passed k) goes out calculated, like the never-published
      month of `job.meses_a_publicar`: there is no earlier version to keep. Only a still-published variation carries
      the frozen ones;
    - **the published reason** is `protecao`, so as not to give a ceiling to the cell; `motivos_internos` only serves
      the tests."""
    antigas = antigas or {}
    por_candidato: dict[str, list[dict]] = {}
    for o in ocorrencias:
        por_candidato.setdefault(o["candidato_id"], []).append(o)
    por_grupo: dict[str, list[dict]] = {}   # the windows of each group
    por_forma: list[tuple[dict, list[dict]]] = []   # (the window, the months) of each published variation
    descricao: dict[tuple[str, str], dict] = {}
    for cand in candidatos:
        gid = cand["grupo_id"]
        if cand["publicado_como"] not in ("visivel", "ja_no_catalogo") or contagem[gid]["pessoas"] < K_PESSOAS:
            continue
        g, c = estado["grupos"][gid], contagem[gid]
        formas = [(gid, {"relacao": "original", "titulo": g["titulo"], "descricao": g["descricao"],
                         "parece": g["parece"], "risco_tipo": g["risco_tipo"], "primeiro_mes": None,
                         "encaixe_motivo": None, "versao_descoberta": None})] if g["titulo"] is not None else []
        # phase 7: the critical catalog form left every count of the group (`recontar`): it does not enter even hidden
        formas += [(v["variante_id"], {x: v[x] for x in ("relacao", "titulo", "descricao", "parece", "risco_tipo",
                                                         "primeiro_mes", "encaixe_motivo", "versao_descoberta")})
                   for v in _variantes(estado, gid, fora=criticas, pessoas=pessoas_da_forma, k=k)]
        for fid, desc in formas:
            occ = por_candidato.get(fid, [])
            if not occ:
                continue
            descricao[(gid, fid)] = desc
            janela = _celula(gid, fid, "janela", c["ultimo_mes"], occ, desc["parece"], k)
            por_grupo.setdefault(gid, []).append(janela)
            meses: dict[str, list[dict]] = {}
            for o in occ:
                meses.setdefault(_mes(o["dia"]), []).append(o)
            for (ag, af, am) in antigas:  # the frozen month the table has, even with no occurrence now (the erase)
                if (ag, af) == (gid, fid) and congelado(am):
                    meses.setdefault(am, [])
            celulas = []
            for m, os_ in sorted(meses.items()):
                cel = _celula(gid, fid, "mes", m, os_, desc["parece"], k)
                if congelado(m) and (gid, fid, m) in antigas:
                    velha = antigas[(gid, fid, m)]
                    cel["_congelada"] = velha
                    cel["suprimida"] = bool(velha["suprimida"])
                    cel["_motivo"] = "congelada" if cel["suprimida"] else None
                celulas.append(cel)
            por_forma.append((janela, celulas))

    def peso(l):
        return len(l["_quem"])

    def quem(l):
        return l["_quem"]

    def oculta(l):
        return l["suprimida"]

    def ocultar(l):
        l["suprimida"], l["_motivo"] = True, l["_motivo"] or "complementar"

    def forma_antes(l):
        return l["_ocorr"], l["forma_id"]

    def mes_antes(l):
        return l["_ocorr"], l["mes_ref"]

    def aberta(l):
        return "_congelada" not in l   # the frozen one does not change: the visible one does not get hidden along

    def passo() -> int:
        antes = sum(oculta(l) for ls in por_grupo.values() for l in ls) + sum(
            oculta(m) for _, ms in por_forma for m in ms)
        for janelas in por_grupo.values():
            # each side first (its sum is in new_behavior); then the group, which is the sum of the two
            for lado in sorted({str(l["_parece"]) for l in janelas}):
                agregados._complementar([l for l in janelas if str(l["_parece"]) == lado], None, peso, oculta, ocultar,
                                        minimo=k, ordem=forma_antes, pessoas=quem)
            agregados._complementar(janelas, None, peso, oculta, ocultar, minimo=k, ordem=forma_antes, pessoas=quem)
        for janela, meses in por_forma:
            agregados._complementar(meses, janela, peso, oculta, ocultar, minimo=k, ordem=mes_antes, pessoas=quem,
                                    parceiro=aberta)
        depois = sum(oculta(l) for ls in por_grupo.values() for l in ls) + sum(
            oculta(m) for _, ms in por_forma for m in ms)
        return depois - antes

    while passo():
        pass
    linhas = []
    for janela, meses in por_forma:
        gid, fid = janela["grupo_id"], janela["forma_id"]
        desc = descricao[(gid, fid)]
        total = contagem[gid]["ocorrencias_sorteio"]
        for l in [janela] + meses:
            chave = {"grupo_id": gid, "forma_id": fid, "recorte": l["recorte"], "mes_ref": l["mes_ref"], **desc}
            if not aberta(l):
                if l["_congelada"] is not None:
                    linhas.append({**chave, **{x: l["_congelada"][x] for x in _CONTAGEM}})
                continue
            if l is not janela and janela["suprimida"]:
                # a variation with a hidden window has no open month row: the months would split the window
                continue
            visivel = not l["suprimida"]
            motivo = None if visivel else (l["_motivo"] if motivos_internos else PROTECAO)
            linhas.append({
                **chave, "ocorrencias_sorteio": l["_ocorr"] if visivel else None,
                "pct_do_grupo": _pontos(l["_ocorr"], total) if visivel and l["recorte"] == "janela" else None,
                "pessoas_distintas": faixa_pessoas(l["_pessoas"]) if visivel else None,
                "suprimida": not visivel, "motivo_supressao": motivo})
    linhas.sort(key=lambda l: (l["grupo_id"], l["forma_id"], RECORTES_FORMA.index(l["recorte"]), l["mes_ref"]))
    return [{p: l[p] for p, _, _ in DE_PARA_VARIACAO} for l in linhas]


# ------------------------------------------------------------------------------------------------ the queue (V7)

def fila(dados: dict, em: str) -> dict:
    """`fila-descoberta/1`, only from what enablement reads (`descoberta_do_enablement`): the alerts, the open
    patterns (by level, then by draw occurrences), the `ja_no_catalogo` ones and the V7 counts. The fields are a closed
    list: nothing else passes. The tables come in English and go back to the inner names (`da_tabela`); the variants
    are the window rows of `new_behavior_variation` that are not the original."""
    linhas = [da_tabela(r, DE_PARA_BEHAVIOR_NOVO) for r in dados["new_behavior"]]
    variantes = [v for v in (da_tabela(r, DE_PARA_VARIACAO) for r in dados["new_behavior_variation"])
                 if v["recorte"] == "janela" and v["relacao"] != "original"]
    ordem = lambda r: (NIVEIS.index(r["risco_nivel"]) if r["risco_nivel"] in NIVEIS else len(NIVEIS),  # noqa: E731
                       -(r["ocorrencias_sorteio"] or 0), r["grupo_id"])
    alertas = [{k: r[k] for k in ("grupo_id", "titulo", "descricao", "risco_tipo", "risco_nivel", "desde_mes")}
               | {"mes": r["primeiro_mes"]}
               for r in sorted((r for r in linhas if r["publicado_como"] == "alerta"), key=ordem)]
    abertos = [r for r in linhas if r["publicado_como"] == "visivel" and r["situacao"] in ("novo", "em_revisao")]
    padroes = [{k: r[k] for k in ("grupo_id", "titulo", "descricao", "parece", "situacao", "risco_tipo",
                                  "risco_nivel", "ocorrencias_sorteio", "ocorrencias_sinal", "ocorrencias_boa_pratica",
                                  "ocorrencias_ma_pratica", "ocorrencias_fecho", "ocorrencias_fecho_boa_pratica",
                                  "ocorrencias_fecho_ma_pratica", "pessoas_distintas", "times_distintos",
                                  "primeiro_mes", "ultimo_mes")}
               | {"variantes": [{"titulo": v["titulo"], "descricao": v["descricao"], "relacao": v["relacao"]}
                                for v in variantes if v["grupo_id"] == r["grupo_id"]]}
               for r in sorted(abertos, key=ordem)]
    catalogo = [{"behavior": r["relacionado_a"], "pessoas_distintas": r["pessoas_distintas"],
                 "ocorrencias_sorteio": r["ocorrencias_sorteio"], "ocorrencias_sinal": r["ocorrencias_sinal"],
                 "parece": r["parece"], "ocorrencias_boa_pratica": r["ocorrencias_boa_pratica"],
                 "ocorrencias_ma_pratica": r["ocorrencias_ma_pratica"], "variantes_criticas": r["variantes_criticas"],
                 "ocorrencias_fecho": r["ocorrencias_fecho"],
                 "ocorrencias_fecho_boa_pratica": r["ocorrencias_fecho_boa_pratica"],
                 "ocorrencias_fecho_ma_pratica": r["ocorrencias_fecho_ma_pratica"],
                 "encaixes": [{"titulo": v["titulo"], "parece": v["parece"], "motivo": v["encaixe_motivo"]}
                              for v in variantes if v["grupo_id"] == r["grupo_id"]]}
                for r in sorted((r for r in linhas if r["publicado_como"] == "ja_no_catalogo"),
                                key=lambda r: r["relacionado_a"])]
    limite = _dias_antes(em[:10], DIAS_EM_REVISAO)
    return {"esquema": ESQUEMA_FILA, "mes": _mes(em[:10]), "alertas": alertas, "padroes": padroes,
            "ja_no_catalogo": catalogo,
            "novos_no_mes": sum(1 for r in abertos if r["situacao"] == "novo" and r["primeiro_mes"] == _mes(em[:10])),
            "em_revisao_ha_mais_de_30_dias": sum(1 for r in abertos if r["situacao"] == "em_revisao"
                                                  and r["em_revisao_desde"] and r["em_revisao_desde"] < limite)}


def _dias_antes(dia: str, n: int) -> str:
    """Date arithmetic only: the day comes from `em`, never from the clock."""
    return (dt.date.fromisoformat(dia) - dt.timedelta(days=n)).isoformat()


RODAPE = {"pt": "Esta fila nunca cita pessoas e não serve para avaliação de desempenho.",
          "en": "This queue never names people and is not for performance evaluation."}


def _ou(n, t: dict) -> str:
    """The count, or the protection word when it went out without a number (phase 7: the sides below k)."""
    return t["protegido"] if n is None else str(n)


def fila_markdown(f: dict) -> str:
    """The queue report, in PT and EN, with the fixed footer."""
    partes = []
    def quando(a: dict, t: dict) -> str:
        if a["mes"]:
            return a["mes"][:7]
        return f"{t['desde']} {a['desde_mes'][:7]}" if a["desde_mes"] else t["sem_mes"]

    for lingua, t in (("pt", {"titulo": "Padrões novos", "alertas": "Alertas de risco crítico", "padroes": "Padrões",
                              "catalogo": "Já no catálogo", "nenhum": "Nenhum.", "desde": "desde",
                              "sem_mes": "sem mês", "boa": "boa prática", "ma": "má prática",
                              "sem_motivo": "sem motivo", "criticas": "formas críticas",
                              "sem_parafrase": "sem paráfrase (o texto daria a área)", "protegido": "protegido"}),
                      ("en", {"titulo": "New patterns", "alertas": "Critical-risk alerts", "padroes": "Patterns",
                              "catalogo": "Already in the catalog", "nenhum": "None.", "desde": "since",
                              "sem_mes": "no month", "boa": "good practice", "ma": "bad practice",
                              "sem_motivo": "no reason", "criticas": "critical forms",
                              "sem_parafrase": "no paraphrase (the text would reveal the area)",
                              "protegido": "protected"})):
        partes += [f"# {t['titulo']} ({f['mes'][:7]})", "", f"## {t['alertas']}", ""]
        partes += [(f"- **{a['titulo']}** ({a['risco_tipo']}, {a['risco_nivel']}, {quando(a, t)}): {a['descricao']}"
                    if a["titulo"] is not None else
                    f"- **`{a['risco_tipo']}`** ({a['risco_nivel']}, {quando(a, t)}): {t['sem_parafrase']}")
                   for a in f["alertas"]] or [t["nenhum"]]
        partes += ["", f"## {t['padroes']}", ""]
        partes += [f"- **{p['titulo']}** ({p['risco_nivel']}; {p['parece']}; {p['pessoas_distintas']}): "
                   f"{p['descricao']}" for p in f["padroes"]] or [t["nenhum"]]
        partes += ["", f"## {t['catalogo']}", ""]
        for c in f["ja_no_catalogo"]:
            partes.append(f"- `{c['behavior']}` ({c['parece']}; {c['pessoas_distintas']}; "
                          f"{t['boa']} {_ou(c['ocorrencias_boa_pratica'], t)}, "
                          f"{t['ma']} {_ou(c['ocorrencias_ma_pratica'], t)}"
                          + (f", {t['criticas']} {c['variantes_criticas']}" if c["variantes_criticas"] else "") + ")")
            partes += [f"  - {e['titulo']} ({e['parece']}): {e['motivo'] or t['sem_motivo']}" for e in c["encaixes"]]
        if not f["ja_no_catalogo"]:
            partes.append(t["nenhum"])
        partes += ["", f"_{RODAPE[lingua]}_", ""]
    return "\n".join(partes)


# ------------------------------------------------------------------------------------------------ the team decision

def decidir(estado: dict, grupo_id: str, situacao: str, motivo: str, em: str) -> None:
    """The enablement team's decision. The reason goes through the mask and is refused if it replaces
    anything."""
    g = estado["grupos"].get(grupo_id)
    if g is None or g["situacao"] == "ja_no_catalogo":
        raise ValueError("decidir: grupo que não existe, ou do catálogo")
    if situacao not in DECISOES_DO_TIME:
        raise ValueError("decidir: situação fora da lista")
    if not isinstance(motivo, str) or not motivo.strip() or mascara.Mask().text(motivo) != \
            unicodedata.normalize("NFC", motivo):
        raise ValueError("decidir: o motivo é texto sem dado de pessoa")
    g.update(situacao=situacao, decisao_motivo=motivo, decidido_em=em[:10])
    if situacao == "em_revisao":
        g["em_revisao_desde"] = em[:10]


def consolidar_rascunho(estado: dict, grupo_id: str, texto, termos=()) -> bool:
    """Decision 7: swaps the group's consolidated draft for the one the classifier returned, if it passes the
    format (`erros_do_rascunho`), the mask and the forbidden terms, and keeps the group's `name`, `parece` and
    `risco_tipo` (the state's risk does not change through here). Otherwise, the group keeps the draft it had. Returns
    whether it swapped."""
    g = estado["grupos"].get(grupo_id)
    if not g or g.get("titulo") is None or erros_do_rascunho(texto):
        return False
    texto = _normal(texto)
    fm, meta, _ = _partes(texto)
    if (fm["name"], meta["parece"], meta["risco_tipo"]) != (catalogo.PREFIXO + g["titulo"], g["parece"],
                                                             g["risco_tipo"]):
        return False
    for t in textos_do_rascunho(texto):
        if mascara.Mask().text(t) != unicodedata.normalize("NFC", t) or _tem_termo(t, termos):
            return False
    g["rascunho"] = texto
    return True


def rascunho_behavior(estado: dict, grupo_id: str) -> str:
    """The group's provisional `BEHAVIOR.md`, `estado: candidato` (decision 7), with no `ref` or excerpt: the
    consolidated draft (a group from before the decision gets it written in the template), with the forms found at the
    end. The skill `construir-behavior` takes it to the catalog, in calibration; the step is human (the D36 and D58
    filters, built cases and the review request)."""
    g = estado["grupos"][grupo_id]
    if g["titulo"] is None:
        raise ValueError("rascunho: o grupo do catálogo não tem rascunho")
    formas = [v for _, v in sorted(estado["variantes"].items()) if v["grupo_id"] == grupo_id]
    linhas = [rascunho_do_grupo(g).rstrip("\n"), "", "## Formas encontradas", ""]
    linhas += [f"- **{v['titulo']}** ({v['relacao']}): {v['descricao']}" for v in formas] or ["Nenhuma."]
    return "\n".join(linhas) + "\n"


def gravar_rascunho(restrito: Path, estado: dict, grupo_id: str) -> Path:
    destino = Path(restrito) / "descoberta" / "candidatos" / grupo_id / "BEHAVIOR.md"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(rascunho_behavior(estado, grupo_id).encode("utf-8"))
    return destino


def arrumar_rascunhos(restrito: Path, estado: dict) -> dict:
    """I2: after recounting, deletes the draft folder of a group that left the state and rewrites a draft that
    changed (that of a promoted group that lost a variant through the erase, for example). Only touches drafts that
    already exist."""
    base = Path(restrito) / "descoberta" / "candidatos"
    conta = {"rascunhos_apagados": 0, "rascunhos_regravados": 0}
    for pasta in (sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else ()):
        g = estado["grupos"].get(pasta.name)
        if g is None or g["titulo"] is None:
            shutil.rmtree(pasta)
            conta["rascunhos_apagados"] += 1
            continue
        arquivo, texto = pasta / "BEHAVIOR.md", rascunho_behavior(estado, pasta.name).encode("utf-8")
        if not arquivo.is_file() or arquivo.read_bytes() != texto:
            arquivo.write_bytes(texto)
            conta["rascunhos_regravados"] += 1
    return conta


# ------------------------------------------------------------------------------------------------ the round

def pasta_da_rodada(restrito: Path, em: str) -> Path:
    return Path(restrito) / "descoberta" / "rodadas" / em[:10]


def arquivo_do_estado(restrito: Path) -> Path:
    return Path(restrito) / "descoberta" / "estado.json"


def _gravar_pedido(rodada: Path, etapa: str, chave: str, texto: str) -> str:
    caminho = rodada / "pedidos" / etapa / f"{chave}.md"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(texto.encode("utf-8"))
    return str(caminho)


def _gravar_lista(rodada: Path, etapa: str, caminhos: list[str]) -> None:
    (rodada / f"pedidos-{etapa}.txt").write_bytes("".join(f"{etapa}\t{c}\n" for c in caminhos).encode("utf-8"))


def _resposta(rodada: Path, etapa: str, chave: str) -> str | None:
    caminho = rodada / "respostas" / etapa / f"{chave}.json"
    return caminho.read_bytes().decode("utf-8") if caminho.is_file() else None


def gravar_resposta(rodada: Path, etapa: str, chave: str, texto: str) -> None:
    caminho = Path(rodada) / "respostas" / etapa / f"{chave}.json"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(texto.encode("utf-8"))


def _da_amostra(rodada: Path, conversas: list[dict]) -> list[dict]:
    por_id = {c["conversa_id"]: c for c in conversas}
    return [{**por_id[a["conversa_id"]], **a} for a in _ler_json(rodada / "amostra.json") if a["conversa_id"] in por_id]


def preparar_observador(rodada: Path, conversas: list[dict], julgadas=()) -> dict:
    """Step 1: the sample and the observer requests."""
    rodada = Path(rodada)
    escolhidas, resumo = amostra(conversas, julgadas)
    rodada.mkdir(parents=True, exist_ok=True)
    (rodada / ARQ_ID_DA_RODADA).write_bytes(secrets.token_hex(8).encode("utf-8"))  # A1 of 7a: the day is not unique
    (rodada / "amostra.json").write_bytes(_bytes_json(escolhidas))
    por_id = {c["conversa_id"]: c for c in conversas}
    _gravar_lista(rodada, "observador", [_gravar_pedido(rodada, "observador", e["conversa_id"],
                                                        pedido_observador(por_id[e["conversa_id"]]["linhas"]))
                                         for e in escolhidas])
    return resumo


def preparar_cetico(rodada: Path, conversas: list[dict], termos=(), estritos=(), criticos=()) -> dict:
    """Step 3: checks the observer's answer and writes the skeptic request (only for those that found some
    pattern), with the forbidden terms (3e-r1) and the strict rule for the pattern that may become an alert."""
    rodada = Path(rodada)
    conta, caminhos = {"sem_resposta": 0, "fora_do_formato": 0, "sem_padrao": 0, "pedidos": 0}, []
    for c in _da_amostra(rodada, conversas):
        texto = _resposta(rodada, "observador", c["conversa_id"])
        if texto is None:
            conta["sem_resposta"] += 1
        elif erros_observador(texto):
            conta["fora_do_formato"] += 1
        elif not _objeto(texto)[0]["padroes"]:
            conta["sem_padrao"] += 1
        else:
            conta["pedidos"] += 1
            caminhos.append(_gravar_pedido(rodada, "cetico", c["conversa_id"],
                                           pedido_cetico(c["linhas"], _objeto(texto)[0]["padroes"], termos, estritos,
                                                         criticos)))
    _gravar_lista(rodada, "cetico", caminhos)
    return conta


ARQ_VERSAO = "versao_descoberta.txt"
ARQ_ID_DA_RODADA = "id.txt"
# D116 (2): the closing conversations the round takes to the classifier, [{conversa_id, pessoa_id, dia, contagem,
# candidatos}], with the paraphrase only (the job puts them in the round when it opens, `job._parte_descoberta`)
ARQ_FECHO = "fecho.json"


def ler_fecho(rodada: Path) -> list[dict]:
    arq = Path(rodada) / ARQ_FECHO
    return _ler_json(arq) if arq.is_file() else []


def gravar_fecho(rodada: Path, entradas: list[dict]) -> None:
    rodada = Path(rodada)
    rodada.mkdir(parents=True, exist_ok=True)
    (rodada / ARQ_FECHO).write_bytes(_bytes_json(entradas))


def _id_da_rodada(rodada: Path) -> str | None:
    arq = Path(rodada) / ARQ_ID_DA_RODADA
    return arq.read_bytes().decode("utf-8").strip() or None if arq.is_file() else None


def preparar_classificador(rodada: Path, conversas: list[dict], catalogo: list[dict], estado: dict, termos,
                           sal, criticos=None) -> dict:
    """Step 5: closes the debate and writes the classifier request for each candidate. The `criticos` (the
    Installation's; without them, the Core's) stay out of the closing here too (S2 of 7a): a closing stored before the
    Installation hardened a type does not give birth to an alert."""
    rodada = Path(rodada)
    conta = {"sem_resposta_do_cetico": 0, "cetico_fora_do_formato": 0}
    candidatos, caminhos = [], []
    for c in _da_amostra(rodada, conversas):
        obs = _resposta(rodada, "observador", c["conversa_id"])
        if obs is None or erros_observador(obs) or not _objeto(obs)[0]["padroes"]:
            continue
        observador = _objeto(obs)[0]
        cet = _resposta(rodada, "cetico", c["conversa_id"])
        if cet is None:
            conta["sem_resposta_do_cetico"] += 1
            continue
        if erros_cetico(cet, len(observador["padroes"])):
            conta["cetico_fora_do_formato"] += 1
            continue
        novos, c_conta = fechar_debate(c, observador, _objeto(cet)[0], termos, sal)
        for k, v in c_conta.items():
            conta[k] = conta.get(k, 0) + v
        candidatos += novos
    # D116 (2): the closing candidates enter here, with no observer or skeptic in the round (the session already did
    # them)
    do_fecho, conta["fecho"] = candidatos_do_fecho(ler_fecho(rodada), termos, sal, criticos)
    candidatos += do_fecho
    for cand in candidatos:
        lista = parecidos(cand, estado)
        formas = formas_parecidas(cand, estado, lista)
        # the targets the answer may give: the groups (the original of each) and the forms in the list (phase 7)
        cand["parecidos"] = [g["grupo_id"] for g in lista] + [f["forma_id"] for f in formas]
        caminhos.append(_gravar_pedido(rodada, "classificador", cand["candidato_id"],
                                       pedido_classificador(cand, catalogo, lista, formas=formas)))
    (rodada / "candidatos.json").write_bytes(_bytes_json(candidatos))
    (rodada / "contagens.json").write_bytes(_bytes_json(conta))
    # N2 of 7a in 3e-r3: the version of what the classifier read in these requests, so each form takes it to the table
    (rodada / ARQ_VERSAO).write_bytes((catalogo[0]["versao_descoberta"] if catalogo else "").encode("utf-8"))
    _gravar_lista(rodada, "classificador", caminhos)
    return conta


def _de_novo(rodada: Path) -> dict[str, list[str]]:
    """The requests that already went back to the agent because of the long reason, per stage."""
    arq = Path(rodada) / "de-novo.json"
    return _ler_json(arq) if arq.is_file() else {}


def _marcar_de_novo(rodada: Path, etapa: str, chave: str) -> None:
    marcados = _de_novo(rodada)
    marcados[etapa] = sorted(set(marcados.get(etapa, [])) | {chave})
    (Path(rodada) / "de-novo.json").write_bytes(_bytes_json(marcados))


def _so_motivo_longo(texto, alvos, nomes_catalogo) -> bool:
    return (erros_classificador(texto, alvos, nomes_catalogo) == [ERRO_MOTIVO_LONGO]
            and not erros_classificador(texto, alvos, nomes_catalogo, motivo_longo_vale=True))


def _classificacao(rodada: Path, etapa: str, chave: str, alvos, nomes_catalogo=()) -> dict | None:
    """The valid answer, or None. One that only has the long reason, after the retry, goes on with
    `MOTIVO_LONGO_DEMAIS`."""
    texto = _resposta(rodada, etapa, chave)
    if texto is None:
        return None
    if not erros_classificador(texto, alvos, nomes_catalogo):
        return _objeto(texto)[0]
    if chave in _de_novo(rodada).get(etapa, []) and _so_motivo_longo(texto, alvos, nomes_catalogo):
        return {**_objeto(texto)[0], "motivo": MOTIVO_LONGO_DEMAIS}
    return None


def _alvos(rodada: Path, etapa: str, chave: str, nomes_catalogo=()) -> tuple[list, list]:
    """(groups, catalog names) against which the request's answer is checked."""
    if etapa == "juntar":
        return _ler_json(Path(rodada) / "juntar.json")[chave], []
    cand = next(c for c in _ler_json(Path(rodada) / "candidatos.json") if c["candidato_id"] == chave)
    return cand["parecidos"], list(nomes_catalogo)


def pedir_de_novo(rodada: Path, etapa: str, nomes_catalogo=()) -> int:
    """The manual mode of the long reason (3e-r2): an answer that fails only on it goes back to the agent once.
    The request gets the second-try note with the error, the answer is removed and the request stays pending. Returns
    how many went back."""
    rodada = Path(rodada)
    if etapa not in ETAPAS_COM_MOTIVO or not (rodada / f"pedidos-{etapa}.txt").is_file():
        return 0
    ja = set(_de_novo(rodada).get(etapa, []))
    n = 0
    for linha in (rodada / f"pedidos-{etapa}.txt").read_bytes().decode("utf-8").splitlines():
        if not linha.strip():
            continue
        caminho = Path(linha.split("\t", 1)[1])
        chave = caminho.stem
        texto = _resposta(rodada, etapa, chave)
        if chave in ja or texto is None or not _so_motivo_longo(texto, *_alvos(rodada, etapa, chave, nomes_catalogo)):
            continue
        caminho.write_bytes((caminho.read_bytes().decode("utf-8") + "\n\n" + modelo_mod.NOTA_DA_SEGUNDA_VOLTA
                             + "\n- " + ERRO_MOTIVO_LONGO).encode("utf-8"))
        (rodada / "respostas" / etapa / f"{chave}.json").unlink()
        _marcar_de_novo(rodada, etapa, chave)
        n += 1
    return n


def preparar_juntar(rodada: Path) -> dict:
    """Step 6, the 2nd pass: with 2 or more `novo` candidates in the round, writes the request of each new one,
    from the second on, against the new ones before it (the most similar, up to `PARECIDOS`). Without this, two of the
    same pattern in the same round became two groups, because the 1st pass only sees the groups from before the
    round."""
    rodada = Path(rodada)
    candidatos = _ler_json(rodada / "candidatos.json") if (rodada / "candidatos.json").is_file() else []
    novos = [c for c in candidatos
             if (_classificacao(rodada, "classificador", c["candidato_id"], c["parecidos"]) or {}).get("classe") == "novo"]
    irmaos, caminhos = {}, []
    if len(novos) >= 2:
        for i, cand in enumerate(novos[1:], 1):
            antes = [{"grupo_id": n["candidato_id"], "titulo": n["nome"], "descricao": n["intencao"],
                      "rascunho": n.get("rascunho")} for n in novos[:i]]
            lista = _mais_parecidos(cand, antes, PARECIDOS)
            irmaos[cand["candidato_id"]] = [g["grupo_id"] for g in lista]
            caminhos.append(_gravar_pedido(rodada, "juntar", cand["candidato_id"], pedido_juntar(cand, lista)))
    (rodada / "juntar.json").write_bytes(_bytes_json(irmaos))
    _gravar_lista(rodada, "juntar", caminhos)
    return {"novos": len(novos), "pedidos": len(caminhos)}


def validador(rodada: Path, etapa: str, chave: str, nomes_catalogo=()):
    """The format validator of a request (the one of `julgar_dossies`, which has the second try)."""
    rodada = Path(rodada)
    if etapa == "observador":
        return erros_observador
    if etapa == "cetico":
        n = len(_objeto(_resposta(rodada, "observador", chave))[0]["padroes"])
        return lambda t: erros_cetico(t, n)
    alvos, nomes = _alvos(rodada, etapa, chave, nomes_catalogo)
    voltas: list[list[str]] = []

    def validar(t) -> list[str]:
        """On the retry requested only for the long reason (3e-r2), the long reason passes; `consolidar` swaps
        it."""
        erros = erros_classificador(t, alvos, nomes, motivo_longo_vale=voltas[-1:] == [[ERRO_MOTIVO_LONGO]])
        voltas.append(erros)
        return erros
    return validar


def responder_com_modelo(rodada: Path, etapa: str, modelo, orcamento: int | None, nomes_catalogo=(),
                         sistema: str = "", usos: list | None = None) -> dict:
    """The automatic mode of a step: one `modelo.julgar_dossies` per request, with its validator, and the token
    budget deducted on each one. Each call carries the stage schema (`esquema_da_etapa`), and the answer goes through
    the validator anyway. Writes the valid answers. {resumo, uso}; the usage goes to the cost in the `descoberta`
    stage. Phase 7 critique: a request that already has an answer (a round that stopped at the budget and continues in
    another load) is not paid for again; and `usos`, when given, receives the usage of each request as soon as it
    comes back (it is not lost in an exception)."""
    rodada = Path(rodada)
    esquema = esquema_da_etapa(etapa)
    lista = (rodada / f"pedidos-{etapa}.txt").read_bytes().decode("utf-8")
    pedidos, _ = modelo_mod.ler_dossies(lista)
    resumo = {"pedidos": len(pedidos), "respondidos": 0, "sem_resposta": 0, "fora_por_orcamento": 0, "tokens": 0}
    uso: dict[str, dict] = {}
    for i, (_, caminho) in enumerate(pedidos):
        chave = Path(caminho).stem
        if (rodada / "respostas" / etapa / f"{chave}.json").is_file():
            resumo["respondidos"] += 1
            continue
        restante = None if orcamento is None else orcamento - resumo["tokens"]
        if restante is not None and restante <= 0:
            resumo["fora_por_orcamento"] = sum(not (rodada / "respostas" / etapa / f"{Path(c).stem}.json").is_file()
                                               for _, c in pedidos[i:])
            break
        r = modelo_mod.julgar_dossies([(etapa, caminho)], modelo, validador(rodada, etapa, chave, nomes_catalogo),
                                      restante, sistema, esquema=esquema)
        if usos is not None:
            usos.extend(r["uso"])
        resumo["tokens"] += r["resumo"]["tokens"]
        for j in r["julgados"]:
            gravar_resposta(rodada, etapa, chave, j["texto"])
            resumo["respondidos"] += 1
            if etapa in ETAPAS_COM_MOTIVO and j["voltas"] > 1 and _so_motivo_longo(
                    j["texto"], *_alvos(rodada, etapa, chave, nomes_catalogo)):
                _marcar_de_novo(rodada, etapa, chave)
        resumo["sem_resposta"] += not r["julgados"]
        for u in r["uso"]:
            soma = uso.setdefault(u["modelo"], {**{k: 0 for k in u if k not in ("dimensao", "modelo")},
                                                "etapa": "descoberta", "modelo": u["modelo"]})
            for k, v in u.items():
                if k not in ("dimensao", "modelo"):
                    soma[k] += v
    return {"resumo": resumo, "uso": [uso[m] for m in sorted(uso)]}


def consolidar(rodada: Path, destino, estado_arquivo: Path, sal, nomes_catalogo, config: dict | None,
               carregado_em: str, textos_individuais: bool = True, congela_dias: int | None = None) -> dict:
    """Step 7: applies the classifier answers (the 2nd pass joins a new one to the group of an earlier new one
    in the round), writes the occurrences, publishes and deletes the round folder (which has the masked text). The
    summary carries the final classes, to measure `ja_no_catalogo` against `novo` (E5), and how many the 2nd pass
    joined.
    With `textos_individuais` off (the Installation key), the occurrence goes out without the excerpt and without the
    why. With `congela_dias`, the closed months of the variations are not recalculated (`publicar`, with the day of
    `carregado_em`)."""
    rodada = Path(rodada)
    estado = ler_estado(estado_arquivo)
    # pessoas-10 of the 0.12.2 audit: the round id (written when it opens; the day is not enough, A1 of 7a) goes to the
    # state in the same write as its sum. If the folder was left over (the failure came after the state and before the
    # rmtree), it is just removed: the sample does not enter the alerts again. The list keeps only the ids of the
    # folders that still exist
    rid = _id_da_rodada(rodada)
    abertas = {_id_da_rodada(r) for r in rodada.parent.iterdir()} if rodada.parent.is_dir() else set()
    estado["rodadas_consolidadas"] = [i for i in estado["rodadas_consolidadas"] if i in abertas]
    if rid and rid in estado["rodadas_consolidadas"]:
        shutil.rmtree(rodada)
        estado["rodadas_consolidadas"].remove(rid)
        gravar_estado(estado_arquivo, estado)
        return {"ja_consolidada": True}
    candidatos = _ler_json(rodada / "candidatos.json") if (rodada / "candidatos.json").is_file() else []
    conta = _ler_json(rodada / "contagens.json") if (rodada / "contagens.json").is_file() else {}
    irmaos = _ler_json(rodada / "juntar.json") if (rodada / "juntar.json").is_file() else {}
    versao = (rodada / ARQ_VERSAO).read_bytes().decode("utf-8").strip() if (rodada / ARQ_VERSAO).is_file() else ""
    classes = {k: 0 for k in CLASSES}
    linhas, sem_classe, juntados, longos, forma_do_novo, riscos = [], 0, 0, 0, {}, {}
    consolidados = {True: 0, False: 0}  # decision 7: the consolidated draft the classifier returned
    # D118: the team on the conversation day, by the same rule as `person_behavior_observation` (that of
    # `judged_conversation`; without it, the person's); and the terms with the roster teams, as in the skeptic
    individuais = destino.individuais()
    pessoas_time = {p["person_id"]: p.get("team_id") for p in individuais["person"]}
    time_da_conversa = {c["conversation_id"]: c.get("team_id_at_time")
                        for c in individuais.get("judged_conversation", [])}
    termos = termos_proibidos(sorted({t for t in pessoas_time.values() if t}), config)
    for cand in candidatos:
        cid = cand["candidato_id"]
        resposta = _classificacao(rodada, "classificador", cid, cand["parecidos"], nomes_catalogo)
        if resposta is None:
            sem_classe += 1
            continue
        novo = resposta["classe"] == "novo"
        if novo and cid in irmaos:
            junta = _classificacao(rodada, "juntar", cid, irmaos[cid])
            if junta and junta["classe"] != "novo" and junta["alvo"] in forma_do_novo:
                # phase 7: the target is the form the earlier new one fell into (the duplicate adds to it; the variant
                # goes to its group)
                resposta, juntados = {**junta, "alvo": forma_do_novo[junta["alvo"]]}, juntados + 1
        classes[_classe_final(estado, resposta)] += 1
        longos += resposta.get("motivo") == MOTIVO_LONGO_DEMAIS
        time_id = time_da_conversa.get(cand["conversa_id"]) or pessoas_time.get(cand["pessoa_id"])
        linha = aplicar_classificacao(estado, cand, resposta, sal, carregado_em, versao or None, time_id)
        if resposta["classe"] in ("duplicata_de", "variante_de") and resposta.get("rascunho") is not None:
            ok = consolidar_rascunho(estado, linha["new_behavior_id"], resposta["rascunho"], termos)
            consolidados[ok] += 1
        if novo:  # the next one that joins this one goes to its form, even if it joined another
            forma_do_novo[cid] = linha["variation_id"]
        linhas.append(linha)
        riscos[linha["variation_id"]] = riscos_da_linha(estado, linha, cand["risco_tipo"])
    textos = textos_da_descoberta(linhas, riscos, termos, tipos_criticos(config))
    if not textos_individuais:
        textos["desligados"] = sum(o.get(c) is not None for o in linhas for c in ("evidence", "rationale"))
        for o in linhas:
            o["evidence"] = o["rationale"] = None
    if linhas:
        destino.gravar_ocorrencias_descoberta(linhas)
    amostrados = _ler_json(rodada / "amostra.json") if (rodada / "amostra.json").is_file() else []
    amostrados += ler_fecho(rodada)  # D116 (2): whoever came through the closing counts in the alert people, as in K
    alertas = estado["alertas"]
    alertas["pessoas_desde"] = sorted(set(alertas["pessoas_desde"]) | {a["pessoa_id"] for a in amostrados})
    for a in amostrados:  # I1: per month, so the alert only carries the month that had `K_ALERTA` people
        mes = _mes(a["dia"])
        alertas["pessoas_por_mes"][mes] = sorted(set(alertas["pessoas_por_mes"].get(mes, [])) | {a["pessoa_id"]})
    publicado = publicar(destino, estado, pessoas_time, config, sal=sal, hoje=carregado_em[:10],
                         congela_dias=congela_dias)
    rascunhos = arrumar_rascunhos(Path(estado_arquivo).parent.parent, estado)
    descartadas, estado["rodadas_descartadas_pelo_apagar"] = estado["rodadas_descartadas_pelo_apagar"], 0
    if rid:
        estado["rodadas_consolidadas"].append(rid)
    gravar_estado(estado_arquivo, estado)
    shutil.rmtree(rodada)
    if rid:  # the folder is gone: the id goes too (if this write fails, the next consolidation removes it)
        estado["rodadas_consolidadas"].remove(rid)
        gravar_estado(estado_arquivo, estado)
    return {**conta, "classes": classes, "sem_classificacao": sem_classe, "juntados_na_rodada": juntados,
            "motivos_longos_demais": longos, "ocorrencias": len(linhas), "rodadas_descartadas_pelo_apagar": descartadas,
            "rascunhos_consolidados": consolidados[True], "rascunhos_consolidados_recusados": consolidados[False],
            "textos": textos, **rascunhos, **publicado}


def republicar(restrito: Path, destino, config: dict | None = None, sal=None, hoje: str | None = None,
               congela_dias: int | None = None) -> dict:
    """Recounts from the state and publishes, outside the consolidation. Without a state, nothing. Counts only.

    Phase 7 ("clean and delay", product owner decision): the job no longer calls it after the erase (that was
    pessoas-4 of the 0.12.2 audit), because a publication of the erase alone, compared with the previous one, would
    isolate the person. The count without them goes out at the next consolidation, together with what it brings. It
    stays for the tests and for a manual use by the admin."""
    caminho = arquivo_do_estado(restrito)
    if not caminho.is_file():
        return {}
    estado = ler_estado(caminho)
    pessoas_time = {p["person_id"]: p.get("team_id") for p in destino.individuais()["person"]}
    publicado = publicar(destino, estado, pessoas_time, config, sal=sal, hoje=hoje, congela_dias=congela_dias)
    rascunhos = arrumar_rascunhos(Path(restrito), estado)
    gravar_estado(caminho, estado)
    return {**rascunhos, **publicado}


def tirar_pessoas(restrito: Path, pessoa_ids) -> int:
    """The erase in the restricted storage (the merge calls it together with `custo_rodada.tirar_pessoas`):
    removes the people from the accumulated alert sample (overall and per month, I1) and deletes any not yet
    consolidated round that has a conversation of theirs, with the others' conversations (the safe side). Returns how
    many rounds were removed and counts them in the state, for the summary of the next consolidation (I4). The
    occurrences leave through `DO_APAGAR`; the next publication recounts and tidies the drafts (I2)."""
    fora, n = set(pessoa_ids), 0
    base = Path(restrito) / "descoberta" / "rodadas"
    for rodada in (sorted(base.iterdir()) if base.is_dir() else ()):
        a = rodada / "amostra.json"
        if any(x["pessoa_id"] in fora for x in (_ler_json(a) if a.is_file() else []) + ler_fecho(rodada)):
            shutil.rmtree(rodada)
            n += 1
    caminho = arquivo_do_estado(restrito)
    if caminho.is_file() or n:
        estado = ler_estado(caminho)
        alertas = estado["alertas"]
        alertas["pessoas_desde"] = [p for p in alertas["pessoas_desde"] if p not in fora]
        alertas["pessoas_por_mes"] = {m: [p for p in ps if p not in fora] for m, ps in alertas["pessoas_por_mes"].items()
                                      if any(p not in fora for p in ps)}
        estado["rodadas_descartadas_pelo_apagar"] += n
        gravar_estado(caminho, estado)
    return n
