"""Fase 5: a chave dos textos individuais (decisão 4 do prompt do repositório; D117, D118) e o idioma das saídas.

Ligada (o padrão deste repositório), a `pessoa_ocorrencia` e a `descoberta_ocorrencia` levam o trecho (`evidencia`) e o
porquê (`justificativa`). Desligada (a Instalação que promete só números somados, como o BEP), os dois saem nulos, e o
que já estava gravado vira nulo na rodada. Só dados inventados; nada de rede nem de relógio."""

from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "plataforma" / "pessoas"
sys.path.insert(0, str(PESSOAS))

import catalogo  # noqa: E402
import contrato  # noqa: E402
import descoberta as d  # noqa: E402
import job  # noqa: E402
import tabelas_pessoas as tp  # noqa: E402
import textos  # noqa: E402
from adaptadores import databricks_job, sqlite  # noqa: E402

AGORA = "2026-11-30T09:00:00Z"
EM = "2026-11-30"
CAT = catalogo.carregar()
PID = "a" * 64
CID = "b" * 64


def conversa():
    return {"esquema": contrato.ESQUEMA_CONSOLIDADO, "tipo": "conversa", "conversa_id": CID, "pessoa_id": PID,
            "superficie": "cowork", "fonte_tipo": "conversa_pronta", "adaptador": None, "contexto_bep": "sim",
            "degrau": 2, "eventos": 30, "dimensoes_com_gatilho": [CAT[0]["dimensao"]],
            "julgado_em": "2026-11-20T10:00:00Z", "dia": "2026-11-20", "versao_catalogo": CAT[0]["versao_catalogo"],
            "versao_juiz": "pessoas-1.0", "juizes": 1, "estado": "julgada"}


def ocorrencia(n, **troca):
    l = {"esquema": contrato.ESQUEMA_CONSOLIDADO, "tipo": "ocorrencia", "conversa_id": CID, "pessoa_id": PID,
         "behavior": CAT[0]["name"], "dimensao": CAT[0]["dimensao"], "n": n, "veredito": "true", "motivo_na": None,
         "clausula_id": None, "ref": "E0003", "etapa": 2, "conduzida": False, "confirmada": True,
         "julgado_por": "modelo"}
    l.update(troca)
    return l


class Carga(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.pasta, True)
        self.db = self.pasta / "t.db"
        self.entrada = self.pasta / "c.jsonl"
        linhas = [conversa(), ocorrencia(1, evidencia="confere os totais", justificativa="Conferiu antes."),
                  ocorrencia(2, evidencia="pede a conta aberta", justificativa="Pediu a conta.")]
        self.entrada.write_bytes("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in linhas).encode("utf-8"))

    def rodar(self, **k):
        return job.rodar(sqlite.Adaptador({"arquivo": self.db, "texto_livre": "nao"}), em=EM, entrada=self.entrada,
                         carregado_em=AGORA, **k)

    def consultar(self, sql):
        c = sqlite3.connect(str(self.db))
        try:
            return c.execute(sql).fetchall()
        finally:
            c.close()

    def textos(self):
        return self.consultar("SELECT n, evidencia, justificativa FROM pessoa_ocorrencia ORDER BY n")

    def test_ligada_por_padrao(self):
        self.assertIs(job.PADROES["textos_individuais"], True)
        self.rodar()
        self.assertEqual(self.textos(), [(1, "confere os totais", "Conferiu antes."),
                                         (2, "pede a conta aberta", "Pediu a conta.")])

    def test_desligada_os_dois_saem_nulos(self):
        r = self.rodar(config={"textos_individuais": False})
        self.assertEqual(self.textos(), [(1, None, None), (2, None, None)])  # a linha fica, com os códigos
        self.assertEqual(r["textos"]["desligados"], 4)
        self.assertNotIn("confere", json.dumps(r))  # o resumo só tem contagens

    def test_desligar_depois_tira_o_que_ja_estava_gravado(self):
        self.rodar()
        r = self.rodar(config={"textos_individuais": False})  # a mesma entrada: pulada, mas o texto antigo sai
        self.assertTrue(r["fontes"]["entrada"]["pulada"])
        self.assertEqual(self.textos(), [(1, None, None), (2, None, None)])
        self.assertEqual(r["textos_desligados"], 2)
        self.assertNotIn("textos_desligados", self.rodar(config={"textos_individuais": False}))  # nada mais a tirar

    def test_a_descoberta_sintetica_tambem(self):
        job.rodar(sqlite.Adaptador({"arquivo": self.db, "texto_livre": "nao"}), em=EM, sintetico_sp="7:20",
                  carregado_em=AGORA, config={"textos_individuais": False})
        n, com = self.consultar("SELECT COUNT(*), SUM(evidencia IS NOT NULL OR justificativa IS NOT NULL) "
                                "FROM descoberta_ocorrencia")[0]
        self.assertGreater(n, 0)
        self.assertEqual(com or 0, 0)
        self.assertEqual(self.consultar("SELECT COUNT(*) FROM pessoa_ocorrencia WHERE evidencia IS NOT NULL "
                                        "OR justificativa IS NOT NULL")[0][0], 0)

    def test_a_chave_e_um_logico(self):
        for ruim in ("nao", 0, None, "false"):
            with self.subTest(ruim=ruim), self.assertRaises(ValueError):
                job._config({"textos_individuais": ruim})
        self.assertIs(job._config({"textos_individuais": False})["textos_individuais"], False)


class Consolidar(unittest.TestCase):
    """A descoberta de verdade (`consolidar`) também respeita a chave."""

    class Destino:
        def __init__(self):
            self.occ, self.publicado = [], None

        def individuais(self):
            return {"pessoa": [{"pessoa_id": PID, "time_id": None}], "conversa_julgada": []}

        def gravar_ocorrencias_descoberta(self, linhas):
            self.occ += [dict(l) for l in linhas]

        def ocorrencias_descoberta(self):
            return self.occ

        def publicar_descoberta(self, dados):
            self.publicado = dados

    def _rodada(self, base: Path) -> Path:
        rodada = base / "descoberta" / "rodadas" / EM
        (rodada / "respostas" / "classificador").mkdir(parents=True)
        cand = {"candidato_id": "c-1", "conversa_id": CID, "pessoa_id": PID, "dia": "2026-11-20", "motivo": "sorteio",
                "refs": ["E0001"], "nome": "pede-a-conta-aberta", "intencao": "Pede a conta passo a passo.",
                "gatilho": "Quando recebe um total.", "ato": "Pede os passos.", "situacao": "Um fechamento.",
                "modo": "Acerto: vê a conta. Prova: o pedido logo depois do total.", "parece": "boa_pratica",
                "risco_tipo": "nenhum", "evidencia": "me mostra a conta", "justificativa": "Pediu a conta.",
                "parecidos": []}
        (rodada / "candidatos.json").write_bytes(json.dumps([cand]).encode("utf-8"))
        (rodada / "respostas" / "classificador" / "c-1.json").write_bytes(json.dumps(
            {"classe": "novo", "alvo": None, "motivo": "Pedir a conta aberta; nada da lista cobre."}).encode("utf-8"))
        return rodada

    def test_desligada_a_ocorrencia_sai_sem_os_textos(self):
        for ligada in (True, False):
            with self.subTest(ligada=ligada):
                base = Path(tempfile.mkdtemp())
                self.addCleanup(shutil.rmtree, base, True)
                destino = self.Destino()
                r = d.consolidar(self._rodada(base), destino, d.arquivo_do_estado(base), b"sal-de-teste", [], None,
                                 AGORA, textos_individuais=ligada)
                (linha,) = destino.occ
                if ligada:
                    self.assertEqual((linha["evidencia"], linha["justificativa"]),
                                     ("me mostra a conta", "Pediu a conta."))
                    self.assertNotIn("desligados", r["textos"])
                else:
                    self.assertEqual((linha["evidencia"], linha["justificativa"]), (None, None))
                    self.assertEqual(r["textos"]["desligados"], 2)


class Tabelas(unittest.TestCase):
    def test_sem_textos(self):
        linhas = [{"evidencia": "x", "justificativa": None}, {"n": 1}]
        self.assertEqual(tp.sem_textos(linhas), 1)
        self.assertEqual(linhas, [{"evidencia": None, "justificativa": None},
                                  {"n": 1, "evidencia": None, "justificativa": None}])
        self.assertEqual(tp.CAMPOS_DE_TEXTO, ("evidencia", "justificativa"))


class Implantacao(unittest.TestCase):
    """As duas chaves são variáveis da implantação no exemplo de bundle, e o job as passa ao `job.rodar`."""

    def test_os_argumentos(self):
        base = ["--catalogo", "c", "--schema", "s"]
        self.assertEqual(databricks_job._config(databricks_job.argumentos(base)), {})
        a = databricks_job.argumentos(base + ["--textos-individuais", "nao", "--idioma", "en"])
        self.assertEqual(databricks_job._config(a), {"textos_individuais": False, "idioma": "en"})
        with self.assertRaises(SystemExit):
            databricks_job.argumentos(base + ["--textos-individuais", "talvez"])

    def test_o_bundle(self):
        t = (RAIZ / "instalacao" / "exemplo-databricks" / "databricks.yml").read_bytes().decode("utf-8")
        t = t.replace("\r\n", "\n")
        self.assertRegex(t, r"\n  textos_individuais:\n\s+description: .+\n\s+default: sim\n")
        self.assertRegex(t, r"\n  idioma:\n\s+description: .+\n\s+default: pt\n")
        self.assertIn("- --textos-individuais\n              - ${var.textos_individuais}\n", t)
        self.assertIn("- --idioma\n              - ${var.idioma}\n", t)
        # crítica da fase 5: os termos proibidos da configuração, por um arquivo fora do git
        self.assertRegex(t, r"\n  termos_proibidos:\n\s+description: .+\n\s+default: \"\"\n")
        self.assertIn("- --termos-proibidos\n              - ${var.termos_proibidos}\n", t)
        self.assertEqual(databricks_job.argumentos(["--catalogo", "c", "--schema", "s"]).termos_proibidos, "")
        self.assertEqual(databricks_job.ler_termos(""), [])


class Idioma(unittest.TestCase):
    def test_a_chave_do_idioma(self):
        self.assertEqual(job.PADROES["idioma"], "pt")
        self.assertEqual(job._config({"idioma": "en"})["idioma"], "en")
        with self.assertRaises(ValueError):
            job._config({"idioma": "fr"})

    def test_o_en_cai_no_pt(self):
        pt, en = textos.carregar("pt"), textos.carregar("en")
        self.assertTrue(pt)
        self.assertEqual(set(en), set(pt))  # a chave que falta no `en` vem do português
        if not (textos.PASTA / "en.json").is_file():
            self.assertEqual(en, pt)
        self.assertEqual(textos.texto("verificar.falhou", passo=2), "Verificação: parou no passo 2.")
        with self.assertRaises(KeyError):
            textos.texto("nao.existe")
        with self.assertRaises(ValueError):
            textos.carregar("fr")

    def test_os_textos_sao_limpos(self):
        """Nenhum texto de saída leva dado, nome de ferramenta nem chave sem texto."""
        import mascara
        m = mascara.Mascara()
        for chave, valor in textos.carregar("pt").items():
            with self.subTest(chave):
                self.assertTrue(valor.strip())
                self.assertEqual(m.texto(valor), valor)


if __name__ == "__main__":
    unittest.main()
