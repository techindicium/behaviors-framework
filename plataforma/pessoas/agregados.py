"""Os agregados da empresa (M26, frente 3c; `painel-empresa.md` §2 e §6.1): as quatro tabelas que o painel lê, sem
pessoa, **já com os grupos juntos e as células suprimidas** (a supressão é na escrita, nunca na tela).

Entra o que as tabelas individuais têm (`person`, `judged_conversation`, `person_behavior_observation`), como listas
de dicionários, e o catálogo (`catalogo.carregar`). Sai `{company_behavior_practice, company_level, company_coverage,
company_training_focus}`, nas colunas de `tabelas_pessoas.TABELAS`. Quem grava é o job (a 3b o liga).

As regras (os números são de partida, A_CONFIRMAR, painel §8):
- **a janela:** 90 dias que terminam no `month`, o último dia do mês (`fim - 90 dias <= day <= fim`, como o nível);
- **a medida principal, por pessoa** (§2.1): os gatilhos são as ocorrências confirmadas, não conduzidas, `practiced`
  ou `missed`; a pessoa é elegível com 3 gatilhos ou mais e pratica com `practiced` em 2/3 ou mais deles. Na
  dimensão, somam-se só os behaviors `medido` dela; sem nenhum, a célula sai `em_calibracao`;
- **os grupos (R1, R2):** um time aparece sozinho com 5 pessoas ou mais (da `person`, que só tem quem está no cadastro); os
  menores e as pessoas sem time vão a `outros_times`; se ele fica com 1 a 4, o menor time visível entra nele (no
  empate, o primeiro pelo nome), até passar de 4 ou não sobrar time visível;
- **a célula (R3):** com menos de 5 elegíveis, `suprimida` (`menos_de_k_pessoas`), sem número; o behavior em
  calibração, `suprimida` (`em_calibracao`), sem número;
- **a supressão complementar (S1 da 7a):** a empresa é a soma dos grupos, então a célula escondida de um time sairia
  pela diferença. Em cada item da prática, em cada faixa do nível, no movimento (com 10 reavaliadas) e na cobertura,
  se um time está escondido, os menores visíveis saem junto (`complementar`) até os escondidos somarem 5 pessoas e
  serem ao menos dois; sem visível, sai a da empresa. Entre as faixas da empresa, vale o mesmo (o total dela está à
  vista). As colunas exatas (`capped_triggers`, `capped_practiced`, `guided`) somem com a célula;
- **o motivo publicado (S1-d):** `menos_de_k_pessoas` e `complementar` são internos; na tabela, os dois saem como
  `protecao`, para o motivo não dar um teto à célula. A calibração segue com o motivo dela;
- **a taxa por conversa (R4):** os 10 gatilhos mais recentes de cada pessoa no item (pelo dia, pela conversa, pelo
  behavior e pelo `n`); com menos de 20 conversas entre eles, as duas colunas ficam nulas;
- **as contagens de pessoas (R5)** são texto: `<5`, `5-9`, `10-19`, ou o número de 20 em diante. As taxas são
  inteiras, em pontos percentuais (os tipos neutros não têm decimal; painel §8, item 7);
- **o nível (V4, R6, R7):** as faixas `1`, `2_ou_mais` e `sem_evidencia`, pelo `nivel_observado.valor_para_subida` no
  `month` (só a amostra `completa` dá faixa de número); a faixa com menos de 5 pessoas sai suprimida; o movimento
  conta quem passou de `1` para `2_ou_mais` desde o `month` de 3 meses antes, e fica nulo com menos de 10
  reavaliadas (com faixa de número nas duas datas);
- **a cobertura (V1):** `people_in_roster` só no recorte `empresa`; as conversas viram razões (julgadas e não
  confiáveis sobre as recebidas), nunca contagem, que é vaidade (§5); as conduzidas também, sobre as ocorrências;
- **as frentes (V6):** de um arquivo da configuração (`frentes/1`), sem pessoa. Campo fora da lista recusa a frente
  inteira.

Só biblioteca padrão. Não depende do relógio: o `month` e o `written_at` vêm do chamador.

Os nomes das colunas estão em inglês (decisão do produto, 2026-11-25); os valores dos rótulos daqui (`empresa`,
`outros_times`, as faixas, os motivos) ficam como estavam.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

import contrato
import nivel_observado
from tabelas_pessoas import TABELAS

K = 5
GATILHOS_ELEGIVEL = 3
TETO = 10
CONVERSAS_TAXA = 20
REAVALIADAS_MIN = 10
JANELA_DIAS = nivel_observado.JANELA_DIAS
MESES_TENDENCIA = 3
EMPRESA = "empresa"
OUTROS = "outros_times"
RECORTES = (EMPRESA, "time")
ITENS = ("comportamento", "dimensao")
FAIXAS_NIVEL = ("1", "2_ou_mais", "sem_evidencia")
# S1-d da 7a: o motivo publicado é um só para as duas supressões que protegem. Publicar `menos_de_k_pessoas` dava um teto
# de 4 à célula, e duas assim, numa conta com sobra de 8, saíam exatas. Os internos ficam só aqui dentro.
MOTIVOS_SUPRESSAO = ("protecao", "em_calibracao")
MOTIVOS_INTERNOS = ("menos_de_k_pessoas", "complementar")
PROTECAO = "protecao"
MISTA = "mista"  # a janela tem conversas julgadas com mais de uma versão do catálogo: não se compara com outra

ESQUEMA_FRENTES = "frentes/1"
TIPOS_FRENTE = ("workshop", "trilha", "champions", "desafio", "tempo_protegido", "acesso")
ALVOS_FRENTE = ("dimensao", "comportamento", "nenhum")
SITUACOES_FRENTE = ("planejada", "em_andamento", "concluida", "cancelada")
CAMPOS_FRENTE = ("frente_id", "tipo", "alvo_tipo", "alvo", "times", "inicio", "fim", "situacao")
_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_MES = re.compile(r"(\d{4})-(\d{2})(?:-(\d{2}))?")


def fim_do_mes(mes_ref) -> date:
    """O último dia do mês de `AAAA-MM` ou de `AAAA-MM-DD` (que tem de ser o último dia). Fora disso, ValueError."""
    m = _MES.fullmatch(str(mes_ref))
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise ValueError("mes_ref deve ser AAAA-MM ou o último dia do mês")
    a, me = int(m.group(1)), int(m.group(2))
    fim = date(a, me, calendar.monthrange(a, me)[1])
    if m.group(3) and int(m.group(3)) != fim.day:
        raise ValueError("mes_ref deve ser AAAA-MM ou o último dia do mês")
    return fim


def meses_antes(fim: date, n: int) -> date:
    """O último dia do mês `n` meses antes do de `fim`."""
    total = fim.year * 12 + fim.month - 1 - n
    a, m = divmod(total, 12)
    return date(a, m + 1, calendar.monthrange(a, m + 1)[1])


def faixa(n: int) -> str:
    """R5: a contagem de pessoas em texto; abaixo de 20, só a faixa."""
    if n >= 20:
        return str(n)
    return "10-19" if n >= 10 else "5-9" if n >= K else "<5"


def pontos(num: int, den: int) -> int | None:
    """A razão em pontos percentuais inteiros, arredondada para cima no meio; nula sem denominador."""
    return (200 * num + den) // (2 * den) if den else None


def _dia(v) -> date:
    return date.fromisoformat(str(v)[:10])


def grupos(pessoas: list[dict]) -> dict[str, str]:
    """{person_id: grupo} pelas regras R1 e R2. O grupo é o `team_id` do time visível, ou `outros_times`."""
    por_time: dict = {}
    for p in pessoas:
        por_time.setdefault(p.get("team_id"), []).append(p["person_id"])
    visiveis = {t: ids for t, ids in por_time.items() if t not in (None, OUTROS) and len(ids) >= K}
    outros = [i for t, ids in por_time.items() if t not in visiveis for i in ids]
    while 0 < len(outros) < K and visiveis:
        menor = min(visiveis, key=lambda t: (len(visiveis[t]), t))
        outros += visiveis.pop(menor)
    g = {i: t for t, ids in visiveis.items() for i in ids}
    g.update({i: OUTROS for i in outros})
    return g


def _ordem_dos_grupos(nomes) -> list[str]:
    """Os times em ordem alfabética, com `outros_times` no fim (nunca ranking)."""
    return sorted(n for n in set(nomes) if n != OUTROS) + ([OUTROS] if OUTROS in nomes else [])


def _recortes(g: dict[str, str]) -> list[tuple[str, str, list[str]]]:
    """[(recorte, grupo, pessoas)]: a empresa inteira e cada grupo do recorte `time`."""
    saida = [(EMPRESA, EMPRESA, sorted(g))]
    for nome in _ordem_dos_grupos(g.values()):
        saida.append(("time", nome, sorted(p for p, x in g.items() if x == nome)))
    return saida


def _na_janela(dia, inicio: date, fim: date) -> bool:
    return inicio <= _dia(dia) <= fim


def versao_da_janela(conversas, catalogo, inicio: date, fim: date) -> str | None:
    """A etiqueta da janela: a versão do catálogo com que as conversas dela foram julgadas, ou `mista` quando há
    mais de uma (auditoria 0.12.2, pessoas-7). Sem conversa julgada na janela, a do catálogo de hoje."""
    vistas = {c["catalog_version"] for c in conversas
              if c.get("catalog_version") and _na_janela(c["day"], inicio, fim)}
    if len(vistas) > 1:
        return MISTA
    return vistas.pop() if vistas else (catalogo[0]["versao_catalogo"] if catalogo else None)


def _complementar(times: list[dict], empresa: dict | None, peso, oculta, ocultar, minimo: int = K,
                  parceiro=lambda l: True, ordem=lambda l: l["group_code"], pessoas=None) -> None:
    """S1 da 7a na 3c: a supressão complementar dentro de um item (ou de uma faixa). O recorte `empresa` é a soma dos
    grupos, então a célula escondida de um grupo sairia pela diferença. Se há célula escondida entre os `times`,
    escondem-se também as visíveis de menor `peso` (no empate, a primeira pelo nome do grupo) até as escondidas
    somarem `minimo` ou mais e serem ao menos duas; sem visível para esconder junto, esconde-se a da `empresa`.
    `peso(l)` é a contagem de pessoas por trás da célula; `oculta(l)` diz se ela está escondida; `ocultar(l)` a
    esconde com o motivo `complementar`; `parceiro(l)` diz se a visível pode ser escondida junto (no nível, a faixa
    com zero pessoas nunca é: fica à vista e não protege nada). `ordem(l)` desempata (o nome do grupo; outra tabela
    sem pessoa que reaproveite a regra passa a própria chave).

    Correção da fase 7: o conjunto escondido tem de ter `minimo` pessoas **distintas**. Aqui, os grupos de um recorte
    são disjuntos (cada pessoa está num grupo só, e numa faixa só), e a soma dos pesos já conta pessoas distintas. Quem
    reaproveita a regra com células que dividem pessoas (as formas e os meses dos shadow behaviors) passa `pessoas(l)`, o
    conjunto das pessoas da célula, e a conta passa a ser a da união."""
    escondidas = [l for l in times if oculta(l)]
    if not escondidas:
        return
    visiveis = sorted((l for l in times if not oculta(l) and parceiro(l)), key=lambda l: (peso(l), ordem(l)))

    def poucas() -> bool:
        if pessoas is None:
            return sum(peso(l) for l in escondidas) < minimo
        return len(set().union(*(pessoas(l) for l in escondidas))) < minimo

    while poucas() or len(escondidas) < 2:
        if not visiveis:
            if empresa is not None and not oculta(empresa):
                ocultar(empresa)
            return
        l = visiveis.pop(0)
        ocultar(l)
        escondidas.append(l)


def _pratica(recortes, ocorrencias, catalogo, inicio, fim, base) -> list[dict]:
    gat: dict = {}  # (pessoa, behavior) → [(dia, conversa, behavior, n, praticou)]
    conduzidas: dict = {}  # (pessoa, behavior) → quantas
    for o in ocorrencias:
        if not _na_janela(o["day"], inicio, fim):
            continue
        chave = (o["person_id"], o["behavior"])
        if o.get("guided"):
            conduzidas[chave] = conduzidas.get(chave, 0) + 1
        elif o["verdict"] in ("practiced", "missed"):
            gat.setdefault(chave, []).append((str(o["day"])[:10], o["conversation_id"], o["behavior"], int(o["n"]),
                                              o["verdict"] == "practiced"))
    itens = [("comportamento", c["name"], [c["name"]] if c["estado"] == "medido" else [], c["estado"], [c["name"]])
             for c in catalogo]
    for d in contrato.DIMENSOES:
        dela = [c["name"] for c in catalogo if c["dimensao"] == d]
        medidos = [c["name"] for c in catalogo if c["dimensao"] == d and c["estado"] == "medido"]
        itens.append(("dimensao", d, medidos, "medido" if medidos else "em_calibracao", dela))
    linhas = []
    for recorte, grupo, pessoas in recortes:
        for item_tipo, item, medidos, estado, todos in itens:
            linha = {**base, "group_type": recorte, "group_code": grupo, "item_type": item_tipo, "item": item,
                     "measurement_status": estado, "eligible_people": None, "practicing_people": None,
                     "practice_rate": None, "capped_triggers": None, "capped_practiced": None, "guided": None,
                     "suppressed": True, "suppression_reason": None}
            if not medidos:
                linha["suppression_reason"] = "em_calibracao"
                linhas.append(linha)
                continue
            elegiveis = praticam = gt = pt = 0
            conversas = set()
            for p in pessoas:
                ls = sorted(x for b in medidos for x in gat.get((p, b), ()))
                if len(ls) >= GATILHOS_ELEGIVEL:
                    elegiveis += 1
                    praticam += 3 * sum(1 for x in ls if x[4]) >= 2 * len(ls)
                ultimos = ls[-TETO:]
                gt += len(ultimos)
                pt += sum(1 for x in ultimos if x[4])
                conversas.update(x[1] for x in ultimos)
            linha["_peso"] = elegiveis
            if elegiveis < K:
                linha["suppression_reason"] = "menos_de_k_pessoas"
                linhas.append(linha)
                continue
            linha.update(suppressed=False, eligible_people=faixa(elegiveis), practicing_people=faixa(praticam),
                         practice_rate=pontos(praticam, elegiveis),
                         guided=sum(conduzidas.get((p, b), 0) for p in pessoas for b in todos))
            if len(conversas) >= CONVERSAS_TAXA:
                linha.update(capped_triggers=gt, capped_practiced=pt)
            linhas.append(linha)

    def ocultar(l: dict) -> None:
        l.update(suppressed=True, suppression_reason="complementar", eligible_people=None, practicing_people=None,
                 practice_rate=None, capped_triggers=None, capped_practiced=None, guided=None)

    for item_tipo, item, medidos, _, _ in itens:
        if not medidos:
            continue
        do_item = [l for l in linhas if (l["item_type"], l["item"]) == (item_tipo, item)]
        _complementar([l for l in do_item if l["group_type"] != EMPRESA],
                      next((l for l in do_item if l["group_type"] == EMPRESA), None),
                      lambda l: l["_peso"], lambda l: l["suppressed"], ocultar)
    return linhas


def _cobertura(recortes, conversas, ocorrencias, inicio, fim, base) -> list[dict]:
    linhas = []
    for recorte, grupo, pessoas in recortes:
        dele = set(pessoas)
        cs = [c for c in conversas if c["person_id"] in dele and _na_janela(c["day"], inicio, fim)]
        linha = {**base, "group_type": recorte, "group_code": grupo, "people_in_roster": None,
                 "people_observed": None, "judged_coverage": None, "unreliable": None, "sources": None,
                 "guided": None, "suppressed": len(pessoas) < K, "_peso": len(pessoas)}
        if not linha["suppressed"]:
            os_ = [o for o in ocorrencias if o["person_id"] in dele and _na_janela(o["day"], inicio, fim)]
            linha.update(
                people_in_roster=faixa(len(pessoas)) if recorte == EMPRESA else None,
                people_observed=faixa(len({c["person_id"] for c in cs})),
                _observadas=len({c["person_id"] for c in cs}),
                judged_coverage=pontos(sum(1 for c in cs if c["status"] == "julgada"), len(cs)),
                unreliable=pontos(sum(1 for c in cs if c["status"] == "nao_confiavel"), len(cs)),
                sources=",".join(sorted({c["source_type"] for c in cs if c.get("source_type")})),
                # a razão, e não a contagem (V-1 da 7a: a contagem de ocorrências é placar, e era número exato)
                guided=pontos(sum(1 for o in os_ if o.get("guided")), len(os_)))
        linhas.append(linha)

    def ocultar(l: dict) -> None:
        l.update(suppressed=True, people_in_roster=None, people_observed=None, judged_coverage=None,
                 unreliable=None, sources=None, guided=None)

    _complementar([l for l in linhas if l["group_type"] != EMPRESA],
                  next((l for l in linhas if l["group_type"] == EMPRESA), None),
                  lambda l: l["_peso"], lambda l: l["suppressed"], ocultar)

    # fase 7: as métricas que saem das conversas (as razões, as fontes e as conduzidas) são de quem conversou; o k vale
    # para as pessoas observadas, e não para as do cadastro. Com menos de `K` observadas, a linha fica (o cadastro e a
    # faixa das observadas), mas as métricas saem sem valor, com a complementar entre os grupos pelas observadas
    for l in linhas:
        l["_metricas_ocultas"] = l["suppressed"] or l.get("_observadas", 0) < K

    def sem_metricas(l: dict) -> None:
        l.update(_metricas_ocultas=True, judged_coverage=None, unreliable=None, sources=None, guided=None)

    for l in linhas:
        if l["_metricas_ocultas"]:
            sem_metricas(l)
    _complementar([l for l in linhas if l["group_type"] != EMPRESA],
                  next((l for l in linhas if l["group_type"] == EMPRESA), None),
                  lambda l: l.get("_observadas", 0), lambda l: l["_metricas_ocultas"], sem_metricas)
    return linhas


def faixa_de_nivel(resultado: dict) -> str:
    v = nivel_observado.valor_para_subida(resultado)
    return "sem_evidencia" if v is None else "1" if v == 1 else "2_ou_mais"


def _faixas(pessoas, ocorrencias, conversas, catalogo, em: date) -> dict[str, str]:
    por_o, por_c = {p: [] for p in pessoas}, {p: [] for p in pessoas}
    for o in ocorrencias:
        if o["person_id"] in por_o:
            por_o[o["person_id"]].append(o)
    for c in conversas:
        if c["person_id"] in por_c:
            por_c[c["person_id"]].append(c)
    return {p: faixa_de_nivel(nivel_observado.calcular(por_o[p], catalogo, em.isoformat(), conversas=por_c[p]))
            for p in pessoas}


def _nivel(recortes, ocorrencias, conversas, catalogo, fim, base) -> list[dict]:
    todas = recortes[0][2]
    agora = _faixas(todas, ocorrencias, conversas, catalogo, fim)
    antes = _faixas(todas, ocorrencias, conversas, catalogo, meses_antes(fim, MESES_TENDENCIA))
    # o movimento é do grupo (o mesmo nas três faixas): nulo com menos de 10 reavaliadas, e com a complementar entre
    # os grupos, para o do grupo nulo não sair da diferença com a empresa
    movs = []
    for recorte, grupo, pessoas in recortes:
        reav = [p for p in pessoas if agora[p] != "sem_evidencia" and antes[p] != "sem_evidencia"]
        subiram = sum(1 for p in reav if antes[p] == "1" and agora[p] == "2_ou_mais")
        mov = {"group_type": recorte, "group_code": grupo, "_peso": len(reav), "reassessed_quarter": None,
               "moved_up_quarter": None}
        if len(reav) >= REAVALIADAS_MIN:
            mov.update(reassessed_quarter=faixa(len(reav)), moved_up_quarter=pontos(subiram, len(reav)))
        movs.append(mov)
    _complementar([m for m in movs if m["group_type"] != EMPRESA], movs[0], lambda m: m["_peso"],
                  lambda m: m["moved_up_quarter"] is None,
                  lambda m: m.update(reassessed_quarter=None, moved_up_quarter=None),
                  minimo=REAVALIADAS_MIN)
    linhas = []
    for (recorte, grupo, pessoas), mov in zip(recortes, movs):
        for f in FAIXAS_NIVEL:
            n = sum(1 for p in pessoas if agora[p] == f)
            # a faixa vazia fica à vista ("0"): "ninguém está aqui" é um fato sobre o grupo inteiro, não um grupo pequeno
            mostra = n == 0 or n >= K
            linhas.append({**base, "group_type": recorte, "group_code": grupo, "level_band": f,
                           "people": ("0" if n == 0 else faixa(n)) if mostra else None,
                           "reassessed_quarter": mov["reassessed_quarter"],
                           "moved_up_quarter": mov["moved_up_quarter"], "suppressed": not mostra,
                           "suppression_reason": None if mostra else "menos_de_k_pessoas",
                           "rule_version": nivel_observado.REGRA_VERSAO, "_peso": n})

    def ocultar(l: dict) -> None:
        l.update(suppressed=True, suppression_reason="complementar", people=None)

    def peso(l):
        return l["_peso"]

    def oculta(l):
        return l["suppressed"]

    def com_gente(l):
        return l["_peso"] > 0

    # A supressão nas duas direções, repetida até nada mudar (S1-c da 7a, rodada 3): cada passo pode abrir um caminho
    # no outro sentido. O zero nunca é parceiro: com ele à vista e o total exato, a outra faixa sairia pela diferença.
    # a parceira da coluna precisa de outra faixa com gente no grupo dela: a única com gente vale o total do grupo,
    # voltaria pela conta da linha e deixaria a coluna desprotegida
    com_gente_no_grupo: dict = {}
    for l in linhas:
        if com_gente(l):
            chave = (l["group_type"], l["group_code"])
            com_gente_no_grupo[chave] = com_gente_no_grupo.get(chave, 0) + 1

    def parceira_da_coluna(l) -> bool:
        return com_gente(l) and com_gente_no_grupo[(l["group_type"], l["group_code"])] >= 2

    def passo() -> int:
        antes_ = sum(1 for l in linhas if oculta(l))
        for f in FAIXAS_NIVEL:
            # a coluna: em cada faixa, entre os grupos, com a empresa como total
            da_faixa = [l for l in linhas if l["level_band"] == f]
            emp = next((l for l in da_faixa if l["group_type"] == EMPRESA), None)
            times = [l for l in da_faixa if l["group_type"] != EMPRESA]
            _complementar(times, emp, peso, oculta, ocultar, parceiro=parceira_da_coluna)
            # S1-b (rodada 2): a faixa escondida da empresa não volta pela soma dos times; sem time escondido nela,
            # esconde-se junto o menor time visível dela (no empate, o primeiro pelo nome)
            if emp is not None and oculta(emp) and not any(oculta(l) and com_gente(l) for l in times):
                visiveis = sorted((l for l in times if parceira_da_coluna(l)),
                                  key=lambda l: (peso(l), l["group_code"]))
                if visiveis:
                    ocultar(visiveis[0])
        for recorte, grupo, _ in recortes:
            # a linha: as faixas de um grupo somam o grupo (o total sai em `people_in_roster`, na empresa, e em
            # `people_observed`, quando todos conversaram)
            _complementar([l for l in linhas if (l["group_type"], l["group_code"]) == (recorte, grupo)], None, peso,
                          oculta, ocultar, parceiro=com_gente)
        return sum(1 for l in linhas if oculta(l)) - antes_

    while passo():
        pass
    return linhas


def faixa_larga(n: int) -> str:
    """S1-c (reforço): o total de um grupo com faixa de nível escondida não sai exato; de 20 em diante, a dezena."""
    if n < 20:
        return faixa(n)
    return f"{n // 10 * 10}-{n // 10 * 10 + 9}"


def _observadas_em_faixa(cobertura: list[dict], nivel: list[dict]) -> None:
    """O `people_observed` do grupo com alguma faixa de nível escondida sai em `faixa_larga`."""
    com_escondida = {(l["group_type"], l["group_code"]) for l in nivel if l["suppressed"]}
    for l in cobertura:
        if (l["group_type"], l["group_code"]) in com_escondida and l["people_observed"] is not None:
            l["people_observed"] = faixa_larga(l["_observadas"])


def ler_frentes(config, catalogo) -> tuple[list[dict], int]:
    """(frentes válidas, quantas recusadas) de um `frentes/1`: {"esquema", "frentes": [{frente_id, tipo, alvo_tipo,
    alvo, times, inicio, fim, situacao}]}. Uma frente com campo fora da lista, ou com valor fora do formato, sai
    inteira (sem pessoa: nem participante, nem facilitador)."""
    if not isinstance(config, dict) or config.get("esquema") != ESQUEMA_FRENTES \
            or not isinstance(config.get("frentes"), list) or set(config) - {"esquema", "frentes"}:
        raise ValueError(f"as frentes devem ser um `{ESQUEMA_FRENTES}`")
    nomes = {c["name"] for c in catalogo}
    validas, recusadas, vistos = [], 0, set()
    for f in config["frentes"]:
        if _frente_ok(f, nomes) and f["frente_id"] not in vistos:
            vistos.add(f["frente_id"])
            validas.append(f)
        else:
            recusadas += 1
    return validas, recusadas


def _frente_ok(f, nomes) -> bool:
    if not isinstance(f, dict) or set(f) != set(CAMPOS_FRENTE):
        return False
    try:
        inicio, fim = date.fromisoformat(f["inicio"]), date.fromisoformat(f["fim"])
    except (TypeError, ValueError):
        return False
    alvo_ok = {"dimensao": f["alvo"] in contrato.DIMENSOES, "comportamento": f["alvo"] in nomes,
               "nenhum": f["alvo"] is None}.get(f["alvo_tipo"], False)
    times = f["times"]
    return (isinstance(f["frente_id"], str) and bool(_ID.fullmatch(f["frente_id"])) and f["tipo"] in TIPOS_FRENTE
            and alvo_ok and f["situacao"] in SITUACOES_FRENTE and inicio <= fim
            and isinstance(times, list) and bool(times) and len(set(map(str, times))) == len(times)
            and all(isinstance(t, str) and _ID.fullmatch(t) for t in times))


def _frentes(frentes, origem, gravado_em) -> list[dict]:
    return [{"focus_id": f["frente_id"], "team_id": t, "focus_type": f["tipo"], "target_type": f["alvo_tipo"],
             "target": f["alvo"], "starts_on": f["inicio"], "ends_on": f["fim"], "status": f["situacao"],
             "origin": origem, "written_at": gravado_em}
            for f in sorted(frentes, key=lambda f: f["frente_id"]) for t in sorted(f["times"])]


def calcular(individuais: dict[str, list[dict]], catalogo: list[dict], mes_ref, gravado_em: str,
             frentes: list[dict] = (), origem_frentes: str | None = None,
             motivos_internos: bool = False) -> dict[str, list[dict]]:
    """As quatro tabelas da empresa no `mes_ref`. `individuais` tem `person`, `judged_conversation` e
    `person_behavior_observation`; `frentes` vêm do `ler_frentes`. O motivo de supressão sai como `protecao` (S1-d);
    `motivos_internos` só serve aos testes, para ver qual regra escondeu a célula, e o job nunca o passa."""
    fim = fim_do_mes(mes_ref)
    inicio = fim - timedelta(days=JANELA_DIAS)
    # R2 da 7a (3b), sem aceite desde 2026-11-25: conta quem está em `person`; quem pediu para apagar já não tem linha
    # lá (o apagar tira a pessoa de todas as individuais), e as ocorrências e conversas sem pessoa ficam de fora
    pessoas = list(individuais.get("person", []))
    g = grupos(pessoas)
    ocorrencias = [o for o in individuais.get("person_behavior_observation", []) if o["person_id"] in g]
    conversas = [c for c in individuais.get("judged_conversation", []) if c["person_id"] in g]
    rec = _recortes(g)
    versao = versao_da_janela(conversas, catalogo, inicio, fim)
    base = {"month": fim.isoformat(), "written_at": gravado_em}
    tabelas = {
        "company_behavior_practice": _pratica(rec, ocorrencias, catalogo, inicio, fim,
                                              {**base, "window_start": inicio.isoformat(), "catalog_version": versao}),
        "company_level": _nivel(rec, ocorrencias, conversas, catalogo, fim, base),
        "company_coverage": _cobertura(rec, conversas, ocorrencias, inicio, fim,
                                       {**base, "window_start": inicio.isoformat()}),
        "company_training_focus": _frentes(frentes, origem_frentes, gravado_em),
    }
    _observadas_em_faixa(tabelas["company_coverage"], tabelas["company_level"])
    if not motivos_internos:
        for linhas in tabelas.values():
            for l in linhas:
                if l.get("suppression_reason") in MOTIVOS_INTERNOS:
                    l["suppression_reason"] = PROTECAO
    # cada linha nas colunas da tabela, na mesma ordem
    return {nome: [{c: l[c] for c, _ in TABELAS[nome][0]} for l in linhas] for nome, linhas in tabelas.items()}
