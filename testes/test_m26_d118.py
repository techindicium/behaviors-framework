"""D118 (decisão do produto, 2026-11-25, em continuidade à D117): a `descoberta_ocorrencia` ganha o time da pessoa no
dia da conversa (`time_id_no_momento`), o trecho que sustenta o padrão (`evidencia`) e o porquê curto
(`justificativa`), com as regras da D117: a máscara e os termos de novo, nulo com termo, a retenção dos textos, o
apagar e o acesso restrito; o padrão de risco crítico sem trecho (S2). E a descoberta sintética, com até 12 meses, para
a demonstração. Nada de rede, nada de relógio; só dados inventados.

Desde a junção de 2026-11-25, a tabela é a `new_behavior_observation`, em inglês: `team_id_at_time`, `evidence` e
`rationale`. O candidato que entra no `aplicar_classificacao` segue nos nomes de dentro."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "plataforma" / "pessoas"
sys.path.insert(0, str(PESSOAS))

import contrato  # noqa: E402
import descoberta  # noqa: E402
import descoberta_sintetica as ds  # noqa: E402
import job  # noqa: E402
import mascara  # noqa: E402
import semantica  # noqa: E402
import tabelas_pessoas as tp  # noqa: E402
from adaptadores import sqlite  # noqa: E402
from fontes import sintetico  # noqa: E402

AGORA = "2026-11-30T09:00:00Z"
EM = "2026-11-30"
SAL = b"sal-de-teste-d118"
PID = "a" * 64
CID = "b" * 64


def _destino(pasta: str, nome: str = "d.db"):
    return sqlite.Adaptador({"arquivo": str(Path(pasta) / nome), "texto_livre": "nao"})


class Tabela(unittest.TestCase):
    def test_as_colunas_novas_e_sem_versao_anterior(self):
        colunas = [c for c, _ in tp.TABELAS["new_behavior_observation"][0]]
        for c in ("team_id_at_time", "evidence", "rationale"):
            self.assertIn(c, colunas)
        self.assertEqual(tp.TABELAS["new_behavior_observation"][1], ("variation_id", "conversation_id"))
        self.assertEqual(colunas, [c for c, _ in descoberta.COLUNAS_OCORRENCIA])
        # o nome em inglês começa sem versão anterior (a `descoberta_ocorrencia` de antes é outra tabela)
        self.assertNotIn("new_behavior_observation", tp.VERSOES_ANTERIORES)
        self.assertIn("new_behavior_observation", tp.TABELAS_COM_TEXTO)
        self.assertIn("new_behavior_observation", tp.DO_APAGAR)

    def test_os_tetos_sao_os_do_contrato(self):
        self.assertEqual(descoberta.EVIDENCIA_MAXIMA, contrato.EVIDENCIA_MAXIMA)
        self.assertEqual(descoberta.JUSTIFICATIVA_MAXIMA, contrato.JUSTIFICATIVA_MAXIMA)

    def test_a_semantica_diz_o_acesso_restrito(self):
        cols = semantica.carregar()["pecas"]["new_behavior_observation"]["colunas"]
        for c in ("evidence", "rationale"):
            self.assertIn("restrito", cols[c]["descricao"]["pt"])
            self.assertIn("D118", cols[c]["descricao"]["pt"])
        self.assertIn("team_id_at_time", cols)

    def test_a_retencao_alcanca_a_descoberta(self):
        with tempfile.TemporaryDirectory() as d:
            dest = _destino(d)
            dest.preparar()
            base = {"new_behavior_id": "g-1", "person_id": PID, "team_id_at_time": "time-x", "reason": "sample",
                    "event_refs": "E0001", "loaded_at": AGORA}
            dest.gravar_ocorrencias_descoberta([
                {**base, "variation_id": "g-1", "conversation_id": CID, "day": "2026-01-10",
                 "evidence": "um trecho antigo.", "rationale": "um porquê antigo."},
                {**base, "variation_id": "g-1", "conversation_id": "c" * 64, "day": "2026-11-10",
                 "evidence": "um trecho novo.", "rationale": "um porquê novo."}])
            self.assertEqual(dest.limpar_textos("2026-06-01"), 1)
            linhas = {o["day"][:10]: o for o in dest.ocorrencias_descoberta()}
            self.assertIsNone(linhas["2026-01-10"]["evidence"])
            self.assertIsNone(linhas["2026-01-10"]["rationale"])
            self.assertEqual(linhas["2026-01-10"]["team_id_at_time"], "time-x")  # a linha fica
            self.assertEqual(linhas["2026-11-10"]["evidence"], "um trecho novo.")
            self.assertEqual(dest.limpar_textos("2026-06-01"), 0)


class Textos(unittest.TestCase):
    def test_mascara_termo_risco_e_teto(self):
        linhas = [
            {"variation_id": "g-a", "evidence": "manda para fulano@exemplo.com o resumo.", "rationale": "ok."},
            {"variation_id": "g-b", "evidence": "pede ao time financeiro a tabela.", "rationale": "porquê."},
            {"variation_id": "g-c", "evidence": "cola o trecho.", "rationale": "porquê crítico."},
            {"variation_id": "g-d", "evidence": "x" * 500, "rationale": "   "}]
        riscos = {"g-a": "nenhum", "g-b": "nenhum", "g-c": "credencial", "g-d": "nenhum"}
        termos = descoberta.termos_proibidos(["financeiro"])
        conta = descoberta.textos_da_descoberta(linhas, riscos, termos, descoberta.tipos_criticos())
        self.assertNotIn("fulano@exemplo.com", linhas[0]["evidence"])
        self.assertEqual(linhas[0]["evidence"], mascara.Mascara().texto("manda para fulano@exemplo.com o resumo."))
        self.assertIsNone(linhas[1]["evidence"])
        self.assertEqual(linhas[1]["rationale"], "porquê.")
        self.assertIsNone(linhas[2]["evidence"])
        self.assertIsNone(linhas[2]["rationale"])
        self.assertEqual(len(linhas[3]["evidence"]), descoberta.EVIDENCIA_MAXIMA)
        self.assertIsNone(linhas[3]["rationale"])
        self.assertEqual(conta, {"mascarados": 1, "nulos_por_termo": 1, "nulos_por_risco": 2})

    def test_o_termo_na_borda_do_corte_nao_escapa(self):
        # aa, nota 2: o termo é conferido no texto inteiro, antes do corte de 200
        texto = "a" * 190 + " pede ao time financeiro a tabela."
        self.assertFalse(descoberta._tem_termo(descoberta._cortar(texto, descoberta.EVIDENCIA_MAXIMA),
                                               descoberta.termos_proibidos(["financeiro"])))
        linhas = [{"variation_id": "g-a", "evidence": texto, "rationale": None}]
        conta = descoberta.textos_da_descoberta(linhas, {}, descoberta.termos_proibidos(["financeiro"]), [])
        self.assertIsNone(linhas[0]["evidence"])
        self.assertEqual(conta["nulos_por_termo"], 1)

    def test_a_s2_usa_o_pior_risco(self):
        # aa, nota 1: o candidato `nenhum` juntado a um grupo `credencial` fica sem texto
        estado = descoberta.estado_novo()
        estado["grupos"]["g-x"] = {"risco_tipo": "credencial"}
        estado["variantes"]["v-y"] = {"risco_tipo": "nenhum", "grupo_id": "g-x"}
        linha = {"variation_id": "v-y", "new_behavior_id": "g-x", "evidence": "um trecho.", "rationale": "um porquê."}
        riscos = {"v-y": descoberta.riscos_da_linha(estado, linha, "nenhum")}
        self.assertEqual(set(riscos["v-y"]), {"nenhum", "credencial"})
        conta = descoberta.textos_da_descoberta([linha], riscos, [], descoberta.tipos_criticos())
        self.assertEqual((linha["evidence"], linha["rationale"]), (None, None))
        self.assertEqual(conta["nulos_por_risco"], 2)

    def test_a_linha_leva_o_time_e_os_textos(self):
        estado = descoberta.estado_novo()
        cand = {"candidato_id": "c-1", "conversa_id": CID, "pessoa_id": PID, "dia": "2026-11-10",
                "motivo": "sorteio", "refs": ["E0002"], "nome": "um-padrao", "intencao": "faz algo.",
                "gatilho": "g", "ato": "a", "situacao": "s", "modo": "m", "parece": "boa_pratica",
                "risco_tipo": "nenhum", "evidencia": "o trecho.", "justificativa": "o porquê."}
        linha = descoberta.aplicar_classificacao(estado, cand, {"classe": "novo"}, SAL, AGORA, None, "time-y")
        self.assertEqual([c for c, _ in tp.TABELAS["new_behavior_observation"][0]], list(linha))
        self.assertEqual((linha["team_id_at_time"], linha["evidence"], linha["rationale"], linha["reason"]),
                         ("time-y", "o trecho.", "o porquê.", "sample"))
        sem = {k: v for k, v in cand.items() if k not in ("evidencia", "justificativa")}  # rodada de antes da D118
        linha = descoberta.aplicar_classificacao(estado, {**sem, "candidato_id": "c-2"}, {"classe": "novo"}, SAL,
                                                 AGORA)
        self.assertEqual((linha["team_id_at_time"], linha["evidence"], linha["rationale"]), (None, None, None))

    def test_o_fecho_nao_traz_texto(self):
        entrada = {"conversa_id": CID, "pessoa_id": PID, "dia": "2026-11-10", "contagem": {"candidatos": 1},
                   "candidatos": [{"ordem": 1, "nome": "um-padrao", "intencao": "faz algo.", "gatilho": "g",
                                   "ato": "a", "situacao": "s", "modo": "m", "parece": "boa_pratica",
                                   "risco_tipo": "nenhum"}]}
        cands, _ = descoberta.candidatos_do_fecho([entrada], [], SAL)
        self.assertEqual(len(cands), 1)
        self.assertIsNone(cands[0]["evidencia"])
        self.assertIsNone(cands[0]["justificativa"])


class Sintetico(unittest.TestCase):
    def test_sem_meses_as_linhas_de_antes(self):
        self.assertEqual(sintetico.gerar(7, 12), sintetico.gerar(7, 12, meses=None))
        self.assertEqual(sintetico.janela(), (sintetico.INICIO, sintetico.DIAS))
        self.assertEqual(job.sintetico_partes("7:12"), (7, 12, None))
        self.assertEqual(job.conversas_max_dos_meses(None), 8)

    def test_doze_meses(self):
        inicio, dias = sintetico.janela(12)
        self.assertEqual(inicio.isoformat(), "2025-12-01")
        self.assertEqual(dias, 365)
        linhas = sintetico.gerar(7, 30, conversas_max=job.conversas_max_dos_meses(12), meses=12)
        meses = {l["dia"][:7] for l in linhas if l["tipo"] == "conversa"}
        self.assertEqual(len(meses), 12)
        self.assertEqual(job.sintetico_partes("7:30:12"), (7, 30, 12))
        for errado in ("7:30:0", "7:30:13", "7:30:x", "7:30:1:2"):
            with self.assertRaises(ValueError):
                job.sintetico_partes(errado)
        with self.assertRaises(ValueError):
            sintetico.janela(13)

    def test_os_textos_ficticios_passam_pela_mascara_e_nos_tetos(self):
        m = mascara.Mascara()
        for nome, p in list(ds.PADROES.items()) + [ds.RARO, ds.RARO_DO_CATALOGO]:
            for ev, ju in p["textos"]:
                self.assertEqual(m.texto(ev), ev, nome)
                self.assertEqual(m.texto(ju), ju, nome)
                self.assertLessEqual(len(ev), descoberta.EVIDENCIA_MAXIMA)
                self.assertLessEqual(len(ju), descoberta.JUSTIFICATIVA_MAXIMA)
            if descoberta.RISCO_NIVEL[p["risco_tipo"]] == "critico":
                self.assertEqual(p["textos"], (), nome)  # S2: o crítico não tem trecho
            self.assertIn(p["parece"], descoberta.PARECE)
            self.assertIn(p["risco_tipo"], descoberta.RISCO_TIPOS)

    def test_a_descoberta_sintetica_no_job(self):
        with tempfile.TemporaryDirectory() as d:
            resumos, tabelas = [], []
            for n in (1, 2):
                dest = _destino(d, f"{n}.db")
                resumos.append(job.rodar(dest, sintetico_sp="7:30", em=EM, carregado_em=AGORA))
                tabelas.append((dest.ocorrencias_descoberta(), dest.descoberta_do_enablement()))
            self.assertEqual(tabelas[0], tabelas[1])  # determinística
            r = resumos[0]["descoberta_sintetica"]
            self.assertNotIn("falhas", resumos[0])
            self.assertEqual(resumos[0]["fontes"]["sintetico"]["marca"], "sintetico:7:30")
            ocorrencias, publicadas = tabelas[0]
            self.assertEqual(r["ocorrencias"], len(ocorrencias))
            self.assertTrue(all(o["team_id_at_time"] for o in ocorrencias))
            self.assertTrue(any(o["evidence"] for o in ocorrencias))
            self.assertTrue(any(o["reason"] == "signal" for o in ocorrencias))
            criticos = set(descoberta.tipos_criticos())
            estado, _ = ds.gerar(sintetico.gerar(7, 30), sintetico.SAL, AGORA)
            riscos = {**{k: g["risco_tipo"] for k, g in estado["grupos"].items()},
                      **{k: v["risco_tipo"] for k, v in estado["variantes"].items()}}
            for o in ocorrencias:
                if riscos.get(o["variation_id"]) in criticos:
                    self.assertIsNone(o["evidence"])
                    self.assertIsNone(o["rationale"])
            cands = [descoberta.da_tabela(c, descoberta.DE_PARA_BEHAVIOR_NOVO) for c in publicadas["new_behavior"]]
            visiveis = [c for c in cands if c["publicado_como"] == "visivel"]
            self.assertGreaterEqual(len(visiveis), 5)
            self.assertTrue(all(c["pessoas_distintas"] for c in visiveis))  # o K de 3 pessoas
            self.assertTrue(any(c["times_distintos"] for c in visiveis))
            self.assertTrue(any(c["parece"] == "ma_pratica" for c in visiveis))
            self.assertEqual(sum(c["publicado_como"] == "alerta" for c in cands), 2)
            self.assertEqual(sum(c["publicado_como"] == "ja_no_catalogo" for c in cands), 1)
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
            r = job.rodar(dest, sintetico_sp="7:30", em=EM, carregado_em=AGORA, restrito=restrito)
            self.assertNotIn("descoberta_sintetica", r)
            self.assertNotIn("descoberta_sintetica", r.get("falhas", {}))
            self.assertEqual(dest.ocorrencias_descoberta(), [])
            self.assertEqual(dest.descoberta_do_enablement()["new_behavior"], [])

    def test_os_meses_no_job(self):
        with tempfile.TemporaryDirectory() as d:
            dest = _destino(d)
            r = job.rodar(dest, sintetico_sp="7:30:12", em=EM, carregado_em=AGORA)
            self.assertEqual(r["fontes"]["sintetico"]["marca"], "sintetico:7:30:12")
            ocorrencias = dest.ocorrencias_descoberta()
            self.assertEqual(len({str(o["day"])[:7] for o in ocorrencias}), 12)
            # D117 e D118: o trecho com mais de 180 dias já sai nulo na mesma rodada
            for o in ocorrencias:
                if str(o["day"])[:10] < "2026-06-03":
                    self.assertIsNone(o["evidence"])
            self.assertTrue(any(o["evidence"] for o in ocorrencias))


if __name__ == "__main__":
    unittest.main()
