"""D118 (decisão do produto, 2026-11-25, em continuidade à D117): a `descoberta_ocorrencia` ganha o time da pessoa no
dia da conversa (`time_id_no_momento`), o trecho que sustenta o padrão (`evidencia`) e o porquê curto
(`justificativa`), com as regras da D117: a máscara e os termos de novo, nulo com termo, a retenção dos textos, o
apagar e o acesso restrito; o padrão de risco crítico sem trecho (S2). E a descoberta sintética, com até 12 meses, para
a demonstração. Nada de rede, nada de relógio; só dados inventados.

Desde a junção de 2026-11-25, a tabela é a `new_behavior_observation`, em inglês: `team_id_at_time`, `evidence` e
`rationale`. O candidato que entra no `apply_classification` segue nos nomes de dentro."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "platform" / "people"
sys.path.insert(0, str(PESSOAS))

import contract as contrato  # noqa: E402
import discovery as descoberta  # noqa: E402
import synthetic_discovery as ds  # noqa: E402
import job  # noqa: E402
import mask as mascara  # noqa: E402
import semantics as semantica  # noqa: E402
import people_tables as tp  # noqa: E402
from adapters import sqlite  # noqa: E402
from sources import synthetic as sintetico  # noqa: E402

AGORA = "2026-11-30T09:00:00Z"
EM = "2026-11-30"
SAL = b"sal-de-teste-d118"
PID = "a" * 64
CID = "b" * 64


def _destino(pasta: str, nome: str = "d.db"):
    return sqlite.Adapter({"file": str(Path(pasta) / nome), "free_text": "no"})


class Tabela(unittest.TestCase):
    def test_as_colunas_novas_e_sem_versao_anterior(self):
        colunas = [c for c, _ in tp.TABLES["new_behavior_observation"][0]]
        for c in ("team_id_at_time", "evidence", "rationale"):
            self.assertIn(c, colunas)
        self.assertEqual(tp.TABLES["new_behavior_observation"][1], ("variation_id", "conversation_id"))
        self.assertEqual(colunas, [c for c, _ in descoberta.OBSERVATION_COLUMNS])
        # o nome em inglês começa sem versão anterior (a `descoberta_ocorrencia` de antes é outra tabela)
        self.assertNotIn("new_behavior_observation", tp.PREVIOUS_VERSIONS)
        self.assertIn("new_behavior_observation", tp.TABLES_WITH_TEXT)
        self.assertIn("new_behavior_observation", tp.ERASABLE)

    def test_os_tetos_sao_os_do_contrato(self):
        self.assertEqual(descoberta.MAX_EVIDENCE, contrato.MAX_EVIDENCE)
        self.assertEqual(descoberta.MAX_RATIONALE, contrato.MAX_RATIONALE)

    def test_a_semantica_diz_o_acesso_restrito(self):
        cols = semantica.load()["objects"]["new_behavior_observation"]["columns"]
        for c in ("evidence", "rationale"):
            self.assertIn("restrito", cols[c]["description"]["pt"])
            self.assertIn("D118", cols[c]["description"]["pt"])
        self.assertIn("team_id_at_time", cols)

    def test_a_retencao_alcanca_a_descoberta(self):
        with tempfile.TemporaryDirectory() as d:
            dest = _destino(d)
            dest.prepare()
            base = {"new_behavior_id": "g-1", "person_id": PID, "team_id_at_time": "time-x", "reason": "sample",
                    "event_refs": "E0001", "loaded_at": AGORA}
            dest.write_discovery_observations([
                {**base, "variation_id": "g-1", "conversation_id": CID, "day": "2026-01-10",
                 "evidence": "um trecho antigo.", "rationale": "um porquê antigo."},
                {**base, "variation_id": "g-1", "conversation_id": "c" * 64, "day": "2026-11-10",
                 "evidence": "um trecho novo.", "rationale": "um porquê novo."}])
            self.assertEqual(dest.clear_texts("2026-06-01"), 1)
            linhas = {o["day"][:10]: o for o in dest.discovery_observations()}
            self.assertIsNone(linhas["2026-01-10"]["evidence"])
            self.assertIsNone(linhas["2026-01-10"]["rationale"])
            self.assertEqual(linhas["2026-01-10"]["team_id_at_time"], "time-x")  # a linha fica
            self.assertEqual(linhas["2026-11-10"]["evidence"], "um trecho novo.")
            self.assertEqual(dest.clear_texts("2026-06-01"), 0)


class Textos(unittest.TestCase):
    def test_mascara_termo_risco_e_teto(self):
        linhas = [
            {"variation_id": "g-a", "evidence": "manda para fulano@exemplo.com o resumo.", "rationale": "ok."},
            {"variation_id": "g-b", "evidence": "pede ao time financeiro a tabela.", "rationale": "porquê."},
            {"variation_id": "g-c", "evidence": "cola o trecho.", "rationale": "porquê crítico."},
            {"variation_id": "g-d", "evidence": "x" * 500, "rationale": "   "}]
        riscos = {"g-a": "nenhum", "g-b": "nenhum", "g-c": "credencial", "g-d": "nenhum"}
        termos = descoberta.forbidden_terms(["financeiro"])
        conta = descoberta.discovery_texts(linhas, riscos, termos, descoberta.critical_types())
        self.assertNotIn("fulano@exemplo.com", linhas[0]["evidence"])
        self.assertEqual(linhas[0]["evidence"], mascara.Mask().text("manda para fulano@exemplo.com o resumo."))
        self.assertIsNone(linhas[1]["evidence"])
        self.assertEqual(linhas[1]["rationale"], "porquê.")
        self.assertIsNone(linhas[2]["evidence"])
        self.assertIsNone(linhas[2]["rationale"])
        self.assertEqual(len(linhas[3]["evidence"]), descoberta.MAX_EVIDENCE)
        self.assertIsNone(linhas[3]["rationale"])
        self.assertEqual(conta, {"masked": 1, "nulled_by_term": 1, "nulled_by_risk": 2})

    def test_o_termo_na_borda_do_corte_nao_escapa(self):
        # aa, nota 2: o termo é conferido no texto inteiro, antes do corte de 200
        texto = "a" * 190 + " pede ao time financeiro a tabela."
        self.assertFalse(descoberta.has_term(descoberta._cut(texto, descoberta.MAX_EVIDENCE),
                                               descoberta.forbidden_terms(["financeiro"])))
        linhas = [{"variation_id": "g-a", "evidence": texto, "rationale": None}]
        conta = descoberta.discovery_texts(linhas, {}, descoberta.forbidden_terms(["financeiro"]), [])
        self.assertIsNone(linhas[0]["evidence"])
        self.assertEqual(conta["nulled_by_term"], 1)

    def test_a_s2_usa_o_pior_risco(self):
        # aa, nota 1: o candidato `nenhum` juntado a um grupo `credencial` fica sem texto
        estado = descoberta.new_state()
        estado["new_behaviors"]["g-x"] = {"risk_type": "credencial"}
        estado["variations"]["v-y"] = {"risk_type": "nenhum", "new_behavior_id": "g-x"}
        linha = {"variation_id": "v-y", "new_behavior_id": "g-x", "evidence": "um trecho.", "rationale": "um porquê."}
        riscos = {"v-y": descoberta.row_risks(estado, linha, "nenhum")}
        self.assertEqual(set(riscos["v-y"]), {"nenhum", "credencial"})
        conta = descoberta.discovery_texts([linha], riscos, [], descoberta.critical_types())
        self.assertEqual((linha["evidence"], linha["rationale"]), (None, None))
        self.assertEqual(conta["nulled_by_risk"], 2)

    def test_a_linha_leva_o_time_e_os_textos(self):
        estado = descoberta.new_state()
        cand = {"candidate_id": "c-1", "conversation_id": CID, "person_id": PID, "day": "2026-11-10",
                "reason": "sorteio", "event_refs": ["E0002"], "name": "um-padrao", "intent": "faz algo.",
                "trigger": "g", "action": "a", "situation": "s", "mode": "m", "side": "boa_pratica",
                "risk_type": "nenhum", "evidence": "o trecho.", "rationale": "o porquê."}
        linha = descoberta.apply_classification(estado, cand, {"class": "novo"}, SAL, AGORA, None, "time-y")
        self.assertEqual([c for c, _ in tp.TABLES["new_behavior_observation"][0]], list(linha))
        self.assertEqual((linha["team_id_at_time"], linha["evidence"], linha["rationale"], linha["reason"]),
                         ("time-y", "o trecho.", "o porquê.", "sample"))
        sem = {k: v for k, v in cand.items() if k not in ("evidence", "rationale")}  # rodada de antes da D118
        linha = descoberta.apply_classification(estado, {**sem, "candidate_id": "c-2"}, {"class": "novo"}, SAL,
                                                 AGORA)
        self.assertEqual((linha["team_id_at_time"], linha["evidence"], linha["rationale"]), (None, None, None))

    def test_o_fecho_nao_traz_texto(self):
        entrada = {"conversation_id": CID, "person_id": PID, "day": "2026-11-10", "count": {"candidates": 1},
                   "candidates": [{"order": 1, "name": "um-padrao", "intent": "faz algo.", "trigger": "g",
                                   "action": "a", "situation": "s", "mode": "m", "side": "boa_pratica",
                                   "risk_type": "nenhum"}]}
        cands, _ = descoberta.closing_candidates([entrada], [], SAL)
        self.assertEqual(len(cands), 1)
        self.assertIsNone(cands[0]["evidence"])
        self.assertIsNone(cands[0]["rationale"])


class Sintetico(unittest.TestCase):
    def test_sem_meses_as_linhas_de_antes(self):
        self.assertEqual(sintetico.generate(7, 12), sintetico.generate(7, 12, months=None))
        self.assertEqual(sintetico.window(), (sintetico.START, sintetico.DAYS))
        self.assertEqual(job.synthetic_parts("7:12"), (7, 12, None))
        self.assertEqual(job.max_conversations_for_months(None), 8)

    def test_doze_meses(self):
        inicio, dias = sintetico.window(12)
        self.assertEqual(inicio.isoformat(), "2025-12-01")
        self.assertEqual(dias, 365)
        linhas = sintetico.generate(7, 30, max_conversations=job.max_conversations_for_months(12), months=12)
        meses = {l["day"][:7] for l in linhas if l["type"] == "conversation"}
        self.assertEqual(len(meses), 12)
        self.assertEqual(job.synthetic_parts("7:30:12"), (7, 30, 12))
        for errado in ("7:30:0", "7:30:13", "7:30:x", "7:30:1:2"):
            with self.assertRaises(ValueError):
                job.synthetic_parts(errado)
        with self.assertRaises(ValueError):
            sintetico.window(13)

    def test_os_textos_ficticios_passam_pela_mascara_e_nos_tetos(self):
        m = mascara.Mask()
        for nome, p in list(ds.PATTERNS.items()) + [ds.RARE, ds.RARE_IN_CATALOG]:
            for ev, ju in p["texts"]:
                self.assertEqual(m.text(ev), ev, nome)
                self.assertEqual(m.text(ju), ju, nome)
                self.assertLessEqual(len(ev), descoberta.MAX_EVIDENCE)
                self.assertLessEqual(len(ju), descoberta.MAX_RATIONALE)
            if descoberta.RISK_LEVEL[p["risk_type"]] == "critico":
                self.assertEqual(p["texts"], (), nome)  # S2: o crítico não tem trecho
            self.assertIn(p["side"], descoberta.SIDES)
            self.assertIn(p["risk_type"], descoberta.RISK_TYPES)

    def test_a_descoberta_sintetica_no_job(self):
        with tempfile.TemporaryDirectory() as d:
            resumos, tabelas = [], []
            for n in (1, 2):
                dest = _destino(d, f"{n}.db")
                resumos.append(job.run(dest, synthetic_spec="7:30", as_of=EM, loaded_at=AGORA))
                tabelas.append((dest.discovery_observations(), dest.discovery_for_enablement()))
            self.assertEqual(tabelas[0], tabelas[1])  # determinística
            r = resumos[0]["synthetic_discovery"]
            self.assertNotIn("failures", resumos[0])
            self.assertEqual(resumos[0]["sources"]["synthetic"]["mark"], "synthetic:7:30")
            ocorrencias, publicadas = tabelas[0]
            self.assertEqual(r["observations"], len(ocorrencias))
            self.assertTrue(all(o["team_id_at_time"] for o in ocorrencias))
            self.assertTrue(any(o["evidence"] for o in ocorrencias))
            self.assertTrue(any(o["reason"] == "signal" for o in ocorrencias))
            criticos = set(descoberta.critical_types())
            estado, _ = ds.generate(sintetico.generate(7, 30), sintetico.SALT, AGORA)
            riscos = {**{k: g["risk_type"] for k, g in estado["new_behaviors"].items()},
                      **{k: v["risk_type"] for k, v in estado["variations"].items()}}
            for o in ocorrencias:
                if riscos.get(o["variation_id"]) in criticos:
                    self.assertIsNone(o["evidence"])
                    self.assertIsNone(o["rationale"])
            cands = [descoberta.from_table(c, descoberta.NEW_BEHAVIOR_COLUMNS) for c in publicadas["new_behavior"]]
            visiveis = [c for c in cands if c["published_as"] == "visivel"]
            self.assertGreaterEqual(len(visiveis), 5)
            self.assertTrue(all(c["distinct_people"] for c in visiveis))  # o K de 3 pessoas
            self.assertTrue(any(c["distinct_teams"] for c in visiveis))
            self.assertTrue(any(c["side"] == "ma_pratica" for c in visiveis))
            self.assertEqual(sum(c["published_as"] == "alerta" for c in cands), 2)
            self.assertEqual(sum(c["published_as"] == "ja_no_catalogo" for c in cands), 1)
            self.assertTrue([v for v in publicadas["new_behavior_variation"]
                             if v["slice"] == "window" and v["relation"] != "original"])
            self.assertEqual({c["published_as"] for c in publicadas["new_behavior"]},
                             {"visible", "alert", "catalog_variation"})
            # aa, nota 7: o id da forma, no formato da semântica (como o da descoberta de verdade)
            for o in ocorrencias:
                self.assertRegex(o["variation_id"], r"^[gv]-[0-9a-f]{16}$")
                self.assertRegex(o["new_behavior_id"], r"^g-[0-9a-f]{16}$")

    def test_o_sintetico_nao_roda_com_o_restrito(self):
        # aa, ponto 5: com o restrito ligado, a rodada pode ser de verdade; a descoberta sintética não roda
        with tempfile.TemporaryDirectory() as d:
            dest = _destino(d)
            restrito = Path(d) / "restrito"
            restrito.mkdir()
            r = job.run(dest, synthetic_spec="7:30", as_of=EM, loaded_at=AGORA, restricted=restrito)
            self.assertNotIn("synthetic_discovery", r)
            self.assertNotIn("synthetic_discovery", r.get("failures", {}))
            self.assertEqual(dest.discovery_observations(), [])
            self.assertEqual(dest.discovery_for_enablement()["new_behavior"], [])

    def test_os_meses_no_job(self):
        with tempfile.TemporaryDirectory() as d:
            dest = _destino(d)
            r = job.run(dest, synthetic_spec="7:30:12", as_of=EM, loaded_at=AGORA)
            self.assertEqual(r["sources"]["synthetic"]["mark"], "synthetic:7:30:12")
            ocorrencias = dest.discovery_observations()
            self.assertEqual(len({str(o["day"])[:7] for o in ocorrencias}), 12)
            # D117 e D118: o trecho com mais de 180 dias já sai nulo na mesma rodada
            for o in ocorrencias:
                if str(o["day"])[:10] < "2026-06-03":
                    self.assertIsNone(o["evidence"])
            self.assertTrue(any(o["evidence"] for o in ocorrencias))


if __name__ == "__main__":
    unittest.main()
