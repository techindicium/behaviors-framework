"""A regra do nível observado (M26, frente 1c; D99, a D-P24 da spec). Código num lugar só: o `perfil.py` a usa na
sessão, sobre o `pratica/1`, e o módulo, sobre a tabela `person_behavior_observation`, também num cliente sem o BEP.

A regra é a da spec, §3.1, "A regra do nível observado, em casos", com um aperto (N1, abaixo):
  - **entrada:** as linhas da pessoa na janela de 90 dias antes da data do cálculo (`em - 90 dias <= dia <= em`).
    Contam só as ocorrências confirmadas, não conduzidas, de behavior `medido`, com veredito `true` ou `false`. Uma
    conversa julgada é uma conversa com pelo menos uma linha na janela, qualquer que seja o veredito (no módulo,
    também a que só está em `judged_conversation`, pelo parâmetro `conversas`);
  - **situação:** `sem_medidos` quando o catálogo não tem behavior `medido` (vence as outras); `completa` com 6
    conversas julgadas ou mais em 3 semanas ISO diferentes ou mais; `parcial` com 2 ou mais que não fecham a completa;
    `poucos_dados` com menos de 2;
  - **contado:** o behavior com gatilho em 3 conversas ou mais (`completa`) ou em 2 ou mais (`parcial`).
    **Praticado:** `true` em 2/3 ou mais das ocorrências dele. **Oportunidade sustentada:** só no behavior contado
    (N1, decisão da orquestradora, que aperta a letra da §3.1: um `false` isolado, sem amostra para contar, não derruba
    o nível), `false` em mais da metade das últimas 5 conversas com gatilho dele (ou das que houver); a conversa tem
    `false` quando tem ao menos uma ocorrência `false`, e as últimas são as mais recentes pelo dia (e pelo id, no
    empate);
  - **retrato OK para N** (1 ou 2): pelo menos 2 behaviors de nível N contados, todos os contados de nível N
    praticados, e nenhum behavior de nível até N em oportunidade sustentada;
  - **valor:** nulo ("sem evidência"); 1 com retrato OK para 1; 2 com OK para 1 e para 2; nunca 3 nem 4. Em
    `sem_medidos` e `poucos_dados`, nulo. O `parcial` só se mostra: `valor_para_subida` o ignora.

O `medido` provisório (`gabarito: nao_validado`) conta como `medido`; quem mostra a marca é o relatório e o retrato.

É uma das seis peças que o pacote leva (D76): só biblioteca padrão. Não depende do relógio: a data vem do chamador.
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
# os dois vocabulários: o do `pratica/1` (true, false, na) e o da tabela (practiced, missed, na)
_VEREDITO = {"true": "true", "false": "false", "na": "na", "practiced": "true", "missed": "false"}


def _dia(valor) -> date:
    return date.fromisoformat(str(valor)[:10])


def _normalizar(linha: dict) -> dict:
    """Uma linha de `pratica/1` (`conversa`, `em`, `behavior`, `veredito`, `conduzida`) ou de
    `person_behavior_observation` (`conversation_id`, `day`, `behavior`, `verdict`, `guided`; toda linha da tabela
    já é confirmada) no mesmo formato."""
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
    """{behavior: {nivel_esperado, estado}}, da lista do `catalogo.carregar` ou de um dicionário."""
    if isinstance(catalogo, dict):
        return {b: {"nivel_esperado": int(c["nivel_esperado"]), "estado": c["estado"]} for b, c in catalogo.items()}
    return {c["name"]: {"nivel_esperado": int(c["nivel_esperado"]), "estado": c["estado"]} for c in catalogo}


def calcular(linhas, catalogo, em, janela_dias: int = JANELA_DIAS, conversas=None) -> dict:
    """O nível observado de uma pessoa em `em` (`AAAA-MM-DD`): {valor, situacao, calculado_em, regra_versao,
    conversas_na_janela, semanas, por_behavior}. `por_behavior` só tem os behaviors `medido`.

    `conversas`: no módulo, as linhas de `judged_conversation` da pessoa (`conversation_id`, `day`). A tabela de
    ocorrências
    só tem as confirmadas, e a conversa julgada sem ocorrência confirmada contaria na sessão (o `pratica/1` traz a
    linha) e não no módulo; com `conversas`, os dois lados contam a mesma janela."""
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
        com_gatilho: dict = {}  # conversa → (dia, tem false)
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
    """O valor que a regra de subida pode usar: só o da amostra completa. O `parcial` só se mostra (D-P24)."""
    return resultado["valor"] if resultado.get("situacao") == "completa" else None
