"""D117 (decisão do produto, 2026-11-25): a `person_behavior_observation` ganha a `evidencia` (a citação do juiz) e a
`justificativa` (o porquê dele). O contrato, o sintético, o exportar a partir dos julgamentos, a máscara e os termos
de novo no job, a retenção dos textos, o apagar e a versão anterior da tabela. Nada de rede, nada de relógio; só
dados inventados."""

from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "plataforma" / "pessoas"
sys.path.insert(0, str(PESSOAS))

import catalogo  # noqa: E402
import contrato  # noqa: E402
import job  # noqa: E402
import juiz_pessoas as jp  # noqa: E402
import mascara  # noqa: E402
import rodar  # noqa: E402
import semantica  # noqa: E402
import tabelas_pessoas as tp  # noqa: E402
from adaptadores import databricks, sqlite  # noqa: E402
from fontes import sintetico  # noqa: E402

AGORA = "2026-11-30T09:00:00Z"
EM = "2026-11-30"
CAT = catalogo.carregar()
PID = "a" * 64
CID = "b" * 64


def conversa(dia="2026-11-20", **troca):
    l = {"schema": contrato.CONSOLIDATED_SCHEMA, "type": "conversa", "conversation_id": CID, "person_id": PID,
         "consent_ref": "R117-2026-11-25", "surface": "cowork", "source_type": "conversa_pronta", "adapter": None,
         "bep_context": "sim", "rung": 2, "events": 30, "triggered_dimensions": [CAT[0]["dimensao"]],
         "judged_at": "2026-11-20T10:00:00Z", "day": dia, "catalog_version": CAT[0]["versao_catalogo"],
         "judge_version": "pessoas-1.0", "judges": 1, "status": "julgada"}
    l.update(troca)
    return l


def ocorrencia(n=1, veredito="true", **troca):
    l = {"schema": contrato.CONSOLIDATED_SCHEMA, "type": "ocorrencia", "conversation_id": CID, "person_id": PID,
         "behavior": CAT[0]["name"], "dimension": CAT[0]["dimensao"], "n": n, "verdict": veredito,
         "na_reason": "lacuna" if veredito == "na" else None,
         "clause_id": "modos-de-falha:1" if veredito == "false" else None, "ref": "E0003", "step": 2,
         "guided": False, "confirmed": True, "judged_by": "modelo"}
    l.update(troca)
    return l


class Contrato(unittest.TestCase):
    def test_os_dois_campos_opcionais_e_com_teto(self):
        self.assertEqual(contrato.validate_consolidated([conversa(), ocorrencia()]), [])  # o de antes vale
        ok = ocorrencia(evidence="confere os totais antes", rationale="Conferiu antes de adotar.")
        self.assertEqual(contrato.validate_consolidated([conversa(), ok]), [])
        for campo, teto in (("evidence", contrato.MAX_EVIDENCE), ("rationale", contrato.MAX_RATIONALE)):
            for ruim in ("x" * (teto + 1), "", 3):
                with self.subTest(campo=campo, ruim=str(ruim)[:5]):
                    self.assertTrue(contrato.validate_consolidated([conversa(), ocorrencia(**{campo: ruim})]))
        # os nomes antigos continuam proibidos: o texto entra só por estes dois
        self.assertTrue(contrato.validate_consolidated([conversa(), ocorrencia(trecho_literal="x")]))


class Sintetico(unittest.TestCase):
    def test_textos_ficticios_deterministicos_e_limpos(self):
        a, b = sintetico.generate(7, 20), sintetico.generate(7, 20)
        self.assertEqual(a, b)
        self.assertEqual(contrato.validate_consolidated(a), [])
        ocs = [l for l in a if l["type"] == "ocorrencia"]
        self.assertTrue(ocs)
        m = mascara.Mask()
        for o in ocs:
            if o["verdict"] == "na":
                self.assertIsNone(o["evidence"])
                self.assertIn(o["na_reason"], o["rationale"])
            else:
                # o texto é do banco do próprio behavior e do próprio veredito (a evidência e a justificativa juntas)
                self.assertIn((o["evidence"], o["rationale"]), sintetico.TEXTS[o["behavior"]][o["verdict"]])
            for t in (o["evidence"], o["rationale"]):
                if t is not None:
                    self.assertEqual(m.text(t), t)  # nenhum dado: a máscara não troca nada
                    self.assertNotIn("time-ficticio", t)

    def test_todo_behavior_do_catalogo_tem_o_seu_banco(self):
        """Cada behavior do catálogo tem de 2 a 3 pares por veredito (praticou e oportunidade), sem behavior a mais,
        dentro dos tetos do contrato e sem nada que a máscara troque."""
        self.assertEqual(set(sintetico.TEXTS), {c["name"] for c in CAT})
        m = mascara.Mask()
        for behavior, banco in sintetico.TEXTS.items():
            self.assertEqual(set(banco), {"true", "false"}, behavior)
            for veredito, pares in banco.items():
                self.assertTrue(2 <= len(pares) <= 3, (behavior, veredito))
                self.assertEqual(len({e for e, _ in pares}), len(pares), (behavior, veredito))
                for evidencia, justificativa in pares:
                    self.assertLessEqual(len(evidencia), contrato.MAX_EVIDENCE)
                    self.assertLessEqual(len(justificativa), contrato.MAX_RATIONALE)
                    for t in (evidencia, justificativa):
                        self.assertEqual(m.text(t), t, t)
        # os textos de um behavior não se repetem noutro
        todas = [e for banco in sintetico.TEXTS.values() for pares in banco.values() for e, _ in pares]
        self.assertEqual(len(todas), len(set(todas)))

    def test_os_codigos_de_antes_nao_mudam(self):
        # os textos saem por hash, e não pelo random: sem eles, as linhas são as de antes da D117
        sem = [{k: v for k, v in l.items() if k not in ("evidence", "rationale")} for l in sintetico.generate(5, 3)]
        self.assertEqual(len(sem), len(sintetico.generate(5, 3)))
        self.assertEqual(sum(l["type"] == "ocorrencia" for l in sem),
                         sum(1 for l in sintetico.generate(5, 3) if "evidence" in l))


class Exportar(unittest.TestCase):
    def setUp(self):
        self.P = Path(tempfile.mkdtemp()) / CID
        self.addCleanup(shutil.rmtree, self.P.parent, True)
        (self.P / "todas").mkdir(parents=True)
        (self.P / jp.ARQ_CONTEXTO).write_bytes(json.dumps({"dossies": ["todas"]}).encode("utf-8"))
        b = CAT[0]["name"]
        jul = {"julgamentos": [{"comportamento": b, "achado": "  Conferiu os totais antes de adotar.  ", "ocorrencias": [
            {"veredito": "true", "ref": "E0003", "citacoes": [{"ref": "E0003", "trecho_literal": "confere os totais"}]},
            {"veredito": "false", "ref": "E0004", "ato_ref": "E0005",
             "citacoes": [{"ref": "E0005", "trecho_literal": "pode mandar assim"}, {"ref": "E0004",
                                                                                      "trecho_literal": "outra"}]},
            {"veredito": "true", "ref": "E0005", "citacoes": [{"ref": "E0005", "trecho_literal": "pode mandar"}]}]}]}
        (self.P / "todas" / jp.ARQ_JULGAMENTO).write_bytes(json.dumps(jul).encode("utf-8"))

    def test_a_mesma_juncao_do_consolidar(self):
        t = rodar.textos_do_julgamento(self.P)
        b = CAT[0]["name"]
        self.assertEqual(t[(b, 1)], ("confere os totais", "Conferiu os totais antes de adotar."))
        # o mesmo ato (E0005) junta duas: o dobrado é false, e a evidência é a primeira citação dela (o ato da pessoa)
        self.assertEqual(t[(b, 2)][0], "pode mandar assim")
        self.assertNotIn((b, 3), t)

    def test_o_codigo_tem_justificativa_fixa_e_nenhuma_evidencia(self):
        t = rodar.textos_do_julgamento(self.P)
        o = {"behavior": CAT[0]["name"], "n": 1, "julgado_por": "codigo", "motivo_na": "sem_gatilho"}
        self.assertEqual(rodar._textos_da_ocorrencia(o, t),
                         {"rationale": rodar.JUSTIFICATIVA_DO_CODIGO["sem_gatilho"]})
        o = {"behavior": "pessoa-outra", "n": 1, "julgado_por": "modelo", "motivo_na": None}
        self.assertEqual(rodar._textos_da_ocorrencia(o, t), {})  # sem julgamento: sem texto, e não um texto inventado

    def test_o_corte(self):
        self.assertEqual(len(rodar._cortar("x" * 300, 200)), 200)
        self.assertTrue(rodar._cortar("x" * 300, 200).endswith("…"))
        self.assertIsNone(rodar._cortar("   ", 200))


class Carga(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.pasta, True)
        self.db = self.pasta / "t.db"
        self.entrada = self.pasta / "c.jsonl"

    def rodar(self, linhas, **k):
        self.entrada.write_bytes("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in linhas).encode("utf-8"))
        k.setdefault("carregado_em", AGORA)
        return job.rodar(sqlite.Adaptador({"arquivo": self.db, "texto_livre": "nao"}), em=EM, entrada=self.entrada,
                         **k)

    def textos(self):
        c = sqlite3.connect(str(self.db))
        try:
            return c.execute("SELECT n, evidence, rationale FROM person_behavior_observation ORDER BY n").fetchall()
        finally:
            c.close()

    def test_grava_mascara_e_tira_o_termo(self):
        r = self.rodar([conversa(), ocorrencia(1, evidence="confere os totais", rationale="Conferiu antes."),
                        ocorrencia(2, evidence="manda para fulano@exemplo.invalid", rationale="Mandou."),
                        ocorrencia(3, evidence="pede ao time-ficticio-2 a conferência", rationale="Pediu."),
                        ocorrencia(4, veredito="na")],
                       config={"descoberta": {"termos_proibidos": ["time-ficticio-2"]}})
        linhas = self.textos()
        self.assertEqual(linhas[0], (1, "confere os totais", "Conferiu antes."))
        self.assertNotIn("fulano@exemplo.invalid", linhas[1][1])  # a máscara trocou
        self.assertIsNone(linhas[2][1])  # o termo proibido: nulo
        self.assertEqual(linhas[3][1:], (None, None))
        self.assertEqual(r["textos"], {"mascarados": 1, "nulos_por_termo": 1})
        self.assertNotIn("fulano", json.dumps(r))  # o resumo só tem contagens

    def test_a_retencao_tira_so_o_texto(self):
        linhas = [conversa(dia="2026-03-01"), ocorrencia(1, evidence="confere os totais", rationale="Conferiu.")]
        r = self.rodar(linhas, config={"retencao": {"textos_dias": 100}})
        self.assertEqual(self.textos(), [(1, None, None)])  # a linha fica, com os códigos
        self.assertEqual(r["textos_vencidos"], 1)
        with self.assertRaises(ValueError):
            job._config({"retencao": {"textos_dias": 0}})
        self.assertEqual(job.PADROES["retencao"]["textos_dias"], 180)

    def test_o_sintetico_entra_com_os_textos(self):
        r = job.rodar(sqlite.Adaptador({"arquivo": self.db, "texto_livre": "nao"}), em=EM, sintetico_sp="7:20",
                      carregado_em=AGORA)
        c = sqlite3.connect(str(self.db))
        try:
            com, na_sem = c.execute("SELECT SUM(evidence IS NOT NULL), SUM(verdict = 'na' AND evidence IS NULL "
                                    "AND rationale IS NOT NULL) FROM person_behavior_observation").fetchone()
        finally:
            c.close()
        self.assertGreater(com, 0)
        self.assertGreater(na_sem, 0)
        self.assertNotIn("textos", r)  # o fictício não tem o que mascarar


class Tabela(unittest.TestCase):
    def test_a_versao_anterior_falha_sem_apagar(self):
        """Os nomes em inglês ainda não têm versão anterior (`VERSOES_ANTERIORES` vazio): a de mentira é a de antes da
        D117, sem os dois textos."""
        pasta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, pasta, True)
        db = pasta / "t.db"
        antigas = tuple(x for x, _ in tp.TABELAS["person_behavior_observation"][0] if x not in tp.CAMPOS_DE_TEXTO)
        c = sqlite3.connect(str(db))
        c.execute(f"CREATE TABLE person_behavior_observation ({', '.join(antigas)})")
        c.commit()
        c.close()
        with mock.patch.dict(tp.VERSOES_ANTERIORES, {"person_behavior_observation": antigas}), \
                self.assertRaisesRegex(tp.ErroDoDestino, "versão anterior"):
            sqlite.Adaptador({"arquivo": db, "texto_livre": "nao"}).preparar()
        self.assertEqual([x for x, _ in tp.TABELAS["person_behavior_observation"][0] if x not in antigas],
                         ["evidence", "rationale"])

    def test_o_apagar_alcanca_os_textos(self):
        # a tabela está no apagar: a linha sai inteira, com os dois textos
        self.assertIn("person_behavior_observation", tp.DO_APAGAR)

    def test_a_semantica_diz_o_acesso_restrito(self):
        """Fase 7: o teste olha a peça `person_behavior_observation` (o `carregar` devolve {pecas, ...}); antes, olhava a
        semântica inteira, e passava pelas outras peças mesmo sem a promessa da D117 nesta."""
        peca = semantica.carregar()["pecas"]["person_behavior_observation"]
        acesso = semantica.texto(peca.get("acesso"))
        self.assertTrue(acesso.lower().startswith("restrito"), acesso)
        for palavra in ("evidência", "justificativa"):
            self.assertIn(palavra, acesso)
        self.assertEqual(set(peca["colunas"]) & {"evidence", "rationale"}, {"evidence", "rationale"})
        for coluna in ("evidence", "rationale"):
            self.assertIn("restrit", json.dumps(peca["colunas"][coluna], ensure_ascii=False).lower(), coluna)

    def test_a_plataforma_so_muda_quando_ha_texto_vencido(self):
        class Ex:
            def __init__(self, n):
                self.n, self.feito = n, []

            def sql(self, texto, parametros=None):
                self.feito.append(texto)
                return [(self.n,)] if texto.startswith("SELECT COUNT") else []

            def fonte_temporaria(self, *a):
                pass
        # D118: as duas tabelas com texto, cada uma contada antes (o dublê dá a mesma contagem às duas)
        self.assertEqual(tp.TABELAS_COM_TEXTO, ("person_behavior_observation", "new_behavior_observation"))
        for n, muda in ((0, False), (2, True)):
            ex = Ex(n)
            d = databricks.Adaptador({"catalogo": "cat_teste", "schema": "sch_teste", "texto_livre": "nao"}, ex)
            self.assertEqual(d.limpar_textos("2026-06-01"), n * len(tp.TABELAS_COM_TEXTO))
            atualizadas = [t for t in ex.feito if t.startswith("UPDATE")]
            self.assertEqual(len(atualizadas), len(tp.TABELAS_COM_TEXTO) if muda else 0)
            for tabela in tp.TABELAS_COM_TEXTO:
                self.assertEqual(any(tabela in t for t in atualizadas), muda)
            self.assertEqual(any(t.startswith("VACUUM") for t in ex.feito), muda)


if __name__ == "__main__":
    unittest.main()
