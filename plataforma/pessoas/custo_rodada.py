"""O custo das rodadas do job de pessoas (D106, X5 da 7a): as linhas de `capacitacao_carga_custo`, sem pessoa (D97).

A conta de preço é a do `monitoramento/custo.py` (a única da Plataforma); aqui só se agrupa e se suprime.

- **A rodada:** uma linha `contagem` (as conversas que foram ao juiz e as que ficaram de fora pelo teto e pelo
  orçamento) e uma linha de uso por etapa × dimensão × modelo, do resumo do `modelo.julgar_dossies`. Sem modelo ligado
  (nenhum uso), a linha de uso é uma só: `dimensao = todas`, `modelo = desconhecido`, `origem_uso = sem_uso`, com
  tokens e custos vazios.
- **X5:** a rodada com menos de 5 pessoas julgadas não publica linha nenhuma: com o cadastro de uma pessoa só, o custo
  da rodada é o custo daquela pessoa naquele dia (o que a C4 proíbe). O uso dela vai só ao total do mês.
- **O total do mês** (`periodo = mes`, `dimensao = todas`): o acumulado de todas as rodadas do mês, por etapa ×
  modelo, guardado no armazenamento restrito (`<restrito>/custo/<AAAA-MM>.json`, com os `pessoa_id` para contar as
  pessoas distintas; o apagar os tira). Sai depois de o mês fechar, com a folga (X2, padrão 7 dias), e daí não muda:
  o arquivo fica com `publicado_em` e sem os `pessoa_id`. A rodada que cai num mês já publicado vai ao seguinte, com
  `atrasado`. Com menos de 5 pessoas no mês, a linha sai suprimida (tokens e custos vazios). Sem armazenamento
  restrito, não há total do mês.
- Nenhuma linha leva custo por conversa nem por dia de uma pessoa: o grão mínimo é a rodada de 5 pessoas ou mais.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_PLATAFORMA = Path(__file__).resolve().parents[1]
if str(_PLATAFORMA) not in sys.path:
    sys.path.insert(0, str(_PLATAFORMA))

from monitoramento import custo as preco  # noqa: E402

RODADA, MES = "rodada", "mes"
MODELO, SEM_USO, CONTAGEM = "modelo", "sem_uso", "contagem"
TODAS, DESCONHECIDO, NENHUM = "todas", "desconhecido", "nenhum"
ETAPA_COLETA, ETAPA_JUIZ = "coleta", "juiz"
CONTAGENS = ("conversas", "fora_por_teto", "fora_por_orcamento")
PASTA = "custo"


def _vazia() -> dict:
    return {c: None for c in preco.COLUNAS}


def _linha(periodo, carregado_em, mes, etapa, dimensao, origem_uso, pessoas, atrasado, contagens, uso) -> dict:
    return {"periodo": periodo, "carregado_em": carregado_em, "mes": mes, "etapa": etapa, "dimensao": dimensao,
            "origem_uso": origem_uso, "pessoas": pessoas, "atrasado": atrasado,
            **{c: (contagens or {}).get(c) for c in CONTAGENS}, **uso}


def _usos(uso_do_modelo) -> list[dict]:
    """[{etapa, dimensao, modelo, os cinco tokens}] do resumo do juiz (a etapa é `juiz` quando não vem)."""
    return [{"etapa": u.get("etapa", ETAPA_JUIZ), "dimensao": u["dimensao"], "modelo": u["modelo"],
             **{t: u.get(t, 0) for t in preco.TOKENS}} for u in (uso_do_modelo or [])]


def linhas_da_rodada(carregado_em: str, pessoas: int, contagens: dict, uso_do_modelo, precos,
                     limiar: float = preco.DIVERGENCIA) -> list[dict]:
    """As linhas da rodada, ou nenhuma com menos de 5 pessoas (X5)."""
    if pessoas < preco.K_MINIMO:
        return []
    mes, faixa = preco.mes_de(carregado_em), preco.faixa(pessoas)
    linhas = [_linha(RODADA, carregado_em, mes, ETAPA_COLETA, TODAS, CONTAGEM, faixa, False, contagens,
                     {**_vazia(), "modelo": NENHUM})]
    usos = _usos(uso_do_modelo)
    if not usos:
        linhas.append(_linha(RODADA, carregado_em, mes, ETAPA_JUIZ, TODAS, SEM_USO, faixa, False, None,
                             {**_vazia(), "modelo": DESCONHECIDO}))
    for u in sorted(usos, key=lambda u: (u["etapa"], u["dimensao"], u["modelo"])):
        linhas.append(_linha(RODADA, carregado_em, mes, u["etapa"], u["dimensao"], MODELO, faixa, False, None,
                             preco.custo(u, precos, limiar)))
    return linhas


# ------------------------------------------------------------------------------------------------ o total do mês

def _arquivo(restrito: Path, mes: str) -> Path:
    return restrito / PASTA / f"{mes[:7]}.json"


def _ler(p: Path) -> dict | None:
    return json.loads(p.read_bytes().decode("utf-8")) if p.is_file() else None


def _gravar(p: Path, dado: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(json.dumps(dado, ensure_ascii=False, sort_keys=True).encode("utf-8") + b"\n")


def acumular(restrito: Path, carregado_em: str, pessoa_ids, contagens: dict, uso_do_modelo) -> str:
    """Soma a rodada ao total do mês dela, ou ao primeiro mês seguinte ainda não publicado. Devolve o mês."""
    mes = preco.mes_de(carregado_em)
    while (_ler(_arquivo(restrito, mes)) or {}).get("publicado_em"):
        mes = preco.proximo_mes(mes)
    p = _arquivo(restrito, mes)
    a = _ler(p) or {"mes": mes, "publicado_em": None, "pessoas": [], "atrasado": False, "rodadas": 0,
                    "contagens": {c: 0 for c in CONTAGENS}, "uso": {}}
    a["pessoas"] = sorted(set(a["pessoas"]) | set(pessoa_ids))
    a["atrasado"] = a["atrasado"] or mes != preco.mes_de(carregado_em)
    a["rodadas"] += 1
    for c in CONTAGENS:
        a["contagens"][c] += int(contagens.get(c) or 0)
    for u in _usos(uso_do_modelo):
        chave = f"{u['etapa']}|{u['modelo']}"
        soma = a["uso"].setdefault(chave, {t: 0 for t in preco.TOKENS})
        for t in preco.TOKENS:
            soma[t] += u[t]
    _gravar(p, a)
    return mes


def publicar(restrito: Path, carregado_em: str, precos, folga_dias: int = preco.FOLGA_DIAS,
             limiar: float = preco.DIVERGENCIA) -> list[dict]:
    """As linhas dos meses que fecham agora. Marca cada um como publicado e tira dele os `pessoa_id`."""
    linhas = []
    for p in sorted((restrito / PASTA).glob("*.json")) if (restrito / PASTA).is_dir() else ():
        a = _ler(p)
        if a.get("publicado_em") or not preco.publicavel(a["mes"], carregado_em, folga_dias):
            continue
        n = len(a["pessoas"])
        suprimida = n < preco.K_MINIMO
        faixa = preco.faixa(n)
        base = (MES, carregado_em, a["mes"])
        contagens = {c: (None if suprimida else v) for c, v in a["contagens"].items()}
        linhas.append(_linha(*base, ETAPA_COLETA, TODAS, CONTAGEM, faixa, a["atrasado"], contagens,
                             {**_vazia(), "modelo": NENHUM}))
        if not a["uso"]:
            linhas.append(_linha(*base, ETAPA_JUIZ, TODAS, SEM_USO, faixa, a["atrasado"], None,
                                 {**_vazia(), "modelo": DESCONHECIDO}))
        for chave, tokens in sorted(a["uso"].items()):
            etapa, modelo = chave.split("|", 1)
            uso = preco.custo({"modelo": modelo, **tokens}, precos, limiar)
            linhas.append(_linha(*base, etapa, TODAS, MODELO, faixa, a["atrasado"], None,
                                 preco.suprimir(uso) if suprimida else uso))
        _gravar(p, {**a, "pessoas": [], "pessoas_faixa": faixa, "publicado_em": carregado_em})
    return linhas


def tirar_pessoas(restrito: Path, pessoa_ids) -> int:
    """O apagar: tira os `pessoa_id` dos totais ainda abertos. Devolve em quantos meses alguém saiu."""
    fora, n = set(pessoa_ids), 0
    for p in sorted((restrito / PASTA).glob("*.json")) if (restrito / PASTA).is_dir() else ():
        a = _ler(p)
        if fora & set(a.get("pessoas", [])):
            _gravar(p, {**a, "pessoas": sorted(set(a["pessoas"]) - fora)})
            n += 1
    return n
