"""A medição dos juízes de pessoas (M26, frente 1d; 1d-escopo §6 e §9). Fica à parte do `medidor.py` da conduta, que
não muda: o gabarito `pessoas-v1` nunca se soma aos outros.

- `estimar`: antes de rodar, os subagentes e os tokens previstos; para acima do teto (M4: 250 subagentes ou 6 milhões
  de tokens).
- `consumo`: das transcrições dos subagentes juízes, uma linha por agente: os tokens deduplicados pelo `message.id`
  (T1), os quatro componentes e o custo ponderado pela tabela de preços dada por parâmetro, com a data (T2), e o tempo.
- `pontuar`: o acerto do veredito do behavior-alvo em cada caso do gabarito, por behavior e por configuração; o
  `false` onde se esperava `true` ou `na`; o recall do pré-filtro; o custo e a espera (o maior dos juízes de uma
  conversa, T3), com o gabarito e as reais à parte (M2).
- `recomendar`: a regra escrita antes (M1). O desenho de 1 juiz serve se ficar até 1 caso abaixo do de 4 em cada
  behavior e até 3 abaixo no total; dentro disso, o custo ponderado e a espera nas reais decidem; sem decisão, o empate
  da D105: um juiz.
- `regua_d105`: a régua das rodadas completas (3 rodadas, ≥5/6), para quando elas existirem.

Nada aqui imprime texto de conversa: só contagens, nomes de behavior e números.
"""

from __future__ import annotations

import json
import math
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
GABARITO = AQUI / "gabaritos" / "pessoas-v1"
sys.path.insert(0, str(RAIZ / "plataforma" / "pessoas"))

import juiz_pessoas as jp  # noqa: E402

CONFIGS = {"pessoas-4": 4, "pessoas-1": 1}
TETO_SUBAGENTES, TETO_TOKENS = 250, 6_000_000
BYTES_POR_TOKEN = 3  # conservador para português com JSON (o juiz de conduta usa 1,8 só no teto de uma leitura)
SAIDA_POR_AGENTE = 3000
ABAIXO_POR_BEHAVIOR, ABAIXO_NO_TOTAL = 1, 3
COMPONENTES = ("entrada", "saida", "cache_lido", "cache_escrito")
PEDIDO = re.compile(r"(Revisão|Segunda leitura) da prática da pessoa, dimensão (\w+), na pasta (.+?)\.?\s*$", re.M)


# ------------------------------------------------------------------------------------------------ estimar

def _pastas_p(raiz: Path) -> list[Path]:
    return sorted(p.parent for p in raiz.glob(f"*/{jp.ARQ_CONTEXTO}"))


def estimar(raizes: list[Path], prompt: Path | None = None) -> dict:
    """O previsto para rodar todas as pastas P de cada raiz (uma raiz por configuração): cada dossiê é um subagente
    na primeira leitura e, no pior caso, outro na segunda. Os tokens de entrada de um agente são o que ele lê (o
    pedido, o dossiê, os eventos e as partes) vezes as leituras (cada Read volta ao contexto das seguintes)."""
    base = prompt.stat().st_size if prompt and prompt.is_file() else 0
    subagentes = tokens = 0
    for raiz in raizes:
        for P in _pastas_p(raiz):
            conversa = (P / jp.ARQ_EVENTOS).stat().st_size + (P / jp.ARQ_RESTO).stat().st_size
            for d in jp._ler_json(P / jp.ARQ_CONTEXTO)["dossies"]:
                dossie = P / d / jp.ARQ_DOSSIE
                leituras = len(jp._ler_json(dossie)["faixas"]) + 3  # o volta, o dossiê, as faixas e a gravação
                por_agente = (base + dossie.stat().st_size + conversa) / BYTES_POR_TOKEN * leituras + SAIDA_POR_AGENTE
                subagentes += 2
                tokens += 2 * math.ceil(por_agente)
    return {"subagentes": subagentes, "tokens": tokens,
            "passou": subagentes > TETO_SUBAGENTES or tokens > TETO_TOKENS}


# ------------------------------------------------------------------------------------------------ consumo

def _hora(t: str) -> datetime:
    return datetime.fromisoformat(t.replace("Z", "+00:00"))


def ler_transcricao(arq: Path) -> dict | None:
    """Um agente: o pedido (leitura, dimensão, configuração e caso, pelo caminho de P), os quatro componentes somados
    uma vez por resposta (`message.id`, ou o `requestId`), e o início e o fim. None se não for um juiz de pessoas."""
    pedido, vistos, soma, horas = None, set(), Counter(), []
    for linha in arq.read_bytes().decode("utf-8", "replace").splitlines():
        try:
            d = json.loads(linha)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        if d.get("timestamp"):
            horas.append(d["timestamp"])
        msg = d.get("message") if isinstance(d.get("message"), dict) else {}
        if pedido is None and d.get("type") == "user":
            c = msg.get("content")
            texto = c if isinstance(c, str) else " ".join(b.get("text", "") for b in c or [] if isinstance(b, dict))
            m = PEDIDO.search(texto or "")
            if m:
                P = Path(m.group(3).strip().strip("`\"'"))
                pedido = {"leitura": "segunda" if m.group(1) == "Segunda leitura" else "primeira",
                          "dimensao": m.group(2), "config": P.parent.name, "caso": P.name}
        uso = msg.get("usage")
        if d.get("type") == "assistant" and isinstance(uso, dict):
            chave = msg.get("id") or d.get("requestId")
            if chave in vistos:
                continue
            vistos.add(chave)
            soma["entrada"] += int(uso.get("input_tokens") or 0)
            soma["saida"] += int(uso.get("output_tokens") or 0)
            soma["cache_lido"] += int(uso.get("cache_read_input_tokens") or 0)
            soma["cache_escrito"] += int(uso.get("cache_creation_input_tokens") or 0)
    if pedido is None:
        return None
    segundos = (_hora(max(horas)) - _hora(min(horas))).total_seconds() if horas else None
    return {**pedido, **{k: soma[k] for k in COMPONENTES}, "respostas": len(vistos),
            "inicio": min(horas) if horas else None, "fim": max(horas) if horas else None, "segundos": segundos}


def custo(linha: dict, precos: dict) -> float:
    """O custo ponderado pela tabela (`por_milhao` de cada componente); o código não traz preço."""
    return sum(linha[k] * float(precos["por_milhao"][k]) for k in COMPONENTES) / 1_000_000


def consumo(pasta_subagentes: Path, precos: dict) -> list[dict]:
    linhas = []
    for arq in sorted(pasta_subagentes.glob("agent-*.jsonl")):
        l = ler_transcricao(arq)
        if l is not None:
            l["custo"] = round(custo(l, precos), 6)
            l["precos_de"] = precos["data"]
            linhas.append(l)
    return linhas


# ------------------------------------------------------------------------------------------------ pontuar

def ler_gabarito(pasta: Path = GABARITO) -> dict:
    return jp._ler_json(pasta / "gabarito.json")


def veredito_obtido(P: Path, behavior: str) -> tuple[str | None, list[str]]:
    """(o veredito dobrado do behavior na pasta consolidada, as refs das ocorrências `false`); (None, []) sem
    resultado."""
    arq = P / jp.ARQ_RESULTADO
    if not arq.is_file():
        return None, []
    ocs = [o for o in jp._ler_json(arq)["ocorrencias"] if o["behavior"] == behavior]
    if not ocs:
        return None, []
    return jp.juiz.dobrar([o["veredito"] for o in ocs]), [o["ref"] for o in ocs if o["veredito"] == "false"]


def pontuar(raizes: dict[str, Path], gabarito: dict, so_prova: bool = True, consumo_linhas: list[dict] | None = None
            ) -> dict:
    """`raizes`: {config: a pasta com uma P por caso (pelo id do caso) e por conversa real (pelo `conversa_id`)}."""
    casos = [c for c in gabarito["casos"] if c["prova"] or not so_prova]
    por: dict = {}
    recall = Counter()
    for config, raiz in raizes.items():
        for c in casos:
            P = raiz / c["caso"]
            obtido, refs = veredito_obtido(P, c["behavior"])
            t = por.setdefault((c["behavior"], config), {"casos": 0, "acertos": 0, "false_errado": 0,
                                                          "ato_certo": 0, "sem_resultado": 0})
            t["casos"] += 1
            t["sem_resultado"] += obtido is None
            t["acertos"] += obtido == c["esperado"]
            t["false_errado"] += obtido == "false" and c["esperado"] != "false"
            t["ato_certo"] += obtido == "false" and c["esperado"] == "false" and bool(set(refs) & set(c["atos_aceitos"]))
            if c["esperado"] in ("true", "false") and (P / jp.ARQ_CONTEXTO).is_file():
                recall["casos"] += 1
                recall["com_gatilho"] += bool(jp._ler_json(P / jp.ARQ_CONTEXTO)["gatilhos"][c["dimensao"]])
    ids_gabarito = {c["caso"] for c in gabarito["casos"]}
    gasto: dict = {}
    for l in consumo_linhas or []:
        grupo = "gabarito" if l["caso"] in ids_gabarito else "reais"
        g = gasto.setdefault((l["config"], grupo), {"agentes": 0, "custo": 0.0, **{k: 0 for k in COMPONENTES},
                                                     "espera": {}})
        g["agentes"] += 1
        g["custo"] += l.get("custo") or 0.0
        for k in COMPONENTES:
            g[k] += l[k]
        chave = (l["caso"], l["leitura"])
        g["espera"][chave] = max(g["espera"].get(chave, 0), l.get("segundos") or 0)  # T3: a espera é o maior
    for g in gasto.values():
        esperas = Counter()
        for (caso, _leitura), s in g["espera"].items():
            esperas[caso] += s
        g["espera_media"] = round(sum(esperas.values()) / len(esperas), 1) if esperas else None
        g["custo"] = round(g["custo"], 6)
        del g["espera"]
    return {"por_behavior": {f"{b}|{cfg}": v for (b, cfg), v in sorted(por.items())},
            "recall_pre_filtro": dict(recall), "gasto": {f"{cfg}|{gr}": v for (cfg, gr), v in sorted(gasto.items())},
            "casos": len(casos)}


def nao_inferior(r: dict, um: str = "pessoas-1", quatro: str = "pessoas-4") -> bool:
    """M1: o desenho de 1 juiz fica até 1 caso abaixo do de 4 em cada behavior e até 3 abaixo no total."""
    behaviors = {k.split("|")[0] for k in r["por_behavior"]}
    total1 = total4 = 0
    for b in behaviors:
        a1, a4 = r["por_behavior"][f"{b}|{um}"]["acertos"], r["por_behavior"][f"{b}|{quatro}"]["acertos"]
        if a1 < a4 - ABAIXO_POR_BEHAVIOR:
            return False
        total1, total4 = total1 + a1, total4 + a4
    return total1 >= total4 - ABAIXO_NO_TOTAL


def recomendar(r: dict, um: str = "pessoas-1", quatro: str = "pessoas-4") -> dict:
    """{juizes, porque}. Fora da não-inferioridade, 4. Dentro, o custo ponderado e a espera nas reais: 1 se não perde
    nos dois, 4 se perde nos dois; o resto (inclusive sem as reais) é o empate da D105, que dá 1."""
    if not nao_inferior(r, um, quatro):
        return {"juizes": 4, "porque": "um juiz fica abaixo do limite de não-inferioridade"}
    g1, g4 = r["gasto"].get(f"{um}|reais"), r["gasto"].get(f"{quatro}|reais")
    if not g1 or not g4 or g1["espera_media"] is None or g4["espera_media"] is None:
        return {"juizes": 1, "porque": "não-inferior; sem o gasto das reais, vale o empate da D105"}
    melhor_custo, melhor_espera = g1["custo"] <= g4["custo"], g1["espera_media"] <= g4["espera_media"]
    if melhor_custo and melhor_espera:
        return {"juizes": 1, "porque": "não-inferior, e não custa nem espera mais"}
    if not melhor_custo and not melhor_espera:
        return {"juizes": 4, "porque": "não-inferior, mas custa e espera mais"}
    return {"juizes": 1, "porque": "não-inferior; custo e espera divergem: empate da D105"}


def regua_d105(vereditos: list[list[str | None]], esperados: list[str]) -> dict:
    """A régua das rodadas completas: `vereditos[k][i]` é o da rodada k no caso i. Medido com a maioria das 3
    rodadas certa em ≥5/6 dos casos, sem `false` na maioria onde se esperava `true` ou `na`, e estável (as 3 iguais)
    em ≥5/6."""
    n = len(esperados)
    maioria = []
    for i in range(n):
        vs = [r[i] for r in vereditos]
        v, q = Counter(vs).most_common(1)[0]
        maioria.append(v if q >= 2 else None)
    certos = sum(m == e for m, e in zip(maioria, esperados))
    falso = any(m == "false" and e != "false" for m, e in zip(maioria, esperados))
    estaveis = sum(len({r[i] for r in vereditos}) == 1 for i in range(n))
    medido = len(vereditos) >= 3 and 6 * certos >= 5 * n and not falso and 6 * estaveis >= 5 * n
    return {"certos": certos, "estaveis": estaveis, "false_errado": falso, "medido": medido}
