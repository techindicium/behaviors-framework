"""O custo da carga de pessoas (D106; X5 e Y1 da 7a): as linhas de `load_cost`, sem pessoa (D97).

A conta de preço é a do `monitoramento/custo.py` (a única da Plataforma); aqui só se acumula e se suprime.

- **Só o total do mês, nenhuma linha por rodada (Y1).** Uma linha por rodada, ao lado do total, deixava subtrair: o
  total menos as rodadas publicadas dava o uso da rodada retida, de uma pessoa num dia. A rodada é detalhe de
  operação; o resumo do job a mostra a quem opera, só com contagens.
- **O acumulado:** cada rodada soma ao total do mês dela, no armazenamento restrito (`<restrito>/custo/<AAAA-MM>.json`,
  com os `pessoa_id` só para contar as pessoas distintas; o apagar os tira). A rodada que cai num mês já publicado
  vai ao seguinte, com `atrasado`. Sem armazenamento restrito, não há total.
- **O mês publicado:** sai depois de o mês fechar, com a folga (X2, padrão 7 dias), e daí não muda (o arquivo fica
  com `publicado_em` e sem os `pessoa_id`). Uma linha `contagem` (as conversas que foram ao juiz e as que ficaram de
  fora pelo teto e pelo orçamento) e uma por etapa × modelo, do resumo do `modelo.julgar_dossies`. Sem uso (modelo
  não ligado), a linha `sem_uso`, com `modelo = desconhecido`. **Com menos de 5 pessoas no mês, tudo sai suprimido,
  também a contagem.**
- Nenhuma linha leva custo por conversa, por dia, por dimensão nem por pessoa.
- As colunas da tabela estão em inglês (decisão do produto, 2026-11-25): as do custo, que o `monitoramento/custo.py`
  divide com outras tabelas, trocam de nome só aqui (`COLUNA_DA_TABELA`); o acumulado no restrito não muda.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_PLATAFORMA = Path(__file__).resolve().parents[1]
if str(_PLATAFORMA) not in sys.path:
    sys.path.insert(0, str(_PLATAFORMA))

from monitoramento import custo as preco  # noqa: E402

MODELO, SEM_USO, CONTAGEM = "modelo", "sem_uso", "contagem"
DESCONHECIDO, NENHUM = "desconhecido", "nenhum"
ETAPA_COLETA, ETAPA_JUIZ = "coleta", "juiz"
CONTAGENS = ("conversas", "fora_por_teto", "fora_por_orcamento")
PASTA = "custo"


# o nome de dentro → a coluna de `load_cost` (as contagens e as colunas do `monitoramento/custo.py`, na ordem dele)
COLUNA_DA_TABELA = {
    "conversas": "conversations", "fora_por_teto": "excluded_by_cap", "fora_por_orcamento": "excluded_by_budget",
    "modelo": "model", "tokens_entrada": "input_tokens", "tokens_saida": "output_tokens",
    "tokens_cache_lido": "cache_read_tokens", "tokens_cache_gravado_5m": "cache_write_5m_tokens",
    "tokens_cache_gravado_1h": "cache_write_1h_tokens", "custo_usd": "cost_usd",
    "custo_entrada_brl": "input_cost_brl", "custo_saida_brl": "output_cost_brl",
    "custo_cache_lido_brl": "cache_read_cost_brl", "custo_cache_gravado_brl": "cache_write_cost_brl",
    "custo_brl": "cost_brl", "economia_cache_usd": "cache_savings_usd", "economia_cache_brl": "cache_savings_brl",
    "precos_versao": "price_version", "cambio": "exchange_rate", "custo_usd_fonte": "source_cost_usd",
    "diverge_da_fonte": "differs_from_source"}


def _vazia() -> dict:
    return {c: None for c in preco.COLUNAS}


def _linha(carregado_em, mes, etapa, origem_uso, pessoas, atrasado, contagens, uso) -> dict:
    return {"loaded_at": carregado_em, "month": mes, "stage": etapa, "usage_origin": origem_uso, "people": pessoas,
            "late": atrasado, **{COLUNA_DA_TABELA[c]: (contagens or {}).get(c) for c in CONTAGENS},
            **{COLUNA_DA_TABELA[c]: v for c, v in uso.items() if c in COLUNA_DA_TABELA}}


def _usos(uso_do_modelo) -> list[dict]:
    """[{etapa, modelo, os cinco tokens}] do resumo do juiz (a etapa é `juiz` quando não vem; a dimensão não fica)."""
    return [{"etapa": u.get("etapa", ETAPA_JUIZ), "modelo": u["modelo"],
             **{t: u.get(t, 0) for t in preco.TOKENS}} for u in (uso_do_modelo or [])]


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
        base = (carregado_em, a["mes"])
        contagens = {c: (None if suprimida else v) for c, v in a["contagens"].items()}
        linhas.append(_linha(*base, ETAPA_COLETA, CONTAGEM, faixa, a["atrasado"], contagens,
                             {**_vazia(), "modelo": NENHUM}))
        if not a["uso"]:
            linhas.append(_linha(*base, ETAPA_JUIZ, SEM_USO, faixa, a["atrasado"], None,
                                 {**_vazia(), "modelo": DESCONHECIDO}))
        for chave, tokens in sorted(a["uso"].items()):
            etapa, modelo = chave.split("|", 1)
            uso = preco.custo({"modelo": modelo, **tokens}, precos, limiar)
            linhas.append(_linha(*base, etapa, MODELO, faixa, a["atrasado"], None,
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
