"""M26, frente 3c: a guarda de privacidade dos agregados da empresa (`aggregates.py`; painel §2.4). Nenhuma célula com
número tem menos de 5 pessoas elegíveis; `outros_times` fecha a conta; as contagens vão em faixa; `pessoas_no_cadastro`
só na empresa; nenhuma tabela da empresa tem `pessoa_id` nem valor de 64 hexadecimais; o behavior em calibração sem
número; a medida é por pessoa (quem conversa muito não muda o número); o teto de 10; as frentes recusam campo fora da
lista. Tudo sobre dados inventados; nada de rede nem de relógio."""

from __future__ import annotations

import copy
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "platform" / "people"
sys.path.insert(0, str(PESSOAS))

import aggregates as agregados  # noqa: E402
import catalog as catalogo  # noqa: E402
import contract as contrato  # noqa: E402
import job  # noqa: E402
import people_tables as tp  # noqa: E402
from adapters import sqlite  # noqa: E402
from sources import synthetic as sintetico  # noqa: E402

AGORA = "2026-12-01T06:00:00Z"
MES = "2026-11"
SAL = b"sal-de-teste-da-supressao"
HEX64 = re.compile(r"[0-9a-f]{64}")
B = "pessoa-confere-antes-de-usar"


def medido(cat=None) -> list[dict]:
    """O catálogo real com todos `medido` (o de hoje está todo em calibração)."""
    cat = copy.deepcopy(cat or catalogo.load())
    for c in cat:
        c["status"] = "medido"
    return cat


CAT = catalogo.load()
CAT_MEDIDO = medido(CAT)


def calcular(*a, **k):
    """Os agregados com os motivos internos (`menos_de_k_pessoas`, `complementar`), para os testes verem qual regra
    escondeu a célula. O que sai publicado (`protecao`) tem teste próprio (`MotivoPublicado`)."""
    return agregados.compute(*a, internal_reasons=True, **k)


def sinteticas(semente=7, pessoas=60) -> dict:
    dados, recusadas = tp.load_rows(sintetico.generate(semente, pessoas, max_conversations=30), AGORA, CAT_MEDIDO,
                                          "sintetico")
    assert recusadas == []
    return dados


class Montagem:
    """Linhas das tabelas individuais feitas à mão: cada gatilho numa conversa própria, dentro da janela."""

    def __init__(self):
        self.pessoas, self.conversas, self.ocorrencias, self.n = [], [], [], 0

    def pessoa(self, nome: str, time_id: str | None) -> str:
        pid = contrato.person_id(nome, SAL)
        self.pessoas.append({"person_id": pid, "team_id": time_id, "roster_origin": "sintetico",
                             "updated_at": AGORA})
        return pid

    def gatilhos(self, pid: str, praticou: int, oportunidade: int, behavior: str = B, conduzida: bool = False):
        for veredito in ["practiced"] * praticou + ["missed"] * oportunidade:
            self.n += 1
            cid = contrato.conversation_id(f"conversa-{self.n}", SAL)
            dia = (date(2026, 9, 5) + timedelta(days=self.n % 80)).isoformat()
            self.conversas.append({"conversation_id": cid, "person_id": pid, "day": dia, "status": "julgada",
                                   "source_type": "sintetico"})
            dim = next(c["dimension"] for c in CAT if c["name"] == behavior)
            self.ocorrencias.append({"conversation_id": cid, "behavior": behavior, "n": 1, "person_id": pid,
                                     "day": dia, "dimension": dim, "verdict": veredito, "guided": conduzida})

    def tabelas(self) -> dict:
        return {"person": self.pessoas, "judged_conversation": self.conversas, "person_behavior_observation": self.ocorrencias}


def time_de_seis() -> tuple[Montagem, list[str]]:
    """Um time de 6: três praticam B (3 de 3), três não (0 de 3). A taxa é 50."""
    m = Montagem()
    ids = [m.pessoa(f"pessoa-{i}", "time-a") for i in range(6)]
    for i, p in enumerate(ids):
        m.gatilhos(p, 3, 0) if i < 3 else m.gatilhos(p, 0, 3)
    return m, ids


def celula(agg: dict, grupo: str, item: str = B) -> dict:
    return next(l for l in agg["company_behavior_practice"] if l["group_code"] == grupo and l["item"] == item)


class Grupos(unittest.TestCase):
    def pessoas(self, tamanhos: dict) -> list[dict]:
        return [{"person_id": f"{t}-{i}", "team_id": None if t == "sem" else t}
                for t, n in tamanhos.items() for i in range(n)]

    def test_outros_puxa_o_menor_time_visivel(self):
        g = agregados.groups(self.pessoas({"time-a": 7, "time-b": 6, "time-c": 2}))
        self.assertEqual({p for p, x in g.items() if x == agregados.OTHER_TEAMS} >= {"time-b-0", "time-c-0"}, True)
        self.assertEqual(sorted(set(g.values())), ["outros_times", "time-a"])

    def test_no_empate_vai_o_primeiro_pelo_nome(self):
        g = agregados.groups(self.pessoas({"time-b": 6, "time-a": 6, "sem": 1}))
        self.assertEqual(sorted(set(g.values())), ["outros_times", "time-b"])

    def test_outros_fecha_a_conta(self):
        """O total da empresa menos os times visíveis nunca dá de 1 a 4 (R2), em muitos tamanhos."""
        for semente in range(40):
            dados = tp.load_rows(sintetico.generate(semente, 3 + semente % 37), AGORA, CAT, "sintetico")[0]
            g = agregados.groups(dados["person"])
            visiveis = {x for x in g.values() if x != agregados.OTHER_TEAMS}
            resto = len(g) - sum(1 for x in g.values() if x in visiveis)
            with self.subTest(semente=semente):
                self.assertTrue(resto == 0 or resto >= agregados.K or not visiveis, (resto, visiveis))
                for t in visiveis:
                    self.assertGreaterEqual(sum(1 for x in g.values() if x == t), agregados.K)

    def test_sem_time_vai_para_outros(self):
        g = agregados.groups(self.pessoas({"time-a": 5, "sem": 5}))
        self.assertEqual(sum(1 for x in g.values() if x == agregados.OTHER_TEAMS), 5)


class Celulas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.agg = calcular(sinteticas(), CAT_MEDIDO, MES, AGORA)

    def test_nenhuma_celula_com_numero_abaixo_de_k(self):
        for l in self.agg["company_behavior_practice"]:
            if l["suppressed"]:
                self.assertTrue(all(l[c] is None for c in ("eligible_people", "practicing_people", "practice_rate",
                                                           "capped_triggers", "capped_practiced", "guided")))
                # com `motivos_internos`, também os internos; o que sai publicado é o `MotivoPublicado`
                self.assertIn(l["suppression_reason"], agregados.SUPPRESSION_REASONS + agregados.INTERNAL_REASONS)
            else:
                self.assertNotIn(l["eligible_people"], (None, "<5"))
        for l in self.agg["company_level"]:
            self.assertEqual(l["people"] is None, l["suppressed"])
            self.assertNotEqual(l["people"], "<5")
        self.assertTrue(any(not l["suppressed"] for l in self.agg["company_behavior_practice"]))

    def test_tres_pessoas_elegiveis_suprimem(self):
        m, ids = time_de_seis()
        for p in ids[3:]:
            m.ocorrencias = [o for o in m.ocorrencias if o["person_id"] != p]
        c = celula(calcular(m.tabelas(), CAT_MEDIDO, MES, AGORA), "time-a")
        self.assertEqual((c["suppressed"], c["suppression_reason"], c["practice_rate"]), (True, "menos_de_k_pessoas", None))

    def test_faixas_de_contagem(self):
        casos = {0: "<5", 4: "<5", 5: "5-9", 9: "5-9", 10: "10-19", 19: "10-19", 20: "20", 137: "137"}
        self.assertEqual({n: agregados.band(n) for n in casos}, casos)
        for l in self.agg["company_behavior_practice"] + self.agg["company_coverage"] + self.agg["company_level"]:
            for col in ("eligible_people", "practicing_people", "people_in_roster", "people_observed",
                        "people", "reassessed_quarter"):
                v = l.get(col)
                # o "0" só no nível (a faixa vazia fica à vista; decisão da orquestradora na rodada 2)
                zero = v == "0" and col == "people"
                # a dezena (S1-c): só as observadas do grupo com faixa de nível escondida
                dezena = col == "people_observed" and bool(re.fullmatch(r"([2-9]|\d{2,})0-(?:\1)9", v or ""))
                self.assertTrue(v is None or zero or dezena or v in ("<5", "5-9", "10-19")
                                or (v.isdigit() and int(v) >= 20), (col, v))

    def test_pessoas_no_cadastro_so_na_empresa(self):
        for l in self.agg["company_coverage"]:
            if l["group_type"] == agregados.COMPANY:
                self.assertIsNotNone(l["people_in_roster"])
            else:
                self.assertIsNone(l["people_in_roster"])

    def test_a_cobertura_conta_o_k_nas_pessoas_observadas(self):
        """Fase 7: um time com 6 no cadastro e 1 só que conversa publicava as razões das conversas dessa pessoa. O k
        das métricas tiradas das conversas é das observadas: sem 5, saem sem valor, e um parceiro sai junto (a
        empresa é a soma)."""
        m = Montagem()
        a = [m.pessoa(f"a-{i}", "time-a") for i in range(6)]
        b = [m.pessoa(f"b-{i}", "time-b") for i in range(8)]
        c = [m.pessoa(f"c-{i}", "time-c") for i in range(9)]
        m.gatilhos(a[0], 2, 1)
        m.gatilhos(a[0], 1, 0, conduzida=True)
        for p in b + c:
            m.gatilhos(p, 3, 0)
        t = m.tabelas()
        t["judged_conversation"][0]["status"] = "nao_confiavel"
        cob = {l["group_code"]: l for l in calcular(t, CAT_MEDIDO, MES, AGORA)["company_coverage"]}
        metricas = ("judged_coverage", "unreliable", "sources", "guided")
        self.assertEqual([cob["time-a"][x] for x in metricas], [None] * 4)
        self.assertEqual(cob["time-a"]["people_observed"], "<5")
        # o menor visível (time-b, 8 observadas) sai junto; o time-c e a empresa ficam
        self.assertEqual([cob["time-b"][x] for x in metricas], [None] * 4)
        self.assertIsNotNone(cob["time-c"]["judged_coverage"])
        self.assertIsNotNone(cob[agregados.COMPANY]["judged_coverage"])

    def test_sem_pessoa_id_nem_hex64(self):
        for nome in tp.COMPANY:
            self.assertNotIn("person_id", [c for c, _ in tp.TABLES[nome][0]])
        texto = json.dumps(self.agg)
        self.assertIsNone(HEX64.search(texto))
        for linhas in self.agg.values():
            for l in linhas:
                self.assertNotIn("person_id", l)

    def test_colunas_sao_as_das_tabelas(self):
        frentes, _ = agregados.read_focus({"esquema": "frentes/1", "frentes": [FRENTE]}, CAT)
        agg = calcular(sinteticas(3, 20), CAT_MEDIDO, MES, AGORA, frentes, "frentes.json@teste")
        for nome, linhas in agg.items():
            self.assertTrue(linhas, nome)
            for l in linhas:
                self.assertEqual(list(l), [c for c, _ in tp.TABLES[nome][0]], nome)

    def test_conversas_so_como_razao(self):
        """V1: a contagem de conversas é vaidade (§5); a cobertura só tem razões."""
        for nome in tp.COMPANY:
            for c, _ in tp.TABLES[nome][0]:
                self.assertFalse(c.startswith("conversations"), (nome, c))

    def test_calibracao_sem_numero(self):
        agg = calcular(sinteticas(), CAT, MES, AGORA)
        for l in agg["company_behavior_practice"]:
            self.assertEqual((l["suppressed"], l["suppression_reason"], l["practice_rate"]), (True, "em_calibracao", None))
            self.assertEqual(l["measurement_status"], "em_calibracao")

    def test_dimensao_soma_so_os_medidos(self):
        m, _ = time_de_seis()
        cat = copy.deepcopy(CAT)
        dim = next(c["dimension"] for c in cat if c["name"] == B)
        self.assertEqual(celula(calcular(m.tabelas(), cat, MES, AGORA), "time-a", dim)["suppression_reason"],
                         "em_calibracao")
        for c in cat:
            c["status"] = "medido" if c["name"] == B else c["status"]
        d = celula(calcular(m.tabelas(), cat, MES, AGORA), "time-a", dim)
        self.assertEqual((d["measurement_status"], d["practice_rate"]), ("medido", 50))


class Subtracao(unittest.TestCase):
    """S1 da 7a na 3c: a célula escondida de um time não sai pela diferença entre a empresa e os times visíveis. Em
    cada item (e em cada faixa do nível, e no movimento), se a empresa mostra número e algum time está escondido, há
    ao menos dois escondidos, e eles somam 5 pessoas ou mais (10 reavaliadas, no movimento)."""

    def sonda(self) -> Montagem:
        """A sonda da 7a: time-a com 6 pessoas, 3 elegíveis que não praticam; time-b com 22 e time-c com 21, todas
        praticando."""
        m = Montagem()
        for i in range(6):
            p = m.pessoa(f"a-{i}", "time-a")
            if i < 3:
                m.gatilhos(p, 0, 3)
        for t, n in (("time-b", 22), ("time-c", 21)):
            for i in range(n):
                m.gatilhos(m.pessoa(f"{t}-{i}", t), 3, 0)
        return m

    def conferir_pratica(self, individuais: dict, agg: dict) -> int:
        """Confere a regra em cada item; devolve quantos itens tinham time escondido com a empresa visível."""
        g = agregados.groups(individuais["person"])
        gat: dict = {}
        for o in individuais["person_behavior_observation"]:
            if not o.get("guided") and o["verdict"] in ("practiced", "missed"):
                gat[(o["person_id"], o["behavior"])] = gat.get((o["person_id"], o["behavior"]), 0) + 1
        vistos = 0
        for (item_tipo, item), linhas in self.por_item(agg["company_behavior_practice"]).items():
            empresa = next(l for l in linhas if l["group_type"] == agregados.COMPANY)
            escondidos = [l for l in linhas if l["group_type"] == "time" and l["suppressed"]]
            if empresa["suppressed"] or not escondidos or empresa["suppression_reason"] == "em_calibracao":
                continue
            vistos += 1
            bs = [item] if item_tipo == "comportamento" else [c["name"] for c in CAT_MEDIDO if c["dimension"] == item]
            eleg = sum(1 for p, x in g.items() if x in {l["group_code"] for l in escondidos}
                       and sum(gat.get((p, b), 0) for b in bs) >= agregados.MIN_TRIGGERS)
            with self.subTest(item=item):
                self.assertGreaterEqual(len(escondidos), 2)
                self.assertGreaterEqual(eleg, agregados.K)
                for l in escondidos:
                    self.assertTrue(all(l[c] is None for c in ("eligible_people", "practicing_people",
                                                                "practice_rate", "capped_triggers",
                                                                "capped_practiced", "guided")))
        return vistos

    @staticmethod
    def por_item(linhas: list[dict]) -> dict:
        saida: dict = {}
        for l in linhas:
            saida.setdefault((l["item_type"], l["item"]), []).append(l)
        return saida

    def test_a_sonda_da_7a(self):
        m = self.sonda()
        agg = calcular(m.tabelas(), CAT_MEDIDO, MES, AGORA)
        a, b, c = (celula(agg, t) for t in ("time-a", "time-b", "time-c"))
        self.assertEqual(a["suppression_reason"], "menos_de_k_pessoas")
        # o menor time visível sai junto, com o motivo novo; o maior fica
        self.assertEqual((c["suppressed"], c["suppression_reason"]), (True, "complementar"))
        self.assertFalse(b["suppressed"])
        self.assertFalse(celula(agg, agregados.COMPANY)["suppressed"])
        self.assertGreaterEqual(self.conferir_pratica(m.tabelas(), agg), 1)

    def test_sem_visivel_para_esconder_junto_sai_a_empresa(self):
        m = Montagem()
        for i in range(6):
            p = m.pessoa(f"a-{i}", "time-a")
            if i < 3:
                m.gatilhos(p, 3, 0)
        for i in range(8):
            m.gatilhos(m.pessoa(f"b-{i}", "time-b"), 3, 0)
        agg = calcular(m.tabelas(), CAT_MEDIDO, MES, AGORA)
        # time-a escondido (3), time-b sai junto (8): os dois somam 11, e a empresa pode ficar
        self.assertEqual(celula(agg, "time-b")["suppression_reason"], "complementar")
        self.assertFalse(celula(agg, agregados.COMPANY)["suppressed"])
        um = Montagem()
        for i in range(6):
            p = um.pessoa(f"a-{i}", "time-a")
            if i < 3:
                um.gatilhos(p, 3, 0)
        agg = calcular(um.tabelas(), CAT_MEDIDO, MES, AGORA)
        # um time só, escondido: a empresa seria ele mesmo
        self.assertEqual(sorted({l["group_code"] for l in agg["company_behavior_practice"]}), ["empresa", "time-a"])
        self.assertTrue(celula(agg, agregados.COMPANY)["suppressed"])

    def test_nos_sinteticos(self):
        vistos = 0
        for semente in range(12):
            dados = tp.load_rows(sintetico.generate(semente, 25 + 7 * semente, max_conversations=12), AGORA,
                                       CAT_MEDIDO, "sintetico")[0]
            agg = calcular(dados, CAT_MEDIDO, MES, AGORA)
            vistos += self.conferir_pratica(dados, agg)
        self.assertGreater(vistos, 0)

    def test_nivel_e_movimento(self):
        for semente in range(8):
            dados = tp.load_rows(sintetico.generate(semente, 30 + 9 * semente, max_conversations=12), AGORA,
                                       CAT_MEDIDO, "sintetico")[0]
            agg = calcular(dados, CAT_MEDIDO, MES, AGORA)
            g = agregados.groups(dados["person"])
            fim = agregados.month_end(MES)
            agora = agregados._bands(list(g), dados["person_behavior_observation"], dados["judged_conversation"], CAT_MEDIDO,
                                      fim)
            antes = agregados._bands(list(g), dados["person_behavior_observation"], dados["judged_conversation"], CAT_MEDIDO,
                                      agregados.months_before(fim, agregados.TREND_MONTHS))
            nivel = agg["company_level"]
            for f in agregados.LEVEL_BANDS:
                da_faixa = [l for l in nivel if l["level_band"] == f]
                empresa = next(l for l in da_faixa if l["group_type"] == agregados.COMPANY)
                escondidos = {l["group_code"] for l in da_faixa if l["group_type"] == "time" and l["suppressed"]}
                if empresa["suppressed"] or not escondidos:
                    continue
                with self.subTest(semente=semente, faixa=f):
                    self.assertGreaterEqual(len(escondidos), 2)
                    self.assertGreaterEqual(sum(1 for p, x in g.items() if x in escondidos and agora[p] == f),
                                            agregados.K)
            por_grupo = {(l["group_type"], l["group_code"]): l for l in nivel}
            empresa = por_grupo[(agregados.COMPANY, agregados.COMPANY)]
            nulos = {gr for (r, gr), l in por_grupo.items() if r == "time" and l["moved_up_quarter"] is None}
            if empresa["moved_up_quarter"] is not None and nulos:
                reav = sum(1 for p, x in g.items() if x in nulos
                           and agora[p] != "sem_evidencia" and antes[p] != "sem_evidencia")
                with self.subTest(semente=semente, movimento=True):
                    self.assertGreaterEqual(len(nulos), 2)
                    self.assertGreaterEqual(reav, agregados.MIN_REASSESSED)
            # entre as faixas da empresa: nunca uma só escondida
            esc = [l for l in nivel if l["group_type"] == agregados.COMPANY and l["suppressed"]]
            self.assertNotEqual(len(esc), 1)
            def n(gr, f):
                return sum(1 for p, x in g.items() if (gr == agregados.COMPANY or x == gr) and agora[p] == f)

            def tamanho(gr):
                return sum(1 for x in g.values() if gr == agregados.COMPANY or x == gr)

            with self.subTest(semente=semente, cadeia=True):
                self.conferir_cadeia({(l["group_code"], l["level_band"]): l for l in nivel}, n)
                self.auditar({(l["group_code"], l["level_band"]): l for l in nivel}, n, tamanho)

    def test_nivel_e_movimento_montados(self):
        """O caso da 7a no nível, com as faixas fixadas: time-a (6) com 3 no `2_ou_mais`, time-b (22) com 10 e time-c
        (21) com 8; antes, todos no `1`."""
        m = Montagem()
        quantos = {"time-a": (6, 3), "time-b": (22, 10), "time-c": (21, 8)}
        dois = set()
        for t, (n, d) in quantos.items():
            for i in range(n):
                p = m.pessoa(f"{t}-{i}", t)
                if i < d:
                    dois.add(p)
        fim = agregados.month_end(MES)

        def faixas(pessoas, _o, _c, _cat, em):
            return {p: ("2_ou_mais" if p in dois else "1") if em == fim else "1" for p in pessoas}

        with mock.patch.object(agregados, "_bands", faixas):
            agg = calcular(m.tabelas(), CAT_MEDIDO, MES, AGORA)
        nivel = {(l["group_code"], l["level_band"]): l for l in agg["company_level"]}
        self.assertEqual(nivel[("time-a", "2_ou_mais")]["suppression_reason"], "menos_de_k_pessoas")
        # S1-c (rodada 3): o 1 do time-a (3) leva o do time-b (12) na coluna, e o 2 do time-a leva o do time-c (8);
        # depois, a linha de cada um leva a outra faixa com gente. Os três times ficam com o 1 e o 2 escondidos
        for t in ("time-b", "time-c"):
            for f in ("1", "2_ou_mais"):
                self.assertEqual(nivel[(t, f)]["suppression_reason"], "complementar", (t, f))
        self.assertEqual(nivel[("time-b", "sem_evidencia")]["people"], "0")
        # o movimento do time-a (6 reavaliadas) é nulo; o do menor visível (time-c, 21) sai junto
        self.assertIsNone(nivel[("time-a", "1")]["moved_up_quarter"])
        self.assertIsNone(nivel[("time-c", "1")]["moved_up_quarter"])
        self.assertIsNotNone(nivel[("time-b", "1")]["moved_up_quarter"])
        self.assertIsNotNone(nivel[("empresa", "1")]["moved_up_quarter"])
        # a faixa `sem_evidencia` da empresa tem 0 pessoas: fica à vista e não leva outra faixa junto
        self.assertEqual((nivel[("empresa", "sem_evidencia")]["people"],
                          nivel[("empresa", "sem_evidencia")]["suppressed"]), ("0", False))
        self.assertFalse(any(nivel[("empresa", f)]["suppressed"] for f in agregados.LEVEL_BANDS))

    @staticmethod
    def contagem(quantos: dict):
        def n(g, f):
            return sum(q.get(f, 0) for t, q in quantos.items() if g in (t, agregados.COMPANY))
        return n

    @staticmethod
    def calcular_montado(quantos: dict, publicado: bool = False) -> dict:
        """As tabelas com as faixas fixadas: {time: {faixa: pessoas}}; antes e agora iguais; uma conversa por pessoa
        na janela (todos observados: a cobertura dá o total do grupo). `publicado`: com o motivo que sai (S1-d)."""
        m, de = Montagem(), {}
        for t, por_faixa in quantos.items():
            i = 0
            for f, n in por_faixa.items():
                for _ in range(n):
                    p = m.pessoa(f"{t}-{i}", t)
                    de[p] = f
                    m.conversas.append({"conversation_id": contrato.conversation_id(f"c-{t}-{i}", SAL), "person_id": p,
                                        "day": "2026-10-10", "status": "julgada", "source_type": "sintetico"})
                    i += 1

        def faixas(pessoas, _o, _c, _cat, _em):
            return {p: de[p] for p in pessoas}

        with mock.patch.object(agregados, "_bands", faixas):
            if publicado:
                return agregados.compute(m.tabelas(), CAT_MEDIDO, MES, AGORA)
            return calcular(m.tabelas(), CAT_MEDIDO, MES, AGORA)

    def nivel_montado(self, quantos: dict) -> dict:
        agg = self.calcular_montado(quantos)
        return {(l["group_code"], l["level_band"]): l for l in agg["company_level"]}

    def auditar(self, nivel: dict, n, tamanho) -> None:
        """S1-c, a conferência genérica. Sabido: as células à vista e o total de cada grupo (`tamanho(grupo)`: o da
        empresa sai em `pessoas_no_cadastro`, o do time em `pessoas_observadas` quando todos conversaram). As contas
        são as linhas (as faixas de um grupo somam o grupo) e as colunas (os times de uma faixa somam a empresa).
        1. em cada linha e em cada coluna, "total publicado menos os visíveis" dá 0 ou 5 ou mais, e nunca há uma
           única escondida com gente;
        2. resolvendo, até nada mudar, toda conta com uma só incógnita, nenhuma célula de 1 a 4 fica sabida."""
        grupos = sorted({g for g, _ in nivel})
        times = [g for g in grupos if g != agregados.COMPANY]
        contas = [([(g, f) for f in agregados.LEVEL_BANDS], [], tamanho(g)) for g in grupos]
        contas += [([(t, f) for t in times], [(agregados.COMPANY, f)], 0) for f in agregados.LEVEL_BANDS]
        sabido = {k: n(*k) for k, l in nivel.items() if not l["suppressed"]}
        for mais, menos, total in contas:
            if any(k not in sabido for k in menos):
                continue  # o total da coluna (a empresa) está escondido
            escondidas = [k for k in mais if k not in sabido and n(*k) > 0]
            resto = total + sum(sabido[k] for k in menos) - sum(sabido[k] for k in mais if k in sabido)
            with self.subTest(conta=mais[0]):
                self.assertTrue(resto == 0 or resto >= agregados.K, (mais, resto))
                self.assertNotEqual(len(escondidas), 1, mais)
        mudou = True
        while mudou:
            mudou = False
            for mais, menos, total in contas:
                faltam = [k for k in mais + menos if k not in sabido]
                if len(faltam) != 1:
                    continue
                k = faltam[0]
                valor = total + sum(sabido[x] for x in menos if x in sabido) - sum(sabido[x] for x in mais
                                                                                   if x in sabido)
                sabido[k] = valor if k in mais else -valor
                mudou = True
        expostas = [k for k in sabido if 0 < n(*k) < agregados.K]
        self.assertEqual(expostas, [])

    def test_s1c_a_cadeia_dentro_do_time(self):
        """O caso D da rodada 3: time-c com 45 observadas, 21 no 1 e 22 sem evidência; antes, 45 − 21 − 22 = 2 no
        2 ou mais. Uma conversa por pessoa."""
        quantos = {"time-b": {"1": 20, "2_ou_mais": 1, "sem_evidencia": 20},
                   "time-c": {"1": 21, "2_ou_mais": 2, "sem_evidencia": 22}}
        agg = self.calcular_montado(quantos)
        nivel = {(l["group_code"], l["level_band"]): l for l in agg["company_level"]}
        n = self.contagem(quantos)
        self.auditar(nivel, n, lambda g: sum(n(g, f) for f in agregados.LEVEL_BANDS))
        for g in ("time-b", "time-c", agregados.COMPANY):
            com_gente = [f for f in agregados.LEVEL_BANDS if n(g, f) > 0]
            self.assertGreaterEqual(sum(1 for f in com_gente if nivel[(g, f)]["suppressed"]), 2, g)
        cob = {l["group_code"]: l for l in agg["company_coverage"]}
        # o reforço: o total do grupo com faixa escondida sai na dezena
        self.assertEqual(cob["time-c"]["people_observed"], "40-49")
        self.assertEqual(cob[agregados.COMPANY]["people_observed"], "80-89")
        self.assertEqual(agregados.wide_band(19), "10-19")

    def conferir_cadeia(self, nivel: dict, n) -> None:
        """S1-b: toda faixa escondida da empresa tem um time escondido nela, com gente; o zero nunca é escondido.
        `n(grupo, faixa)` é a contagem verdadeira de pessoas da célula."""
        grupos = {g for g, _ in nivel} - {agregados.COMPANY}
        for f in agregados.LEVEL_BANDS:
            if nivel[(agregados.COMPANY, f)]["suppressed"]:
                self.assertTrue(any(nivel[(g, f)]["suppressed"] and n(g, f) > 0 for g in grupos), f)
        for (g, f), l in nivel.items():
            if n(g, f) == 0:
                self.assertEqual((l["people"], l["suppressed"]), ("0", False), (g, f))

    def test_s1b_a_cadeia_da_7a(self):
        """A sonda da rodada 2: empresa 86; time-b 20, 1 e 20; time-c 21, 2 e 22 (no 1, no 2 ou mais e sem
        evidência). Antes, o 1 da empresa (41) voltava pela soma dos times, e 86 − 41 − 42 = 3."""
        quantos = {"time-b": {"1": 20, "2_ou_mais": 1, "sem_evidencia": 20},
                   "time-c": {"1": 21, "2_ou_mais": 2, "sem_evidencia": 22}}
        nivel = self.nivel_montado(quantos)
        e = agregados.COMPANY
        self.assertEqual(nivel[(e, "2_ou_mais")]["suppression_reason"], "menos_de_k_pessoas")
        self.assertEqual(nivel[(e, "1")]["suppression_reason"], "complementar")
        self.assertFalse(nivel[(e, "sem_evidencia")]["suppressed"])
        # o 1 da empresa não volta pela soma: o menor time visível dele (time-b, 20) sai junto. Desde o S1-c, o 1 do
        # time-c também sai, pela linha: o 2 ou mais dele (2) estava sozinho entre as escondidas do time
        self.assertEqual(nivel[("time-b", "1")]["suppression_reason"], "complementar")
        self.assertEqual(nivel[("time-c", "1")]["suppression_reason"], "complementar")
        self.assertFalse(nivel[("time-c", "sem_evidencia")]["suppressed"])
        self.conferir_cadeia(nivel, self.contagem(quantos))

    def test_o_zero_aparece_e_nao_e_parceiro(self):
        """Decisão da orquestradora: a faixa com 0 pessoas aparece ("nenhuma pessoa") e nunca conta como a segunda
        escondida. Empresa: 3 no 1, 0 no 2 ou mais, 22 sem evidência."""
        quantos = {"time-a": {"1": 3, "sem_evidencia": 10}, "time-b": {"sem_evidencia": 12}}
        nivel = self.nivel_montado(quantos)
        e = agregados.COMPANY
        self.assertEqual(nivel[(e, "1")]["suppression_reason"], "menos_de_k_pessoas")
        # com o 0 à vista e o total exato, o 1 sairia pela diferença: a outra faixa com gente sai junto
        self.assertEqual((nivel[(e, "2_ou_mais")]["people"], nivel[(e, "2_ou_mais")]["suppressed"]), ("0", False))
        self.assertEqual(nivel[(e, "sem_evidencia")]["suppression_reason"], "complementar")
        # o zero do time-b no 1 fica à vista e não é parceiro do time-a
        self.assertEqual(nivel[("time-b", "1")]["people"], "0")
        self.assertEqual(nivel[("time-a", "sem_evidencia")]["suppression_reason"], "complementar")
        self.assertFalse(nivel[("time-b", "sem_evidencia")]["suppressed"])
        self.conferir_cadeia(nivel, self.contagem(quantos))
        import training_dashboard as painel
        self.assertEqual(painel._people("0"), painel.T("pessoas.nenhuma"))
        self.assertEqual(painel._people("0")["pt"], "nenhuma pessoa")

    @staticmethod
    def atacar(agg: dict) -> dict:
        """O atacante da sonda r4 da 7a, só com o que sai publicado: cada célula vira um intervalo (a escondida,
        (0, infinito); a que diz "menos de K" pelo motivo, (0, K − 1)), propagado pelas somas de linha e de coluna até
        parar. Devolve {(grupo, faixa): (lo, hi)} das escondidas."""
        inf = 10 ** 6

        def intervalo(txt):
            t = str(txt)
            if t == "<5":
                return (0, agregados.K - 1)
            if "-" in t:
                a, b = t.split("-")
                return (int(a), int(b))
            return (int(t), int(t))

        niv, cob = agg["company_level"], agg["company_coverage"]
        e = agregados.COMPANY
        times = sorted({l["group_code"] for l in niv if l["group_code"] != e})
        cel = {}
        for l in niv:
            k = (l["group_code"], l["level_band"])
            cel[k] = (0, inf) if l["suppressed"] else intervalo(l["people"])
            if l["suppressed"] and l["suppression_reason"] == "menos_de_k_pessoas":
                cel[k] = (0, agregados.K - 1)
        tot = {}
        for l in cob:
            v = l["people_in_roster"] if l["group_code"] == e else l["people_observed"]
            tot[l["group_code"]] = (0, inf) if v is None else intervalo(v)
        contas = [(("tot", g), [(g, f) for f in agregados.LEVEL_BANDS]) for g in [e] + times]
        contas += [(("cel", (e, f)), [(t, f) for t in times]) for f in agregados.LEVEL_BANDS]
        mudou = True
        while mudou:
            mudou = False
            for (tipo, chave), partes in contas:
                total = tot[chave] if tipo == "tot" else cel[chave]
                for x in partes:
                    outros = [cel[y] for y in partes if y != x]
                    novo = (max(cel[x][0], total[0] - sum(o[1] for o in outros)),
                            min(cel[x][1], total[1] - sum(o[0] for o in outros)))
                    if novo != cel[x] and novo[0] <= novo[1]:
                        cel[x], mudou = novo, True
                novo = (max(total[0], sum(cel[y][0] for y in partes)), min(total[1], sum(cel[y][1] for y in partes)))
                if novo != total and novo[0] <= novo[1]:
                    if tipo == "tot":
                        tot[chave] = novo
                    else:
                        cel[chave] = novo
                    mudou = True
        return {(l["group_code"], l["level_band"]): cel[(l["group_code"], l["level_band"])] for l in niv if l["suppressed"]}

    def test_s1d_o_caso_e(self):
        """O caso E da rodada 4: na coluna sem evidência, empresa 29, time-a 21 à vista e time-d 0; o time-b e o
        time-c (4 cada) escondidos. Com "menos de 5" na tela, 29 − 21 = 8 = 4 + 4 dava os dois exatos."""
        quantos = {"time-a": {"sem_evidencia": 21, "1": 10}, "time-b": {"sem_evidencia": 4, "1": 6},
                   "time-c": {"sem_evidencia": 4, "1": 7}, "time-d": {"1": 8}}
        n = self.contagem(quantos)
        interno = self.calcular_montado(quantos)
        nivel = {(l["group_code"], l["level_band"]): l for l in interno["company_level"]}
        self.assertEqual(nivel[("time-b", "sem_evidencia")]["suppression_reason"], "menos_de_k_pessoas")
        self.auditar(nivel, n, lambda g: sum(n(g, f) for f in agregados.LEVEL_BANDS))
        # o motivo interno vaza: o atacante acha os dois 4
        self.assertEqual(self.atacar(interno)[("time-b", "sem_evidencia")], (4, 4))
        publicado = self.calcular_montado(quantos, publicado=True)
        for k, (lo, hi) in self.atacar(publicado).items():
            with self.subTest(celula=k):
                self.assertFalse(lo == hi and 0 < n(*k) < agregados.K, (k, lo, hi))


class MotivoPublicado(unittest.TestCase):
    """S1-d: o que sai tem um motivo só para o que esconde por proteção, e nada diz "menos de 5"."""

    def test_so_os_motivos_publicados(self):
        for semente in range(1, 9):
            agg = agregados.compute(sinteticas(semente=semente, pessoas=30), CAT_MEDIDO, MES, AGORA)
            texto = json.dumps(agg, ensure_ascii=False)
            for proibido in ("menos_de_k", "complementar", "menos de 5", "menos de K"):
                self.assertNotIn(proibido, texto, (semente, proibido))
            motivos = {l.get("suppression_reason") for ls in agg.values() for l in ls} - {None}
            self.assertLessEqual(motivos, set(agregados.SUPPRESSION_REASONS), semente)

    def test_a_semantica_e_o_painel_nao_dizem_menos_de_5(self):
        raiz = Path(agregados.__file__).resolve().parent
        for arquivo in (raiz / "semantics" / "aggregate.json", raiz / "training_dashboard.py"):
            texto = arquivo.read_text(encoding="utf-8")
            for proibido in ("menos de 5", "fewer than 5", "menos_de_k", "complementar"):
                self.assertNotIn(proibido, texto, (arquivo.name, proibido))
        sem = json.loads((raiz / "semantics" / "aggregate.json").read_text(encoding="utf-8"))
        self.assertIn(agregados.PROTECTION, json.dumps(sem, ensure_ascii=False))


class PorPessoa(unittest.TestCase):
    def test_quem_conversa_muito_nao_muda_o_numero(self):
        m, ids = time_de_seis()
        base = celula(calcular(m.tabelas(), CAT_MEDIDO, MES, AGORA), "time-a")
        self.assertEqual((base["eligible_people"], base["practice_rate"]), ("5-9", 50))
        m.gatilhos(ids[0], 100, 0)  # quem já pratica, conversando muito
        m.gatilhos(ids[5], 0, 100)  # quem não pratica, conversando muito
        depois = celula(calcular(m.tabelas(), CAT_MEDIDO, MES, AGORA), "time-a")
        self.assertEqual(depois["practice_rate"], 50)
        self.assertEqual(depois["practicing_people"], base["practicing_people"])

    def test_teto_de_10_e_r4(self):
        m, ids = time_de_seis()
        base = celula(calcular(m.tabelas(), CAT_MEDIDO, MES, AGORA), "time-a")
        self.assertIsNone(base["capped_triggers"])  # 18 conversas: menos de 20 (R4)
        m.gatilhos(ids[0], 100, 0)
        c = celula(calcular(m.tabelas(), CAT_MEDIDO, MES, AGORA), "time-a")
        # 10 (teto) da que conversa muito + 3 de cada uma das outras 5
        self.assertEqual((c["capped_triggers"], c["capped_practiced"]), (25, 16))

    def test_conduzida_fica_fora_e_conta_a_parte(self):
        m, ids = time_de_seis()
        m.gatilhos(ids[5], 50, 0, conduzida=True)
        c = celula(calcular(m.tabelas(), CAT_MEDIDO, MES, AGORA), "time-a")
        self.assertEqual((c["practice_rate"], c["guided"]), (50, 50))

    def test_fora_da_janela_nao_conta(self):
        m, ids = time_de_seis()
        for o in m.ocorrencias:
            if o["person_id"] == ids[0]:
                o["day"] = "2026-06-01"
        c = celula(calcular(m.tabelas(), CAT_MEDIDO, MES, AGORA), "time-a")
        self.assertEqual((c["eligible_people"], c["practice_rate"]), ("5-9", 40))


FRENTE = {"frente_id": "oficina-conferencia", "tipo": "workshop", "alvo_tipo": "dimensao", "alvo": "verificar",
          "times": ["time-ficticio-1"], "inicio": "2026-08-01", "fim": "2026-08-31", "situacao": "concluida"}


class Frentes(unittest.TestCase):
    def ler(self, *frentes):
        return agregados.read_focus({"esquema": "frentes/1", "frentes": list(frentes)}, CAT)

    def test_frente_valida(self):
        validas, recusadas = self.ler(FRENTE)
        self.assertEqual((len(validas), recusadas), (1, 0))

    def test_campo_fora_da_lista_recusa_a_frente_inteira(self):
        for extra in ({"participantes": ["alguem"]}, {"facilitador": "alguem"}, {"nota": ""}):
            with self.subTest(extra=list(extra)):
                validas, recusadas = self.ler(FRENTE, {**FRENTE, "frente_id": "outra", **extra})
                self.assertEqual(([f["frente_id"] for f in validas], recusadas), (["oficina-conferencia"], 1))

    def test_valores_fora_do_formato(self):
        ruins = [{**FRENTE, "tipo": "palestra"}, {**FRENTE, "alvo": "pessoa-nao-existe", "alvo_tipo": "comportamento"},
                 {**FRENTE, "inicio": "2026-09-01"}, {**FRENTE, "times": []}, {**FRENTE, "times": ["Time A"]},
                 {**FRENTE, "alvo_tipo": "nenhum"}, {k: v for k, v in FRENTE.items() if k != "situacao"}]
        self.assertEqual(self.ler(*ruins), ([], len(ruins)))

    def test_arquivo_fora_do_esquema(self):
        with self.assertRaises(ValueError):
            agregados.read_focus({"frentes": [FRENTE]}, CAT)
        with self.assertRaises(ValueError):
            agregados.read_focus({"esquema": "frentes/1", "frentes": [], "pessoas": []}, CAT)

    def test_uma_linha_por_time_sem_pessoa(self):
        validas, _ = self.ler({**FRENTE, "times": ["time-ficticio-2", "time-ficticio-1"]})
        linhas = calcular({"person": []}, CAT, MES, AGORA, validas, None)["company_training_focus"]
        self.assertEqual([l["team_id"] for l in linhas], ["time-ficticio-1", "time-ficticio-2"])


class MesRef(unittest.TestCase):
    def test_mes_e_ultimo_dia(self):
        self.assertEqual(agregados.month_end("2026-02"), date(2026, 2, 28))
        self.assertEqual(agregados.month_end("2026-11-30"), date(2026, 11, 30))
        for ruim in ("2026-11-29", "2026-13", "nov"):
            with self.assertRaises(ValueError):
                agregados.month_end(ruim)
        self.assertEqual(agregados.months_before(date(2026, 2, 28), 3), date(2025, 11, 30))


class SobreOdubleSqlite(unittest.TestCase):
    """Os agregados sobre o que a carga da 1c grava no dublê: as tabelas da empresa existem e as linhas cabem nelas."""

    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.pasta, ignore_errors=True)

    def test_da_carga_ao_agregado(self):
        arquivo = self.pasta / "t.db"
        job.run(sqlite.Adapter({"file": arquivo, "free_text": "no"}), synthetic_spec="7:40", as_of="2026-11-30",
                  loaded_at=AGORA)
        c = sqlite3.connect(str(arquivo))
        try:
            lidas = {}
            for nome in ("person", "judged_conversation", "person_behavior_observation"):
                cols = [n for n, _ in tp.TABLES[nome][0]]
                lidas[nome] = [dict(zip(cols, r)) for r in c.execute(f"SELECT {', '.join(cols)} FROM {nome}")]
            existentes = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        finally:
            c.close()
        self.assertTrue(set(tp.COMPANY) <= existentes)
        agg = calcular(lidas, CAT_MEDIDO, MES, AGORA)
        self.assertEqual(agg["company_coverage"][0]["people_in_roster"], "40")
        self.assertTrue(any(not l["suppressed"] for l in agg["company_behavior_practice"]))
        self.assertIsNone(HEX64.search(json.dumps(agg)))


if __name__ == "__main__":
    unittest.main()
