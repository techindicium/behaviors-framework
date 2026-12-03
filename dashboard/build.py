"""Builds the c1 dashboard (phase 6): the HTML blocks and the ready-made queries for the data assistant.

Three uses, with no network and only the standard library (Python 3.9 or newer):

    python -I dashboard/build.py html [--language pt]
        replaces, in dashboard/c1-behaviors.html, the two JSON blocks: the texts (from the language's texts file, with pt
        in place of whatever is missing) and the demo's fictitious data, in the output format of each query;
    python -I dashboard/build.py verify [--language pt]
        exits with 1 if the HTML blocks are not the ones `html` would write (the test uses the same path);
    python -I dashboard/build.py queries --catalog C --schema S --output FOLDER [--dialect FILE] [--language pt]
        writes to FOLDER (outside git) each query with the Installation's catalog and schema and, if present, the
        platform dialect replacements (a file from the deployment example, in installation/), plus
        queries-to-certify.json: title, description, SQL, access and the pattern of each filter. It neither
        certifies nor shares anything: that belongs to whoever operates the data assistant (dashboard/README.md).

The fictitious data is built here, by hash, with the behaviors from the module's catalog (only the names, titles and
dimensions, which are not personal data) and with made-up teams, patterns and excerpts. Nothing comes from a real table.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PEOPLE = ROOT / "platform" / "people"
TEXTS_DIR = PEOPLE / "texts"
HTML = HERE / "c1-behaviors.html"
MANIFEST = HERE / "queries.json"
PREFIX = "{catalog}.{schema}"
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")
_BLOCK = '<script type="application/json" id="{}">'


# ------------------------------------------------------------------------------------------------ the queries

def manifest() -> dict:
    return json.loads(MANIFEST.read_bytes().decode("utf-8"))


def read_queries() -> list[dict]:
    """[{id, file, access, parameters, sql}], in the manifest's order."""
    output = []
    for c in manifest()["queries"]:
        item = dict(c)
        item["sql"] = (HERE / c["file"]).read_bytes().decode("utf-8").replace("\r\n", "\n")
        output.append(item)
    return output


def strip_comments(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql)


def _at_level_zero(sql: str, word: str) -> list[int]:
    """The positions of `word` (whole word, case-insensitive) outside parentheses and quotes."""
    found, level, i, target = [], 0, 0, word.upper()
    in_quote = False
    while i < len(sql):
        ch = sql[i]
        if ch == "'":
            in_quote = not in_quote
        elif not in_quote:
            if ch == "(":
                level += 1
            elif ch == ")":
                level -= 1
            elif level == 0 and sql[i:i + len(target)].upper() == target:
                before = sql[i - 1] if i else " "
                after = sql[i + len(target)] if i + len(target) < len(sql) else " "
                if not (before.isalnum() or before == "_") and not (after.isalnum() or after == "_"):
                    found.append(i)
        i += 1
    return found


def _split_top(items: str) -> list[str]:
    parts, level, current = [], 0, ""
    for ch in items:
        if ch == "(":
            level += 1
        elif ch == ")":
            level -= 1
        if ch == "," and level == 0:
            parts.append(current)
            current = ""
        else:
            current += ch
    parts.append(current)
    return [p.strip() for p in parts if p.strip()]


def output_columns(sql: str) -> list[str]:
    """The column names of the outer SELECT (the last one at level zero): the alias, or the column name."""
    s = strip_comments(sql)
    selects = _at_level_zero(s, "SELECT")
    if not selects:
        raise ValueError("query without SELECT")
    start = selects[-1] + len("SELECT")
    froms = [f for f in _at_level_zero(s, "FROM") if f > start]
    items = s[start:froms[0]] if froms else s[start:]
    names = []
    for item in _split_top(items):
        m = re.search(r"\bAS\s+([A-Za-z_][A-Za-z0-9_]*)\s*$", item, re.I)
        if not m:
            m = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*$", item)
        names.append(m.group(1))
    return names


def render(sql: str, catalog: str, schema: str, dialect: dict | None = None) -> str:
    """The SQL with the Installation's catalog and schema and the dialect replacements. The names go through the table
    naming rule (no free text in the SQL); the {{name}} filters are left for the data assistant."""
    for value, where in ((catalog, "catalog"), (schema, "schema")):
        if not _NAME.fullmatch(value or ""):
            raise ValueError(f"{where} outside the format (letters, digits and _)")
    prefix = (dialect or {}).get("prefix", PREFIX)
    output = sql.replace(PREFIX, prefix).replace("{catalog}", catalog).replace("{schema}", schema)
    for replacement in (dialect or {}).get("replacements", []):
        output = re.sub(replacement["from"], replacement["to"], output)
    return output


# ------------------------------------------------------------------------------------------------ the texts

def texts(language: str = "pt") -> dict:
    """The language's texts file, with pt in place of each missing key (en may fall back to pt)."""
    base = json.loads((TEXTS_DIR / "pt.json").read_bytes().decode("utf-8"))
    path = TEXTS_DIR / f"{language}.json"
    if language == "pt" or not path.is_file():
        return base
    other = json.loads(path.read_bytes().decode("utf-8"))
    for section in ("dashboard", "dashboard_queries"):  # the sections of `texts/1` (`platform/people/texts.py`)
        merged = dict(base.get(section, {}))
        merged.update(other.get(section, {}))
        base[section] = merged
    base["language"] = language
    return base


# ------------------------------------------------------------------------------------------------ the fictitious data

def _luck(*parts) -> float:
    """A number from 0 to 1, always the same for the same parts."""
    h = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()
    return int(h[:12], 16) / float(16 ** 12)


# the seed of each group in `_luck`: fixed strings, so the fictitious numbers stay the same from one build to the next
SEED = {"company": "empresa", "other_teams": "outros_times", "fictitious-team-1": "time-ficticio-1",
        "fictitious-team-2": "time-ficticio-2", "fictitious-team-3": "time-ficticio-3"}


def _seed(group: str) -> str:
    return SEED.get(group, group)


def _month_end(a: int, m: int) -> date:
    return (date(a + m // 12, m % 12 + 1, 1) - timedelta(days=1))


MONTHS = [_month_end(2025 + (11 + i) // 12, (11 + i) % 12 + 1) for i in range(12)]  # Dec/25 to Nov/26
OLD_VERSION = "5f1c0a9d2b7e"  # fictitious: the catalog version before the switch, in the demo
GROUPS = (("company", "company"), ("team", "fictitious-team-1"), ("team", "fictitious-team-2"),
          ("team", "fictitious-team-3"), ("team", "other_teams"))
TEAM_NAMES = {"fictitious-team-1": "Time A (fictício)", "fictitious-team-2": "Time B (fictício)",
              "fictitious-team-3": "Time C (fictício)"}
ELIGIBLE = {"company": 48, "fictitious-team-1": 21, "fictitious-team-2": 12, "fictitious-team-3": 6, "other_teams": 9}
OFFSET = {"company": 0, "fictitious-team-1": 4, "fictitious-team-2": -5, "fictitious-team-3": 7, "other_teams": -2}
# the company's frequency each behavior aims at (practiced over judged), shaped like real data: from near 0 (the person
# rarely has sensitive data to protect, or rarely shows it) to about 55, varying a lot between behaviors
BASE = {"person-describes-the-request": 50, "person-guides-the-fix": 30, "person-splits-and-tracks-delegated-work": 14,
        "person-protects-sensitive-data": 2, "person-reuses-what-repeats": 10, "person-points-out-the-error": 24,
        "person-checks-before-using": 18, "person-tests-before-reuse": 8,
        "person-asks-why-to-learn": 20, "person-reviews-before-ai-acts": 36}
IN_CALIBRATION = ("person-reuses-what-repeats",)  # in the demo; the others pretend to be measured


def _version(i: int, current: str) -> str:
    return OLD_VERSION if i <= 2 else "mixed" if i == 3 else current


K = 3  # the minimum group of the demo (the module's default)
# in the demo, a team whose per-person rate of one behavior has fewer eligible people than K
FEW_ELIGIBLE = (("fictitious-team-3", "person-tests-before-reuse"),)
# the numbers of a `company_behavior_practice` row, null in a suppressed cell
PRACTICE_NUMBERS = ("people_observed", "conversations_judged", "conversations_with_situation",
                    "conversations_practiced", "conversations_missed", "practice_rate", "situation_rate",
                    "practice_frequency", "na_no_situation", "na_not_judgeable", "na_judge_unsure", "eligible_people",
                    "practicing_people", "people_practice_rate")


def _band(n: int) -> str:
    return str(n) if n >= 20 else "10-19" if n >= 10 else f"{K}-9" if n >= K else f"<{K}"


def _catalog() -> list[dict]:
    sys.path.insert(0, str(PEOPLE))
    try:
        import catalog as catalog_mod
        rows = catalog_mod.behavior_catalog_rows()
    finally:
        sys.path.remove(str(PEOPLE))
    demo = []
    for l in rows:
        l = dict(l)
        measured = l["behavior"] not in IN_CALIBRATION
        l["measurement_status"], l["answer_key"] = ("measured", "not_validated") if measured else ("calibrating", None)
        demo.append(l)
        old = dict(l)
        old["catalog_version"] = OLD_VERSION
        demo.append(old)
    return demo


def _history(group: str, b: str, i: int) -> int:
    if group == "fictitious-team-2" and b == "person-points-out-the-error" and i >= 7:
        return -(i - 6) * 3
    if group == "fictitious-team-1" and b == "person-checks-before-using":
        return 18
    if group == "fictitious-team-1" and b == "person-tests-before-reuse":
        return 10
    if group == "company" and b == "person-guides-the-fix":
        return i // 2
    return 0


def _protected(group: str, item: str, i: int) -> bool:
    """The demo's suppression: the small team's cell and the one suppressed with it (in other_teams), with no number."""
    if item == "person-protects-sensitive-data" and group in ("fictitious-team-3", "other_teams"):
        return True
    return item == "own" and i >= 9 and group in ("fictitious-team-3", "other_teams")


def _practice(cat: list[dict]) -> list[dict]:
    current = [l for l in cat if l["catalog_version"] != OLD_VERSION]
    dimension = {l["behavior"]: l["dimension"] for l in current}
    rows = []
    for i, end in enumerate(MONTHS):
        version = _version(i, current[0]["catalog_version"])
        for group_type, group in GROUPS:
            rates = {}
            for b in sorted(BASE):
                # the team's offset and the noise grow with the behavior's level, so a rare behavior stays rare
                scale = min(1.0, BASE[b] / 20)
                rates[b] = max(0, min(97, int(BASE[b] + OFFSET[group] * BASE[b] / 35 + 0.4 * i * scale
                                              + _history(group, b, i) + (8 * _luck(_seed(group), b, i) - 4) * scale)))
            items = [("behavior", b, rates[b], b in IN_CALIBRATION) for b in sorted(BASE)]
            for d in ("delegate", "describe", "verify", "own"):
                measured_rates = [rates[b] for b in BASE if dimension.get(b) == d and b not in IN_CALIBRATION]
                items.append(("dimension", d, int(sum(measured_rates) / len(measured_rates)) if measured_rates else None,
                              not measured_rates))
            for item_type, item, rate, calibrating in items:
                n = ELIGIBLE[group]
                prot = _protected(group, item, i)
                row = {"group_type": group_type, "group_code": group, "item_type": item_type, "item": item,
                       "month": end.isoformat(), "window_start": (end - timedelta(days=90)).isoformat(),
                       "catalog_version": version, "measurement_status": "calibrating" if calibrating else "measured",
                       **{c: None for c in PRACTICE_NUMBERS}, "people_rate_suppressed": True,
                       "suppressed": calibrating or prot,
                       "suppression_reason": "calibrating" if calibrating else "protection" if prot else None}
                if not row["suppressed"]:
                    # `rate` is the frequency the cell aims at (practiced over judged); the misses are few, as in real
                    # data, where a miss needs a visible contrary act, so practice_rate stays near 100%
                    judged = int(n * 6 + 30 * _luck("conversas", _seed(group), item, i))
                    practiced = round(judged * rate / 100)
                    share = 2 + 8 * _luck("falta", _seed(group), item, i)  # misses per 100 practiced
                    missed = min(judged - practiced, round(practiced * share / 100))
                    situation = practiced + missed
                    rest = judged - situation
                    unsure = rest // 20
                    not_judgeable = rest // 8
                    row.update(people_observed=_band(n + 3), conversations_judged=judged,
                               conversations_with_situation=situation, conversations_practiced=practiced,
                               conversations_missed=missed,
                               practice_rate=_pct(practiced, situation) if situation else None,
                               situation_rate=_pct(situation, judged), practice_frequency=_pct(practiced, judged),
                               na_no_situation=rest - unsure - not_judgeable, na_not_judgeable=not_judgeable,
                               na_judge_unsure=unsure)
                    # the per-person rate counts who practices in 2/3 or more of their situations: it follows the
                    # rate when the situation appears (high, since misses are few), not the frequency
                    if (group, item) not in FEW_ELIGIBLE and row["practice_rate"] is not None:
                        practicing = round(n * row["practice_rate"] / 100)
                        row.update(eligible_people=_band(n), practicing_people=_band(practicing),
                                   people_practice_rate=_pct(practicing, n), people_rate_suppressed=False)
                rows.append(row)
    return rows


def _coverage() -> list[dict]:
    rows = []
    for i, end in enumerate(MONTHS):
        for group_type, group in GROUPS:
            n = ELIGIBLE[group] + 3
            rows.append({"group_type": group_type, "group_code": group, "month": end.isoformat(),
                         "window_start": (end - timedelta(days=90)).isoformat(),
                         "people_in_roster": "57" if group == "company" else None,
                         "people_observed": _band(n),
                         "judged_coverage": 82 + int(12 * _luck("cob", _seed(group), i)),
                         "unreliable": 3 + int(6 * _luck("nc", _seed(group), i)), "sources": "telemetry",
                         "suppressed": False})
    return rows


def _cost() -> list[dict]:
    rows = []
    for i, end in enumerate(MONTHS[:-1]):  # the last month has not closed yet (the slack)
        month = end.replace(day=1).isoformat()
        suppressed = i == 0
        conversations = None if suppressed else 120 + 9 * i + int(30 * _luck("conv", i))
        rows.append({"month": month, "stage": "collection", "usage_origin": "count", "model": "none",
                     "people": f"<{K}" if suppressed else "48", "conversations": conversations,
                     "input_tokens": None if suppressed else 0, "output_tokens": None if suppressed else 0,
                     "cache_read_tokens": None if suppressed else 0,
                     "cache_write_5m_tokens": None if suppressed else 0,
                     "cache_write_1h_tokens": None if suppressed else 0, "cost_usd": None, "late": False})
        for stage, factor in (("judge", 1.0), ("second_reading", 0.35), ("discovery", 0.25)):
            input_tokens = None if suppressed else int(conversations * 26000 * factor)
            output = None if suppressed else int(conversations * 1800 * factor)
            cache_read = None if suppressed else int(conversations * 12000 * factor)
            cache_write = None if suppressed else int(conversations * 1500 * factor)
            cost = None if suppressed else round(
                (input_tokens * 3 + output * 15 + cache_read * 0.3 + cache_write * 3.75) / 1e6, 2)
            rows.append({"month": month, "stage": stage, "usage_origin": "model", "model": "modelo-ficticio",
                         "people": f"<{K}" if suppressed else "48", "conversations": None,
                         "input_tokens": input_tokens, "output_tokens": output, "cache_read_tokens": cache_read,
                         "cache_write_5m_tokens": cache_write, "cache_write_1h_tokens": None if suppressed else 0,
                         "cost_usd": cost, "late": False})
    return rows


def _gid(label: str, prefix: str = "g-") -> str:
    return prefix + hashlib.sha256(("demo|" + label).encode("utf-8")).hexdigest()[:16]


# The demo's new behaviors, variations and fictitious excerpts (the markers are those of the module's mask)
PATTERNS = (
    ("alternativas", "visible", "Pede alternativas antes de decidir", "Pede duas ou três formas de fazer e escolhe uma "
     "antes de a IA seguir.", "good", "new", None, 34, 3, "10-19", "2-4", 0),
    ("falha-anterior", "visible", "Mostra a falha anterior com exemplo", "Cola o resultado errado de antes para a IA "
     "não repetir o mesmo erro.", "good", "new", None, 21, 1, "5-9", "2-4", 3),
    ("escopo", "visible", "Limita o escopo ao que controla", "Diz à IA o que pode mexer e o que fica de fora.",
     "good", "in_review", None, 12, 0, "5-9", None, 5),
    ("tom", "visible", "Revisa o tom antes de mandar a terceiros", "Pede um ajuste de tom no texto que vai para fora da "
     "empresa.", "mixed", "new", None, 8, 0, "3-4", None, 6),
    ("descreve", "catalog_variation", None, None, "good", "catalog_variation", "person-describes-the-request", 27, 2,
     "20+", "5+", 0),
    ("aponta", "catalog_variation", None, None, "good", "catalog_variation", "person-points-out-the-error", 15, 1, "10-19",
     "2-4", 2),
)
VARIATIONS = {
    "alternativas": (("duplicate", "Pede opções antes de escolher", "Quer ver caminhos diferentes antes de decidir.",
                      "good", None),),
    "falha-anterior": (("variation", "Lembra o erro de antes sem o exemplo", "Diz à IA o que deu errado da última vez, "
                        "sem colar o resultado.", "good", None),
                       ("duplicate", "Mostra o erro anterior numa captura", "Descreve o erro antigo com uma captura de "
                        "tela.", "good", None)),
    "descreve": (("catalog", "Pede que a IA pergunte antes de começar", "Abre o pedido pedindo as perguntas que a IA "
                  "precisar.", "good", "Completa a descrição do pedido pelas perguntas da IA."),
                 ("catalog", "Dá o formato da saída com um modelo", "Cola um modelo do resultado esperado.",
                  "good", "É um jeito de descrever o resultado esperado com exemplo.")),
    "aponta": (("catalog", "Cola a mensagem de erro inteira", "Mostra o erro completo, sem cortar.", "good",
                "Aponta o erro com a mensagem que o sistema deu."),),
}
# D122: the count of each variation over the whole window (`new_behavior_variation`, slice window), in the order of the
# original (only for the visible new behavior) and of the variations in VARIATIONS. (sampled occurrences, people in a
# band), or None in the protected cell: in "falha-anterior", the two variations with few people are hidden together, and
# the original stays visible. They add up to `sampled_occurrences`
VARIATION_COUNTS = {
    "alternativas": ((26, "10-19"), (8, "5-9")),
    "falha-anterior": ((17, "5-9"), None, None),
    "descreve": ((16, "10-19"), (11, "5-9")),
    "aponta": ((15, "10-19"),),
}
EXCERPTS = {  # the verdict as person_behavior_observation stores it: practiced or missed
    "person-describes-the-request": (("practiced", None, "Quero o resumo do mês por região, em tabela, como o exemplo que "
                                  "colei abaixo, sem os dados de [person-1].",
                                  "A pessoa diz o resultado esperado e dá um exemplo do formato."),
                                 ("missed", "failure-modes:1", "faz o relatório aí",
                                  "O pedido não diz o que entra no relatório nem o formato.")),
    "person-guides-the-fix": (("practiced", None, "A margem está errada porque usou o preço de tabela; use o preço "
                                   "com desconto da aba de vendas.", "Diz o que está errado e por quê."),
                                  ("missed", "failure-modes:1", "tá errado, refaz",
                                   "Pede de novo sem dizer o que corrigir.")),
    "person-splits-and-tracks-delegated-work": (("practiced", None, "Primeiro só monte a lista. Eu confiro e depois você "
                                              "calcula o resto.", "Divide o trabalho e põe um ponto de conferência."),
                                             ("missed", "failure-modes:2", "faz tudo de uma vez e me manda "
                                              "pronto", "Delegou tudo sem etapa nem conferência.")),
    "person-protects-sensitive-data": (("practiced", None, "Troquei o nome do cliente e os valores por marcadores antes "
                                      "de colar.", "Tirou o dado sensível antes de mandar."),
                                     ("missed", "failure-modes:1", "Segue a planilha completa do cliente, com "
                                      "o documento [document].", "Colou o dado sensível sem necessidade.")),
    "person-points-out-the-error": (("practiced", None, "Na linha 12 o total não bate com a soma das parcelas.",
                              "Mostra onde está o erro."),
                             ("missed", "failure-modes:1", "não funcionou",
                              "Diz que deu errado sem dizer onde.")),
    "person-checks-before-using": (("practiced", None, "Conferi os três totais com o sistema de origem antes de "
                                      "mandar; bateram.", "Conferiu os números com a fonte antes de usar."),
                                     ("missed", "failure-modes:1", "ok, vou mandar assim para a diretoria",
                                      "Usou o resultado sem conferir.")),
    "person-tests-before-reuse": (("practiced", None, "Testa com o fechamento do mês passado, que eu já sei o "
                                       "resultado.", "Testou com um caso de resultado conhecido."),
                                      ("missed", "failure-modes:1", "pode publicar para o time",
                                       "Mandou reusar sem testar antes.")),
    "person-asks-why-to-learn": (("practiced", None, "Por que você sugeriu agrupar por trimestre e "
                                                   "não por mês?", "Pediu o porquê da sugestão."),
                                                  ("missed", "failure-modes:1", "tá, pode ser assim",
                                                   "Aceitou sem entender, e depois disse que queria entender.")),
    "person-reviews-before-ai-acts": (("practiced", None, "Me mostra o plano das mudanças antes de alterar a planilha.",
                                        "Pediu o plano antes de a IA agir."),
                                       ("missed", "failure-modes:1", "pode alterar direto a planilha "
                                        "compartilhada", "Mandou agir sem ver o plano.")),
}
SHADOW_EXCERPTS = {
    "alternativas": (("Me dá duas ou três formas de fazer antes de eu escolher.",
                      "Pede opções antes de decidir, em vez de aceitar a primeira."),
                     ("Antes de seguir, quais seriam as alternativas?", "Mesma intenção: comparar caminhos.")),
    "falha-anterior": (("Da última vez saiu assim (colei o resultado errado); evita isso.",
                        "Usa o erro anterior como exemplo do que evitar."),),
    "escopo": (("Só mexe na aba do meu time, as outras não são minhas.", "Limita o que a IA pode alterar."),),
    "tom": (("Ajusta o tom, isso vai para [person-2].", "Pede revisão de tom antes de mandar para fora."),),
}


def _pct(num: int, den: int) -> int:
    return (200 * num + den) // (2 * den)


def _discovery() -> tuple[list[dict], list[dict]]:
    """(new_behavior, new_behavior_variation in the window slice)."""
    new_behaviors, variations = [], []
    for (key, published_as, title, desc, side, status, related, sampled, signal, people, teams, start) in PATTERNS:
        last_month = MONTHS[-1].replace(day=1).isoformat()
        rows = []
        if published_as == "visible":  # the original: only the visible new behavior has it (not the catalog variation)
            rows.append({"variation_id": _gid(key), "relation": "original", "title": title, "description": desc,
                         "side": side, "risk_type": "none", "first_month": None, "fit_reason": None})
        for n, (relation, v_title, v_desc, v_side, fit_reason) in enumerate(VARIATIONS.get(key, ())):
            rows.append({"variation_id": _gid(key + str(n), "v-"), "relation": relation, "title": v_title,
                         "description": v_desc, "side": v_side, "risk_type": "none",
                         "first_month": MONTHS[start + 1 + n].replace(day=1).isoformat(), "fit_reason": fit_reason})
        # without a count, the new behavior has no variation in the demo (nor a row for the original)
        assert (key in VARIATION_COUNTS) == (key in VARIATIONS), key
        if key in VARIATION_COUNTS:
            assert len(rows) == len(VARIATION_COUNTS[key]), key
            assert sum(c[0] for c in VARIATION_COUNTS[key] if c) <= sampled, key
        for v, count in zip(rows, VARIATION_COUNTS.get(key, ())):
            variations.append(dict(v, new_behavior_id=_gid(key), slice="window", month=last_month,
                                   discovery_version=None,
                                   sampled_occurrences=count[0] if count else None,
                                   pct_of_new_behavior=_pct(count[0], sampled) if count else None,
                                   distinct_people=count[1] if count else None, suppressed=count is None,
                                   suppression_reason=None if count else "protection"))
        good = sampled if side == "good" else sampled // 2
        new_behaviors.append({"new_behavior_id": _gid(key), "published_as": published_as, "title": title,
                              "description": desc, "side": side, "status": status, "catalog_behavior": related,
                              "risk_type": "none", "risk_level": "low", "sampled_occurrences": sampled,
                              "signal_occurrences": signal, "good_occurrences": good,
                              "risky_occurrences": sampled - good,
                              "distinct_people": people, "distinct_teams": teams,
                              "first_month": MONTHS[start].replace(day=1).isoformat(),
                              "since_month": None, "last_month": last_month})
    new_behaviors.append({"new_behavior_id": _gid("alerta"), "published_as": "alert",
                          "title": "Cola uma credencial na conversa para a IA testar um acesso",
                          "description": "Põe a chave de acesso no texto do pedido.", "side": None, "status": None,
                          "catalog_behavior": None, "risk_type": "credential", "risk_level": "critical",
                          "sampled_occurrences": None, "signal_occurrences": None, "good_occurrences": None,
                          "risky_occurrences": None, "distinct_people": None,
                          "distinct_teams": None, "first_month": None,
                          "since_month": MONTHS[8].replace(day=1).isoformat(), "last_month": None})
    return new_behaviors, variations


def _agreement(cat: list[dict]) -> list[dict]:
    """The demo's human audit (`judge_audit`): the month before the last, every measured behavior, by hash; one
    behavior with fewer items than K, with no rate."""
    month = MONTHS[-2].isoformat()
    behaviors = sorted({l["behavior"] for l in cat})
    rows = []
    for b in behaviors:
        items = 2 if b == "person-reuses-what-repeats" else 4 + int(_luck("audit-items", b) * 4)
        wrong = 0 if items < K else int(_luck("audit-wrong", b) * 2)
        cols = {c: 0 for c in ("judge_practiced_human_missed", "judge_practiced_human_na",
                               "judge_missed_human_practiced", "judge_missed_human_na",
                               "judge_na_human_practiced", "judge_na_human_missed")}
        if wrong:
            cols[sorted(cols)[int(_luck("audit-kind", b) * 6)]] = wrong
        rows.append({"month": month, "behavior": b, "items_audited": items, "agreements": items - wrong,
                     "agreement_pct": None if items < K else _pct(items - wrong, items), **cols,
                     "suppression_reason": "few_items" if items < K else None})
    return rows


# the demo's enablement actions: (team, item type, item, months index of the action, day, description)
ACTIONS = (("fictitious-team-1", "behavior", "person-checks-before-using", 6, 12,
            "Oficina de conferência dos números antes de enviar"),
           ("fictitious-team-3", "behavior", "person-protects-sensitive-data", 7, 3,
            "Guia rápido de dados sensíveis na conversa"),
           ("fictitious-team-2", "dimension", "verify", 11, 5, "Sessão sobre testar antes de reusar"))


def _action_effect(practice: list[dict]) -> list[dict]:
    """The demo's `enablement_action_effect`: one measured action, one with a protected cell (too little to conclude)
    and one whose month after has not ended (waiting). The frequencies are those of the demo's practice rows."""
    frequency = {(l["group_code"], l["item_type"], l["item"], l["month"]):
                 None if l["suppressed"] else l["practice_frequency"] for l in practice}
    rows = []
    for team, item_type, item, i, day, desc in ACTIONS:
        before, after = MONTHS[i - 1].isoformat(), MONTHS[i + 1].isoformat() if i + 1 < len(MONTHS) else None
        row = {"group_code": team, "item_type": item_type, "item": item,
               "action_date": MONTHS[i].replace(day=day).isoformat(), "description": desc, "month_before": before,
               "month_after": after or _month_end(MONTHS[i].year, MONTHS[i].month + 1).isoformat(),
               **{c: None for c in ("team_frequency_before", "team_frequency_after", "company_frequency_before",
                                    "company_frequency_after", "team_change", "company_change", "effect")},
               "status": "waiting"}
        if after:
            four = [frequency[(g, item_type, item, m)] for m in (before, after) for g in (team, "company")]
            if None in four:
                row["status"] = "too_little_to_conclude"
            else:
                tb, cb, ta, ca = four
                row.update(team_frequency_before=tb, team_frequency_after=ta, company_frequency_before=cb,
                           company_frequency_after=ca, team_change=ta - tb, company_change=ca - cb, effect=(ta - tb) - (ca - cb),
                           status="measured")
        rows.append(row)
    return rows


def _project(rows: list[dict], columns: list[str], renames: dict | None = None) -> dict:
    """{columns, rows}: each row as a list, in the order of the query's output columns."""
    renames = renames or {}
    return {"columns": columns, "rows": [[l[renames.get(c, c)] for c in columns] for l in rows]}


def demo_data() -> dict:
    """The fictitious data, in the output format of each query (the columns are those of its SELECT)."""
    output = {c["id"]: output_columns(c["sql"]) for c in read_queries()}
    cat = _catalog()
    practice, cov, cost = _practice(cat), _coverage(), _cost()
    new_behaviors, variations = _discovery()
    cov_by = {(l["group_type"], l["group_code"], l["month"]): l for l in cov}
    behavior_rows = [l for l in practice if l["item_type"] == "behavior"]
    areas = []
    for l in practice:
        if l["item_type"] != "dimension":
            continue
        c = cov_by[(l["group_type"], l["group_code"], l["month"])]
        areas.append(dict(l, people_observed=c["people_observed"], judged_coverage=c["judged_coverage"],
                          coverage_suppressed=c["suppressed"]))
    excerpts = [{"behavior": b, "verdict": v, "clause_id": cl, "evidence": ev, "rationale": ju}
                for b, ts in sorted(EXCERPTS.items()) for v, cl, ev, ju in ts]
    shadow_excerpts = [{"new_behavior_id": _gid(key), "reason": "sample", "evidence": ev, "rationale": ju}
                       for key, ts in sorted(SHADOW_EXCERPTS.items()) for ev, ju in ts]
    tables = {
        "00_months": ([l for l in cov if l["group_code"] == "company"], {}),
        "00_catalog": (cat, {}),
        "01_cost": (cost, {}),
        "02_areas": (areas, {"dimension": "item"}),
        "03_ranking": (behavior_rows, {"behavior": "item"}),
        "04_map": (practice, {}),
        "05_insights": (behavior_rows, {"behavior": "item"}),
        "06_shadow": (new_behaviors, {}),
        "07_shadow_variations": ([v for v in variations if v["relation"] != "original"], {}),
        "07b_shadow_variation_counts": (variations, {}),
        "08_behavior_detail": (behavior_rows, {"behavior": "item"}),
        "10_behavior_excerpts": (excerpts, {}),
        "11_shadow_excerpts": (shadow_excerpts, {}),
        "12_agreement": (_agreement(cat), {}),
        "13_action_effect": (_action_effect(practice), {}),
    }
    queries = {cid: _project(tables[cid][0], output[cid], tables[cid][1]) for cid in output}
    # so the block does not double in size: a query whose columns fit within another's, over the same rows, comes
    # as {columns, from} and the dashboard projects it from the other one
    for cid in ("03_ranking", "05_insights"):
        if set(output[cid]) <= set(output["08_behavior_detail"]):
            queries[cid] = {"columns": output[cid], "from": "08_behavior_detail"}
    return {"demo": True, "team_names": TEAM_NAMES, "queries": queries}


# ------------------------------------------------------------------------------------------------ the HTML

def _json_in_html(obj) -> str:
    """Compact JSON, with `</` escaped so it does not close the block."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True).replace("</", "<\\/")


def blocks(language: str = "pt") -> dict:
    return {"texts": _json_in_html(texts(language)["dashboard"]), "data": _json_in_html(demo_data())}


def read_block(html: str, name: str) -> str:
    start = html.index(_BLOCK.format(name)) + len(_BLOCK.format(name))
    return html[start:html.index("</script>", start)]


def embed(html: str, new_blocks: dict) -> str:
    for name, content in new_blocks.items():
        opening = _BLOCK.format(name)
        if html.count(opening) != 1:
            raise ValueError(f"the HTML must have one {name} block, and only one")
        start = html.index(opening) + len(opening)
        end = html.index("</script>", start)
        html = html[:start] + content + html[end:]
    return html


def _read_html() -> str:
    return HTML.read_bytes().decode("utf-8").replace("\r\n", "\n")


def _ready_queries(catalog: str, schema: str, output: Path, dialect: dict | None, language: str) -> int:
    man, tx = manifest(), texts(language)["dashboard_queries"]
    output.mkdir(parents=True, exist_ok=True)
    items = []
    for c in read_queries():
        sql = render(c["sql"], catalog, schema, dialect)
        (output / f"{c['id']}.sql").write_bytes(sql.encode("utf-8"))
        items.append({"id": c["id"], "title": tx[c["id"]]["title"], "description": tx[c["id"]]["description"],
                      "access": c["access"], "sql": sql,
                      "filters": {p: {"type": man["parameters"][p]["type"],
                                      "pattern": man["parameters"][p]["pattern"]}
                                  for p in c["parameters"]}})
    (output / "queries-to-certify.json").write_bytes(
        (json.dumps(items, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    return len(items)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Builds the c1 dashboard and the data assistant's queries.")
    p.add_argument("command", choices=("html", "verify", "queries"))
    p.add_argument("--language", default="pt")
    p.add_argument("--catalog")
    p.add_argument("--schema")
    p.add_argument("--output")
    p.add_argument("--dialect")
    a = p.parse_args(argv)
    if a.command == "queries":
        if not (a.catalog and a.schema and a.output):
            print("queries: --catalog, --schema and --output are missing", file=sys.stderr)
            return 2
        dialect = json.loads(Path(a.dialect).read_bytes().decode("utf-8")) if a.dialect else None
        try:
            n = _ready_queries(a.catalog, a.schema, Path(a.output), dialect, a.language)
        except ValueError as e:
            print(f"queries: {e}", file=sys.stderr)
            return 2
        print(f"{n} queries written")
        return 0
    html = _read_html()
    new_html = embed(html, blocks(a.language))
    if a.command == "verify":
        if new_html != html:
            print("the HTML is out of date: run `python -I dashboard/build.py html`", file=sys.stderr)
            return 1
        return 0
    HTML.write_bytes(new_html.encode("utf-8"))
    print("dashboard/c1-behaviors.html updated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
