"""M26, frente 3c: o painel de capacitação (`training_dashboard.py` e `assets/training-dashboard.html`), no modelo do painel de
andamento (D47): o código calcula, a página não. A página sem rede e sem `innerHTML`, com PT e EN; a faixa em toda
vista; os times em ordem alfabética, sem ranking; o behavior em calibração sem número; nenhuma métrica de vaidade
(painel §5); a V4 nas três faixas, com a frase dos níveis 3 e 4; nada de pessoa; o bloco trocado uma vez; o relatório
mensal com o rodapé. Dados inventados; nada de rede nem de relógio."""

from __future__ import annotations

import copy
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "platform" / "people"
sys.path.insert(0, str(PESSOAS))

import aggregates as agregados  # noqa: E402
import catalog as catalogo  # noqa: E402
import training_dashboard as painel  # noqa: E402
import people_tables as tp  # noqa: E402
import texts as textos  # noqa: E402
from sources import synthetic as sintetico  # noqa: E402

AGORA = "2026-12-01T06:00:00Z"
MES = "2026-11"
HEX64 = re.compile(r"[0-9a-f]{64}")
CAT = catalogo.load()
CAT_MEDIDO = copy.deepcopy(CAT)
for _c in CAT_MEDIDO:
    _c["status"] = "measured"
# painel §5: o que mede volume, acesso ou esforço não aparece como dado do painel
VAIDADES = ("conversas", "mensagens", "tokens", "licenca", "ativos", "usa_ia", "ocorrencias", "skills",
            "plugins", "projetos_criados", "horas", "minutos", "conclusao", "participantes", "satisfacao",
            "fluencia", "ranking", "posicao", "indice", "maturidade", "receita", "score")


def individuais(semente=7, pessoas=60) -> dict:
    return tp.load_rows(sintetico.generate(semente, pessoas, max_conversations=30), AGORA, CAT_MEDIDO, "synthetic")[0]


def tabelas(cat=CAT_MEDIDO) -> dict:
    return agregados.compute(individuais(), cat, MES, AGORA)


def chaves(x, saida=None) -> set:
    saida = set() if saida is None else saida
    if isinstance(x, dict):
        for k, v in x.items():
            saida.add(k)
            chaves(v, saida)
    elif isinstance(x, list):
        for v in x:
            chaves(v, saida)
    return saida


def vista(d, id_):
    return next(v for v in d["vistas"] if v["id"] == id_)


class APagina(unittest.TestCase):
    MODELO = painel.TEMPLATE.read_text(encoding="utf-8")

    def test_sem_rede(self):
        for proibido in ("fetch(", "XMLHttpRequest", "import(", "WebSocket", "sendBeacon", "EventSource", "@import"):
            self.assertNotIn(proibido, self.MODELO)
        self.assertIsNone(re.search(r"""(src|href)\s*=\s*["']?\s*(https?:)?//""", self.MODELO))
        self.assertIsNone(re.search(r"url\(", self.MODELO))

    def test_sem_html_montado_de_texto(self):
        for proibido in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
            self.assertNotIn(proibido, self.MODELO)
        self.assertIn("textContent", self.MODELO)
        self.assertIn("createElement", self.MODELO)

    def test_pt_e_en(self):
        self.assertIn('data-idioma="pt"', self.MODELO)
        self.assertIn('data-idioma="en"', self.MODELO)

    def test_um_bloco_so_e_tokens_com_tema_escuro(self):
        self.assertEqual(len(painel.BLOCK.findall(self.MODELO)), 1)
        self.assertIn(":root", self.MODELO)
        self.assertIn("prefers-color-scheme: dark", self.MODELO)

    def test_a_pagina_nao_calcula(self):
        """A página só lê o bloco e monta: nada de conta, ordenação ou filtro sobre os dados."""
        script = self.MODELO.split('id="bep-painel">{}</script>')[1]
        for proibido in (".sort(", ".filter(", ".reduce(", "Math.", "parseInt", "parseFloat", "toFixed"):
            self.assertNotIn(proibido, script)


class OsTextos(unittest.TestCase):
    """Crítica da fase 7: os nomes das dimensões são os mesmos nos dois painéis e no `CATALOG.md`, e o `training_dashboard.py` não
    tem texto de saída solto (vem do `texts/pt.json`, `training_dashboard.*`)."""

    def test_as_dimensoes_com_o_nome_dos_dois_paineis(self):
        sec = textos.section("dashboard")
        cat = (PESSOAS / "catalog" / "CATALOG.md").read_text(encoding="utf-8")
        for d, nome in painel.DIMENSION.items():
            self.assertEqual(nome["pt"], sec[f"dim_{d}"])
            self.assertIn(f"| **{d.capitalize()}** | {nome['en']} |", cat)  # estágio 4: o CATALOG.md em inglês
        self.assertEqual(painel.DIMENSION["describe"]["pt"], "Pedir bem")
        for antigo in ("Descrever", "Verificar", "Responder"):
            self.assertNotIn(antigo, json.dumps(painel.DIMENSION, ensure_ascii=False))

    def test_nenhum_texto_solto_no_codigo(self):
        """O `L(pt, en)` só leva dado ou nome da configuração, nunca uma frase literal (o `T` lê o `textos`)."""
        fonte = (PESSOAS / "training_dashboard.py").read_text(encoding="utf-8")
        literais = re.findall(r"""\bL\(\s*f?["']""", fonte)
        self.assertEqual(literais, [], "texto de saída solto no training_dashboard.py: use T(<chave>) e o texts/pt.json")
        chaves = set(re.findall(r"""\bT\(\s*f?["']([\w.]+)""", fonte))
        self.assertTrue(chaves)
        pt = textos.load("pt")
        for c in chaves:
            if "{" not in c and not c.endswith("."):
                self.assertIn("training_dashboard." + c, pt)


class OsDados(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.agg = tabelas()
        cls.d = painel.build(cls.agg, CAT_MEDIDO, {}, MES)

    def test_esquema_e_seis_vistas(self):
        self.assertEqual(self.d["esquema"], "painel-capacitacao/1")
        self.assertEqual([v["id"] for v in self.d["vistas"]], ["v1", "v2", "v3", "v4", "v5", "v6"])
        self.assertEqual(len(self.d["topo"]), 3)

    def test_a_faixa_em_toda_vista_nas_duas_linguas(self):
        for f in [self.d["faixa"]] + [v["faixa"] for v in self.d["vistas"]]:
            self.assertIn("Não é proficiência testada nem valor de negócio", f["pt"])
            self.assertIn("capacitar, nunca para avaliar", f["pt"])
            self.assertEqual(f["en"], textos.text("training_dashboard.band", "en"))  # o en vem do en.json
        self.assertIn("vista(v)", APagina.MODELO)
        self.assertIn("t(v.faixa)", APagina.MODELO)

    def test_tudo_nas_duas_linguas(self):
        def textos(x):
            if isinstance(x, dict) and set(x) == {"pt", "en"}:
                yield x
            elif isinstance(x, dict):
                for v in x.values():
                    yield from textos(v)
            elif isinstance(x, list):
                for v in x:
                    yield from textos(v)
        todos = list(textos(self.d))
        self.assertTrue(todos)
        for t in todos:
            self.assertTrue(t["pt"] and t["en"], t)

    def test_times_em_ordem_alfabetica_sem_ranking(self):
        for id_ in ("v1", "v2", "v4"):
            rotulos = [l["rotulo"]["pt"] for l in vista(self.d, id_)["linhas"]]
            self.assertEqual(rotulos[0], "Empresa")
            self.assertEqual(rotulos[-1], "Outros times")
            self.assertEqual(rotulos[1:-1], sorted(rotulos[1:-1]))
        self.assertEqual([l["rotulo"]["pt"] for l in vista(self.d, "v5")["linhas"]][-1], "Outros times")

    def test_a_cor_vai_sobre_a_pratica(self):
        for l in vista(self.d, "v2")["linhas"]:
            for c in l["celulas"]:
                self.assertIn(c["intensidade"], (None, 0, 1, 2, 3, 4))
        for id_ in ("v1", "v4", "v5", "v6"):
            for l in vista(self.d, id_)["linhas"]:
                self.assertTrue(all(c["intensidade"] is None for c in l["celulas"]), id_)

    def test_sem_vaidade(self):
        for k in chaves(self.d):
            for v in VAIDADES:
                self.assertNotIn(v, k.lower(), k)

    def test_nada_de_pessoa(self):
        texto = json.dumps(self.d, ensure_ascii=False)
        self.assertIsNone(HEX64.search(texto))
        self.assertEqual({"pessoa_id", "person_id"} & chaves(self.d), set())
        self.assertNotRegex(texto, r"fictitious-(\d|session-)")

    def test_v4_tres_faixas_e_os_niveis_3_e_4(self):
        v4 = vista(self.d, "v4")
        self.assertEqual([c["pt"] for c in v4["colunas"][:3]], ["Nível 1", "2 ou mais", "Sem evidência"])
        self.assertIn("O catálogo de hoje não alcança os níveis 3 e 4", " ".join(n["pt"] for n in v4["notas"]))
        self.assertIn(painel.NO_3_AND_4, v4["notas"])
        for l in v4["linhas"]:
            self.assertEqual(len(l["celulas"]), 4)

    def test_topo_forte_e_fraco(self):
        self.assertIn("A empresa é mais forte em", self.d["topo"][0]["pt"])
        self.assertIn("de cada 10", self.d["topo"][0]["pt"])

    def test_sem_lista_de_programa_nao_ve_trava(self):
        self.assertIn("não vê trava de acesso", self.d["topo"][1]["pt"])

    def test_trava_e_sugestao_pela_configuracao(self):
        config = {"pessoas_no_programa": {"fictitious-team-1": 500, "fictitious-team-2": 16},
                  "frentes_sugeridas": {d: {"pt": f"a oficina de {d}", "en": f"the {d} workshop"}
                                        for d in ("delegate", "describe", "verify", "own")},
                  "times": {"fictitious-team-1": {"pt": "Time Um", "en": "Team One"}}}
        d = painel.build(self.agg, CAT_MEDIDO, config, MES)
        self.assertIn("Em Time Um, a maior trava é acesso", d["topo"][1]["pt"])
        self.assertIn("Team One", d["topo"][1]["en"])  # o nome do time vem na língua de cada lado
        self.assertNotIn("Time Um", d["topo"][1]["en"])
        self.assertRegex(d["topo"][2]["pt"], r"^Sugestão: a oficina de \w+ para .+ \(a lacuna maior em .+\)\.$")
        self.assertNotRegex(d["topo"][2]["pt"], r"pontos|%|de cada")  # sem número de efeito no topo (crítica C17)
        self.assertIn("acesso", [c["texto"]["pt"] for l in vista(d, "v5")["linhas"] for c in l["celulas"]])

    def test_lacunas(self):
        self.assertEqual(len(self.d["lacunas"]), 2)
        for l in self.d["lacunas"]:
            self.assertIn("de cada 10 praticam", l["pt"])


class Calibracao(unittest.TestCase):
    def test_behavior_em_calibracao_sem_numero(self):
        d = painel.build(tabelas(CAT), CAT, {}, MES)
        for l in vista(d, "v3")["linhas"]:
            textos = [c["texto"]["pt"] for c in l["celulas"]]
            self.assertIn("em calibração", textos)
            self.assertFalse(any("de cada 10" in t or re.search(r"\d+%", t) for t in textos), textos)
        for l in vista(d, "v2")["linhas"]:
            self.assertTrue(all(c["intensidade"] is None for c in l["celulas"]))
        self.assertIn("Ainda não há duas dimensões com número", d["topo"][0]["pt"])
        self.assertIn("O piso de governança não está sendo visto", " ".join(n["pt"] for n in vista(d, "v3")["notas"]))


def celula(recorte, grupo, item, mes, taxa, versao="v1", item_tipo="dimension"):
    return {"recorte": recorte, "grupo": grupo, "item_tipo": item_tipo, "item": item, "mes_ref": mes,
            "versao_catalogo": versao, "pessoas_elegiveis": "10-19", "pessoas_praticam": "5-9",
            "taxa_pessoas": taxa, "suprimida": taxa is None,
            "motivo_supressao": None if taxa is not None else "protection"}


class Tendencia(unittest.TestCase):
    def test_r8(self):
        agora, antes = celula("company", "company", "x", "m", 60), celula("company", "company", "x", "m", 45)
        self.assertEqual(painel.trend(agora, antes), "up")
        self.assertEqual(painel.trend(antes, agora), "down")
        self.assertEqual(painel.trend(agora, {**antes, "taxa_pessoas": 55}), "stable")
        self.assertEqual(painel.trend(agora, None), "few_data")
        self.assertEqual(painel.trend(agora, celula("company", "company", "x", "m", None)), "few_data")
        self.assertEqual(painel.trend(agora, {**antes, "versao_catalogo": "v0"}), "catalog_changed")

    def test_o_mes_misto_nao_tem_tendencia_nem_com_outro_misto(self):
        # auditoria 0.12.2, pessoas-7
        agora, antes = celula("company", "company", "x", "m", 60), celula("company", "company", "x", "m", 45)
        mista = {"versao_catalogo": agregados.MIXED}
        self.assertEqual(painel.trend({**agora, **mista}, {**antes, **mista}), "catalog_changed")
        self.assertEqual(painel.trend({**agora, **mista}, antes), "catalog_changed")
        self.assertEqual(painel.trend(agora, antes), "up")

    def test_a_etiqueta_vem_das_conversas_da_janela(self):
        ind = individuais()
        hoje = CAT_MEDIDO[0]["catalog_version"]
        versoes = lambda i: {l["catalog_version"] for l in agregados.compute(i, CAT_MEDIDO, MES, AGORA)[
            "company_behavior_practice"]}
        self.assertEqual(versoes(ind), {hoje})
        conversas = sorted(ind["judged_conversation"], key=lambda c: str(c["day"]))
        # uma conversa de antes da janela, julgada com outra versão, não muda a etiqueta
        fora = copy.deepcopy(ind)
        fora["judged_conversation"] = [dict(conversas[0], conversation_id="fora", day="2026-01-01",
                                            catalog_version="0" * 12)] + conversas
        self.assertEqual(versoes(fora), {hoje})
        # uma da janela, sim: o mês sai misto
        dentro = copy.deepcopy(ind)
        dentro["judged_conversation"] = [dict(conversas[-1], catalog_version="0" * 12)] + conversas[:-1]
        self.assertEqual(versoes(dentro), {agregados.MIXED})
        # e toda a janela numa versão antiga leva a etiqueta dela, não a de hoje
        antiga = copy.deepcopy(ind)
        antiga["judged_conversation"] = [dict(c, catalog_version="0" * 12) for c in conversas]
        self.assertEqual(versoes(antiga), {"0" * 12})

    def test_v3_le_o_mes_de_3_meses_antes(self):
        agg = tabelas()
        antes = [{**l, "month": "2026-08-31", "practice_rate": max(0, l["practice_rate"] - 20)}
                 for l in agg["company_behavior_practice"] if not l["suppressed"]]
        tabs = {**agg, "company_behavior_practice": agg["company_behavior_practice"] + antes}
        d = painel.build(tabs, CAT_MEDIDO, {}, MES)
        tendencias = {l["celulas"][4]["texto"]["pt"] for l in vista(d, "v3")["linhas"]}
        self.assertIn("subiu", tendencias)


class Frentes(unittest.TestCase):
    """O Δ da frente e o dos times de comparação, calculados no código (V6)."""

    def tabs(self, frentes):
        """As tabelas como o painel as lê, com os nomes em inglês (o `celula` dá os nomes de dentro do painel)."""
        para_fora = {v: k for k, v in painel.DE_VOLTA.items()}
        pratica = [celula("team", "time-a", "verify", "2026-07-31", 40),
                   celula("team", "time-a", "verify", "2026-10-31", 60),
                   celula("team", "time-b", "verify", "2026-07-31", 30),
                   celula("team", "time-b", "verify", "2026-10-31", 35),
                   celula("team", "time-c", "verify", "2026-07-31", None),
                   celula("team", "time-c", "verify", "2026-10-31", 50)]
        linhas = [{"focus_id": f["frente_id"], "team_id": t, "focus_type": "workshop", "target_type": f["alvo_tipo"],
                   "target": f["alvo"], "starts_on": f["inicio"], "ends_on": f["fim"], "status": "done",
                   "origin": None, "written_at": AGORA} for f in frentes for t in f["times"]]
        return {"company_behavior_practice": [{para_fora.get(k, k): v for k, v in l.items()} for l in pratica],
                "company_training_focus": linhas}

    def test_delta_com_comparacao(self):
        f = {"frente_id": "oficina", "alvo_tipo": "dimension", "alvo": "verify", "times": ["time-a"],
             "inicio": "2026-08-15", "fim": "2026-08-31"}
        d = painel.build(self.tabs([f]), CAT, {}, MES)
        l = vista(d, "v6")["linhas"][0]
        self.assertEqual([c["texto"]["pt"] for c in l["celulas"][5:]], ["+20 pontos", "+5 pontos"])
        self.assertIn("Comparação, não prova", vista(d, "v6")["notas"][0]["pt"])

    def test_janela_aberta_e_sem_alvo(self):
        aberta = {"frente_id": "trilha", "alvo_tipo": "dimension", "alvo": "verify", "times": ["time-a"],
                  "inicio": "2026-11-01", "fim": "2026-11-20"}
        sem_alvo = {"frente_id": "acesso", "alvo_tipo": "none", "alvo": None, "times": ["time-b"],
                    "inicio": "2026-08-15", "fim": "2026-08-31"}
        d = painel.build(self.tabs([aberta, sem_alvo]), CAT, {}, MES)
        por_id = {l["rotulo"]["pt"]: [c["texto"]["pt"] for c in l["celulas"]] for l in vista(d, "v6")["linhas"]}
        self.assertEqual(por_id["trilha"][5], "a janela de depois ainda não fechou")
        self.assertEqual(por_id["acesso"][5:], ["—", "—"])


class Gravar(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.pasta, ignore_errors=True)

    def test_bloco_trocado_uma_vez_e_escapado(self):
        d = painel.build(tabelas(), CAT_MEDIDO, {"empresa": "</script><b>x</b>"}, MES)
        destino = painel.write(d, self.pasta / "painel.html")
        html = destino.read_bytes().decode("utf-8")
        self.assertNotIn(b"\r\n", destino.read_bytes())
        self.assertEqual(len(painel.BLOCK.findall(html)), 1)
        self.assertNotIn("</script><b>", html)
        corpo = painel.BLOCK.search(html).group(2)
        lido = json.loads(corpo)
        self.assertEqual(lido["empresa"], "</script><b>x</b>")
        self.assertEqual(lido["mes_ref"], "2026-11-30")

    def test_modelo_com_dois_blocos_falha(self):
        modelo = self.pasta / "modelo.html"
        bloco = '<script type="application/json" id="bep-painel">{}</script>'
        modelo.write_bytes(("<html>" + bloco + bloco + "</html>").encode("utf-8"))
        with self.assertRaises(ValueError):
            painel.page({}, modelo)

    def test_recusa_dentro_de_git(self):
        with self.assertRaises(ValueError):
            painel.write({}, RAIZ / "painel-teste.html")
        self.assertFalse((RAIZ / "painel-teste.html").exists())


class RetornoDaCritica(unittest.TestCase):
    """O retorno da 7a na 3c: o rótulo da V1 e a célula escondida junto com outra."""

    def test_rotulo_da_v1_e_conduzidas_em_razao(self):
        d = painel.build(tabelas(), CAT_MEDIDO, {}, MES)
        v1 = next(v for v in d["vistas"] if v["id"] == "v1")
        rotulos = [c["pt"] for c in v1["colunas"]]
        self.assertIn("Conversas julgadas (das recebidas)", rotulos)
        for l in v1["linhas"]:
            texto = l["celulas"][-1]["texto"]["pt"]
            self.assertTrue(texto == "—" or texto.endswith("%"), texto)

    def test_celula_protegida_nao_diz_quantas(self):
        """S1-d: toda célula escondida por proteção diz só que está protegida, sem "menos de 5"."""
        c = painel._practice_cell({"motivo_supressao": "protection", "suprimida": True})
        self.assertEqual(c["texto"], painel.PROTECTED)
        self.assertNotIn("5", c["texto"]["pt"] + c["texto"]["en"])
        self.assertEqual(painel._people(None), painel.PROTECTED)


class RelatorioMensal(unittest.TestCase):
    def test_frases_lacunas_e_rodape(self):
        d = painel.build(tabelas(), CAT_MEDIDO, {}, MES)
        md = painel.monthly_report(d)
        for frase in d["topo"]:
            self.assertIn(frase["pt"], md)
        self.assertIn("## As duas maiores lacunas", md)
        # V-2 da 7a na 3c: a lista não vira ranking de times
        self.assertIn("Não compara times; mostra onde a capacitação ajuda mais.", md)
        self.assertTrue(md.rstrip().endswith("O relatório nunca cita pessoas e não serve para avaliação de "
                                             "desempenho. Mostra onde a empresa precisa de apoio."))
        self.assertIsNone(HEX64.search(md))


if __name__ == "__main__":
    unittest.main()
