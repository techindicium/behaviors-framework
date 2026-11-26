"""The company aggregates (M26, front 3c; `painel-empresa.md` §2 and §6.1): the four tables the panel reads, without
a person, **with the groups already merged and the cells suppressed** (suppression happens on write, never on screen).

In goes what the individual tables have (`person`, `judged_conversation`, `person_behavior_observation`), as lists
of dictionaries, and the catalog (`catalogo.carregar`). Out comes `{company_behavior_practice, company_level,
company_coverage, company_training_focus}`, in the columns of `tabelas_pessoas.TABELAS`. The job writes them (3b wires
it).

The rules (the numbers are starting points, A_CONFIRMAR, panel §8):
- **the window:** 90 days ending on `month`, the last day of the month (`fim - 90 dias <= day <= fim`, like the level);
- **the main measure, per person** (§2.1): the triggers are the confirmed, non-guided occurrences, `practiced`
  or `missed`; a person is eligible with 3 or more triggers and practices with `practiced` in 2/3 or more of them. In
  the dimension, only its `medido` behaviors are summed; with none, the cell comes out `em_calibracao`;
- **the groups (R1, R2):** a team appears on its own with 5 or more people (from `person`, which only has those in the
  roster); the smaller ones and people without a team go to `outros_times`; if it ends up with 1 to 4, the smallest
  visible team joins it (on a tie, the first by name), until it exceeds 4 or no visible team is left;
- **the cell (R3):** with fewer than 5 eligible, `suprimida` (`menos_de_k_pessoas`), with no number; a behavior in
  calibration, `suprimida` (`em_calibracao`), with no number;
- **complementary suppression (S1 of 7a):** the company is the sum of the groups, so a team's hidden cell would come
  out by difference. In each practice item, in each level band, in the movement (with 10 reassessed) and in coverage,
  if a team is hidden, the smallest visible ones go along (`complementar`) until the hidden ones add up to 5 people
  and are at least two; with no visible one, the company's goes. Among the company's bands, the same applies (its
  total is in view). The exact columns (`capped_triggers`, `capped_practiced`, `guided`) disappear with the cell;
- **the published reason (S1-d):** `menos_de_k_pessoas` and `complementar` are internal; in the table, both come out
  as `protecao`, so the reason does not give the cell a ceiling. Calibration keeps its own reason;
- **the per-conversation rate (R4):** each person's 10 most recent triggers in the item (by day, conversation,
  behavior and `n`); with fewer than 20 conversations among them, the two columns stay null;
- **the people counts (R5)** are text: `<5`, `5-9`, `10-19`, or the number from 20 on. The rates are integers, in
  percentage points (the neutral types have no decimal; panel §8, item 7);
- **the level (V4, R6, R7):** the bands `1`, `2_ou_mais` and `sem_evidencia`, by `nivel_observado.value_for_promotion`
  at `month` (only the `completa` sample gives a numeric band); a band with fewer than 5 people comes out suppressed;
  the movement counts who went from `1` to `2_ou_mais` since the `month` 3 months earlier, and stays null with fewer
  than 10 reassessed (with a numeric band on both dates);
- **coverage (V1):** `people_in_roster` only in the `empresa` slice; conversations become ratios (judged and
  unreliable over received), never a count, which is vanity (§5); the guided ones too, over the occurrences;
- **the fronts (V6):** from a configuration file (`frentes/1`), without a person. A field outside the list
  rejects the whole front.

Standard library only. Does not depend on the clock: `month` and `written_at` come from the caller.

The column names are in English (product decision, 2026-11-25); the label values here (`empresa`, `outros_times`, the
bands, the reasons) stay as they were.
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
JANELA_DIAS = nivel_observado.WINDOW_DAYS
MESES_TENDENCIA = 3
EMPRESA = "empresa"
OUTROS = "outros_times"
RECORTES = (EMPRESA, "time")
ITENS = ("comportamento", "dimensao")
FAIXAS_NIVEL = ("1", "2_ou_mais", "sem_evidencia")
# S1-d of 7a: the published reason is a single one for the two protecting suppressions. Publishing `menos_de_k_pessoas`
# gave the cell a ceiling of 4, and two such cells, in a sum with a remainder of 8, came out exact. The internal ones
# stay in here only.
MOTIVOS_SUPRESSAO = ("protecao", "em_calibracao")
MOTIVOS_INTERNOS = ("menos_de_k_pessoas", "complementar")
PROTECAO = "protecao"
MISTA = "mista"  # the window has conversations judged with more than one catalog version: not comparable with another

ESQUEMA_FRENTES = "frentes/1"
TIPOS_FRENTE = ("workshop", "trilha", "champions", "desafio", "tempo_protegido", "acesso")
ALVOS_FRENTE = ("dimensao", "comportamento", "nenhum")
SITUACOES_FRENTE = ("planejada", "em_andamento", "concluida", "cancelada")
CAMPOS_FRENTE = ("frente_id", "tipo", "alvo_tipo", "alvo", "times", "inicio", "fim", "situacao")
_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_MES = re.compile(r"(\d{4})-(\d{2})(?:-(\d{2}))?")


def fim_do_mes(mes_ref) -> date:
    """The last day of the month of `AAAA-MM` or of `AAAA-MM-DD` (which must be the last day). Otherwise,
    ValueError."""
    m = _MES.fullmatch(str(mes_ref))
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise ValueError("mes_ref deve ser AAAA-MM ou o último dia do mês")
    a, me = int(m.group(1)), int(m.group(2))
    fim = date(a, me, calendar.monthrange(a, me)[1])
    if m.group(3) and int(m.group(3)) != fim.day:
        raise ValueError("mes_ref deve ser AAAA-MM ou o último dia do mês")
    return fim


def meses_antes(fim: date, n: int) -> date:
    """The last day of the month `n` months before that of `fim`."""
    total = fim.year * 12 + fim.month - 1 - n
    a, m = divmod(total, 12)
    return date(a, m + 1, calendar.monthrange(a, m + 1)[1])


def faixa(n: int) -> str:
    """R5: the people count as text; below 20, only the band."""
    if n >= 20:
        return str(n)
    return "10-19" if n >= 10 else "5-9" if n >= K else "<5"


def pontos(num: int, den: int) -> int | None:
    """The ratio in whole percentage points, rounded half up; null without a denominator."""
    return (200 * num + den) // (2 * den) if den else None


def _dia(v) -> date:
    return date.fromisoformat(str(v)[:10])


def grupos(pessoas: list[dict]) -> dict[str, str]:
    """{person_id: grupo} by rules R1 and R2. The group is the `team_id` of the visible team, or `outros_times`."""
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
    """The teams in alphabetical order, with `outros_times` at the end (never a ranking)."""
    return sorted(n for n in set(nomes) if n != OUTROS) + ([OUTROS] if OUTROS in nomes else [])


def _recortes(g: dict[str, str]) -> list[tuple[str, str, list[str]]]:
    """[(recorte, grupo, pessoas)]: the whole company and each group of the `time` slice."""
    saida = [(EMPRESA, EMPRESA, sorted(g))]
    for nome in _ordem_dos_grupos(g.values()):
        saida.append(("time", nome, sorted(p for p, x in g.items() if x == nome)))
    return saida


def _na_janela(dia, inicio: date, fim: date) -> bool:
    return inicio <= _dia(dia) <= fim


def versao_da_janela(conversas, catalogo, inicio: date, fim: date) -> str | None:
    """The window's label: the catalog version its conversations were judged with, or `mista` when there is more than
    one (audit 0.12.2, pessoas-7). With no judged conversation in the window, today's catalog version."""
    vistas = {c["catalog_version"] for c in conversas
              if c.get("catalog_version") and _na_janela(c["day"], inicio, fim)}
    if len(vistas) > 1:
        return MISTA
    return vistas.pop() if vistas else (catalogo[0]["catalog_version"] if catalogo else None)


def _complementar(times: list[dict], empresa: dict | None, peso, oculta, ocultar, minimo: int = K,
                  parceiro=lambda l: True, ordem=lambda l: l["group_code"], pessoas=None) -> None:
    """S1 of 7a in 3c: complementary suppression within an item (or a band). The `empresa` slice is the sum of the
    groups, so a group's hidden cell would come out by difference. If there is a hidden cell among the `times`, the
    visible ones with the smallest `peso` are hidden too (on a tie, the first by group name) until the hidden ones add
    up to `minimo` or more and are at least two; with no visible one to hide along, the `empresa` one is hidden.
    `peso(l)` is the count of people behind the cell; `oculta(l)` says whether it is hidden; `ocultar(l)` hides it
    with the reason `complementar`; `parceiro(l)` says whether the visible one can be hidden along (in the level, a
    band with zero people never is: it stays in view and protects nothing). `ordem(l)` breaks ties (the group name;
    another table without a person that reuses the rule passes its own key).

    Phase 7 fix: the hidden set must have `minimo` **distinct** people. Here, the groups of a slice are disjoint (each
    person is in only one group, and in only one band), and the sum of the weights already counts distinct people.
    Whoever reuses the rule with cells that share people (the forms and months of the shadow behaviors) passes
    `pessoas(l)`, the set of the cell's people, and the count becomes that of the union."""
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
    conduzidas: dict = {}  # (pessoa, behavior) → how many
    for o in ocorrencias:
        if not _na_janela(o["day"], inicio, fim):
            continue
        chave = (o["person_id"], o["behavior"])
        if o.get("guided"):
            conduzidas[chave] = conduzidas.get(chave, 0) + 1
        elif o["verdict"] in ("practiced", "missed"):
            gat.setdefault(chave, []).append((str(o["day"])[:10], o["conversation_id"], o["behavior"], int(o["n"]),
                                              o["verdict"] == "practiced"))
    itens = [("comportamento", c["name"], [c["name"]] if c["status"] == "medido" else [], c["status"], [c["name"]])
             for c in catalogo]
    for d in contrato.DIMENSIONS:
        dela = [c["name"] for c in catalogo if c["dimension"] == d]
        medidos = [c["name"] for c in catalogo if c["dimension"] == d and c["status"] == "medido"]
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
                # the ratio, not the count (V-1 of 7a: the occurrence count is a scoreboard, and was an exact number)
                guided=pontos(sum(1 for o in os_ if o.get("guided")), len(os_)))
        linhas.append(linha)

    def ocultar(l: dict) -> None:
        l.update(suppressed=True, people_in_roster=None, people_observed=None, judged_coverage=None,
                 unreliable=None, sources=None, guided=None)

    _complementar([l for l in linhas if l["group_type"] != EMPRESA],
                  next((l for l in linhas if l["group_type"] == EMPRESA), None),
                  lambda l: l["_peso"], lambda l: l["suppressed"], ocultar)

    # phase 7: the metrics that come from conversations (the ratios, the sources and the guided ones) belong to those
    # who conversed; k applies to the observed people, not to those in the roster. With fewer than `K` observed, the
    # row stays (the roster and the band of the observed), but the metrics come out with no value, with the
    # complementary suppression among groups by the observed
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
    v = nivel_observado.value_for_promotion(resultado)
    return "sem_evidencia" if v is None else "1" if v == 1 else "2_ou_mais"


def _faixas(pessoas, ocorrencias, conversas, catalogo, em: date) -> dict[str, str]:
    por_o, por_c = {p: [] for p in pessoas}, {p: [] for p in pessoas}
    for o in ocorrencias:
        if o["person_id"] in por_o:
            por_o[o["person_id"]].append(o)
    for c in conversas:
        if c["person_id"] in por_c:
            por_c[c["person_id"]].append(c)
    return {p: faixa_de_nivel(nivel_observado.compute(por_o[p], catalogo, em.isoformat(), conversations=por_c[p]))
            for p in pessoas}


def _nivel(recortes, ocorrencias, conversas, catalogo, fim, base) -> list[dict]:
    todas = recortes[0][2]
    agora = _faixas(todas, ocorrencias, conversas, catalogo, fim)
    antes = _faixas(todas, ocorrencias, conversas, catalogo, meses_antes(fim, MESES_TENDENCIA))
    # the movement belongs to the group (the same in the three bands): null with fewer than 10 reassessed, and with the
    # complementary suppression among groups, so a null group's movement does not come out by difference with the company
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
            # an empty band stays in view ("0"): "nobody is here" is a fact about the whole group, not a small group
            mostra = n == 0 or n >= K
            linhas.append({**base, "group_type": recorte, "group_code": grupo, "level_band": f,
                           "people": ("0" if n == 0 else faixa(n)) if mostra else None,
                           "reassessed_quarter": mov["reassessed_quarter"],
                           "moved_up_quarter": mov["moved_up_quarter"], "suppressed": not mostra,
                           "suppression_reason": None if mostra else "menos_de_k_pessoas",
                           "rule_version": nivel_observado.RULE_VERSION, "_peso": n})

    def ocultar(l: dict) -> None:
        l.update(suppressed=True, suppression_reason="complementar", people=None)

    def peso(l):
        return l["_peso"]

    def oculta(l):
        return l["suppressed"]

    def com_gente(l):
        return l["_peso"] > 0

    # Suppression in both directions, repeated until nothing changes (S1-c of 7a, round 3): each step can open a path
    # in the other direction. Zero is never a partner: with it in view and the exact total, the other band would come
    # out by difference.
    # the column partner needs another band with people in its group: the only one with people equals the group total,
    # would come back through the row sum and would leave the column unprotected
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
            # the column: in each band, among the groups, with the company as the total
            da_faixa = [l for l in linhas if l["level_band"] == f]
            emp = next((l for l in da_faixa if l["group_type"] == EMPRESA), None)
            times = [l for l in da_faixa if l["group_type"] != EMPRESA]
            _complementar(times, emp, peso, oculta, ocultar, parceiro=parceira_da_coluna)
            # S1-b (round 2): the company's hidden band does not come back through the sum of the teams; with no hidden
            # team in it, its smallest visible team is hidden along (on a tie, the first by name)
            if emp is not None and oculta(emp) and not any(oculta(l) and com_gente(l) for l in times):
                visiveis = sorted((l for l in times if parceira_da_coluna(l)),
                                  key=lambda l: (peso(l), l["group_code"]))
                if visiveis:
                    ocultar(visiveis[0])
        for recorte, grupo, _ in recortes:
            # the row: a group's bands add up to the group (the total comes out in `people_in_roster`, in the company,
            # and in `people_observed`, when everyone conversed)
            _complementar([l for l in linhas if (l["group_type"], l["group_code"]) == (recorte, grupo)], None, peso,
                          oculta, ocultar, parceiro=com_gente)
        return sum(1 for l in linhas if oculta(l)) - antes_

    while passo():
        pass
    return linhas


def faixa_larga(n: int) -> str:
    """S1-c (reinforcement): the total of a group with a hidden level band does not come out exact; from 20 on, the
    tens range."""
    if n < 20:
        return faixa(n)
    return f"{n // 10 * 10}-{n // 10 * 10 + 9}"


def _observadas_em_faixa(cobertura: list[dict], nivel: list[dict]) -> None:
    """The `people_observed` of a group with some hidden level band comes out in `faixa_larga`."""
    com_escondida = {(l["group_type"], l["group_code"]) for l in nivel if l["suppressed"]}
    for l in cobertura:
        if (l["group_type"], l["group_code"]) in com_escondida and l["people_observed"] is not None:
            l["people_observed"] = faixa_larga(l["_observadas"])


def ler_frentes(config, catalogo) -> tuple[list[dict], int]:
    """(valid fronts, how many rejected) from a `frentes/1`: {"esquema", "frentes": [{frente_id, tipo, alvo_tipo,
    alvo, times, inicio, fim, situacao}]}. A front with a field outside the list, or with a value outside the format,
    is dropped whole (without a person: neither participant nor facilitator)."""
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
    alvo_ok = {"dimensao": f["alvo"] in contrato.DIMENSIONS, "comportamento": f["alvo"] in nomes,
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
    """The four company tables at `mes_ref`. `individuais` has `person`, `judged_conversation` and
    `person_behavior_observation`; `frentes` come from `ler_frentes`. The suppression reason comes out as `protecao`
    (S1-d); `motivos_internos` only serves the tests, to see which rule hid the cell, and the job never passes it."""
    fim = fim_do_mes(mes_ref)
    inicio = fim - timedelta(days=JANELA_DIAS)
    # R2 of 7a (3b), no consent since 2026-11-25: counts those in `person`; whoever asked for deletion no longer has a
    # row there (deletion removes the person from all individual tables), and occurrences and conversations without a
    # person are left out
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
    # each row in the table's columns, in the same order
    return {nome: [{c: l[c] for c, _ in TABELAS[nome][0]} for l in linhas] for nome, linhas in tabelas.items()}
