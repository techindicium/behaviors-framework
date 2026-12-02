"""The company training dashboard (M26): **the program computes, the page computes nothing**, with no network, with
the PT | EN button and neutral tokens.

- `build(tables, catalog, config, month_ref)` returns the `training-dashboard/1`, only with what the company tables
  have (`aggregates.py`, from one or more months: the trend reads the month from 3 months before). It brings the top
  (three sentences assembled here, in PT and EN, from the `training_dashboard.*` texts of `texts/<language>.json`; a
  key missing in `en.json` falls back to PT), the fixed band, views V1, V2, V3 and V5, the footer and the two largest
  gaps. Each view is a ready table: labels, cells with the text and the color intensity (on the practice, never on
  the team), notes, and its `origin` (`count`: every view is counted by the program, never written by the model; the
  `origins` legend says what `count` and `ai` mean, in both dashboards' words). The rate it shows is the per-person one (`people_practice_rate`: of the eligible people, how many
  practice); a cell whose per-person columns are hidden (`people_rate_suppressed`) shows as protected;
- `write(d, destination)` replaces the single `<script type="application/json" id="training-dashboard-data">`
  block of the template (`assets/training-dashboard.html`) and saves outside git;
- `monthly_report(d)` is the month's Markdown: the three sentences, the two largest gaps and the fixed footer.

The Installation configuration (`config`, all optional): `company` (the name in the header), `teams`
({team_id: name}), `people_in_program` ({team_id: how many}, for V5 and the lock), `suggested_focus`
({dimension: {pt, en}}).

Imports: only the standard library and the module.

It reads the company tables (`company_behavior_practice`, `company_coverage`) by their column names.
"""

from __future__ import annotations

import json
import re
from datetime import timedelta
from pathlib import Path

import aggregates
import contract
import report
import texts

SCHEMA = "training-dashboard/1"
HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "assets" / "training-dashboard.html"
BLOCK = re.compile(r'(<script type="application/json" id="training-dashboard-data">)(.*?)(</script>)', re.S)
TREND_POINTS = 10
# the governance floor (dashboard V3): the two behaviors whose risk is the company's
FLOOR = ("person-protects-sensitive-data", "person-reviews-before-ai-acts")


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
    """The dimension name the person reads, the same as in the behaviors dashboard (`texts`, section `dashboard`,
    `dim_<d>`) and, in English, in the "Name in the dashboards" column of `CATALOG.md`."""
    return {i: texts.section("dashboard", i)[f"dim_{d}"] for i in DASHBOARD_LANGUAGES}


BAND = T("band")
FOOTER = T("footer")
# next to the two largest gaps (V-2 of 7a in 3c: the list does not become a ranking of the bottom teams)
GAPS_NOTE = T("gaps_note")
DIMENSION = {d: _dimension_name(d) for d in contract.DIMENSIONS}
# {stored value: text}; the text key is the stored value
TRENDS = ("up", "down", "stable", "few_data", "catalog_changed")
TREND = {k: T(f"trend.{k}") for k in TRENDS}
# every cell hidden for protection (S1-d of 7a in 3c): a single text, which states neither the reason nor a ceiling
PROTECTED = T("protected")
CALIBRATING = T("calibrating")
NO_DATA = T("no_data")
DASH = T("dash")
# where what a view shows comes from: `count` (the program counts, from the verdicts) or `ai` (a model's judgment).
# Every view of this dashboard is a count; the legend names both, the same as the c1 dashboard
ORIGINS = ("count", "ai")
ORIGIN = {o: {"symbol": T(f"origin.{o}_symbol"), "label": T(f"origin.{o}"), "help": T(f"origin.{o}_help")}
          for o in ORIGINS}
VIEW_ORIGIN = "count"


def _text(v) -> dict:
    return L(str(v), str(v))


def _people(band_text: str | None) -> dict:
    """The count as a band (R5) in both languages (`<k` is "up to k - 1")."""
    if band_text is None:
        return PROTECTED
    if band_text == "0":
        return T("people.none")
    if band_text.startswith("<"):
        return T("people.up_to", n=int(band_text[1:]) - 1)
    if "-" in band_text:
        a, b = band_text.split("-")
        return T("people.band", a=a, b=b)
    return _text(band_text)


def _out_of_10(rate: int) -> int:
    return (rate + 5) // 10


def _intensity(rate: int | None) -> int | None:
    """The color goes on the practice (more people practice, stronger color), from 0 to 4; null without a number."""
    return None if rate is None else min(4, rate // 20)


def _hidden(l: dict) -> bool:
    """The per-person rate has no number: the cell is suppressed, or only its per-person columns are."""
    return bool(l["suppressed"] or l.get("people_rate_suppressed"))


def _rate(l: dict) -> int:
    """The per-person rate of a cell with a number (`_hidden` false)."""
    return l["people_practice_rate"]


def _practice_cell(l: dict | None) -> dict:
    if l is None:
        return {"text": NO_DATA, "intensity": None}
    if l["suppression_reason"] == aggregates.CALIBRATING:
        return {"text": CALIBRATING, "intensity": None}
    if _hidden(l):
        return {"text": PROTECTED, "intensity": None}
    x = _out_of_10(_rate(l))
    return {"text": T("practicing", x=x, ten=TEN), "intensity": _intensity(_rate(l))}


def _cell(text: dict) -> dict:
    return {"text": text, "intensity": None}


def _group_name(group: str, config: dict) -> dict:
    if group == aggregates.COMPANY:
        return T("group.company")
    if group == aggregates.OTHER_TEAMS:
        return T("group.other_teams")
    name = (config.get("teams") or {}).get(group)
    if isinstance(name, dict):
        return L(str(name.get("pt") or group), str(name.get("en") or name.get("pt") or group))
    return _text(name or group)


def _of_month(rows: list[dict], month: str) -> list[dict]:
    return [l for l in rows if str(l["month"])[:10] == month]


def _month_groups(coverage: list[dict]) -> list[str]:
    """Company first; then the teams in alphabetical order and `other_teams` at the end (never a ranking)."""
    teams = [l["group_code"] for l in coverage if l["group_type"] == aggregates.TEAM]
    return [aggregates.COMPANY] + aggregates._group_order(teams)


def _index(rows: list[dict], *fields) -> dict:
    return {tuple(l[c] for c in fields): l for l in rows}


def trend(now: dict | None, before: dict | None) -> str:
    """R8: both windows with a number, the same catalog and a difference of 10 points or more; otherwise `stable`, or
    `few_data`."""
    if not now or not before or _hidden(now) or _hidden(before):
        return "few_data"
    if now["catalog_version"] != before["catalog_version"] or aggregates.MIXED in (now["catalog_version"],
                                                                                  before["catalog_version"]):
        return "catalog_changed"
    d = _rate(now) - _rate(before)
    return "stable" if abs(d) < TREND_POINTS else "up" if d > 0 else "down"


def _headline_strong_weak(practice_month: list[dict]) -> dict:
    dims = [l for l in practice_month if l["group_type"] == aggregates.COMPANY and l["item_type"] == aggregates.DIMENSION
            and not _hidden(l)]
    if len(dims) < 2:
        return T("headline.without_two_dimensions")
    order = contract.DIMENSIONS.index
    strong = max(dims, key=lambda l: (_rate(l), -order(l["item"])))
    weak = min(dims, key=lambda l: (_rate(l), order(l["item"])))
    f, w = DIMENSION[strong["item"]], DIMENSION[weak["item"]]
    x, y = _out_of_10(_rate(strong)), _out_of_10(_rate(weak))
    return T("headline.strong_weak", strong=f, weak=w, x=x, y=y, ten=TEN)


def _band_ceiling(band_text: str | None) -> int | None:
    if band_text is None:
        return None
    if band_text.startswith("<"):
        return int(band_text[1:]) - 1
    return int(band_text.split("-")[-1])


def _locks(coverage_month: list[dict], config: dict) -> list[tuple[str, int, int]]:
    """[(team, ceiling of the observed people, people in the program)] of the teams in which, even at the top of the
    band, less than half of the program appears in the conversations."""
    program = config.get("people_in_program") or {}
    out = []
    for l in coverage_month:
        n = program.get(l["group_code"])
        ceiling = _band_ceiling(l["people_observed"])
        if l["group_type"] == aggregates.TEAM and isinstance(n, int) and n > 0 and ceiling is not None and 2 * ceiling < n:
            out.append((l["group_code"], ceiling, n))
    return sorted(out, key=lambda t: (t[1] / t[2], t[0]))


def _headline_lock(coverage_month: list[dict], config: dict) -> dict:
    if not config.get("people_in_program"):
        return T("headline.no_program")
    locks = _locks(coverage_month, config)
    if not locks:
        return T("headline.no_lock")
    return T("headline.lock", team=_group_name(locks[0][0], config))


def _gaps(practice_month: list[dict]) -> list[dict]:
    """The team × dimension cells with a number, from the lowest practice to the highest (without `other_teams`)."""
    order = contract.DIMENSIONS.index
    cells = [l for l in practice_month if l["group_type"] == aggregates.TEAM and l["group_code"] != aggregates.OTHER_TEAMS
            and l["item_type"] == aggregates.DIMENSION and not _hidden(l)]
    return sorted(cells, key=lambda l: (_rate(l), order(l["item"]), l["group_code"]))


def _headline_suggestion(gaps: list[dict], config: dict) -> dict:
    if not gaps:
        return T("headline.no_gap")
    l = gaps[0]
    name, dim = _group_name(l["group_code"], config), DIMENSION[l["item"]]
    focus_item = (config.get("suggested_focus") or {}).get(l["item"])
    if isinstance(focus_item, dict) and focus_item.get("pt"):
        f = L(str(focus_item["pt"]), str(focus_item.get("en") or focus_item["pt"]))
    else:
        f = T("headline.focus_of", dim=dim)
    return T("headline.suggestion", focus=f, team=name, dim=dim)


def _view(id_: str, title: dict, question: dict, columns: list[dict], rows: list[dict],
           notes: list[dict] = ()) -> dict:
    return {"id": id_, "title": title, "question": question, "band": BAND, "origin": VIEW_ORIGIN,
            "columns": columns, "rows": rows, "notes": list(notes)}


def _row(label: dict, cells: list[dict], highlight: bool = False) -> dict:
    return {"label": label, "cells": cells, "highlight": highlight}


def _points(v) -> dict:
    return DASH if v is None else T("points", v=v)


def _v1(coverage_month, groups, config) -> dict:
    idx = _index(coverage_month, "group_code")
    rows, notes = [], []
    for g in groups:
        l = idx.get((g,))
        if l is None or l["suppressed"]:
            rows.append(_row(_group_name(g, config), [_cell(PROTECTED)]
                                 + [_cell(DASH)] * 3))
            continue
        rows.append(_row(_group_name(g, config), [
            _cell(_people(l["people_observed"])), _cell(_points(l["judged_coverage"])),
            _cell(_points(l["unreliable"])), _cell(_text(l["sources"] or "—"))]))
        if str(l["people_observed"]).startswith("<") and g != aggregates.COMPANY:
            notes.append(T("v1.note_few", team=_group_name(g, config)))
        if l["unreliable"] is not None and 3 * l["unreliable"] > 100:
            notes.append(T("v1.note_unreliable", team=_group_name(g, config)))
    company = idx.get((aggregates.COMPANY,))
    if company and not company["suppressed"]:
        notes.insert(0, T("v1.note_roster", n=_people(company["people_in_roster"])))
    return _view("v1", T("v1.title"), T("v1.question"),
                  [T(f"v1.col.{c}") for c in ("observed", "judged", "unreliable", "sources")],
                  rows, notes)


def _v2(practice_month, groups, config) -> dict:
    idx = _index([l for l in practice_month if l["item_type"] == aggregates.DIMENSION], "group_code", "item")
    rows = [_row(_group_name(g, config), [_practice_cell(idx.get((g, d))) for d in contract.DIMENSIONS])
              for g in groups]
    return _view("v2", T("v2.title"), T("v2.question"), [DIMENSION[d] for d in contract.DIMENSIONS], rows,
                  [T("v2.note")])


def _v3(practice_month, practice_before, catalog) -> dict:
    now = _index([l for l in practice_month if l["group_type"] == aggregates.COMPANY], "item_type", "item")
    before = _index([l for l in practice_before if l["group_type"] == aggregates.COMPANY], "item_type", "item")
    order = contract.DIMENSIONS.index
    rows, floor_without_number = [], []
    for c in sorted(catalog, key=lambda c: (order(c["dimension"]), c["name"])):
        l = now.get((aggregates.BEHAVIOR, c["name"]))
        title = L(c["title_pt"], c.get("title_en") or c["title_pt"])
        with_number = l is not None and not _hidden(l)
        if c["name"] in FLOOR and not with_number:
            floor_without_number.append(title)
        rows.append(_row(title, [
            _cell(DIMENSION[c["dimension"]]), _practice_cell(l),
            _cell(_people(l["eligible_people"]) if with_number else DASH),
            _cell(TREND[trend(l, before.get((aggregates.BEHAVIOR, c["name"])))] if with_number else DASH),
            _cell(T("v3.measured") if c["status"] == "measured" else CALIBRATING)],
            highlight=c["name"] in FLOOR))
    notes = [T("v3.note_order")]
    if floor_without_number:
        notes.append(T("v3.note_floor"))
    return _view("v3", T("v3.title"), T("v3.question"),
                  [T(f"v3.col.{c}") for c in ("dimension", "practicing", "eligible", "trend", "status")], rows,
                  notes)


def _v5(coverage_month, groups, config) -> dict:
    idx = _index(coverage_month, "group_code")
    program = config.get("people_in_program") or {}
    locks = {t for t, _, _ in _locks(coverage_month, config)}
    rows = []
    for g in groups:
        if g == aggregates.COMPANY:
            continue
        l = idx.get((g,))
        obs = PROTECTED if l is None or l["suppressed"] else _people(l["people_observed"])
        n = program.get(g)
        rows.append(_row(_group_name(g, config), [
            _cell(obs), _cell(_text(n) if isinstance(n, int) else DASH),
            _cell(T("v5.access") if g in locks else DASH)]))
    return _view("v5", T("v5.title"), T("v5.question"),
                  [T("v5.col.observed"), T("v5.col.program"), T("v5.col.lock")], rows,
                  [T("v5.note_ratio")])


def _window_start(coverage_month: list[dict], end) -> str:
    """The window start the month's rows carry (the Installation's `aggregate_window_days`); without rows, the
    default window."""
    starts = sorted({str(l["window_start"])[:10] for l in coverage_month if l.get("window_start")})
    return starts[0] if starts else (end - timedelta(days=aggregates.WINDOW_DAYS)).isoformat()


def build(tables: dict[str, list[dict]], catalog: list[dict], config: dict | None, month_ref) -> dict:
    """The `training-dashboard/1` of `month_ref`, from the company tables (of one or more months)."""
    config = config or {}
    end = aggregates.month_end(month_ref)
    month, before = end.isoformat(), aggregates.months_before(end, aggregates.TREND_MONTHS).isoformat()
    practice = tables.get("company_behavior_practice", [])
    practice_month, practice_before = _of_month(practice, month), _of_month(practice, before)
    coverage_month = _of_month(tables.get("company_coverage", []), month)
    groups = _month_groups(coverage_month)
    gaps = _gaps(practice_month)
    written = sorted({str(l["written_at"]) for l in practice_month + coverage_month if l.get("written_at")})
    versions = sorted({l["catalog_version"] for l in practice_month if l.get("catalog_version")})
    return {
        "schema": SCHEMA, "month_ref": month, "window_start": _window_start(coverage_month, end),
        "catalog_version": versions[0] if len(versions) == 1 else None,
        "updated_at": written[-1] if written else None,
        "company": str(config["company"]) if config.get("company") else None,
        "title": T("title"),
        "headlines": [_headline_strong_weak(practice_month), _headline_lock(coverage_month, config),
                 _headline_suggestion(gaps, config)],
        "band": BAND,
        "origins": ORIGIN,
        "gaps": [T("gap", team=_group_name(l["group_code"], config), dim=DIMENSION[l["item"]],
                      x=_out_of_10(_rate(l)), ten=TEN) for l in gaps[:2]],
        "gaps_note": GAPS_NOTE,
        "views": [_v1(coverage_month, groups, config), _v2(practice_month, groups, config),
                   _v3(practice_month, practice_before, catalog), _v5(coverage_month, groups, config)],
        "footer": FOOTER,
    }


def _escape(text: str) -> str:
    """The JSON inside `<script>`: nothing that closes the tag or breaks the JavaScript line."""
    return (text.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def page(d: dict, template: str | Path = TEMPLATE) -> str:
    """The template with the data block replaced. The template must have exactly one block."""
    html = Path(template).read_bytes().decode("utf-8").replace("\r\n", "\n")
    if len(BLOCK.findall(html)) != 1:
        raise ValueError("the dashboard template must have exactly one data block")
    body = _escape(json.dumps(d, ensure_ascii=False, separators=(",", ":")))
    return BLOCK.sub(lambda m: m.group(1) + body + m.group(3), html)


def write(d: dict, destination: str | Path, template: str | Path = TEMPLATE) -> Path:
    """Saves the page outside git (the dashboard has company data), in LF. Inside a repository, ValueError."""
    destination = Path(destination)
    if report.inside_git(destination):
        raise ValueError("the dashboard is not written inside a git repository")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(page(d, template).encode("utf-8"))
    return destination


def monthly_report(d: dict) -> str:
    """The month report, in Markdown (PT): the three sentences, the band, the two largest gaps and the fixed
    footer. No new number: everything comes from `build`."""
    out = [f"# {d['title']['pt']}: {d['month_ref'][:7]}", ""]
    if d.get("company"):
        out += [f"{d['company']}.", ""]
    out += [f"{i}. {t['pt']}" for i, t in enumerate(d["headlines"], 1)]
    def tx(key: str, **values) -> str:
        return texts.text(PREFIX + key, "pt", **values)

    out += ["", f"> {d['band']['pt']}", "", f"## {tx('report.gaps')}", "", d["gaps_note"]["pt"], ""]
    out += [f"- {l['pt']}" for l in d["gaps"]] or [f"- {tx('report.no_gap')}"]
    out += ["", "---", "", d["footer"]["pt"]]
    return "\n".join(out) + "\n"
