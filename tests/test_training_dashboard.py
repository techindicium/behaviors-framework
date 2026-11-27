"""M26, front 3c: the training dashboard (`training_dashboard.py` and `assets/training-dashboard.html`), on the model
of the progress dashboard (D47): the code computes, the page does not. The page without network and without
`innerHTML`, with PT and EN; the band on every view; teams in alphabetical order, no ranking; the calibrating behavior
without a number; no vanity metric (dashboard section 5); V4 in the three bands, with the sentence about levels 3 and 4;
nothing about a person; the block replaced once; the monthly report with the footer. Made-up data; no network nor
clock."""

from __future__ import annotations

import copy
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE, ROOT
sys.path.insert(0, str(PEOPLE))

import aggregates  # noqa: E402
import catalog  # noqa: E402
import training_dashboard as dashboard  # noqa: E402
import people_tables as tp  # noqa: E402
import texts  # noqa: E402
from sources import synthetic  # noqa: E402

NOW = "2026-12-01T06:00:00Z"
MONTH = "2026-11"
HEX64 = re.compile(r"[0-9a-f]{64}")
CAT = catalog.load()
CAT_MEASURED = copy.deepcopy(CAT)
for _c in CAT_MEASURED:
    _c["status"] = "measured"
# dashboard section 5: what measures volume, access or effort does not appear as dashboard data
VANITY = ("conversas", "mensagens", "tokens", "licenca", "ativos", "usa_ia", "ocorrencias", "skills",
          "plugins", "projetos_criados", "horas", "minutos", "conclusao", "participantes", "satisfacao",
          "fluencia", "ranking", "posicao", "indice", "maturidade", "receita", "score",
          "conversation", "message", "license", "active", "uses_ai", "occurrence", "projects_created", "hours",
          "minutes", "completion", "participant", "satisfaction", "fluency", "position", "index", "maturity",
          "revenue")


def individual(seed=7, people=60) -> dict:
    return tp.load_rows(synthetic.generate(seed, people, max_conversations=30), NOW, CAT_MEASURED, "synthetic")[0]


def tables(cat=CAT_MEASURED) -> dict:
    return aggregates.compute(individual(), cat, MONTH, NOW)


def keys(x, out=None) -> set:
    out = set() if out is None else out
    if isinstance(x, dict):
        for k, v in x.items():
            out.add(k)
            keys(v, out)
    elif isinstance(x, list):
        for v in x:
            keys(v, out)
    return out


def view(d, id_):
    return next(v for v in d["vistas"] if v["id"] == id_)


class ThePage(unittest.TestCase):
    TEMPLATE = dashboard.TEMPLATE.read_text(encoding="utf-8")

    def test_no_network(self):
        for forbidden in ("fetch(", "XMLHttpRequest", "import(", "WebSocket", "sendBeacon", "EventSource", "@import"):
            self.assertNotIn(forbidden, self.TEMPLATE)
        self.assertIsNone(re.search(r"""(src|href)\s*=\s*["']?\s*(https?:)?//""", self.TEMPLATE))
        self.assertIsNone(re.search(r"url\(", self.TEMPLATE))

    def test_no_html_built_from_text(self):
        for forbidden in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
            self.assertNotIn(forbidden, self.TEMPLATE)
        self.assertIn("textContent", self.TEMPLATE)
        self.assertIn("createElement", self.TEMPLATE)

    def test_pt_and_en(self):
        self.assertIn('data-idioma="pt"', self.TEMPLATE)
        self.assertIn('data-idioma="en"', self.TEMPLATE)

    def test_a_single_block_and_tokens_with_dark_theme(self):
        self.assertEqual(len(dashboard.BLOCK.findall(self.TEMPLATE)), 1)
        self.assertIn(":root", self.TEMPLATE)
        self.assertIn("prefers-color-scheme: dark", self.TEMPLATE)

    def test_page_does_not_compute(self):
        """The page only reads the block and builds: no arithmetic, sorting or filtering over the data."""
        script = self.TEMPLATE.split('id="bep-painel">{}</script>')[1]
        for forbidden in (".sort(", ".filter(", ".reduce(", "Math.", "parseInt", "parseFloat", "toFixed"):
            self.assertNotIn(forbidden, script)


class TheTexts(unittest.TestCase):
    """Phase 7 review: the dimension names are the same in both dashboards and in `CATALOG.md`, and
    `training_dashboard.py` has no loose output text (it comes from `texts/pt.json`, `training_dashboard.*`)."""

    def test_dimensions_with_the_name_of_both_dashboards(self):
        sec = texts.section("dashboard")
        cat = (PEOPLE / "catalog" / "CATALOG.md").read_text(encoding="utf-8")
        for d, name in dashboard.DIMENSION.items():
            self.assertEqual(name["pt"], sec[f"dim_{d}"])
            self.assertIn(f"| **{d.capitalize()}** | {name['en']} |", cat)
        self.assertEqual(dashboard.DIMENSION["describe"]["pt"], "Pedir bem")
        for old in ("Descrever", "Verificar", "Responder"):
            self.assertNotIn(old, json.dumps(dashboard.DIMENSION, ensure_ascii=False))

    def test_no_loose_text_in_the_code(self):
        """`L(pt, en)` only carries data or a configuration name, never a literal sentence (`T` reads `texts`)."""
        source = (PEOPLE / "training_dashboard.py").read_text(encoding="utf-8")
        literals = re.findall(r"""\bL\(\s*f?["']""", source)
        self.assertEqual(literals, [], "loose output text in training_dashboard.py: use T(<key>) and texts/pt.json")
        used_keys = set(re.findall(r"""\bT\(\s*f?["']([\w.]+)""", source))
        self.assertTrue(used_keys)
        pt = texts.load("pt")
        for c in used_keys:
            if "{" not in c and not c.endswith("."):
                self.assertIn("training_dashboard." + c, pt)


class TheData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.agg = tables()
        cls.d = dashboard.build(cls.agg, CAT_MEASURED, {}, MONTH)

    def test_schema_and_six_views(self):
        self.assertEqual(self.d["esquema"], "painel-capacitacao/1")
        self.assertEqual([v["id"] for v in self.d["vistas"]], ["v1", "v2", "v3", "v4", "v5", "v6"])
        self.assertEqual(len(self.d["topo"]), 3)

    def test_band_on_every_view_in_both_languages(self):
        for f in [self.d["faixa"]] + [v["faixa"] for v in self.d["vistas"]]:
            self.assertIn("Não é proficiência testada nem valor de negócio", f["pt"])
            self.assertIn("capacitar, nunca para avaliar", f["pt"])
            self.assertEqual(f["en"], texts.text("training_dashboard.band", "en"))  # the en comes from en.json
        self.assertIn("vista(v)", ThePage.TEMPLATE)
        self.assertIn("t(v.faixa)", ThePage.TEMPLATE)

    def test_everything_in_both_languages(self):
        def bilingual(x):
            if isinstance(x, dict) and set(x) == {"pt", "en"}:
                yield x
            elif isinstance(x, dict):
                for v in x.values():
                    yield from bilingual(v)
            elif isinstance(x, list):
                for v in x:
                    yield from bilingual(v)
        everything = list(bilingual(self.d))
        self.assertTrue(everything)
        for t in everything:
            self.assertTrue(t["pt"] and t["en"], t)

    def test_teams_in_alphabetical_order_without_ranking(self):
        for id_ in ("v1", "v2", "v4"):
            labels = [l["rotulo"]["pt"] for l in view(self.d, id_)["linhas"]]
            self.assertEqual(labels[0], "Empresa")
            self.assertEqual(labels[-1], "Outros times")
            self.assertEqual(labels[1:-1], sorted(labels[1:-1]))
        self.assertEqual([l["rotulo"]["pt"] for l in view(self.d, "v5")["linhas"]][-1], "Outros times")

    def test_color_goes_on_practice(self):
        for l in view(self.d, "v2")["linhas"]:
            for c in l["celulas"]:
                self.assertIn(c["intensidade"], (None, 0, 1, 2, 3, 4))
        for id_ in ("v1", "v4", "v5", "v6"):
            for l in view(self.d, id_)["linhas"]:
                self.assertTrue(all(c["intensidade"] is None for c in l["celulas"]), id_)

    def test_no_vanity(self):
        for k in keys(self.d):
            for v in VANITY:
                self.assertNotIn(v, k.lower(), k)

    def test_nothing_about_a_person(self):
        text = json.dumps(self.d, ensure_ascii=False)
        self.assertIsNone(HEX64.search(text))
        self.assertEqual({"pessoa_id", "person_id"} & keys(self.d), set())
        self.assertNotRegex(text, r"fictitious-(\d|session-)")

    def test_v4_three_bands_and_levels_3_and_4(self):
        v4 = view(self.d, "v4")
        self.assertEqual([c["pt"] for c in v4["colunas"][:3]], ["Nível 1", "2 ou mais", "Sem evidência"])
        self.assertIn("O catálogo de hoje não alcança os níveis 3 e 4", " ".join(n["pt"] for n in v4["notas"]))
        self.assertIn(dashboard.NO_3_AND_4, v4["notas"])
        for l in v4["linhas"]:
            self.assertEqual(len(l["celulas"]), 4)

    def test_top_strong_and_weak(self):
        self.assertIn("A empresa é mais forte em", self.d["topo"][0]["pt"])
        self.assertIn("de cada 10", self.d["topo"][0]["pt"])

    def test_without_program_list_sees_no_blocker(self):
        self.assertIn("não vê trava de acesso", self.d["topo"][1]["pt"])

    def test_blocker_and_suggestion_from_the_configuration(self):
        config = {"pessoas_no_programa": {"fictitious-team-1": 500, "fictitious-team-2": 16},
                  "frentes_sugeridas": {d: {"pt": f"a oficina de {d}", "en": f"the {d} workshop"}
                                        for d in ("delegate", "describe", "verify", "own")},
                  "times": {"fictitious-team-1": {"pt": "Time Um", "en": "Team One"}}}
        d = dashboard.build(self.agg, CAT_MEASURED, config, MONTH)
        self.assertIn("Em Time Um, a maior trava é acesso", d["topo"][1]["pt"])
        self.assertIn("Team One", d["topo"][1]["en"])  # the team name comes in each side's language
        self.assertNotIn("Time Um", d["topo"][1]["en"])
        self.assertRegex(d["topo"][2]["pt"], r"^Sugestão: a oficina de \w+ para .+ \(a lacuna maior em .+\)\.$")
        self.assertNotRegex(d["topo"][2]["pt"], r"pontos|%|de cada")  # no effect number at the top (review C17)
        self.assertIn("acesso", [c["texto"]["pt"] for l in view(d, "v5")["linhas"] for c in l["celulas"]])

    def test_gaps(self):
        self.assertEqual(len(self.d["lacunas"]), 2)
        for l in self.d["lacunas"]:
            self.assertIn("de cada 10 praticam", l["pt"])


class Calibration(unittest.TestCase):
    def test_calibrating_behavior_without_a_number(self):
        d = dashboard.build(tables(CAT), CAT, {}, MONTH)
        for l in view(d, "v3")["linhas"]:
            cell_texts = [c["texto"]["pt"] for c in l["celulas"]]
            self.assertIn("em calibração", cell_texts)
            self.assertFalse(any("de cada 10" in t or re.search(r"\d+%", t) for t in cell_texts), cell_texts)
        for l in view(d, "v2")["linhas"]:
            self.assertTrue(all(c["intensidade"] is None for c in l["celulas"]))
        self.assertIn("Ainda não há duas dimensões com número", d["topo"][0]["pt"])
        self.assertIn("O piso de governança não está sendo visto", " ".join(n["pt"] for n in view(d, "v3")["notas"]))


def cell(cut, group, item, month, rate, version="v1", item_type="dimension"):
    return {"recorte": cut, "grupo": group, "item_tipo": item_type, "item": item, "mes_ref": month,
            "versao_catalogo": version, "pessoas_elegiveis": "10-19", "pessoas_praticam": "5-9",
            "taxa_pessoas": rate, "suprimida": rate is None,
            "motivo_supressao": None if rate is not None else "protection"}


class Trend(unittest.TestCase):
    def test_r8(self):
        now, before = cell("company", "company", "x", "m", 60), cell("company", "company", "x", "m", 45)
        self.assertEqual(dashboard.trend(now, before), "up")
        self.assertEqual(dashboard.trend(before, now), "down")
        self.assertEqual(dashboard.trend(now, {**before, "taxa_pessoas": 55}), "stable")
        self.assertEqual(dashboard.trend(now, None), "few_data")
        self.assertEqual(dashboard.trend(now, cell("company", "company", "x", "m", None)), "few_data")
        self.assertEqual(dashboard.trend(now, {**before, "versao_catalogo": "v0"}), "catalog_changed")

    def test_mixed_month_has_no_trend_not_even_with_another_mixed(self):
        # audit 0.12.2, people-7
        now, before = cell("company", "company", "x", "m", 60), cell("company", "company", "x", "m", 45)
        mixed = {"versao_catalogo": aggregates.MIXED}
        self.assertEqual(dashboard.trend({**now, **mixed}, {**before, **mixed}), "catalog_changed")
        self.assertEqual(dashboard.trend({**now, **mixed}, before), "catalog_changed")
        self.assertEqual(dashboard.trend(now, before), "up")

    def test_label_comes_from_the_window_s_conversations(self):
        ind = individual()
        today = CAT_MEASURED[0]["catalog_version"]
        versions = lambda i: {l["catalog_version"] for l in aggregates.compute(i, CAT_MEASURED, MONTH, NOW)[
            "company_behavior_practice"]}
        self.assertEqual(versions(ind), {today})
        conversations = sorted(ind["judged_conversation"], key=lambda c: str(c["day"]))
        # a conversation from before the window, judged with another version, does not change the label
        outside = copy.deepcopy(ind)
        outside["judged_conversation"] = [dict(conversations[0], conversation_id="fora", day="2026-01-01",
                                               catalog_version="0" * 12)] + conversations
        self.assertEqual(versions(outside), {today})
        # one in the window does: the month comes out mixed
        inside = copy.deepcopy(ind)
        inside["judged_conversation"] = [dict(conversations[-1], catalog_version="0" * 12)] + conversations[:-1]
        self.assertEqual(versions(inside), {aggregates.MIXED})
        # and the whole window in an old version carries its label, not today's
        old = copy.deepcopy(ind)
        old["judged_conversation"] = [dict(c, catalog_version="0" * 12) for c in conversations]
        self.assertEqual(versions(old), {"0" * 12})

    def test_v3_reads_the_month_3_months_before(self):
        agg = tables()
        before = [{**l, "month": "2026-08-31", "practice_rate": max(0, l["practice_rate"] - 20)}
                  for l in agg["company_behavior_practice"] if not l["suppressed"]]
        tabs = {**agg, "company_behavior_practice": agg["company_behavior_practice"] + before}
        d = dashboard.build(tabs, CAT_MEASURED, {}, MONTH)
        trends = {l["celulas"][4]["texto"]["pt"] for l in view(d, "v3")["linhas"]}
        self.assertIn("subiu", trends)


class TrainingFocus(unittest.TestCase):
    """The delta of the focus and that of the comparison teams, computed in the code (V6)."""

    def tabs(self, foci):
        """The tables as the dashboard reads them, with the table column names (`cell` gives the dashboard's internal
        names)."""
        outward = {v: k for k, v in dashboard.DE_VOLTA.items()}
        practice = [cell("team", "time-a", "verify", "2026-07-31", 40),
                    cell("team", "time-a", "verify", "2026-10-31", 60),
                    cell("team", "time-b", "verify", "2026-07-31", 30),
                    cell("team", "time-b", "verify", "2026-10-31", 35),
                    cell("team", "time-c", "verify", "2026-07-31", None),
                    cell("team", "time-c", "verify", "2026-10-31", 50)]
        rows = [{"focus_id": f["frente_id"], "team_id": t, "focus_type": "workshop", "target_type": f["alvo_tipo"],
                 "target": f["alvo"], "starts_on": f["inicio"], "ends_on": f["fim"], "status": "done",
                 "origin": None, "written_at": NOW} for f in foci for t in f["times"]]
        return {"company_behavior_practice": [{outward.get(k, k): v for k, v in l.items()} for l in practice],
                "company_training_focus": rows}

    def test_delta_with_comparison(self):
        f = {"frente_id": "oficina", "alvo_tipo": "dimension", "alvo": "verify", "times": ["time-a"],
             "inicio": "2026-08-15", "fim": "2026-08-31"}
        d = dashboard.build(self.tabs([f]), CAT, {}, MONTH)
        l = view(d, "v6")["linhas"][0]
        self.assertEqual([c["texto"]["pt"] for c in l["celulas"][5:]], ["+20 pontos", "+5 pontos"])
        self.assertIn("Comparação, não prova", view(d, "v6")["notas"][0]["pt"])

    def test_open_window_and_without_target(self):
        open_ = {"frente_id": "trilha", "alvo_tipo": "dimension", "alvo": "verify", "times": ["time-a"],
                 "inicio": "2026-11-01", "fim": "2026-11-20"}
        no_target = {"frente_id": "acesso", "alvo_tipo": "none", "alvo": None, "times": ["time-b"],
                     "inicio": "2026-08-15", "fim": "2026-08-31"}
        d = dashboard.build(self.tabs([open_, no_target]), CAT, {}, MONTH)
        by_id = {l["rotulo"]["pt"]: [c["texto"]["pt"] for c in l["celulas"]] for l in view(d, "v6")["linhas"]}
        self.assertEqual(by_id["trilha"][5], "a janela de depois ainda não fechou")
        self.assertEqual(by_id["acesso"][5:], ["—", "—"])


class Write(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_block_replaced_once_and_escaped(self):
        d = dashboard.build(tables(), CAT_MEASURED, {"empresa": "</script><b>x</b>"}, MONTH)
        destination = dashboard.write(d, self.folder / "painel.html")
        html = destination.read_bytes().decode("utf-8")
        self.assertNotIn(b"\r\n", destination.read_bytes())
        self.assertEqual(len(dashboard.BLOCK.findall(html)), 1)
        self.assertNotIn("</script><b>", html)
        body = dashboard.BLOCK.search(html).group(2)
        read = json.loads(body)
        self.assertEqual(read["empresa"], "</script><b>x</b>")
        self.assertEqual(read["mes_ref"], "2026-11-30")

    def test_template_with_two_blocks_fails(self):
        template = self.folder / "modelo.html"
        block = '<script type="application/json" id="bep-painel">{}</script>'
        template.write_bytes(("<html>" + block + block + "</html>").encode("utf-8"))
        with self.assertRaises(ValueError):
            dashboard.page({}, template)

    def test_refuses_inside_git(self):
        with self.assertRaises(ValueError):
            dashboard.write({}, ROOT / "painel-teste.html")
        self.assertFalse((ROOT / "painel-teste.html").exists())


class ReviewFeedback(unittest.TestCase):
    """The 7a feedback on 3c: the V1 label and the cell hidden together with another."""

    def test_v1_label_and_guided_as_a_ratio(self):
        d = dashboard.build(tables(), CAT_MEASURED, {}, MONTH)
        v1 = next(v for v in d["vistas"] if v["id"] == "v1")
        labels = [c["pt"] for c in v1["colunas"]]
        self.assertIn("Conversas julgadas (das recebidas)", labels)
        for l in v1["linhas"]:
            text = l["celulas"][-1]["texto"]["pt"]
            self.assertTrue(text == "—" or text.endswith("%"), text)

    def test_protected_cell_does_not_say_how_many(self):
        """S1-d: every cell hidden for protection only says it is protected, without "fewer than 5"."""
        c = dashboard._practice_cell({"motivo_supressao": "protection", "suprimida": True})
        self.assertEqual(c["texto"], dashboard.PROTECTED)
        self.assertNotIn("5", c["texto"]["pt"] + c["texto"]["en"])
        self.assertEqual(dashboard._people(None), dashboard.PROTECTED)


class MonthlyReport(unittest.TestCase):
    def test_sentences_gaps_and_footer(self):
        d = dashboard.build(tables(), CAT_MEASURED, {}, MONTH)
        md = dashboard.monthly_report(d)
        for sentence in d["topo"]:
            self.assertIn(sentence["pt"], md)
        self.assertIn("## As duas maiores lacunas", md)
        # V-2 of 7a on 3c: the list does not become a ranking of teams
        self.assertIn("Não compara times; mostra onde a capacitação ajuda mais.", md)
        self.assertTrue(md.rstrip().endswith("O relatório nunca cita pessoas e não serve para avaliação de "
                                             "desempenho. Mostra onde a empresa precisa de apoio."))
        self.assertIsNone(HEX64.search(md))


if __name__ == "__main__":
    unittest.main()
