"""O custo de um uso de modelo pela tabela de preços da Instalação (D106): a única conta de preço da Plataforma, usada
pelo job das tabelas da conduta e dos projetos e pelo job das tabelas de pessoas.

- **A tabela** é o `precos/1` da base da Instalação (`base/precos.json`, da c7), já lida pelo job: os cinco preços
  por modelo, em dólar por milhão de tokens, a versão, a vigência e o câmbio (reais por dólar). Este arquivo não lê
  arquivo nenhum: recebe o objeto.
- **`A_CONFIRMAR`** no lugar de um preço, ou o modelo fora da tabela, deixa vazio o custo daquela linha; os tokens
  ficam. O câmbio em `A_CONFIRMAR` deixa vazios os reais, e os dólares ficam. Sem tabela, todo custo fica vazio.
- **O valor é o do preço de API da tabela, não a fatura.** Os multiplicadores do pedido (o modo rápido, a inferência
  só num país) e a faixa de preço por tamanho do pedido ficam de fora (README da base); por isso, quando a fonte traz o
  custo dela (`custo_usd_fonte`), ele vai ao lado, e `diverge_da_fonte` marca a diferença acima do limiar (padrão
  10%) e acima de US$ 0,01 (abaixo disso é arredondamento; X6 da 7a).
- **A economia do cache** (`economia_cache_usd` e `economia_cache_brl`) é líquida: o que o cache lido poupou em
  relação ao preço de entrada, menos o que a gravação no cache custou a mais que a entrada. Pode sair negativa (o
  cache gravado e pouco lido). Em dólar, fica de pé sem o câmbio.
"""

from __future__ import annotations

from datetime import datetime, timezone

ESQUEMA = "precos/1"
A_CONFIRMAR = "A_CONFIRMAR"
PRECOS = ("entrada", "saida", "cache_lido", "cache_gravado_5m", "cache_gravado_1h")
TOKENS = ("tokens_entrada", "tokens_saida", "tokens_cache_lido", "tokens_cache_gravado_5m", "tokens_cache_gravado_1h")
PARTES_BRL = ("custo_entrada_brl", "custo_saida_brl", "custo_cache_lido_brl", "custo_cache_gravado_brl")
# as colunas de custo, iguais em todas as tabelas de custo (projeto_custo, as revisões e load_cost, nesta com os nomes em inglês)
COLUNAS = (("modelo",) + TOKENS + ("custo_usd",) + PARTES_BRL +
           ("custo_brl", "economia_cache_usd", "economia_cache_brl", "precos_versao", "cambio", "custo_usd_fonte",
            "diverge_da_fonte"))
DIVERGENCIA = 0.10
PISO_DIVERGENCIA_USD = 0.01
POR_MILHAO = 1_000_000
CASAS = 6


class TabelaRecusada(ValueError):
    """O `precos/1` fora do formato. A mensagem diz o campo, nunca o valor."""


def _valor(v, onde: str):
    """O número não negativo, ou None para `A_CONFIRMAR`."""
    if v == A_CONFIRMAR:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
        raise TabelaRecusada(f"{onde}: não é número não negativo nem {A_CONFIRMAR}")
    return float(v)


def conferir_precos(tabela) -> dict | None:
    """A tabela normalizada, {versao, vigencia, cambio, modelos: {id: {preço: float ou None}}}, ou None sem tabela."""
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
    """Verdadeira quando o custo da fonte difere do calculado em mais do `limiar` (fração; padrão 10%) e em mais de
    US$ 0,01; None quando falta um dos dois."""
    if calculado is None or da_fonte is None:
        return None
    diferenca = abs(da_fonte - calculado)
    return diferenca > PISO_DIVERGENCIA_USD and diferenca > limiar * calculado


def custo(uso: dict, precos: dict | None, limiar: float = DIVERGENCIA) -> dict:
    """As colunas de custo de um uso ({modelo, os cinco tokens, custo_usd_fonte?}), pela tabela já conferida.
    `limiar` é o do `diverge_da_fonte` (a configuração da Instalação)."""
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


K_MINIMO = 5  # a supressão da 3c (k = 5): a célula com menos que isso de projetos ou de pessoas não mostra valor
FOLGA_DIAS = 7  # X2 da 7a: o total do mês sai só depois de o mês fechar, com esta folga, e daí não muda


def mes_de(texto) -> str:
    """O primeiro dia do mês de uma data ou data e hora ISO (`AAAA-MM-01`)."""
    return str(texto)[:7] + "-01"


def proximo_mes(mes: str) -> str:
    a, m = int(mes[:4]), int(mes[5:7])
    return f"{a + (m == 12)}-{m % 12 + 1:02d}-01"


def _segundos(texto) -> float:
    d = datetime.fromisoformat(str(texto).strip().replace("Z", "+00:00"))
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def publicavel(mes: str, agora, folga_dias: int = FOLGA_DIAS) -> bool:
    """O mês M sai a partir do dia `folga_dias` de M+1 (X2)."""
    return _segundos(agora) >= _segundos(proximo_mes(mes) + "T00:00:00+00:00") + folga_dias * 86400


def faixa(n: int) -> str:
    """A contagem publicada, pela R5 da 3c: `<5`, `5-9`, `10-19` ou o número de 20 em diante."""
    if n < K_MINIMO:
        return "<5"
    if n < 10:
        return "5-9"
    if n < 20:
        return "10-19"
    return str(n)


def suprimir(linha: dict) -> dict:
    """A linha de custo sem valor: os tokens e os custos vazios. O modelo, a versão e o câmbio ficam."""
    fica = ("modelo", "precos_versao", "cambio")
    return {c: (v if c in fica or c not in COLUNAS else None) for c, v in linha.items()}


def somar(usos) -> dict:
    """Os tokens e o custo da fonte somados; um token vazio em qualquer uso deixa o total vazio (não se completa)."""
    total = {t: 0 for t in TOKENS}
    total["custo_usd_fonte"] = 0.0
    for u in usos:
        for t in TOKENS:
            total[t] = None if total[t] is None or u.get(t) is None else total[t] + u[t]
        f = u.get("custo_usd_fonte")
        total["custo_usd_fonte"] = None if total["custo_usd_fonte"] is None or f is None else total["custo_usd_fonte"] + f
    return total
