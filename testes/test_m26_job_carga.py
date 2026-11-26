"""M26, frente 1c: a carga das tabelas de pessoas (`job.py`) no dublê SQLite. O sintético só gera pessoas fictícias;
a entrada de fixture (`consolidado-1c.jsonl`, inventada) entra com as recusadas em código; a carga é idempotente; o
nível observado é gravado para cada pessoa; nada usa a rede nem o relógio."""

from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import socket
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "plataforma" / "pessoas"
sys.path.insert(0, str(PESSOAS))

import job  # noqa: E402
import tabelas_pessoas as tp  # noqa: E402
from adaptadores import sqlite  # noqa: E402

ENTRADA = RAIZ / "testes" / "fixtures" / "pessoas" / "consolidado-1c.jsonl"
EM = "2026-11-30"
AGORA = "2026-11-30T09:00:00Z"
HEX64 = re.compile(r"\b[0-9a-f]{64}\b")


def sem_rede(*a, **k):
    raise AssertionError("a carga tentou usar a rede")


class Carga(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.arquivo = self.pasta / "t.db"
        self.rede = mock.patch.object(socket, "socket", sem_rede)
        self.rede.start()

    def tearDown(self):
        self.rede.stop()
        shutil.rmtree(self.pasta, ignore_errors=True)

    def destino(self):
        return sqlite.Adaptador({"arquivo": self.arquivo, "texto_livre": "nao"})

    def rodar(self, **k):
        return job.rodar(self.destino(), em=EM, carregado_em=AGORA, **k)

    def consulta(self, sql):
        c = sqlite3.connect(str(self.arquivo))
        try:
            return c.execute(sql).fetchall()
        finally:
            c.close()

    def contar(self):
        return {n: self.consulta(f"SELECT COUNT(*) FROM {n}")[0][0] for n in tp.TABELAS}

    def test_sintetico_so_pessoas_ficticias(self):
        r = self.rodar(sintetico_sp="7:20")
        self.assertEqual(r["pessoas"], 20)
        # sem cadastro, o início da observação fica nulo, e a origem diz que é sintético
        self.assertEqual(self.consulta("SELECT DISTINCT observed_since, roster_origin FROM person"),
                         [(None, "sintetico")])
        times = {t for (t,) in self.consulta("SELECT DISTINCT team_id FROM person")}
        self.assertTrue(times <= {t for t, _ in tp.TIMES_FICTICIOS})
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM person_level")[0][0], 20)
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM behavior_catalog")[0][0], 10)

    def test_entrada_com_recusadas_em_codigo(self):
        r = self.rodar(entrada=ENTRADA)
        f = r["fontes"]["entrada"]
        self.assertEqual(f["recusadas"], 4)
        self.assertEqual(f["motivos"], {"fora_do_formato": 1, "conversa_recusada": 1, "campo_proibido": 1,
                                        "nao_e_objeto": 1})
        motivos = {m for (m,) in self.consulta("SELECT reason FROM load_rejected")}
        self.assertTrue(motivos <= set(tp.MOTIVOS))
        self.assertEqual(self.consulta("SELECT DISTINCT roster_origin, team_id FROM person"), [("teste_r2", None)])
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM judged_conversation WHERE conversation_id = '"
                                       + "f" * 64 + "'"),
                         [(0,)])
        despejo = "\n".join(str(l) for n in tp.TABELAS for l in self.consulta(f"SELECT * FROM {n}"))
        self.assertNotIn("valor-cru-de-teste", despejo)
        self.assertNotIn("ontem", despejo)

    def test_carga_idempotente_e_pula_a_mesma_marca(self):
        self.rodar(sintetico_sp="3:4", entrada=ENTRADA)
        antes = self.contar()
        r = self.rodar(sintetico_sp="3:4", entrada=ENTRADA)
        self.assertTrue(r["fontes"]["sintetico"]["pulada"] and r["fontes"]["entrada"]["pulada"])
        self.assertEqual(self.contar(), antes)
        r = self.rodar(sintetico_sp="3:4", entrada=ENTRADA, reler=True)
        self.assertFalse(r["fontes"]["entrada"]["pulada"])
        self.assertEqual(self.contar(), antes)

    def test_nivel_calculado_sobre_a_tabela(self):
        self.rodar(sintetico_sp="7:20")
        situacoes = {s for (s,) in self.consulta("SELECT DISTINCT sample_status FROM person_level")}
        # o catálogo de hoje está todo em calibração: nenhum behavior decide nada
        self.assertEqual(situacoes, {"sem_medidos"})
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM person_level WHERE observed_level IS NOT "
                                       "NULL"), [(0,)])

    def test_janela_conta_pela_judged_conversation(self):
        """Retorno da orquestradora na 1c: a conversa sem ocorrência confirmada fica fora da `person_behavior_observation`, mas
        conta na janela do nível, como na sessão."""
        import contrato
        from fontes import sintetico
        linhas = sintetico.generate(5, 1)
        primeira = next(l["conversation_id"] for l in linhas if l["type"] == "conversa")
        for l in linhas:
            if l["type"] == "ocorrencia" and l["conversation_id"] == primeira:
                l["confirmed"] = False
        entrada = contrato.write_jsonl(linhas, self.pasta / "uma.jsonl")
        self.rodar(entrada=entrada)
        esperado = len({l["conversation_id"] for l in linhas if l["type"] == "conversa" and "2026-09-01" <= l["day"] <= EM})
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM person_behavior_observation WHERE conversation_id = '"
                                       + primeira + "'"), [(0,)])
        self.assertEqual(self.consulta("SELECT conversations_in_window FROM person_level"), [(esperado,)])

    def test_entrada_nova_retira_o_que_saiu(self):
        """C1 da 7a: retirar uma conversa ou uma pessoa é mandar a entrada sem ela. A conversa sai da
        `judged_conversation`, da `person_behavior_observation` e do nível; a pessoa que sai inteira não deixa linha."""
        import contrato
        from fontes import sintetico
        linhas = sintetico.generate(5, 2)
        conversas = [l["person_id"] for l in linhas if l["type"] == "conversa"]
        p1, p2 = sorted(set(conversas), key=lambda p: (-conversas.count(p), p))  # p1 com mais conversas
        self.assertGreater(conversas.count(p1), 1)
        sai = max((l["day"], l["conversation_id"]) for l in linhas if l["type"] == "conversa" and l["person_id"] == p1)[1]
        self.rodar(entrada=contrato.write_jsonl(linhas, self.pasta / "a.jsonl"))
        (antes,), = self.consulta(f"SELECT conversations_in_window FROM person_level WHERE person_id = '{p1}'")
        nova = [l for l in linhas if l["conversation_id"] != sai and l["person_id"] != p2]
        self.rodar(entrada=contrato.write_jsonl(nova, self.pasta / "b.jsonl"))
        for tabela in ("judged_conversation", "person_behavior_observation"):
            self.assertEqual(self.consulta(f"SELECT COUNT(*) FROM {tabela} WHERE conversation_id = '{sai}'"), [(0,)])
        self.assertEqual(self.consulta(f"SELECT conversations_in_window FROM person_level WHERE person_id = "
                                       f"'{p1}'"), [(antes - 1,)])
        for tabela in ("person", "judged_conversation", "person_behavior_observation", "person_level"):
            self.assertEqual(self.consulta(f"SELECT COUNT(*) FROM {tabela} WHERE person_id = '{p2}'"), [(0,)], tabela)

    def test_data_invalida_falha_antes_de_gravar(self):
        with self.assertRaises(ValueError):
            job.rodar(self.destino(), sintetico_sp="1:1", em="30/11/2026", carregado_em=AGORA)
        self.assertFalse(self.arquivo.exists())

    def test_sintetico_mal_escrito(self):
        for errado in ("7", "a:b", "7:0", "7:5000"):
            with self.subTest(errado), self.assertRaises(ValueError):
                job.semente_e_pessoas(errado)

    def test_linha_de_comando_so_contagens(self):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = job.main(["--destino", f"sqlite:{self.arquivo}", "--sintetico", "7:5", "--entrada",
                               str(ENTRADA), "--em", EM])
        self.assertEqual(codigo, 0)
        texto = saida.getvalue()
        self.assertIsNone(HEX64.search(texto))
        self.assertEqual(json.loads(texto)["pessoas"], 7)

    def test_linha_de_comando_falha_sem_texto(self):
        erro = io.StringIO()
        with contextlib.redirect_stderr(erro), contextlib.redirect_stdout(io.StringIO()):
            codigo = job.main(["--destino", f"sqlite:{self.arquivo}", "--entrada",
                               str(self.pasta / "nao-existe.jsonl"), "--em", EM])
        self.assertEqual(codigo, 2)
        self.assertNotIn("nao-existe", erro.getvalue())

    def test_o_destino_da_linha_de_comando_e_um_adaptador(self):
        """Fase 3 (nomes fora do núcleo): o destino local vem por nome, de adaptadores/; o job não importa nenhum."""
        for errado in ("sem-dois-pontos", "nao_existe:x.db", "origem_github:x.db", ":x.db"):
            with self.subTest(errado):
                erro = io.StringIO()
                with contextlib.redirect_stderr(erro), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(job.main(["--destino", errado, "--sintetico", "7:5", "--em", EM]), 2)
                self.assertNotIn("x.db", erro.getvalue())
        self.assertFalse(self.arquivo.exists())


class EntradaDaPlataforma(unittest.TestCase):
    """O ponto de entrada do job na plataforma, com um executor que só anota (sem Spark)."""

    def test_falha_so_com_o_tipo(self):
        from adaptadores import databricks_job

        class Quebra:
            def sql(self, texto, parametros=None):
                raise RuntimeError("valor-cru-de-teste")

            def fonte_temporaria(self, *a):
                raise RuntimeError("valor-cru-de-teste")

        a = databricks_job.argumentos(["--catalogo", "c", "--schema", "s", "--sintetico", "1:1", "--em", EM])
        r = databricks_job.rodar(a, Quebra())
        self.assertIn("falha", r)
        self.assertNotIn("valor-cru-de-teste", r["falha"])
        # o ErroDoDestino diz a operação que caiu (retorno da primeira rodada na plataforma)
        self.assertEqual(r["falha"], "carga: ErroDoDestino: preparar: as colunas de behavior_catalog: a "
                                     "plataforma recusou (RuntimeError)")

    def test_texto_livre_so_nao(self):
        from adaptadores import databricks_job
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            databricks_job.argumentos(["--catalogo", "c", "--schema", "s", "--texto-livre", "sim"])

    def test_parametros_do_3b_vazios_valem_o_padrao(self):
        """O job passa o parâmetro vazio quando ninguém o preenche: vale o padrão, nunca um erro."""
        from adaptadores import databricks, databricks_job
        a = databricks_job.argumentos(["--catalogo", "c", "--schema", "s", "--restrito", "",
                                       "--retencao-historico-horas", "", "--rejulgar", "nao"])
        self.assertEqual(a.retencao_historico_horas, databricks.RETENCAO_PADRAO_HORAS)
        self.assertFalse(a.restrito)
        self.assertEqual(databricks_job._config(a), {})

    def test_parametros_do_3b_chegam_ao_destino_e_ao_job(self):
        from adaptadores import databricks_job
        a = databricks_job.argumentos(["--catalogo", "c", "--schema", "s", "--retencao-historico-horas", "720",
                                       "--teto-por-pessoa", "3", "--orcamento-conversas", "40"])
        self.assertEqual(a.retencao_historico_horas, 720)
        self.assertEqual(databricks_job._config(a), {"teto_por_pessoa": 3, "orcamento_conversas": 40})
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            databricks_job.argumentos(["--catalogo", "c", "--schema", "s", "--retencao-historico-horas", "-1"])

    def test_parametros_do_custo(self):
        """3b-custo: vazios valem o padrão; os preços vêm de um arquivo e passam pela conferência do prices/1."""
        from adaptadores import databricks_job
        a = databricks_job.argumentos(["--catalogo", "c", "--schema", "s", "--precos", "", "--folga-dias", "",
                                       "--limiar-divergencia", ""])
        self.assertEqual(databricks_job._config(a), {})
        self.assertIsNone(databricks_job.ler_precos(a.precos))
        a = databricks_job.argumentos(["--catalogo", "c", "--schema", "s", "--folga-dias", "3",
                                       "--limiar-divergencia", "0.25"])
        self.assertEqual(databricks_job._config(a), {"folga_dias": 3, "limiar_divergencia": 0.25})
        pasta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, pasta, True)
        arquivo = pasta / "precos.json"
        arquivo.write_bytes(json.dumps({"schema": "prices/1", "version": 1, "currency": "USD", "exchange_rate_brl": "A_CONFIRMAR",
                                        "models": {}}).encode("utf-8"))
        self.assertEqual(databricks_job.ler_precos(str(arquivo))["version"], 1)
        arquivo.write_bytes(b'{"schema": "outro"}')
        with self.assertRaises(ValueError):
            databricks_job.ler_precos(str(arquivo))
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            databricks_job.argumentos(["--catalogo", "c", "--schema", "s", "--limiar-divergencia", "-0.1"])


if __name__ == "__main__":
    unittest.main()
