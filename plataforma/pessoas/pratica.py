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
  ponte de teste); o pseudônimo é o HMAC da identidade com o sal, como no resto do módulo. A conta não sai daqui;
- **o arquivo** vira `consolidado-pessoa/1` (uma linha da conversa e uma por ocorrência, `ref` nulo, `adaptador`
  nulo, `estado` julgada) e passa pelo `contrato.validar_consolidado`. A `proficiencia` não sobe (C4 da 7a): volta
  com coluna, decisão e aviso.

Recusas por arquivo, só com o código: `fora_do_caminho`, `sem_autor`, `sem_aceite` e `fora_do_contrato`. Nenhuma
mensagem traz valor de linha, conta ou caminho.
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
MOTIVOS = ("fora_do_caminho", "sem_autor", "sem_aceite", "fora_do_contrato")


def marca(ponta: str | None) -> str:
    """A marca da fonte: o commit da ponta, ou `pratica:sem_branch`."""
    return MARCA + (ponta or "sem_branch")


def dono(autores) -> str | None:
    """A conta (`login`) do primeiro autor da branch, ou None (a regra do `funil.dono_da_branch`, repetida, D-P23)."""
    primeiro = (list(autores or []) or [None])[0] or {}
    return str(primeiro["login"]) if isinstance(primeiro, dict) and primeiro.get("login") else None


def para_consolidado(texto: str, projeto: str, conversa: str, pessoa_id: str, sal, aceite_ref: str) -> list[dict]:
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
              "aceite_ref": aceite_ref, "superficie": c["superficie"], "fonte_tipo": c["fonte_tipo"],
              "adaptador": None, "contexto_bep": c["contexto_bep"], "degrau": c["degrau"], "eventos": c["eventos"],
              "dimensoes_com_gatilho": c["dimensoes_com_gatilho"], "julgado_em": c["julgado_em"], "dia": c["dia"],
              "versao_catalogo": c["versao_catalogo"], "versao_juiz": c["versao_juiz"], "juizes": c["juizes"],
              "nivel_fonte": c["nivel_fonte"], "idioma": c["idioma"], "estado": "julgada"}]
    saida += [{"esquema": contrato.ESQUEMA_CONSOLIDADO, "tipo": "ocorrencia", "conversa_id": cid,
               "pessoa_id": pessoa_id, **{k: l[k] for k in DA_OCORRENCIA}, "ref": None} for l in linhas]
    if contrato.validar_consolidado(saida):
        raise ValueError("fora do consolidado-pessoa/1")
    return saida


def ler(origem, identidade_de, sal, aceite_ref: str, ponta: str | None = None) -> tuple[list[dict], list[str]]:
    """(as linhas do consolidado, os códigos de recusa, um por arquivo recusado, na ordem do caminho) da branch da
    prática na `ponta` (sem ela, a da origem). `identidade_de(conta)` devolve a identidade de quem aceitou, ou None.
    As falhas da origem sobem (o job as conta como falha da fonte, só pelo tipo)."""
    if not isinstance(aceite_ref, str) or not contrato.ACEITE_REF.match(aceite_ref):
        raise ValueError("aceite_ref fora do formato")
    ponta = ponta or origem.ponta()
    if not ponta:
        return [], []
    caminhos = sorted(c for c, s in origem.arquivos(ponta).items() if c.startswith(PASTA) and s)
    linhas, recusas, validos, donos = [], [], [], {}
    for caminho in caminhos:
        m = CAMINHO.fullmatch(caminho)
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
            recusas.append("sem_aceite")
            continue
        validos.append((caminho, projeto, m.group(2), contrato.pessoa_id(identidade, sal)))
    textos = origem.ler(ponta, [v[0] for v in validos]) if validos else {}
    for caminho, projeto, conversa, pid in validos:
        try:
            linhas += para_consolidado(textos.get(caminho, ""), projeto, conversa, pid, sal, aceite_ref)
        except ValueError:
            recusas.append("fora_do_contrato")
    return linhas, recusas


def identidades_da_lista(contas: dict):
    """A ponte de teste sem cadastro: a lista fechada {conta: identidade} de quem aceitou (com o OK do dono do produto). A conta
    fora dela não entra. Sem lista, ninguém entra."""
    if not isinstance(contas, dict) or any(not isinstance(k, str) or not isinstance(v, str) or not v.strip()
                                           for k, v in contas.items()):
        raise ValueError("a lista de contas deve ser um objeto conta → identidade, com textos")
    chaves = {k.strip().lower(): v for k, v in contas.items()}
    return lambda conta: chaves.get(str(conta).strip().lower())
