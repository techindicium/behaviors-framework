"""The observed level rule (M26, front 1c; D99, the spec's D-P24). The logic lives in one place: `perfil.py` uses it
in the session, over `pratica/1`, and the module, over the `person_behavior_observation` table, also at a client
without the BEP.

The rule is the spec's, §3.1, "A regra do nível observado, em casos", with one tightening (N1, below):
  - **input:** the person's rows in the 90-day window before the calculation date (`em - 90 dias <= dia <= em`).
    Only confirmed, non-guided occurrences of a `medido` behavior count, with verdict `true` or `false`. A judged
    conversation is a conversation with at least one row in the window, whatever the verdict (in the module, also
    one that is only in `judged_conversation`, through the `conversas` parameter);
  - **situation:** `sem_medidos` when the catalog has no `medido` behavior (beats the others); `completa` with 6
    judged conversations or more in 3 different ISO weeks or more; `parcial` with 2 or more that do not make the
    complete one; `poucos_dados` with fewer than 2;
  - **counted:** the behavior with a trigger in 3 conversations or more (`completa`) or in 2 or more (`parcial`).
    **Practiced:** `true` in 2/3 or more of its occurrences. **Sustained opportunity:** only in a counted behavior
    (N1, the orchestrator's decision, which tightens the letter of §3.1: an isolated `false`, without a sample to
    count, does not bring the level down), `false` in more than half of its last 5 conversations with a trigger (or
    of those there are); the conversation has `false` when it has at least one `false` occurrence, and the last ones
    are the most recent by day (and by id, on a tie);
  - **portrait OK for N** (1 or 2): at least 2 counted behaviors of level N, all counted ones of level N
    practiced, and no behavior of level up to N in sustained opportunity;
  - **value:** null ("sem evidência"); 1 with portrait OK for 1; 2 with OK for 1 and for 2; never 3 or 4. In
    `sem_medidos` and `poucos_dados`, null. `parcial` is only shown: `valor_para_subida` ignores it.

The provisional `medido` (`gabarito: nao_validado`) counts as `medido`; the report and the portrait show the mark.

It is one of the six pieces the package carries (D76): standard library only. It does not depend on the clock: the
date comes from the caller.
"""

from __future__ import annotations

from datetime import date, timedelta

REGRA_VERSAO = "1"
JANELA_DIAS = 90
SITUACOES = ("completa", "parcial", "poucos_dados", "sem_medidos")
CONVERSAS_COMPLETA = 6
SEMANAS_COMPLETA = 3
CONVERSAS_PARCIAL = 2
GATILHO_COMPLETA = 3
GATILHO_PARCIAL = 2
ULTIMAS = 5
# the two vocabularies: the one of `pratica/1` (true, false, na) and the table's (practiced, missed, na)
_VEREDITO = {"true": "true", "false": "false", "na": "na", "practiced": "true", "missed": "false"}


def _dia(valor) -> date:
    return date.fromisoformat(str(valor)[:10])


def _normalizar(linha: dict) -> dict:
    """A row of `pratica/1` (`conversa`, `em`, `behavior`, `veredito`, `conduzida`) or of
    `person_behavior_observation` (`conversation_id`, `day`, `behavior`, `verdict`, `guided`; every row of the table
    is already confirmed) in the same format."""
    if "conversation_id" in linha:
        return {"conversa": linha["conversation_id"], "behavior": linha["behavior"], "dia": _dia(linha["day"]),
                "veredito": _VEREDITO.get(str(linha.get("verdict"))), "conduzida": linha.get("guided") is True,
                "confirmada": True}
    return {"conversa": linha["conversa"] if "conversa" in linha else linha["conversa_id"],
            "behavior": linha["behavior"],
            "dia": _dia(linha["dia"] if linha.get("dia") else linha["em"]),
            "veredito": _VEREDITO.get(str(linha.get("veredito"))),
            "conduzida": linha.get("conduzida") is True,
            "confirmada": linha.get("confirmada", True) is not False}


def _catalogo(catalogo) -> dict[str, dict]:
    """{behavior: {nivel_esperado, estado}}, from the `catalogo.carregar` list or from a dictionary."""
    if isinstance(catalogo, dict):
        return {b: {"nivel_esperado": int(c["nivel_esperado"]), "estado": c["estado"]} for b, c in catalogo.items()}
    return {c["name"]: {"nivel_esperado": int(c["nivel_esperado"]), "estado": c["estado"]} for c in catalogo}


def calcular(linhas, catalogo, em, janela_dias: int = JANELA_DIAS, conversas=None) -> dict:
    """The observed level of a person at `em` (`AAAA-MM-DD`): {valor, situacao, calculado_em, regra_versao,
    conversas_na_janela, semanas, por_behavior}. `por_behavior` only has the `medido` behaviors.

    `conversas`: in the module, the person's `judged_conversation` rows (`conversation_id`, `day`). The occurrences
    table only has the confirmed ones, and a judged conversation without a confirmed occurrence would count in the session
    (`pratica/1` brings the row) and not in the module; with `conversas`, both sides count the same window."""
    em_d = _dia(em)
    cat = _catalogo(catalogo)
    medidos = sorted(b for b, c in cat.items() if c["estado"] == "medido")
    inicio = em_d - timedelta(days=janela_dias)
    na_janela = [n for n in map(_normalizar, linhas) if inicio <= n["dia"] <= em_d]
    julgadas = [(c.get("conversa", c.get("conversation_id", c.get("conversa_id"))),
                 _dia(c.get("day") or c.get("dia") or c.get("em"))) for c in conversas or ()]
    conversas = {}
    for cid, dia in [(n["conversa"], n["dia"]) for n in na_janela] + [j for j in julgadas if inicio <= j[1] <= em_d]:
        conversas[cid] = min(dia, conversas.get(cid, dia))
    semanas = {d.isocalendar()[:2] for d in conversas.values()}
    if not medidos:
        situacao = "sem_medidos"
    elif len(conversas) >= CONVERSAS_COMPLETA and len(semanas) >= SEMANAS_COMPLETA:
        situacao = "completa"
    elif len(conversas) >= CONVERSAS_PARCIAL:
        situacao = "parcial"
    else:
        situacao = "poucos_dados"
    limiar = GATILHO_COMPLETA if situacao == "completa" else GATILHO_PARCIAL
    decide = situacao in ("completa", "parcial")

    por: dict[str, dict] = {}
    for b in medidos:
        ocs = [n for n in na_janela if n["behavior"] == b and n["confirmada"] and not n["conduzida"]
               and n["veredito"] in ("true", "false")]
        com_gatilho: dict = {}  # conversation → (day, has false)
        for o in ocs:
            dia, falso = com_gatilho.get(o["conversa"], (o["dia"], False))
            com_gatilho[o["conversa"]] = (min(dia, o["dia"]), falso or o["veredito"] == "false")
        praticou = sum(1 for o in ocs if o["veredito"] == "true")
        oportunidade = len(ocs) - praticou
        contado = decide and len(com_gatilho) >= limiar
        ultimas = sorted(com_gatilho.items(), key=lambda kv: (kv[1][0], str(kv[0])))[-ULTIMAS:]
        por[b] = {"conversas_com_gatilho": len(com_gatilho), "praticou": praticou, "oportunidade": oportunidade,
                  "contado": contado, "praticado": contado and 3 * praticou >= 2 * len(ocs),
                  "oportunidade_sustentada": contado and 2 * sum(1 for _, (_, f) in ultimas if f) > len(ultimas)}

    def retrato_ok(n: int) -> bool:
        contados = [b for b in por if cat[b]["nivel_esperado"] == n and por[b]["contado"]]
        return (len(contados) >= 2 and all(por[b]["praticado"] for b in contados)
                and not any(por[b]["oportunidade_sustentada"] for b in por if cat[b]["nivel_esperado"] <= n))

    valor = None
    if decide and retrato_ok(1):
        valor = 2 if retrato_ok(2) else 1
    return {"valor": valor, "situacao": situacao, "calculado_em": em_d.isoformat(), "regra_versao": REGRA_VERSAO,
            "conversas_na_janela": len(conversas), "semanas": len(semanas), "por_behavior": por}


def valor_para_subida(resultado: dict) -> int | None:
    """The value the promotion rule may use: only that of the complete sample. `parcial` is only shown (D-P24)."""
    return resultado["valor"] if resultado.get("situacao") == "completa" else None
