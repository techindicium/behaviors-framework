"""The cost of a model usage by the Installation price table (D106): the Platform's only price calculation, used
by the job for the conduct and project tables and by the job for the people tables.

- **The table** is the `precos/1` from the Installation base (`base/precos.json`, from c7), already read by the job:
  the five prices per model, in dollars per million tokens, the version, the validity and the exchange rate (reais
  per dollar). This file reads no file at all: it receives the object.
- **`A_CONFIRMAR`** in place of a price, or a model outside the table, leaves the cost of that row empty; the tokens
  stay. The exchange rate as `A_CONFIRMAR` leaves the reais empty, and the dollars stay. Without a table, every cost
  stays empty.
- **The value is the table's API price, not the invoice.** The request multipliers (fast mode, inference in a single
  country) and the price tier by request size are left out (base README); so, when the source carries its own cost
  (`custo_usd_fonte`), it goes alongside, and `diverge_da_fonte` flags a difference above the threshold (default
  10%) and above US$ 0.01 (below that it is rounding; X6 of 7a).
- **The cache savings** (`economia_cache_usd` and `economia_cache_brl`) are net: what the cache read saved relative
  to the input price, minus what the cache write cost beyond the input. It can come out negative (cache written and
  little read). In dollars, it stands without the exchange rate.
"""

from __future__ import annotations

from datetime import datetime, timezone

ESQUEMA = "precos/1"
A_CONFIRMAR = "A_CONFIRMAR"
PRECOS = ("entrada", "saida", "cache_lido", "cache_gravado_5m", "cache_gravado_1h")
TOKENS = ("tokens_entrada", "tokens_saida", "tokens_cache_lido", "tokens_cache_gravado_5m", "tokens_cache_gravado_1h")
PARTES_BRL = ("custo_entrada_brl", "custo_saida_brl", "custo_cache_lido_brl", "custo_cache_gravado_brl")
# the cost columns, the same in every cost table (projeto_custo, the reviews and load_cost, the latter with English names)
COLUNAS = (("modelo",) + TOKENS + ("custo_usd",) + PARTES_BRL +
           ("custo_brl", "economia_cache_usd", "economia_cache_brl", "precos_versao", "cambio", "custo_usd_fonte",
            "diverge_da_fonte"))
DIVERGENCIA = 0.10
PISO_DIVERGENCIA_USD = 0.01
POR_MILHAO = 1_000_000
CASAS = 6


class TabelaRecusada(ValueError):
    """The `precos/1` outside the format. The message states the field, never the value."""


def _valor(v, onde: str):
    """The non-negative number, or None for `A_CONFIRMAR`."""
    if v == A_CONFIRMAR:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
        raise TabelaRecusada(f"{onde}: não é número não negativo nem {A_CONFIRMAR}")
    return float(v)


def conferir_precos(tabela) -> dict | None:
    """The normalized table, {versao, vigencia, cambio, modelos: {id: {preço: float or None}}}, or None without a table."""
    if tabela is None:
        return None
    if not isinstance(tabela, dict) or tabela.get("esquema") != ESQUEMA:
        raise TabelaRecusada(f"a tabela não é {ESQUEMA}")
    versao = tabela.get("versao")
    if isinstance(versao, bool) or not isinstance(versao, int) or versao < 1:
        raise TabelaRecusada("versao: inteiro a partir de 1")
    if tabela.get("moeda") != "USD":
        raise TabelaRecusada("moeda: só USD")
    modelos = tabela.get("modelos")
    if not isinstance(modelos, dict):
        raise TabelaRecusada("modelos: não é um objeto")
    saida = {}
    for m, p in modelos.items():
        if not isinstance(p, dict) or set(p) != set(PRECOS):
            raise TabelaRecusada(f"o modelo {m}: os preços são {', '.join(PRECOS)}")
        saida[m] = {k: _valor(p[k], f"{m}.{k}") for k in PRECOS}
    return {"versao": versao, "vigencia": tabela.get("vigencia"), "cambio": _valor(tabela.get("cambio_brl"), "cambio_brl"),
            "modelos": saida}


def _r(x):
    return None if x is None else round(x, CASAS)


def diverge(calculado, da_fonte, limiar: float = DIVERGENCIA) -> bool | None:
    """True when the source cost differs from the computed one by more than `limiar` (fraction; default 10%) and by
    more than US$ 0.01; None when one of the two is missing."""
    if calculado is None or da_fonte is None:
        return None
    diferenca = abs(da_fonte - calculado)
    return diferenca > PISO_DIVERGENCIA_USD and diferenca > limiar * calculado


def custo(uso: dict, precos: dict | None, limiar: float = DIVERGENCIA) -> dict:
    """The cost columns of a usage ({modelo, the five tokens, custo_usd_fonte?}), by the already checked table.
    `limiar` is the one for `diverge_da_fonte` (the Installation configuration)."""
    linha = {"modelo": uso.get("modelo"), **{t: uso.get(t) for t in TOKENS},
             **{c: None for c in COLUNAS if c != "modelo" and c not in TOKENS}}
    linha["custo_usd_fonte"] = _r(uso.get("custo_usd_fonte"))
    if precos is None:
        return linha
    linha["precos_versao"], linha["cambio"] = precos["versao"], precos["cambio"]
    p = precos["modelos"].get(linha["modelo"])
    toks = [uso.get(t) for t in TOKENS]
    if p is None or any(v is None for v in p.values()) or any(t is None for t in toks):
        return linha
    e, s, lido, g5, g1 = (t / POR_MILHAO for t in toks)
    usd = {"entrada": e * p["entrada"], "saida": s * p["saida"], "lido": lido * p["cache_lido"],
           "gravado": g5 * p["cache_gravado_5m"] + g1 * p["cache_gravado_1h"]}
    linha["custo_usd"] = _r(sum(usd.values()))
    linha["diverge_da_fonte"] = diverge(linha["custo_usd"], linha["custo_usd_fonte"], limiar)
    poupado = lido * (p["entrada"] - p["cache_lido"])
    a_mais = g5 * (p["cache_gravado_5m"] - p["entrada"]) + g1 * (p["cache_gravado_1h"] - p["entrada"])
    linha["economia_cache_usd"] = _r(poupado - a_mais)
    cambio = precos["cambio"]
    if cambio is None:
        return linha
    partes = [_r(usd[k] * cambio) for k in ("entrada", "saida", "lido", "gravado")]
    linha.update(zip(PARTES_BRL, partes))
    linha["custo_brl"] = _r(sum(partes))
    linha["economia_cache_brl"] = _r((poupado - a_mais) * cambio)
    return linha


K_MINIMO = 5  # 3c suppression (k = 5): a cell with fewer projects or people than this shows no value
FOLGA_DIAS = 7  # X2 of 7a: the month total comes out only after the month closes, with this slack, and then does not change


def mes_de(texto) -> str:
    """The first day of the month of an ISO date or date-time (`AAAA-MM-01`)."""
    return str(texto)[:7] + "-01"


def proximo_mes(mes: str) -> str:
    a, m = int(mes[:4]), int(mes[5:7])
    return f"{a + (m == 12)}-{m % 12 + 1:02d}-01"


def _segundos(texto) -> float:
    d = datetime.fromisoformat(str(texto).strip().replace("Z", "+00:00"))
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def publicavel(mes: str, agora, folga_dias: int = FOLGA_DIAS) -> bool:
    """Month M comes out from day `folga_dias` of M+1 onwards (X2)."""
    return _segundos(agora) >= _segundos(proximo_mes(mes) + "T00:00:00+00:00") + folga_dias * 86400


def faixa(n: int) -> str:
    """The published count, by R5 of 3c: `<5`, `5-9`, `10-19` or the number from 20 on."""
    if n < K_MINIMO:
        return "<5"
    if n < 10:
        return "5-9"
    if n < 20:
        return "10-19"
    return str(n)


def suprimir(linha: dict) -> dict:
    """The cost row with no value: tokens and costs empty. The model, the version and the exchange rate stay."""
    fica = ("modelo", "precos_versao", "cambio")
    return {c: (v if c in fica or c not in COLUNAS else None) for c, v in linha.items()}


def somar(usos) -> dict:
    """The tokens and the source cost summed; an empty token in any usage leaves the total empty (it is not filled in)."""
    total = {t: 0 for t in TOKENS}
    total["custo_usd_fonte"] = 0.0
    for u in usos:
        for t in TOKENS:
            total[t] = None if total[t] is None or u.get(t) is None else total[t] + u[t]
        f = u.get("custo_usd_fonte")
        total["custo_usd_fonte"] = None if total["custo_usd_fonte"] is None or f is None else total["custo_usd_fonte"] + f
    return total
