"""D115, a ponte de teste da prática: o que o plugin publica no registro, carregado nas tabelas de pessoas.

O plugin sobe, por pedido aceito, um `pratica/<projeto>/<conversa>.jsonl` na branch da prática do repositório do
registro, uma linha `pratica-registro/1` por ocorrência julgada (`bep/esquemas/pratica-registro/1.schema.json`): sem
trecho, sem o id do evento e sem quem gravou. Aqui:
- **a origem** vem de fora, pelo formato (`ponta`, `arquivos`, `ler` e `autores`, os da origem da conduta): o módulo
  não importa `plataforma/tabelas/` nem o `registro.py` (D-P1, D-P23) e repete no código dele o que precisa;
- **a marca** é o commit da ponta: a mesma ponta não volta a ser lida (`job.rodar`, `reler` relê tudo); como o
  pedido só acrescenta, ler a branch inteira a cada ponta nova é incremental pelo que o destino já tem (a conversa já
  julgada com o mesmo par de versões não volta, o caminho do `--manual`);
- **a pessoa** é a dona do projeto: a conta (`login`) do primeiro autor da branch `projeto/<projeto>`, a mesma regra
  do dono no funil (repetida aqui, D-P23). Só entra quem `identidade_de` reconhece (o cadastro, ou a lista fechada da
  ponte de teste, conta → identidade); o pseudônimo é o HMAC da identidade com o sal, como no resto do módulo. A conta
  não sai daqui. O módulo não tem aceite (2026-11-25): o consentimento do lado do plugin é do plugin;
- **o arquivo** vira `consolidado-pessoa/1` (uma linha da conversa e uma por ocorrência, `ref` nulo, `adaptador`
  nulo, `estado` julgada) e passa pelo `contrato.validar_consolidado`. A `proficiencia` não sobe (C4 da 7a): volta
  com coluna, decisão e aviso.

D116 (2): no mesmo pedido pode vir o `descoberta/<projeto>/<conversa>.jsonl`, a descoberta do fecho
(`descoberta-registro/1`, só a paráfrase). `ler_fecho` o lê com a mesma dona e o mesmo corte; o job o leva à
descoberta, que confere de novo a máscara e os termos proibidos.

Recusas por arquivo, só com o código: `fora_do_caminho`, `sem_autor`, `fora_do_cadastro`, `fora_do_contrato` e
`antes_do_inicio`. Nenhuma mensagem traz valor de linha, conta ou caminho.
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
# os campos da conversa, iguais em toda linha do arquivo (os do `registro.CAMPOS_DA_CONVERSA_NA_PRATICA`)
DA_CONVERSA = ("projeto", "conversa", "julgado_em", "dia", "superficie", "fonte_tipo", "contexto_bep", "degrau",
               "nivel_fonte", "idioma", "eventos", "dimensoes_com_gatilho", "versao_catalogo",
               "versao_juiz", "juizes")
DA_OCORRENCIA = ("behavior", "dimensao", "n", "veredito", "motivo_na", "clausula_id", "etapa", "conduzida",
                 "confirmada", "julgado_por")
CAMPOS = frozenset(("esquema",) + DA_CONVERSA + DA_OCORRENCIA)
MOTIVOS = ("fora_do_caminho", "sem_autor", "fora_do_cadastro", "fora_do_contrato", "antes_do_inicio")


def marca(ponta: str | None) -> str:
    """A marca da fonte: o commit da ponta, ou `pratica:sem_branch`."""
    return MARCA + (ponta or "sem_branch")


def dono(autores) -> str | None:
    """A conta (`login`) do primeiro autor da branch, ou None (a regra do `funil.dono_da_branch`, repetida, D-P23)."""
    primeiro = (list(autores or []) or [None])[0] or {}
    return str(primeiro["login"]) if isinstance(primeiro, dict) and primeiro.get("login") else None


def para_consolidado(texto: str, projeto: str, conversa: str, pessoa_id: str, sal) -> list[dict]:
    """As linhas `consolidado-pessoa/1` de um arquivo da prática. Fora do formato, `ValueError` sem valor."""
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
    cid = contrato.conversa_id(conversa, sal)
    saida = [{"esquema": contrato.ESQUEMA_CONSOLIDADO, "tipo": "conversa", "conversa_id": cid, "pessoa_id": pessoa_id,
              "superficie": c["superficie"], "fonte_tipo": c["fonte_tipo"],
              "adaptador": None, "contexto_bep": c["contexto_bep"], "degrau": c["degrau"], "eventos": c["eventos"],
              "dimensoes_com_gatilho": c["dimensoes_com_gatilho"], "julgado_em": c["julgado_em"], "dia": c["dia"],
              "versao_catalogo": c["versao_catalogo"], "versao_juiz": c["versao_juiz"], "juizes": c["juizes"],
              "nivel_fonte": c["nivel_fonte"], "idioma": c["idioma"], "estado": "julgada"}]
    saida += [{"esquema": contrato.ESQUEMA_CONSOLIDADO, "tipo": "ocorrencia", "conversa_id": cid,
               "pessoa_id": pessoa_id, **{k: l[k] for k in DA_OCORRENCIA}, "ref": None} for l in linhas]
    if contrato.validar_consolidado(saida):
        raise ValueError("fora do consolidado-pessoa/1")
    return saida


def _da_dona(origem, ponta: str, pasta: str, caminho_re, identidade_de, sal) -> tuple[list[tuple], list[str]]:
    """([(caminho, projeto, conversa, pessoa_id, identidade)], recusas) dos arquivos da `pasta` na ponta: o caminho no
    formato e o projeto com dona no cadastro (ou na lista da ponte de teste)."""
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
        validos.append((caminho, projeto, m.group(2), contrato.pessoa_id(identidade, sal), identidade))
    return validos, recusas


def antes_do_inicio(dia, identidade, desde_de) -> bool:
    """C2 da crítica da D115, o lado do módulo: a conversa cujo dia é anterior ao dia do início da observação
    (`desde_de(identidade)`, o `desde` do cadastro) fica fora, como a da coleta (`fontes.interface`). Por dia. Sem
    `desde_de` (a lista fechada da ponte de teste) ou sem o `desde` da pessoa, não há corte. Com o `desde`, o dia
    ilegível também fica fora."""
    if desde_de is None:
        return False
    desde = desde_de(identidade)
    if desde is None:
        return False
    return not (isinstance(desde, str) and isinstance(dia, str) and bool(_DIA.fullmatch(dia)) and dia >= desde[:10])


def ler(origem, identidade_de, sal, ponta: str | None = None, desde_de=None) -> tuple[list[dict], list[str]]:
    """(as linhas do consolidado, os códigos de recusa, um por arquivo recusado, na ordem do caminho) da branch da
    prática na `ponta` (sem ela, a da origem). `identidade_de(conta)` devolve a identidade da pessoa no cadastro, ou
    None; `desde_de(identidade)`, o início da observação dela, e a conversa de antes dele é recusada
    (`antes_do_inicio`). As falhas da origem sobem (o job as conta como falha da fonte, só pelo tipo)."""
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
        if antes_do_inicio(novas[0]["dia"], identidade, desde_de):
            recusas.append("antes_do_inicio")
            continue
        linhas += novas
    return linhas, recusas


# ------------------------------------------------------------------------------------------------ D116 (2), o fecho

PASTA_DESCOBERTA = "descoberta/"
ESQUEMA_DESCOBERTA = "descoberta-registro/1"
CAMINHO_DESCOBERTA = re.compile(
    r"descoberta/([a-z0-9]+(?:-[a-z0-9]+)*-[a-z0-9]{4})/([A-Za-z0-9][A-Za-z0-9._-]{0,79})\.jsonl")
DA_LINHA = ("esquema", "tipo", "projeto", "conversa", "dia", "versao_sessao")
CONTAGENS = ("padroes", "descartado_pelo_cetico", "recusado_por_prova", "recusado_por_dado", "recusado_por_termo",
             "recusado_por_copia", "retido_por_risco", "candidatos")
PARAFRASE = ("nome", "intencao", "gatilho", "ato", "situacao", "modo")
# os da `descoberta.RISCO_TIPOS` e `descoberta.PARECE` (o esquema do plugin os fixa; há teste)
RISCO_TIPOS = ("exposicao_de_dados", "credencial", "acao_irreversivel_sem_conferir", "decisao_sem_verificacao",
               "regra_da_empresa", "nenhum")
# S2 da D116: os críticos da tabela do Core (`descoberta.tipos_criticos()`, o `registro.TIPOS_CRITICOS_DA_DESCOBERTA`)
# não sobem com a paráfrase; o arquivo que traz um deles está fora do contrato, como na conferência do registro
CRITICOS_DO_CORE = ("credencial", "exposicao_de_dados")
PARECE = ("boa_pratica", "ma_pratica")
TEXTO_MAXIMO = 400
_NOME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_DIA = re.compile(r"\d{4}-\d{2}-\d{2}")
_VERSAO = re.compile(r"[0-9a-f]{12}")
_DADO_REAL = re.compile(r"R\$\s*\d|\b[\w.+-]+@[\w-]+\.[\w.]+\b")  # a do registro (`registro.DADO_REAL`), repetida


def _inteiro(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def para_fecho(texto: str, projeto: str, conversa: str, pessoa_id: str, sal) -> dict:
    """{conversa_id, pessoa_id, dia, contagem, candidatos} de um arquivo `descoberta-registro/1`, com a conferência do
    pedido no registro repetida (D-P23): a contagem primeiro, os candidatos na ordem e tantos quantos ela diz, os campos fechados,
    o projeto e a conversa do caminho, o mesmo dia e versão. Fora disso, `ValueError` sem valor."""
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
    return {"conversa_id": contrato.conversa_id(conversa, sal), "pessoa_id": pessoa_id, "dia": cont["dia"],
            "contagem": {k: cont[k] for k in CONTAGENS},
            "candidatos": [{k: c[k] for k in ("ordem",) + PARAFRASE + ("parece", "risco_tipo")} for c in cands]}


def ler_fecho(origem, identidade_de, sal, ponta: str | None = None, desde_de=None) -> tuple[list[dict], list[str]]:
    """D116 (2): (as conversas do fecho, as recusas por arquivo) da pasta `descoberta/` da mesma branch, com a mesma
    dona e o mesmo corte pelo início da observação da prática. O job as leva à descoberta, que confere de novo a
    máscara e os termos."""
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
    """A ponte de teste sem cadastro: a lista fechada {conta: identidade} de quem está no escopo (com o OK do dono do
    produto). A conta fora dela não entra. Sem lista, ninguém entra."""
    if not isinstance(contas, dict) or any(not isinstance(k, str) or not isinstance(v, str) or not v.strip()
                                           for k, v in contas.items()):
        raise ValueError("a lista de contas deve ser um objeto conta → identidade, com textos")
    chaves = {k.strip().lower(): v for k, v in contas.items()}
    return lambda conta: chaves.get(str(conta).strip().lower())
