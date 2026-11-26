"""D115, the practice test bridge: what the plugin publishes in the registry, loaded into the people tables.

The plugin pushes, through an accepted request, a `pratica/<projeto>/<conversa>.jsonl` to the practice branch of the
registry repository, one `pratica-registro/1` line per judged occurrence (`bep/esquemas/pratica-registro/1.schema.json`):
no excerpt, no event id and no record of who wrote it. Here:
- **the origin** comes from outside, through the format (`ponta`, `arquivos`, `ler` and `autores`, those of the conduct
  origin): the module does not import `plataforma/tabelas/` nor `registro.py` (D-P1, D-P23) and repeats in its own
  source what it needs;
- **the marker** is the tip commit: the same tip is not read again (`job.rodar`, `reler` rereads everything); since
  the request only appends, reading the whole branch at each new tip is incremental through what the destination
  already has (a conversation already judged with the same pair of versions does not come back, the `--manual` path);
- **the person** is the project owner: the account (`login`) of the first author of the `projeto/<projeto>` branch,
  the same owner rule as in the funnel (repeated here, D-P23). Only someone `identidade_de` recognizes gets in (the
  roster, or the closed list of the test bridge, account → identity); the pseudonym is the HMAC of the identity with
  the salt, as in the rest of the module. The account does not leave here. The module has no consent (2026-11-25):
  consent on the plugin side belongs to the plugin;
- **the file** becomes `person-consolidated/1` (one line for the conversation and one per occurrence, `ref` null,
  `adaptador` null, `estado` julgada) and goes through `contrato.validate_consolidated`. The `proficiencia` is not
  pushed (C4 of 7a): it comes back with a column, a decision and a notice.

D116 (2): the same request may carry `descoberta/<projeto>/<conversa>.jsonl`, the discovery from the closing
(`descoberta-registro/1`, the paraphrase only). `ler_fecho` reads it with the same owner and the same cutoff; the job
takes it to discovery, which checks the mask and the forbidden terms again.

Rejections per file, with the reason name only: `fora_do_caminho`, `sem_autor`, `fora_do_cadastro`,
`fora_do_contrato` and `antes_do_inicio`. No message carries a line value, account or path.
"""

from __future__ import annotations

import json
import re

import contrato

PASTA = "pratica/"
PREFIXO_DA_BRANCH_DO_PROJETO = "projeto/"
ESQUEMA = "pratica-registro/1"
MARCA = "pratica:"
CAMINHO = re.compile(r"pratica/([a-z0-9]+(?:-[a-z0-9]+)*-[a-z0-9]{4})/([A-Za-z0-9][A-Za-z0-9._-]{0,79})\.jsonl")
# the conversation fields, equal in every line of the file (those of `registro.CAMPOS_DA_CONVERSA_NA_PRATICA`)
DA_CONVERSA = ("projeto", "conversa", "julgado_em", "dia", "superficie", "fonte_tipo", "contexto_bep", "degrau",
               "nivel_fonte", "idioma", "eventos", "dimensoes_com_gatilho", "versao_catalogo",
               "versao_juiz", "juizes")
DA_OCORRENCIA = ("behavior", "dimensao", "n", "veredito", "motivo_na", "clausula_id", "etapa", "conduzida",
                 "confirmada", "julgado_por")
CAMPOS = frozenset(("esquema",) + DA_CONVERSA + DA_OCORRENCIA)
# each occurrence field of the practice file, by its `person-consolidated/1` name
DA_OCORRENCIA_NO_CONSOLIDADO = {"behavior": "behavior", "dimensao": "dimension", "n": "n", "veredito": "verdict",
                                "motivo_na": "na_reason", "clausula_id": "clause_id", "etapa": "step",
                                "conduzida": "guided", "confirmada": "confirmed", "julgado_por": "judged_by"}
MOTIVOS = ("fora_do_caminho", "sem_autor", "fora_do_cadastro", "fora_do_contrato", "antes_do_inicio")


def marca(ponta: str | None) -> str:
    """The source marker: the tip commit, or `pratica:sem_branch`."""
    return MARCA + (ponta or "sem_branch")


def dono(autores) -> str | None:
    """The account (`login`) of the branch's first author, or None (the rule of `funil.dono_da_branch`, repeated,
    D-P23)."""
    primeiro = (list(autores or []) or [None])[0] or {}
    return str(primeiro["login"]) if isinstance(primeiro, dict) and primeiro.get("login") else None


def para_consolidado(texto: str, projeto: str, conversa: str, pessoa_id: str, sal) -> list[dict]:
    """The `person-consolidated/1` lines of a practice file. Outside the format, `ValueError` with no value."""
    try:
        linhas = [json.loads(l) for l in texto.replace("\r\n", "\n").split("\n") if l.strip()]
    except ValueError:
        raise ValueError("não é JSON") from None
    if not linhas or any(not isinstance(l, dict) or set(l) != CAMPOS or l["esquema"] != ESQUEMA for l in linhas):
        raise ValueError(f"fora do {ESQUEMA}")
    if any((l["projeto"], l["conversa"]) != (projeto, conversa) for l in linhas):
        raise ValueError("o projeto ou a conversa não são os do caminho")
    if len({json.dumps({k: l[k] for k in DA_CONVERSA}, sort_keys=True) for l in linhas}) != 1:
        raise ValueError("os campos da conversa mudam de uma linha para outra")
    c = linhas[0]
    cid = contrato.conversation_id(conversa, sal)
    saida = [{"schema": contrato.CONSOLIDATED_SCHEMA, "type": "conversa", "conversation_id": cid, "person_id": pessoa_id,
              "surface": c["superficie"], "source_type": c["fonte_tipo"],
              "adapter": None, "bep_context": c["contexto_bep"], "rung": c["degrau"], "events": c["eventos"],
              "triggered_dimensions": c["dimensoes_com_gatilho"], "judged_at": c["julgado_em"], "day": c["dia"],
              "catalog_version": c["versao_catalogo"], "judge_version": c["versao_juiz"], "judges": c["juizes"],
              "source_level": c["nivel_fonte"], "language": c["idioma"], "status": "julgada"}]
    saida += [{"schema": contrato.CONSOLIDATED_SCHEMA, "type": "ocorrencia", "conversation_id": cid,
               "person_id": pessoa_id, **{DA_OCORRENCIA_NO_CONSOLIDADO[k]: l[k] for k in DA_OCORRENCIA}, "ref": None}
              for l in linhas]
    if contrato.validate_consolidated(saida):
        raise ValueError("fora do person-consolidated/1")
    return saida


def _da_dona(origem, ponta: str, pasta: str, caminho_re, identidade_de, sal) -> tuple[list[tuple], list[str]]:
    """([(caminho, projeto, conversa, pessoa_id, identidade)], recusas) of the files in `pasta` at the tip: the path in
    the format and the project with an owner in the roster (or in the test bridge list)."""
    caminhos = sorted(c for c, s in origem.arquivos(ponta).items() if c.startswith(pasta) and s)
    recusas, validos, donos = [], [], {}
    for caminho in caminhos:
        m = caminho_re.fullmatch(caminho)
        if not m:
            recusas.append("fora_do_caminho")
            continue
        projeto = m.group(1)
        if projeto not in donos:
            donos[projeto] = dono(origem.autores(PREFIXO_DA_BRANCH_DO_PROJETO + projeto))
        if donos[projeto] is None:
            recusas.append("sem_autor")
            continue
        identidade = identidade_de(donos[projeto])
        if not identidade:
            recusas.append("fora_do_cadastro")
            continue
        validos.append((caminho, projeto, m.group(2), contrato.person_id(identidade, sal), identidade))
    return validos, recusas


def antes_do_inicio(dia, identidade, desde_de) -> bool:
    """C2 of the D115 critique, the module side: a conversation whose day is before the day observation starts
    (`desde_de(identidade)`, the roster's `since`) is left out, like the collection one (`fontes.interface`). By day.
    Without `desde_de` (the closed list of the test bridge) or without the person's `desde`, there is no cutoff. With
    `desde`, an unreadable day is also left out."""
    if desde_de is None:
        return False
    desde = desde_de(identidade)
    if desde is None:
        return False
    return not (isinstance(desde, str) and isinstance(dia, str) and bool(_DIA.fullmatch(dia)) and dia >= desde[:10])


def ler(origem, identidade_de, sal, ponta: str | None = None, desde_de=None) -> tuple[list[dict], list[str]]:
    """(the consolidated lines, the rejection reasons, one per rejected file, in path order) of the practice branch
    at `ponta` (without it, the origin's). `identidade_de(conta)` returns the person's identity in the roster, or
    None; `desde_de(identidade)`, the start of their observation, and a conversation before it is rejected
    (`antes_do_inicio`). The origin's failures propagate (the job counts them as a source failure, by type only)."""
    ponta = ponta or origem.ponta()
    if not ponta:
        return [], []
    linhas = []
    validos, recusas = _da_dona(origem, ponta, PASTA, CAMINHO, identidade_de, sal)
    textos = origem.ler(ponta, [v[0] for v in validos]) if validos else {}
    for caminho, projeto, conversa, pid, identidade in validos:
        try:
            novas = para_consolidado(textos.get(caminho, ""), projeto, conversa, pid, sal)
        except ValueError:
            recusas.append("fora_do_contrato")
            continue
        if antes_do_inicio(novas[0]["day"], identidade, desde_de):
            recusas.append("antes_do_inicio")
            continue
        linhas += novas
    return linhas, recusas


# --------------------------------------------------------------------------------------------- D116 (2), the closing

PASTA_DESCOBERTA = "descoberta/"
ESQUEMA_DESCOBERTA = "descoberta-registro/1"
CAMINHO_DESCOBERTA = re.compile(
    r"descoberta/([a-z0-9]+(?:-[a-z0-9]+)*-[a-z0-9]{4})/([A-Za-z0-9][A-Za-z0-9._-]{0,79})\.jsonl")
DA_LINHA = ("esquema", "tipo", "projeto", "conversa", "dia", "versao_sessao")
CONTAGENS = ("padroes", "descartado_pelo_cetico", "recusado_por_prova", "recusado_por_dado", "recusado_por_termo",
             "recusado_por_copia", "retido_por_risco", "candidatos")
PARAFRASE = ("nome", "intencao", "gatilho", "ato", "situacao", "modo")
# those of `descoberta.RISCO_TIPOS` and `descoberta.PARECE` (the plugin's schema fixes them; there is a test)
RISCO_TIPOS = ("exposicao_de_dados", "credencial", "acao_irreversivel_sem_conferir", "decisao_sem_verificacao",
               "regra_da_empresa", "nenhum")
# S2 of D116: the critical ones from the Core table (`descoberta.tipos_criticos()`, `registro.TIPOS_CRITICOS_DA_DESCOBERTA`)
# are not pushed with the paraphrase; a file that carries one of them is outside the contract, as in the registry check
CRITICOS_DO_CORE = ("credencial", "exposicao_de_dados")
PARECE = ("boa_pratica", "ma_pratica")
TEXTO_MAXIMO = 400
_NOME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_DIA = re.compile(r"\d{4}-\d{2}-\d{2}")
_VERSAO = re.compile(r"[0-9a-f]{12}")
_DADO_REAL = re.compile(r"R\$\s*\d|\b[\w.+-]+@[\w-]+\.[\w.]+\b")  # the registry's (`registro.DADO_REAL`), repeated


def _inteiro(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def para_fecho(texto: str, projeto: str, conversa: str, pessoa_id: str, sal) -> dict:
    """{conversa_id, pessoa_id, dia, contagem, candidatos} of a `descoberta-registro/1` file, with the registry's
    request check repeated (D-P23): the count first, the candidates in order and as many as it says, the closed
    fields, the project and conversation from the path, the same day and version. Otherwise, `ValueError` with no
    value."""
    try:
        linhas = [json.loads(l) for l in texto.replace("\r\n", "\n").split("\n") if l.strip()]
    except ValueError:
        raise ValueError("não é JSON") from None
    if not linhas or not all(isinstance(l, dict) for l in linhas) or _DADO_REAL.search(texto):
        raise ValueError(f"fora do {ESQUEMA_DESCOBERTA}")
    cont, cands = linhas[0], linhas[1:]
    ok = (set(cont) == set(DA_LINHA + CONTAGENS) and cont["tipo"] == "contagem"
          and all(_inteiro(cont[k]) for k in CONTAGENS) and cont["candidatos"] == len(cands)
          and all(set(c) == set(DA_LINHA + ("ordem",) + PARAFRASE + ("parece", "risco_tipo"))
                  and c["tipo"] == "candidato" and c["ordem"] == i
                  and all(isinstance(c[k], str) and c[k].strip() and len(c[k]) <= TEXTO_MAXIMO for k in PARAFRASE)
                  and _NOME.fullmatch(c["nome"]) and c["parece"] in PARECE and c["risco_tipo"] in RISCO_TIPOS
                  and c["risco_tipo"] not in CRITICOS_DO_CORE
                  for i, c in enumerate(cands, 1))
          and all(l["esquema"] == ESQUEMA_DESCOBERTA and (l["projeto"], l["conversa"]) == (projeto, conversa)
                  for l in linhas)
          and len({(l["dia"], l["versao_sessao"]) for l in linhas}) == 1
          and isinstance(cont["dia"], str) and _DIA.fullmatch(cont["dia"])
          and isinstance(cont["versao_sessao"], str) and _VERSAO.fullmatch(cont["versao_sessao"]))
    if not ok:
        raise ValueError(f"fora do {ESQUEMA_DESCOBERTA}")
    return {"conversa_id": contrato.conversation_id(conversa, sal), "pessoa_id": pessoa_id, "dia": cont["dia"],
            "contagem": {k: cont[k] for k in CONTAGENS},
            "candidatos": [{k: c[k] for k in ("ordem",) + PARAFRASE + ("parece", "risco_tipo")} for c in cands]}


def ler_fecho(origem, identidade_de, sal, ponta: str | None = None, desde_de=None) -> tuple[list[dict], list[str]]:
    """D116 (2): (the closing conversations, the rejections per file) from the `descoberta/` folder of the same
    branch, with the same owner and the same cutoff by the practice's observation start. The job takes them to
    discovery, which checks the mask and the terms again."""
    ponta = ponta or origem.ponta()
    if not ponta:
        return [], []
    validos, recusas = _da_dona(origem, ponta, PASTA_DESCOBERTA, CAMINHO_DESCOBERTA, identidade_de, sal)
    textos = origem.ler(ponta, [v[0] for v in validos]) if validos else {}
    entradas = []
    for caminho, projeto, conversa, pid, identidade in validos:
        try:
            e = para_fecho(textos.get(caminho, ""), projeto, conversa, pid, sal)
        except ValueError:
            recusas.append("fora_do_contrato")
            continue
        if antes_do_inicio(e["dia"], identidade, desde_de):
            recusas.append("antes_do_inicio")
            continue
        entradas.append(e)
    return entradas, recusas


def identidades_da_lista(contas: dict):
    """The test bridge without a roster: the closed list {conta: identidade} of who is in scope (with the product
    owner's OK). An account outside it does not get in. Without a list, nobody gets in."""
    if not isinstance(contas, dict) or any(not isinstance(k, str) or not isinstance(v, str) or not v.strip()
                                           for k, v in contas.items()):
        raise ValueError("a lista de contas deve ser um objeto conta → identidade, com textos")
    chaves = {k.strip().lower(): v for k, v in contas.items()}
    return lambda conta: chaves.get(str(conta).strip().lower())
