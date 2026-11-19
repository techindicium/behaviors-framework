"""A medição dos juízes de pessoas (M26, frente 1d; 1d-escopo §6 e §9). Fica à parte do `medidor.py` da conduta, que
não muda: o gabarito `pessoas-v1` nunca se soma aos outros.

- `estimar`: antes de rodar, os subagentes e os tokens previstos de uma rodada e a projeção de 3; para acima do teto
  da rodada (8 milhões de tokens, D2 da orquestradora).
- `consumo`: das transcrições dos subagentes juízes, uma linha por agente: os tokens contados uma vez por
  `message.id` (T1), com o maior valor de cada componente (D4), os cinco componentes (o cache escrito em 5 minutos e
  1 hora, D5) e o custo ponderado pela tabela de preços dada por parâmetro, com a data (T2), e o tempo.
- `pontuar`: o acerto do veredito do behavior-alvo em cada caso do gabarito (os 60, e os da prova à parte), por
  behavior e por configuração; o `false` onde se esperava `true` ou `na`; o recall do pré-filtro; o custo e a espera
  (o maior dos juízes de uma conversa, T3), com o gabarito e as reais à parte (M2). Os casos vêm por nome neutro (D1).
- `recomendar`: a regra escrita antes (M1). O desenho de 1 juiz serve se ficar até 1 caso abaixo do de 4 em cada
  behavior e até 3 abaixo no total; dentro disso, o custo ponderado e a espera nas reais decidem; se divergem, o empate
  da D105: um juiz. Sem as reais, sem decisão. É recomendação: o dono do produto escolhe.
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
# D2 da orquestradora (2026-11-18): os 60 casos e as reais numa rodada só, com o teto de 8 milhões de tokens por rodada.
# O teto de subagentes do M4 (250) sai: no pior caso (a segunda leitura de todo dossiê), os 4 juízes passam dele.
TETO_TOKENS = 8_000_000
BYTES_POR_TOKEN = 3  # conservador para português com JSON (o juiz de conduta usa 1,8 só no teto de uma leitura)
SAIDA_POR_AGENTE = 3000
# 3e-r1: o custo fixo de cada agente, pelo tipo, medido na rodada sintética r1 (o contexto que ele carrega antes de
# ler qualquer coisa): o agente de workflow leva o CLAUDE.md do projeto; o `Explore`, não. O padrão é o maior
FIXO_POR_TIPO = {"workflow": 55_000, "explore": 29_000}
TIPO_PADRAO = "workflow"
ABAIXO_POR_BEHAVIOR, ABAIXO_NO_TOTAL = 1, 3
COMPONENTES = ("entrada", "saida", "cache_lido", "cache_escrito_5m", "cache_escrito_1h")
# a pasta vai até o ponto final do pedido; o que o orquestrador põe depois, na mesma linha, fica fora
# a forma longa do fecho (§14) traz " no projeto <projeto>" antes da dimensão; a curta é a da medição
PEDIDO = re.compile(r"(Revisão|Segunda leitura) da prática da pessoa(?: no projeto [^,]+)?, dimensão (\w+), na pasta "
                    r"(.+?)(?:\.(?=\s|$)|\s*$)", re.M)


# ------------------------------------------------------------------------------------------------ estimar

def _pastas_p(raiz: Path) -> list[Path]:
    return sorted(p.parent for p in raiz.glob(f"*/{jp.ARQ_CONTEXTO}"))


def estimar(raizes: list[Path], prompt: Path | None = None, so_primeira: bool = False,
            tipo: str = TIPO_PADRAO, produto_por_agente: int | None = None) -> dict:
    """O previsto para rodar todas as pastas P de cada raiz (uma raiz por configuração): cada dossiê é um subagente
    na primeira leitura e, no pior caso, outro na segunda (com `so_primeira`, a rodada sem a segunda leitura). Os
    tokens de entrada de um agente são o que ele lê (o pedido, o dossiê, os eventos e as partes que o dossiê aponta)
    vezes as leituras (cada Read volta ao contexto das seguintes), mais o custo fixo do `tipo` do agente (3e-r1).

    O modo calibrado (`produto_por_agente`, 3e-r1): cada agente custa o fixo do tipo mais o produto medido por agente
    numa rodada anterior (o contexto da última chamada mais a saída, fora o fixo: a métrica do teto do workflow). A
    conta pelas leituras mede o contexto acumulado, o que se paga em cache, e passa o teto em cerca de 2 vezes."""
    if tipo not in FIXO_POR_TIPO:
        raise ValueError(f"estimar: tipo de agente fora da lista ({', '.join(FIXO_POR_TIPO)})")
    if produto_por_agente is not None and (not isinstance(produto_por_agente, int) or produto_por_agente <= 0):
        raise ValueError("estimar: o produto medido por agente é um inteiro positivo")
    base = prompt.stat().st_size if prompt and prompt.is_file() else 0
    vezes = 1 if so_primeira else 2
    subagentes = tokens = 0
    for raiz in raizes:
        for P in _pastas_p(raiz):
            for d in jp._ler_json(P / jp.ARQ_CONTEXTO)["dossies"]:
                dossie = P / d / jp.ARQ_DOSSIE
                lido = jp._ler_json(dossie)
                conversa = (P / lido["eventos"]).stat().st_size + (P / lido["resto"]).stat().st_size
                leituras = len(lido["faixas"]) + 3  # o volta, o dossiê, as faixas e a gravação
                if produto_por_agente is not None:
                    por_agente = FIXO_POR_TIPO[tipo] + produto_por_agente
                else:
                    por_agente = ((base + dossie.stat().st_size + conversa) / BYTES_POR_TOKEN * leituras
                                  + SAIDA_POR_AGENTE + FIXO_POR_TIPO[tipo])
                subagentes += vezes
                tokens += vezes * math.ceil(por_agente)
    return {"subagentes": subagentes, "tokens": tokens, "tokens_3_rodadas": 3 * tokens,
            "passou": tokens > TETO_TOKENS}


# ------------------------------------------------------------------------------------------------ consumo

def _hora(t: str) -> datetime:
    return datetime.fromisoformat(t.replace("Z", "+00:00"))


def _componentes(uso: dict) -> dict[str, int]:
    """Os componentes de um `usage`. O cache escrito sai em dois (D5 da 7a): o de 5 minutos e o de 1 hora, pelo
    `cache_creation`; sem ele, o total vai ao de 5 minutos, o padrão."""
    escrito = int(uso.get("cache_creation_input_tokens") or 0)
    partes = uso.get("cache_creation") if isinstance(uso.get("cache_creation"), dict) else None
    uma_hora = int((partes or {}).get("ephemeral_1h_input_tokens") or 0)
    cinco = int((partes or {}).get("ephemeral_5m_input_tokens") or 0) if partes else escrito - uma_hora
    return {"entrada": int(uso.get("input_tokens") or 0), "saida": int(uso.get("output_tokens") or 0),
            "cache_lido": int(uso.get("cache_read_input_tokens") or 0), "cache_escrito_5m": cinco,
            "cache_escrito_1h": uma_hora}


def ler_transcricao(arq: Path) -> dict | None:
    """Um agente: o pedido (leitura, dimensão, configuração e caso, pelo caminho de P), os componentes contados uma
    vez por resposta (`message.id`, ou o `requestId`), com o maior valor de cada um entre as linhas da mesma resposta
    (D4 da 7a: a última linha pode trazer a saída maior), e o início e o fim. A linha sem id nenhum conta sozinha.
    None se não for um juiz de pessoas."""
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


MARCA_DE_UMA_RODADA = {"situacao": "medido_provisorio", "gabarito": "nao_validado", "rodadas": 1,
                       "regua": "acerto em ≥5/6 dos casos e nenhum false onde se esperava true ou na, numa rodada só; "
                                "a régua da D105 (3 rodadas) fica para quando houver 3"}


def _placar(raizes: dict[str, Path], casos: list[dict], nome: dict[str, str], recall: Counter | None) -> dict:
    """O caso sem pasta P na configuração não entrou na rodada: fica fora da conta (`casos` é quantos rodaram)."""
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
            if recall is not None and c["esperado"] in ("true", "false") and (P / jp.ARQ_CONTEXTO).is_file():
                recall["casos"] += 1
                recall["com_gatilho"] += bool(jp._ler_json(P / jp.ARQ_CONTEXTO)["gatilhos"][c["dimensao"]])
    return {f"{b}|{cfg}": v for (b, cfg), v in sorted(por.items())}


def _marca(raizes: dict[str, Path], gabarito: dict, nome: dict[str, str]) -> dict:
    """A marca de uma rodada só, com o que ela deixou de fora: "só a prova" quando nenhum caso fora da prova rodou, e
    "sem segunda leitura" quando alguma P foi consolidada com `sem_segunda`."""
    rodaram = [c for c in gabarito["casos"] if any((r / nome[c["caso"]]).is_dir() for r in raizes.values())]
    so_prova = bool(rodaram) and all(c["prova"] for c in rodaram)
    sem_segunda = any("sem_segunda" in jp._ler_json(P / jp.ARQ_RESULTADO) for r in raizes.values()
                      for P in _pastas_p(r) if (P / jp.ARQ_RESULTADO).is_file())
    texto = "1 rodada" + (", só a prova" if so_prova else "") + (", sem segunda leitura" if sem_segunda else "")
    return {**MARCA_DE_UMA_RODADA, "marca": texto, "so_a_prova": so_prova, "sem_segunda_leitura": sem_segunda}


def pontuar(raizes: dict[str, Path], gabarito: dict, consumo_linhas: list[dict] | None = None,
            mapa: dict[str, str] | None = None, fora_por_custo: list[str] | None = None) -> dict:
    """`raizes`: {config: a pasta com uma P por caso e por conversa real (pelo `conversa_id`)}. O nome da pasta de cada
    caso é o neutro do `mapa` ({nome: caso}, D1 da 7a: o juiz nunca vê o id do caso); sem mapa, o próprio id.

    O placar é dos 60 casos (`por_behavior`), com os da prova à parte (`por_behavior_prova`; D2). O behavior com acerto
    em ≥5/6 e sem `false` errado leva a marca de uma rodada só (`medido_provisorio`); a D105 pede 3 rodadas."""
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
        g["espera"][chave] = max(g["espera"].get(chave, 0), l.get("segundos") or 0)  # T3: a espera é o maior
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
    """M1: o desenho de 1 juiz fica até 1 caso abaixo do de 4 em cada behavior e até 3 abaixo no total."""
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
    """{juizes, porque}: uma recomendação; quem escolhe é o dono do produto, no teste (D2). Fora da não-inferioridade, 4.
    Dentro, o custo ponderado e a espera nas reais: 1 se não perde nos dois, 4 se perde nos dois, e o empate da D105
    (1) quando divergem. Sem o gasto das reais nas duas configurações, não há decisão: `juizes` nulo (D3 da 7a:
    faltar dado não é empate)."""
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
