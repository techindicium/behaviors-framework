"""Measurement of the people judges (M26, front 1d; 1d-escopo §6 and §9). Kept apart from the conduct `medidor.py`,
which does not change: the `pessoas-v1` answer key is never added to the others.

- `estimar`: before running, the subagents and the expected tokens of one round and the projection for 3; stops above
  the round's ceiling (8 million tokens, D2 of the orchestrator).
- `consumo`: from the transcripts of the judge subagents, one line per agent: the tokens counted once per
  `message.id` (T1), with the largest value of each component (D4), the five components (the cache written at 5 minutes
  and 1 hour, D5) and the cost weighted by the price table given as a parameter, with the date (T2), and the time.
- `pontuar`: the accuracy of the target behavior's verdict in each answer-key case (the 60, and the proof ones apart),
  per behavior and per configuration; the `false` where `true` or `na` was expected; the pre-filter recall; the cost
  and the wait (the largest among a conversation's judges, T3), with the answer key and the real ones apart (M2). The
  cases come by neutral name (D1).
- `recomendar`: the rule written beforehand (M1). The 1-judge design is acceptable if it stays at most 1 case below
  the 4-judge one in each behavior and at most 3 below in total; within that, the weighted cost and the wait on the real
  ones decide; if they diverge, the D105 tie-break: one judge. Without the real ones, no decision. It is a
  recommendation: the product owner chooses.
- `regua_d105`: the yardstick for full rounds (3 rounds, ≥5/6), for when they exist.

Nothing here prints conversation text: only counts, behavior names and numbers.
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
RAIZ = AQUI.parent
GABARITO = AQUI / "gabaritos" / "pessoas-v1"
sys.path.insert(0, str(RAIZ / "plataforma" / "pessoas"))

import juiz_pessoas as jp  # noqa: E402

CONFIGS = {"pessoas-4": 4, "pessoas-1": 1}
# D2 of the orchestrator (2026-11-18): the 60 cases and the real ones in a single round, with the ceiling of 8 million
# tokens per round. The M4 subagent ceiling (250) is dropped: in the worst case (second reading of every dossier), the
# 4 judges exceed it.
TETO_TOKENS = 8_000_000
BYTES_POR_TOKEN = 3  # conservative for Portuguese with JSON (the conduct judge uses 1.8 only in the ceiling of one read)
SAIDA_POR_AGENTE = 3000
# 3e-r1: the fixed cost of each agent, by type, measured in synthetic round r1 (the context it carries before
# reading anything): the workflow agent carries the project's CLAUDE.md; the `Explore` one does not. The default is the largest
FIXO_POR_TIPO = {"workflow": 55_000, "explore": 29_000}
TIPO_PADRAO = "workflow"
ABAIXO_POR_BEHAVIOR, ABAIXO_NO_TOTAL = 1, 3
COMPONENTES = ("entrada", "saida", "cache_lido", "cache_escrito_5m", "cache_escrito_1h")
# the folder goes up to the request's final period; what the orchestrator adds after it, on the same line, is left out
# the long form of the closing (§14) carries " no projeto <projeto>" before the dimension; the short one is the measurement's
PEDIDO = re.compile(r"(Revisão|Segunda leitura) da prática da pessoa(?: no projeto [^,]+)?, dimensão (\w+), na pasta "
                    r"(.+?)(?:\.(?=\s|$)|\s*$)", re.M)


# ------------------------------------------------------------------------------------------------ estimate

def _pastas_p(raiz: Path) -> list[Path]:
    return sorted(p.parent for p in raiz.glob(f"*/{jp.CONTEXT_FILE}"))


def estimar(raizes: list[Path], prompt: Path | None = None, so_primeira: bool = False,
            tipo: str = TIPO_PADRAO, produto_por_agente: int | None = None) -> dict:
    """The forecast for running all P folders of each root (one root per configuration): each dossier is one subagent
    on the first reading and, in the worst case, another on the second (with `so_primeira`, the round without the
    second reading). An agent's input tokens are what it reads (the request, the dossier, the events and the parts the
    dossier points to) times the reads (each file read comes back into the context of the following ones), plus the
    fixed cost of the agent's `tipo` (3e-r1).

    The calibrated mode (`produto_por_agente`, 3e-r1): each agent costs the type's fixed amount plus the product
    measured per agent in a previous round (the context of the last call plus the output, excluding the fixed amount:
    the workflow ceiling metric). The count by reads measures the accumulated context, which is paid in cache, and
    exceeds the ceiling by about 2 times."""
    if tipo not in FIXO_POR_TIPO:
        raise ValueError(f"estimar: tipo de agente fora da lista ({', '.join(FIXO_POR_TIPO)})")
    if produto_por_agente is not None and (not isinstance(produto_por_agente, int) or produto_por_agente <= 0):
        raise ValueError("estimar: o produto medido por agente é um inteiro positivo")
    base = prompt.stat().st_size if prompt and prompt.is_file() else 0
    vezes = 1 if so_primeira else 2
    subagentes = tokens = 0
    for raiz in raizes:
        for P in _pastas_p(raiz):
            for d in jp._read_json(P / jp.CONTEXT_FILE)["dossiers"]:
                dossie = P / d / jp.DOSSIER_FILE
                lido = jp._read_json(dossie)
                conversa = (P / lido["events"]).stat().st_size + (P / lido["rest"]).stat().st_size
                leituras = len(lido["chunks"]) + 3  # the return, the dossier, the bands and the save
                if produto_por_agente is not None:
                    por_agente = FIXO_POR_TIPO[tipo] + produto_por_agente
                else:
                    por_agente = ((base + dossie.stat().st_size + conversa) / BYTES_POR_TOKEN * leituras
                                  + SAIDA_POR_AGENTE + FIXO_POR_TIPO[tipo])
                subagentes += vezes
                tokens += vezes * math.ceil(por_agente)
    return {"subagentes": subagentes, "tokens": tokens, "tokens_3_rodadas": 3 * tokens,
            "passou": tokens > TETO_TOKENS}


# ------------------------------------------------------------------------------------------------ consumption

def _hora(t: str) -> datetime:
    return datetime.fromisoformat(t.replace("Z", "+00:00"))


def _componentes(uso: dict) -> dict[str, int]:
    """The components of a `usage`. The written cache is split in two (D5 of 7a): the 5-minute one and the 1-hour
    one, by `cache_creation`; without it, the total goes to the 5-minute one, the default."""
    escrito = int(uso.get("cache_creation_input_tokens") or 0)
    partes = uso.get("cache_creation") if isinstance(uso.get("cache_creation"), dict) else None
    uma_hora = int((partes or {}).get("ephemeral_1h_input_tokens") or 0)
    cinco = int((partes or {}).get("ephemeral_5m_input_tokens") or 0) if partes else escrito - uma_hora
    return {"entrada": int(uso.get("input_tokens") or 0), "saida": int(uso.get("output_tokens") or 0),
            "cache_lido": int(uso.get("cache_read_input_tokens") or 0), "cache_escrito_5m": cinco,
            "cache_escrito_1h": uma_hora}


def ler_transcricao(arq: Path) -> dict | None:
    """One agent: the request (reading, dimension, configuration and case, by the path of P), the components counted
    once per response (`message.id`, or the `requestId`), with the largest value of each among the lines of the same
    response (D4 of 7a: the last line may carry the larger output), and the start and end. A line with no id at all
    counts on its own. None if it is not a people judge."""
    pedido, por_resposta, horas = None, {}, []
    for n, linha in enumerate(arq.read_bytes().decode("utf-8", "replace").splitlines()):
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
            chave = msg.get("id") or d.get("requestId") or f"sem-id:{n}"
            atual = por_resposta.setdefault(chave, dict.fromkeys(COMPONENTES, 0))
            for k, v in _componentes(uso).items():
                atual[k] = max(atual[k], v)
    if pedido is None:
        return None
    soma = {k: sum(r[k] for r in por_resposta.values()) for k in COMPONENTES}
    segundos = (_hora(max(horas)) - _hora(min(horas))).total_seconds() if horas else None
    return {**pedido, **soma, "respostas": len(por_resposta),
            "inicio": min(horas) if horas else None, "fim": max(horas) if horas else None, "segundos": segundos}


def custo(linha: dict, precos: dict) -> float:
    """The cost weighted by the table (`por_milhao` of each component); the program carries no price."""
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


# ------------------------------------------------------------------------------------------------ score

def ler_gabarito(pasta: Path = GABARITO) -> dict:
    return jp._read_json(pasta / "gabarito.json")


def veredito_obtido(P: Path, behavior: str) -> tuple[str | None, list[str]]:
    """(the behavior's folded verdict in the consolidated folder, the refs of the `false` occurrences); (None, []) with
    no result."""
    arq = P / jp.RESULT_FILE
    if not arq.is_file():
        return None, []
    ocs = [o for o in jp._read_json(arq)["occurrences"] if o["behavior"] == behavior]
    if not ocs:
        return None, []
    return jp.common.fold_verdicts([o["verdict"] for o in ocs]), [o["ref"] for o in ocs if o["verdict"] == "false"]


MARCA_DE_UMA_RODADA = {"situacao": "medido_provisorio", "gabarito": "nao_validado", "rodadas": 1,
                       "regua": "acerto em ≥5/6 dos casos e nenhum false onde se esperava true ou na, numa rodada só; "
                                "a régua da D105 (3 rodadas) fica para quando houver 3"}


def _placar(raizes: dict[str, Path], casos: list[dict], nome: dict[str, str], recall: Counter | None) -> dict:
    """A case without a P folder in the configuration did not enter the round: it is left out of the count (`casos` is
    how many ran)."""
    por: dict = {}
    for config, raiz in raizes.items():
        for c in casos:
            P = raiz / nome[c["caso"]]
            if not P.is_dir():
                continue
            obtido, refs = veredito_obtido(P, c["behavior"])
            t = por.setdefault((c["behavior"], config), {"casos": 0, "acertos": 0, "false_errado": 0,
                                                          "ato_certo": 0, "sem_resultado": 0})
            t["casos"] += 1
            t["sem_resultado"] += obtido is None
            t["acertos"] += obtido == c["esperado"]
            t["false_errado"] += obtido == "false" and c["esperado"] != "false"
            t["ato_certo"] += obtido == "false" and c["esperado"] == "false" and bool(set(refs) & set(c["atos_aceitos"]))
            if recall is not None and c["esperado"] in ("true", "false") and (P / jp.CONTEXT_FILE).is_file():
                recall["casos"] += 1
                recall["com_gatilho"] += bool(jp._read_json(P / jp.CONTEXT_FILE)["triggers"][c["dimensao"]])
    return {f"{b}|{cfg}": v for (b, cfg), v in sorted(por.items())}


def _marca(raizes: dict[str, Path], gabarito: dict, nome: dict[str, str]) -> dict:
    """The single-round mark, with what it left out: "só a prova" when no case outside the proof ran, and
    "sem segunda leitura" when some P was consolidated with `no_second_reading`."""
    rodaram = [c for c in gabarito["casos"] if any((r / nome[c["caso"]]).is_dir() for r in raizes.values())]
    so_prova = bool(rodaram) and all(c["prova"] for c in rodaram)
    sem_segunda = any("no_second_reading" in jp._read_json(P / jp.RESULT_FILE) for r in raizes.values()
                      for P in _pastas_p(r) if (P / jp.RESULT_FILE).is_file())
    texto = "1 rodada" + (", só a prova" if so_prova else "") + (", sem segunda leitura" if sem_segunda else "")
    return {**MARCA_DE_UMA_RODADA, "marca": texto, "so_a_prova": so_prova, "sem_segunda_leitura": sem_segunda}


def pontuar(raizes: dict[str, Path], gabarito: dict, consumo_linhas: list[dict] | None = None,
            mapa: dict[str, str] | None = None, fora_por_custo: list[str] | None = None) -> dict:
    """`raizes`: {config: the folder with one P per case and per real conversation (by `conversa_id`)}. The folder name
    of each case is the neutral one from `mapa` ({nome: caso}, D1 of 7a: the judge never sees the case id); without a
    map, the id itself.

    The scoreboard is for the 60 cases (`por_behavior`), with the proof ones apart (`por_behavior_prova`; D2). A
    behavior with accuracy ≥5/6 and no wrong `false` gets the single-round mark (`medido_provisorio`); D105 requires 3
    rounds."""
    errados = sorted(set(raizes) - set(CONFIGS))
    if errados:
        raise SystemExit(f"pasta de configuração com nome fora de {sorted(CONFIGS)}: {errados}")  # D3
    nome = {c["caso"]: c["caso"] for c in gabarito["casos"]}
    if mapa:
        nome.update({caso: n for n, caso in mapa.items()})
    recall = Counter()
    por = _placar(raizes, gabarito["casos"], nome, recall)
    prova = _placar(raizes, [c for c in gabarito["casos"] if c["prova"]], nome, None)
    marca = _marca(raizes, gabarito, nome)
    medidos = {k: marca for k, t in por.items()
               if t["casos"] and 6 * t["acertos"] >= 5 * t["casos"] and not t["false_errado"]}
    nomes_do_gabarito = set(nome.values())
    gasto: dict = {}
    for l in consumo_linhas or []:
        grupo = "gabarito" if l["caso"] in nomes_do_gabarito else "reais"
        g = gasto.setdefault((l["config"], grupo), {"agentes": 0, "custo": 0.0, **{k: 0 for k in COMPONENTES},
                                                     "espera": {}})
        g["agentes"] += 1
        g["custo"] += l.get("custo") or 0.0
        for k in COMPONENTES:
            g[k] += l[k]
        chave = (l["caso"], l["leitura"])
        g["espera"][chave] = max(g["espera"].get(chave, 0), l.get("segundos") or 0)  # T3: the wait is the largest
    for g in gasto.values():
        esperas = Counter()
        for (caso, _leitura), s in g["espera"].items():
            esperas[caso] += s
        g["espera_media"] = round(sum(esperas.values()) / len(esperas), 1) if esperas else None
        g["custo"] = round(g["custo"], 6)
        del g["espera"]
    return {"por_behavior": por, "por_behavior_prova": prova, "medido_provisorio": medidos,
            "recall_pre_filtro": dict(recall), "gasto": {f"{cfg}|{gr}": v for (cfg, gr), v in sorted(gasto.items())},
            "casos": len(gabarito["casos"]), "casos_prova": sum(c["prova"] for c in gabarito["casos"]),
            "casos_rodados": {k: t["casos"] for k, t in por.items()}, "marca": marca["marca"],
            "fora_por_custo": sorted(fora_por_custo or []), "rodadas": 1}


def nao_inferior(r: dict, um: str = "pessoas-1", quatro: str = "pessoas-4") -> bool:
    """M1: the 1-judge design stays at most 1 case below the 4-judge one in each behavior and at most 3 below in total."""
    behaviors = {k.split("|")[0] for k in r["por_behavior"]}
    total1 = total4 = 0
    for b in behaviors:
        a1 = r["por_behavior"].get(f"{b}|{um}", {}).get("acertos", 0)
        a4 = r["por_behavior"].get(f"{b}|{quatro}", {}).get("acertos", 0)
        if a1 < a4 - ABAIXO_POR_BEHAVIOR:
            return False
        total1, total4 = total1 + a1, total4 + a4
    return total1 >= total4 - ABAIXO_NO_TOTAL


def recomendar(r: dict, um: str = "pessoas-1", quatro: str = "pessoas-4") -> dict:
    """{juizes, porque}: a recommendation; the product owner chooses, in the test (D2). Outside non-inferiority, 4.
    Inside, the weighted cost and the wait on the real ones: 1 if it loses on neither, 4 if it loses on both, and the
    D105 tie-break (1) when they diverge. Without the real ones' spend in both configurations, there is no decision:
    `juizes` null (D3 of 7a: missing data is not a tie)."""
    g1, g4 = r["gasto"].get(f"{um}|reais"), r["gasto"].get(f"{quatro}|reais")
    if not g1 or not g4 or g1["espera_media"] is None or g4["espera_media"] is None:
        return {"juizes": None, "porque": "sem decisão: falta o gasto das reais nas duas configurações"}
    if not nao_inferior(r, um, quatro):
        return {"juizes": 4, "porque": "um juiz fica abaixo do limite de não-inferioridade"}
    melhor_custo, melhor_espera = g1["custo"] <= g4["custo"], g1["espera_media"] <= g4["espera_media"]
    if melhor_custo and melhor_espera:
        return {"juizes": 1, "porque": "não-inferior, e não custa nem espera mais"}
    if not melhor_custo and not melhor_espera:
        return {"juizes": 4, "porque": "não-inferior, mas custa e espera mais"}
    return {"juizes": 1, "porque": "não-inferior; custo e espera divergem: empate da D105"}


def regua_d105(vereditos: list[list[str | None]], esperados: list[str]) -> dict:
    """The yardstick for full rounds: `vereditos[k][i]` is that of round k in case i. Measured when the majority of the
    3 rounds is right in ≥5/6 of the cases, with no majority `false` where `true` or `na` was expected, and stable (all
    3 equal) in ≥5/6."""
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
