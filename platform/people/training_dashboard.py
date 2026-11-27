"""The company training dashboard (M26, front 3c; `painel-empresa.md` §1 to §7), on the model of the progress
dashboard (D45, D47, D51): **the program computes, the page computes nothing**, with no network, with the PT | EN
button and neutral tokens.

- `dados(tabelas, catalogo, config, mes_ref)` returns the `painel-capacitacao/1`, only with what the company tables
  have (`aggregates.py`, from one or more months: the trend and the fronts' Δ read the month from 3 months before and
  the fronts' months). It brings the top (three sentences assembled here, in PT and EN, from the `training_dashboard.*`
  texts of `texts/<language>.json`; a key missing in `en.json` falls back to PT), the fixed band, views V1 to V6 (V7 belongs
  to 3e), the footer and the two largest gaps. Each view is a ready table: labels, cells with the text and the color
  intensity (on the practice, never on the team), notes;
- `gravar(dados, destino)` replaces the single `<script type="application/json" id="bep-painel">` block of the
  template (`assets/training-dashboard.html`) and saves outside git;
- `monthly_report(dados)` is the month's Markdown: the three sentences, the two largest gaps, the fronts and the
  fixed footer.

The Installation configuration (`config`, all optional): `empresa` (the name in the header), `times`
({time_id: nome}), `pessoas_no_programa` ({time_id: quantas}, for V5 and the lock), `frentes_sugeridas`
({dimensão: {pt, en}}).

Imports: only the standard library and the module; nothing from `bep/` (D-P23): the block escaping is that of
`andamento.py`, written anew.

The company tables are in English since 2026-11-25 (`company_behavior_practice`, `company_level`,
`company_coverage`, `company_training_focus`); `dados` brings them back to the internal names (`DE_VOLTA`) and the
rest of the dashboard keeps using those.
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path

import aggregates
import contract
import report
import texts

SCHEMA = "painel-capacitacao/1"
HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "assets" / "training-dashboard.html"
BLOCK = re.compile(r'(<script type="application/json" id="bep-painel">)(.*?)(</script>)', re.S)
DAYS_AFTER_FOCUS = 60
TREND_POINTS = 10
# the company tables → the internal name of each, and the English column → the internal name
COMPANY_TABLES = {"company_behavior_practice": "pratica", "company_level": "nivel",
                      "company_coverage": "cobertura", "company_training_focus": "frente"}
DE_VOLTA = {
    "group_type": "recorte", "group_code": "grupo", "item_type": "item_tipo", "month": "mes_ref",
    "window_start": "janela_inicio", "catalog_version": "versao_catalogo", "measurement_status": "estado_medicao",
    "eligible_people": "pessoas_elegiveis", "practicing_people": "pessoas_praticam", "practice_rate": "taxa_pessoas",
    "capped_triggers": "gatilhos_com_teto", "capped_practiced": "praticou_com_teto", "guided": "conduzidas",
    "suppressed": "suprimida", "suppression_reason": "motivo_supressao", "written_at": "gravado_em",
    "level_band": "faixa", "people": "pessoas", "reassessed_quarter": "reavaliadas_trimestre",
    "moved_up_quarter": "movimento_trimestre", "rule_version": "regra_versao",
    "people_in_roster": "pessoas_no_cadastro", "people_observed": "pessoas_observadas",
    "judged_coverage": "cobertura_julgada", "unreliable": "nao_confiaveis", "sources": "fontes",
    "focus_id": "frente_id", "team_id": "time_id", "focus_type": "tipo", "target_type": "alvo_tipo",
    "target": "alvo", "starts_on": "inicio", "ends_on": "fim", "status": "situacao", "origin": "origem"}


def _de_volta(rows: list[dict]) -> list[dict]:
    return [{DE_VOLTA.get(k, k): v for k, v in l.items()} for l in rows]


# the governance floor (dashboard V3): the two level-1 behaviors whose risk is the company's
FLOOR = ("pessoa-protege-dado-sensivel", "pessoa-ve-antes-de-mandar-agir")


DASHBOARD_LANGUAGES = ("pt", "en")  # the page's PT | EN button
PREFIX = "training_dashboard."
TEN = 10


def L(pt: str, en: str) -> dict:
    """A value in the dashboard's two languages. Only for what is not module text: the data (a number, an id) and the
    name that comes from the Installation configuration (team, suggested front)."""
    return {"pt": pt, "en": en}


def T(key: str, **values) -> dict:
    """The `training_dashboard.<key>` text from `texts/<language>.json` (phase 7 review: nothing loose in the source),
    in the dashboard's two languages. A value that is `{pt, en}` goes in each side's language. When `en.json` lacks the
    key, `en` falls back to Portuguese (`texts.py`)."""
    out = {}
    for language in DASHBOARD_LANGUAGES:
        v = {k: (x[language] if isinstance(x, dict) else x) for k, x in values.items()}
        out[language] = texts.text(PREFIX + key, language, **v)
    return out


def _dimension_name(d: str) -> dict:
    """The dimension name the person reads, the same as in the behaviors dashboard (`textos`, section `dashboard`,
    `dim_<d>`) and in the "Nome nos painéis" column of `CATALOG.md`."""
    return {i: texts.section("dashboard", i)[f"dim_{d}"] for i in DASHBOARD_LANGUAGES}


BAND = T("band")
FOOTER = T("footer")
NO_3_AND_4 = T("without_3_and_4", n3=3, n4=4, n2=2)
SCALE = T("scale")
# next to the two largest gaps (V-2 of 7a in 3c: the list does not become a ranking of the bottom teams)
GAPS_NOTE = T("gaps_note")
COMPARISON = T("comparison")
DIMENSION = {d: _dimension_name(d) for d in contract.DIMENSIONS}
LEVEL_BAND = {"1": T("level_band.1", n=1), "2_ou_mais": T("level_band.2_or_more", n=2),
               "sem_evidencia": T("level_band.no_evidence")}
# {stored value: text}; the text key is in English, the value is the one the tables store
TREND = {k: T(f"trend.{t}") for k, t in (("subiu", "up"), ("caiu", "down"), ("estavel", "stable"),
                                          ("poucos_dados", "few_data"), ("catalogo_diferente", "catalog_changed"))}
FOCUS_TYPE = {k: T(f"focus.type.{t}")
               for k, t in (("workshop", "workshop"), ("trilha", "track"), ("champions", "champions"),
                            ("desafio", "challenge"), ("tempo_protegido", "protected_time"), ("acesso", "access"))}
FOCUS_STATUS = {k: T(f"focus.status.{t}") for k, t in (("planejada", "planned"), ("em_andamento", "in_progress"),
                                                        ("concluida", "done"), ("cancelada", "cancelled"))}
# every cell hidden for protection (S1-d of 7a in 3c): a single text, which states neither the reason nor a ceiling
PROTECTED = T("protected")
CALIBRATING = T("calibrating")
NO_DATA = T("no_data")
DASH = T("dash")


def _text(v) -> dict:
    return L(str(v), str(v))


def _people(band_text: str | None) -> dict:
    """The count as a band (R5) in both languages."""
    if band_text is None:
        return PROTECTED
    if band_text == "0":
        return T("people.none")
    if band_text == "<5":
        return T("people.up_to", n=aggregates.K - 1)
    if "-" in band_text:
        a, b = band_text.split("-")
        return T("people.band", a=a, b=b)
    return _text(band_text)


def _out_of_10(rate: int) -> int:
    return (rate + 5) // 10


def _intensity(rate: int | None) -> int | None:
    """The color goes on the practice (more people practice, stronger color), from 0 to 4; null without a number."""
    return None if rate is None else min(4, rate // 20)


def _practice_cell(l: dict | None) -> dict:
    if l is None:
        return {"texto": NO_DATA, "intensidade": None}
    if l["motivo_supressao"] == "em_calibracao":
        return {"texto": CALIBRATING, "intensidade": None}
    if l["suprimida"]:
        return {"texto": PROTECTED, "intensidade": None}
    x = _out_of_10(l["taxa_pessoas"])
    return {"texto": T("practicing", x=x, ten=TEN), "intensidade": _intensity(l["taxa_pessoas"])}


def _cell(text: dict) -> dict:
    return {"texto": text, "intensidade": None}


def _group_name(group: str, config: dict) -> dict:
    if group == aggregates.COMPANY:
        return T("group.company")
    if group == aggregates.OTHER_TEAMS:
        return T("group.other_teams")
    name = (config.get("times") or {}).get(group)
    if isinstance(name, dict):
        return L(str(name.get("pt") or group), str(name.get("en") or name.get("pt") or group))
    return _text(name or group)


def _of_month(rows: list[dict], month: str) -> list[dict]:
    return [l for l in rows if str(l["mes_ref"])[:10] == month]


def _month_groups(coverage: list[dict]) -> list[str]:
    """Company first; then the teams in alphabetical order and `outros_times` at the end (never a ranking)."""
    teams = [l["grupo"] for l in coverage if l["recorte"] == "time"]
    return [aggregates.COMPANY] + aggregates._group_order(teams)


def _index(rows: list[dict], *fields) -> dict:
    return {tuple(l[c] for c in fields): l for l in rows}


def trend(now: dict | None, before: dict | None) -> str:
    """R8: both windows with a number, the same catalog and a difference of 10 points or more; otherwise `estavel`, or
    `poucos_dados`."""
    if not now or not before or now["suprimida"] or before["suprimida"]:
        return "poucos_dados"
    if now["versao_catalogo"] != before["versao_catalogo"] or aggregates.MIXED in (now["versao_catalogo"],
                                                                                  before["versao_catalogo"]):
        return "catalogo_diferente"
    d = now["taxa_pessoas"] - before["taxa_pessoas"]
    return "estavel" if abs(d) < TREND_POINTS else "subiu" if d > 0 else "caiu"


def _headline_strong_weak(practice_month: list[dict]) -> dict:
    dims = [l for l in practice_month if l["recorte"] == aggregates.COMPANY and l["item_tipo"] == "dimensao"
            and not l["suprimida"]]
    if len(dims) < 2:
        return T("headline.without_two_dimensions")
    order = contract.DIMENSIONS.index
    strong = max(dims, key=lambda l: (l["taxa_pessoas"], -order(l["item"])))
    weak = min(dims, key=lambda l: (l["taxa_pessoas"], order(l["item"])))
    f, w = DIMENSION[strong["item"]], DIMENSION[weak["item"]]
    x, y = _out_of_10(strong["taxa_pessoas"]), _out_of_10(weak["taxa_pessoas"])
    return T("headline.strong_weak", strong=f, weak=w, x=x, y=y, ten=TEN)


def _band_ceiling(band_text: str | None) -> int | None:
    if band_text is None:
        return None
    if band_text == "<5":
        return aggregates.K - 1
    return int(band_text.split("-")[-1])


def _locks(coverage_month: list[dict], config: dict) -> list[tuple[str, int, int]]:
    """[(team, ceiling of the observed people, people in the program)] of the teams in which, even at the top of the
    band, less than half of the program appears in the conversations."""
    program = config.get("pessoas_no_programa") or {}
    out = []
    for l in coverage_month:
        n = program.get(l["grupo"])
        ceiling = _band_ceiling(l["pessoas_observadas"])
        if l["recorte"] == "time" and isinstance(n, int) and n > 0 and ceiling is not None and 2 * ceiling < n:
            out.append((l["grupo"], ceiling, n))
    return sorted(out, key=lambda t: (t[1] / t[2], t[0]))


def _headline_lock(coverage_month: list[dict], config: dict) -> dict:
    if not config.get("pessoas_no_programa"):
        return T("headline.no_program")
    locks = _locks(coverage_month, config)
    if not locks:
        return T("headline.no_lock")
    return T("headline.lock", team=_group_name(locks[0][0], config))


def _gaps(practice_month: list[dict]) -> list[dict]:
    """The team × dimension cells with a number, from the lowest practice to the highest (without `outros_times`)."""
    order = contract.DIMENSIONS.index
    cells = [l for l in practice_month if l["recorte"] == "time" and l["grupo"] != aggregates.OTHER_TEAMS
            and l["item_tipo"] == "dimensao" and not l["suprimida"]]
    return sorted(cells, key=lambda l: (l["taxa_pessoas"], order(l["item"]), l["grupo"]))


def _headline_suggestion(gaps: list[dict], config: dict) -> dict:
    if not gaps:
        return T("headline.no_gap")
    l = gaps[0]
    name, dim = _group_name(l["grupo"], config), DIMENSION[l["item"]]
    focus_item = (config.get("frentes_sugeridas") or {}).get(l["item"])
    if isinstance(focus_item, dict) and focus_item.get("pt"):
        f = L(str(focus_item["pt"]), str(focus_item.get("en") or focus_item["pt"]))
    else:
        f = T("headline.focus_of", dim=dim)
    return T("headline.suggestion", focus=f, team=name, dim=dim)


def _view(id_: str, title: dict, question: dict, columns: list[dict], rows: list[dict],
           notes: list[dict] = (), band: dict = BAND) -> dict:
    return {"id": id_, "titulo": title, "pergunta": question, "faixa": band, "colunas": columns,
            "linhas": rows, "notas": list(notes)}


def _row(label: dict, cells: list[dict], highlight: bool = False) -> dict:
    return {"rotulo": label, "celulas": cells, "destaque": highlight}


def _points(v) -> dict:
    return DASH if v is None else T("points", v=v)


def _v1(coverage_month, groups, config) -> dict:
    idx = _index(coverage_month, "grupo")
    rows, notes = [], []
    for g in groups:
        l = idx.get((g,))
        if l is None or l["suprimida"]:
            rows.append(_row(_group_name(g, config), [_cell(PROTECTED)]
                                 + [_cell(DASH)] * 4))
            continue
        rows.append(_row(_group_name(g, config), [
            _cell(_people(l["pessoas_observadas"])), _cell(_points(l["cobertura_julgada"])),
            _cell(_points(l["nao_confiaveis"])), _cell(_text(l["fontes"] or "—")),
            _cell(_points(l["conduzidas"]))]))
        if l["pessoas_observadas"] == "<5" and g != aggregates.COMPANY:
            notes.append(T("v1.note_few", team=_group_name(g, config)))
        if l["nao_confiaveis"] is not None and 3 * l["nao_confiaveis"] > 100:
            notes.append(T("v1.note_unreliable", team=_group_name(g, config)))
    empresa = idx.get((aggregates.COMPANY,))
    if empresa and not empresa["suprimida"]:
        notes.insert(0, T("v1.note_roster", n=_people(empresa["pessoas_no_cadastro"])))
    return _view("v1", T("v1.title"), T("v1.question"),
                  [T(f"v1.col.{c}") for c in ("observed", "judged", "unreliable", "sources", "guided")],
                  rows, notes)


def _v2(practice_month, groups, config) -> dict:
    idx = _index([l for l in practice_month if l["item_tipo"] == "dimensao"], "grupo", "item")
    rows = [_row(_group_name(g, config), [_practice_cell(idx.get((g, d))) for d in contract.DIMENSIONS])
              for g in groups]
    return _view("v2", T("v2.title"), T("v2.question"), [DIMENSION[d] for d in contract.DIMENSIONS], rows,
                  [T("v2.note")])


def _v3(practice_month, practice_before, catalog) -> dict:
    now = _index([l for l in practice_month if l["recorte"] == aggregates.COMPANY], "item_tipo", "item")
    before = _index([l for l in practice_before if l["recorte"] == aggregates.COMPANY], "item_tipo", "item")
    order = contract.DIMENSIONS.index
    rows, floor_without_number = [], []
    for c in sorted(catalog, key=lambda c: (order(c["dimension"]), c["expected_level"], c["name"])):
        l = now.get(("comportamento", c["name"]))
        title = L(c["title_pt"], c.get("title_en") or c["title_pt"])
        with_number = l is not None and not l["suprimida"]
        if c["name"] in FLOOR and not with_number:
            floor_without_number.append(title)
        rows.append(_row(title, [
            _cell(DIMENSION[c["dimension"]]), _cell(_text(c["expected_level"])), _practice_cell(l),
            _cell(_people(l["pessoas_elegiveis"]) if with_number else DASH),
            _cell(TREND[trend(l, before.get(("comportamento", c["name"])))] if with_number else DASH),
            _cell(T("v3.measured") if c["status"] == "medido" else CALIBRATING)],
            highlight=c["name"] in FLOOR))
    notes = [T("v3.note_order")]
    if floor_without_number:
        notes.append(T("v3.note_floor"))
    return _view("v3", T("v3.title"), T("v3.question"),
                  [T(f"v3.col.{c}") for c in ("dimension", "expected_level", "practicing", "eligible", "trend",
                                              "status")], rows, notes)


def _v4(level_month, groups, config) -> dict:
    idx = _index(level_month, "grupo", "faixa")
    rows = []
    for g in groups:
        cells = []
        for f in aggregates.LEVEL_BANDS:
            l = idx.get((g, f))
            cells.append(_cell(PROTECTED if l is None or l["suprimida"] else _people(l["pessoas"])))
        l = idx.get((g, "1"))
        mov = None if l is None else l["movimento_trimestre"]
        cells.append(_cell(T("v4.few_reassessments") if mov is None else _points(mov)))
        rows.append(_row(_group_name(g, config), cells))
    return _view("v4", T("v4.title"), T("v4.question"),
                  [LEVEL_BAND[f] for f in aggregates.LEVEL_BANDS]
                  + [T("v4.col.moved_up", from_level=1, to_level=2, months=3)],
                  rows, [NO_3_AND_4, SCALE])


def _v5(coverage_month, groups, config) -> dict:
    idx = _index(coverage_month, "grupo")
    program = config.get("pessoas_no_programa") or {}
    locks = {t for t, _, _ in _locks(coverage_month, config)}
    rows = []
    for g in groups:
        if g == aggregates.COMPANY:
            continue
        l = idx.get((g,))
        obs = PROTECTED if l is None or l["suprimida"] else _people(l["pessoas_observadas"])
        n = program.get(g)
        rows.append(_row(_group_name(g, config), [
            _cell(obs), _cell(_text(n) if isinstance(n, int) else DASH),
            _cell(T("v5.access") if g in locks else DASH)]))
    return _view("v5", T("v5.title"), T("v5.question"),
                  [T("v5.col.observed"), T("v5.col.program"), T("v5.col.lock")], rows,
                  [T("v5.note_ratio"), T("v5.note_projects")])


def _month_of(day: date) -> date:
    return aggregates.month_end(f"{day.year:04d}-{day.month:02d}")


def _delta(practice: list[dict], group: str, item_type: str, item: str, before: date, after: date) -> int | None:
    idx = _index(practice, "recorte", "grupo", "item_tipo", "item", "mes_ref")
    a = idx.get(("time", group, item_type, item, before.isoformat()))
    d = idx.get(("time", group, item_type, item, after.isoformat()))
    if not a or not d or a["suprimida"] or d["suprimida"] or a["versao_catalogo"] != d["versao_catalogo"] \
            or a["versao_catalogo"] == aggregates.MIXED:
        return None
    return d["taxa_pessoas"] - a["taxa_pessoas"]


def _focus_windows(f: dict) -> tuple[date, date]:
    """The month of the window ending at the start (the last one closed up to it) and that of the one ending 60 days
    after the end."""
    start, end = date.fromisoformat(str(f["inicio"])[:10]), date.fromisoformat(str(f["fim"])[:10])
    before = _month_of(start)
    if before != start:
        before = aggregates.months_before(before, 1)
    return before, _month_of(end + timedelta(days=DAYS_AFTER_FOCUS))


def _signed(d: int) -> str:
    return f"+{d}" if d > 0 else str(d)


def _focus_with_delta(focus: list[dict], practice: list[dict], month: date) -> list[dict]:
    """Each `company_training_focus` row with the target team's Δ and the average Δ of the comparison teams (the visible
    ones without the front, with a number in both windows). Computed here, never in the page."""
    teams = sorted({l["grupo"] for l in practice if l["recorte"] == "time" and l["grupo"] != aggregates.OTHER_TEAMS})
    targets: dict = {}
    for f in focus:
        targets.setdefault(f["frente_id"], set()).add(f["time_id"])
    out = []
    for f in focus:
        before, after = _focus_windows(f)
        r = {**f, "delta": None, "delta_comparacao": None, "situacao_delta": "sem_alvo"}
        if f["alvo_tipo"] != "nenhum":
            if after > month:
                r["situacao_delta"] = "janela_aberta"
            else:
                r["delta"] = _delta(practice, f["time_id"], f["alvo_tipo"], f["alvo"], before, after)
                others = [d for t in teams if t not in targets[f["frente_id"]]
                          for d in [_delta(practice, t, f["alvo_tipo"], f["alvo"], before, after)] if d is not None]
                if others:
                    r["delta_comparacao"] = round(sum(others) / len(others))
                r["situacao_delta"] = "sem_dados" if r["delta"] is None else \
                    "com_comparacao" if others else "sem_comparacao"
        out.append(r)
    return out


def _v6(focus_delta: list[dict], catalog, config) -> dict:
    titles = {c["name"]: L(c["title_pt"], c.get("title_en") or c["title_pt"]) for c in catalog}
    rows = []
    for f in sorted(focus_delta, key=lambda f: (str(f["inicio"]), f["frente_id"], f["time_id"])):
        target = DIMENSION.get(f["alvo"]) if f["alvo_tipo"] == "dimensao" else titles.get(f["alvo"], DASH)
        delta = {"sem_alvo": DASH, "janela_aberta": T("v6.window_open"),
                 "sem_dados": NO_DATA}.get(f["situacao_delta"])
        if delta is None:
            delta = T("v6.points", d=_signed(f["delta"]))
        comp = DASH if f["situacao_delta"] in ("sem_alvo", "janela_aberta", "sem_dados") else \
            T("v6.no_comparison") if f["delta_comparacao"] is None else \
            T("v6.points", d=_signed(f["delta_comparacao"]))
        rows.append(_row(_text(f["frente_id"]), [
            _cell(FOCUS_TYPE[f["tipo"]]), _cell(target or DASH), _cell(_group_name(f["time_id"], config)),
            _cell(_text(f"{str(f['inicio'])[:10]} → {str(f['fim'])[:10]}")),
            _cell(FOCUS_STATUS[f["situacao"]]), _cell(delta), _cell(comp)]))
    return _view("v6", T("v6.title"), T("v6.question"),
                  [T(f"v6.col.{c}") for c in ("type", "target", "team", "dates", "status", "team_delta",
                                              "other_teams_delta")], rows, [COMPARISON])


# the funnel (D107): the stages of `projeto_funil` (`plataforma/tabelas/funil.py`, written anew here, D-P23)
# {the stage value of the BEP's table: text}; the skill-named stages (entender..publicar) keep the name in the key
FUNNEL_STEP = {e: T(f"funnel.step.{t}") for e, t in (
    ("contou_uma_dor", "told_a_pain"), ("abriu_projeto", "opened_project"), ("entender", "entender"),
    ("sabatina", "sabatina"), ("planejar", "planejar"), ("construir", "construir"), ("validar", "validar"),
    ("publicar", "publicar"), ("concluido", "done"))}
FUNNEL_BAND = T("funnel.band")
REGISTRY_NOTE = T("funnel.registry_note")
MIN_SESSIONS = 20  # below this, the first stage (in sessions) stays hidden


def _funnel_of_month(rows: list[dict], end: date) -> list[dict]:
    """The month snapshot (`mes_foto`, G3): the job rewrites only the current month's; a closed month's stays as it was."""
    return [l for l in rows if l["mes_foto"] == end.isoformat()[:7]]


def _funnel_label(month: str, rung: str) -> dict:
    if rung == "todos":
        return T("funnel.label_all", month=month)
    if rung == "a_definir":
        return T("funnel.label_tbd", month=month)
    return T("funnel.label_rung", month=month, rung=rung)


def _how_many(band_text: str | None) -> dict | None:
    """The band (R5) of stalled or abandoned; nothing below 5 (the `<5` band includes zero)."""
    return None if band_text in (None, "0", "<5") else _people(band_text)


def _funnel_cell(l: dict | None, previous: dict | None) -> dict:
    if l is None:
        return _cell(DASH)
    if l["fonte"] == "sem_dado":
        return _cell(NO_DATA)
    if l["suprimida"]:
        return _cell(PROTECTED)
    if l["chegaram"] is None:
        n = _people(l["chegaram_faixa"])
    else:
        n = _text(l["chegaram"])
    unit = T("funnel.unit." + {"sessoes": "sessions", "usuarios": "users"}.get(l["unidade"], "other"))
    parts = [T("funnel.reached", n=n, unit=unit)]
    # the ratio only with both cells visible, in the same unit (F2)
    if previous and not previous["suprimida"] and previous["unidade"] == l["unidade"] and previous["chegaram"] \
            and l["chegaram"] is not None:
        parts.append(T("funnel.ratio", x=_out_of_10(100 * l["chegaram"] // previous["chegaram"]), ten=TEN))
    for field, key in (("parados", "stalled"), ("desistiram", "gave_up")):
        q = _how_many(l.get(field))
        if q:
            parts.append(T(f"funnel.{key}", n=q))
    return _cell(_join(parts))


def _join(parts: list[dict]) -> dict:
    return {i: "; ".join(p[i] for p in parts) for i in DASHBOARD_LANGUAGES}


def _brl(cents: int) -> dict:
    """The value with each language's separator (pt with a dot for thousands and a comma for cents)."""
    whole, remainder = divmod(int(cents), 100)
    pt, en = f"{whole:,}".replace(",", ".") + f",{remainder:02d}", f"{whole:,}.{remainder:02d}"
    return T("funnel.brl", value=L(pt, en))


def _time_cell(l: dict | None) -> dict:
    if l is None:
        return _cell(DASH)
    if l["suprimida"]:
        return _cell(PROTECTED)
    days, cost = l["mediana_dias_ate_chegar"], l["mediana_custo_centavos_brl"]
    if days is None and cost is None:
        return _cell(DASH)
    parts = []
    if days is not None:
        parts.append(T("funnel.day", n=days))
    if cost is not None:
        parts.append(_brl(cost))
    return _cell(_join(parts))


def _funnel_views(funnel_month: list[dict], stalled_days: int | None) -> list[dict]:
    idx = {(l["mes_inicio"], l["degrau"], l["etapa"]): l for l in funnel_month}
    # from the newest month to the oldest; in each month, the first stage, the step to be defined and the steps
    order = {"todos": 0, "a_definir": 1}
    keys = sorted({(l["mes_inicio"], l["degrau"]) for l in funnel_month}, key=lambda k: (order.get(k[1], 2), k[1]))
    keys = sorted(keys, key=lambda k: k[0], reverse=True)
    steps = list(FUNNEL_STEP)
    rows, timing, sessions = [], [], False
    for month, rung in keys:
        cells, previous = [], None
        for e in steps:
            l = idx.get((month, rung, e))
            cells.append(_funnel_cell(l, previous))
            previous = l
            sessions = sessions or bool(l and l["unidade"] == "sessoes" and not l["suprimida"]
                                      and l["fonte"] != "sem_dado")
        rows.append(_row(_funnel_label(month, rung), cells))
        if rung != "todos":
            timing.append(_row(_funnel_label(month, rung), [_time_cell(idx.get((month, rung, e)))
                                                              for e in steps[1:]]))
    stalled = T("funnel.stalled_days", n=stalled_days) if stalled_days else T("funnel.stalled_one")
    k = aggregates.K
    notes = [T("funnel.note_owners", k=k), T("funnel.note_reach"), stalled, T("funnel.note_stalled", k=k),
             T("funnel.note_gave_up")]
    if sessions:
        notes.append(T("funnel.note_sessions", n=MIN_SESSIONS))
    if any(l["etapa"] == "contou_uma_dor" and l["fonte"] == "sem_dado" for l in funnel_month):
        notes.append(T("funnel.note_no_data"))
    notes.append(REGISTRY_NOTE)
    return [
        _view("funil", T("funnel.title"), T("funnel.question"),
               [FUNNEL_STEP[e] for e in steps], rows, notes, band=FUNNEL_BAND),
        _view("funil_tempo", T("funnel_time.title"), T("funnel_time.question"),
               [FUNNEL_STEP[e] for e in steps[1:]], timing,
               [T("funnel_time.note", k=k), REGISTRY_NOTE], band=FUNNEL_BAND),
    ]


def build(tabelas: dict[str, list[dict]], catalog: list[dict], config: dict | None, month_ref) -> dict:
    """The `painel-capacitacao/1` of `mes_ref`, from the company tables (of one or more months)."""
    config = config or {}
    end = aggregates.month_end(month_ref)
    month, before = end.isoformat(), aggregates.months_before(end, aggregates.TREND_MONTHS).isoformat()
    company = {d: _de_volta(tabelas.get(t, [])) for t, d in COMPANY_TABLES.items()}
    practice = company["pratica"]
    practice_month, practice_before = _of_month(practice, month), _of_month(practice, before)
    coverage_month = _of_month(company["cobertura"], month)
    level_month = _of_month(company["nivel"], month)
    groups = _month_groups(coverage_month)
    gaps = _gaps(practice_month)
    focus = _focus_with_delta(company["frente"], practice, end)
    written = sorted({str(l["gravado_em"]) for l in practice_month + coverage_month if l.get("gravado_em")})
    versions = sorted({l["versao_catalogo"] for l in practice_month if l.get("versao_catalogo")})
    funnel_month = _funnel_of_month(tabelas.get("projeto_funil", []), end)
    funnel = _funnel_views(funnel_month, funnel_month[0].get("dias_parado")) if funnel_month else []
    return {
        "esquema": SCHEMA, "mes_ref": month, "janela_inicio": (end - timedelta(days=aggregates.WINDOW_DAYS)).isoformat(),
        "versao_catalogo": versions[0] if len(versions) == 1 else None,
        "atualizado_em": written[-1] if written else None,
        "empresa": str(config["empresa"]) if config.get("empresa") else None,
        "titulo": T("title"),
        "topo": [_headline_strong_weak(practice_month), _headline_lock(coverage_month, config),
                 _headline_suggestion(gaps, config)],
        "faixa": BAND,
        "lacunas": [T("gap", team=_group_name(l["grupo"], config), dim=DIMENSION[l["item"]],
                      x=_out_of_10(l["taxa_pessoas"]), ten=TEN) for l in gaps[:2]],
        "lacunas_nota": GAPS_NOTE,
        "vistas": [_v1(coverage_month, groups, config), _v2(practice_month, groups, config),
                   _v3(practice_month, practice_before, catalog), _v4(level_month, groups, config),
                   _v5(coverage_month, groups, config), _v6(focus, catalog, config)] + funnel,
        "rodape": FOOTER,
    }


def _escape(text: str) -> str:
    """The JSON inside `<script>`: nothing that closes the tag or breaks the JavaScript line (like `andamento.py`)."""
    return (text.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def page(d: dict, template: str | Path = TEMPLATE) -> str:
    """The template with the data block replaced. The template must have exactly one block."""
    html = Path(template).read_bytes().decode("utf-8").replace("\r\n", "\n")
    if len(BLOCK.findall(html)) != 1:
        raise ValueError("o modelo do painel deve ter exatamente um bloco de dados")
    body = _escape(json.dumps(d, ensure_ascii=False, separators=(",", ":")))
    return BLOCK.sub(lambda m: m.group(1) + body + m.group(3), html)


def write(d: dict, destination: str | Path, template: str | Path = TEMPLATE) -> Path:
    """Saves the page outside git (the dashboard has company data), in LF. Inside a repository, ValueError."""
    destination = Path(destination)
    if report.inside_git(destination):
        raise ValueError("o painel não se grava dentro de um repositório git")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(page(d, template).encode("utf-8"))
    return destination


def monthly_report(d: dict) -> str:
    """The month report, in Markdown (PT): the three sentences, the band, the two largest gaps, the fronts and the
    fixed footer. No new number: everything comes from `dados`."""
    out = [f"# {d['titulo']['pt']}: {d['mes_ref'][:7]}", ""]
    if d.get("empresa"):
        out += [f"{d['empresa']}.", ""]
    out += [f"{i}. {t['pt']}" for i, t in enumerate(d["topo"], 1)]
    def tx(key: str, **values) -> str:
        return texts.text(PREFIX + key, "pt", **values)

    out += ["", f"> {d['faixa']['pt']}", "", f"## {tx('report.gaps')}", "", d["lacunas_nota"]["pt"], ""]
    out += [f"- {l['pt']}" for l in d["lacunas"]] or [f"- {tx('report.no_gap')}"]
    v6 = next(v for v in d["vistas"] if v["id"] == "v6")
    if v6["linhas"]:
        out += ["", f"## {tx('report.focus')}", ""]
        for l in v6["linhas"]:
            c = [x["texto"]["pt"] for x in l["celulas"]]
            out.append("- " + tx("report.focus_item", focus=l["rotulo"]["pt"], type=c[0], target=c[1], team=c[2],
                                   status=c[4], delta=c[5], comparison=c[6]))
        out.append(f"- {COMPARISON['pt']}")
    out += ["", "---", "", d["rodape"]["pt"]]
    return "\n".join(out) + "\n"
