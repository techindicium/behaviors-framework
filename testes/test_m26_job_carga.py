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
PESSOAS = RAIZ / "platform" / "people"
sys.path.insert(0, str(PESSOAS))

import job  # noqa: E402
import people_tables as tp  # noqa: E402
from adapters import sqlite  # noqa: E402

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
        return sqlite.Adapter({"file": self.arquivo, "free_text": "no"})

    def rodar(self, **k):
        return job.run(self.destino(), as_of=EM, loaded_at=AGORA, **k)

    def consulta(self, sql):
        c = sqlite3.connect(str(self.arquivo))
        try:
            return c.execute(sql).fetchall()
        finally:
            c.close()

    def contar(self):
        return {n: self.consulta(f"SELECT COUNT(*) FROM {n}")[0][0] for n in tp.TABLES}

    def test_sintetico_so_pessoas_ficticias(self):
        r = self.rodar(synthetic_spec="7:20")
        self.assertEqual(r["people"], 20)
        # sem cadastro, o início da observação fica nulo, e a origem diz que é sintético
        self.assertEqual(self.consulta("SELECT DISTINCT observed_since, roster_origin FROM person"),
                         [(None, "synthetic")])
        times = {t for (t,) in self.consulta("SELECT DISTINCT team_id FROM person")}
        self.assertTrue(times <= {t for t, _ in tp.FICTITIOUS_TEAMS})
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM person_level")[0][0], 20)
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM behavior_catalog")[0][0], 10)

    def test_entrada_com_recusadas_em_codigo(self):
        r = self.rodar(input_path=ENTRADA)
        f = r["sources"]["input"]
        self.assertEqual(f["rejected"], 4)
        self.assertEqual(f["reasons"], {"bad_format": 1, "rejected_conversation": 1, "forbidden_field": 1,
                                        "not_an_object": 1})
        motivos = {m for (m,) in self.consulta("SELECT reason FROM load_rejected")}
        self.assertTrue(motivos <= set(tp.REASONS))
        self.assertEqual(self.consulta("SELECT DISTINCT roster_origin, team_id FROM person"), [("test_r2", None)])
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM judged_conversation WHERE conversation_id = '"
                                       + "f" * 64 + "'"),
                         [(0,)])
        despejo = "\n".join(str(l) for n in tp.TABLES for l in self.consulta(f"SELECT * FROM {n}"))
        self.assertNotIn("valor-cru-de-teste", despejo)
        self.assertNotIn("ontem", despejo)

    def test_carga_idempotente_e_pula_a_mesma_marca(self):
        self.rodar(synthetic_spec="3:4", input_path=ENTRADA)
        antes = self.contar()
        r = self.rodar(synthetic_spec="3:4", input_path=ENTRADA)
        self.assertTrue(r["sources"]["synthetic"]["skipped"] and r["sources"]["input"]["skipped"])
        self.assertEqual(self.contar(), antes)
        r = self.rodar(synthetic_spec="3:4", input_path=ENTRADA, reread=True)
        self.assertFalse(r["sources"]["input"]["skipped"])
        self.assertEqual(self.contar(), antes)

    def test_nivel_calculado_sobre_a_tabela(self):
        self.rodar(synthetic_spec="7:20")
        situacoes = {s for (s,) in self.consulta("SELECT DISTINCT sample_status FROM person_level")}
        # o catálogo de hoje está todo em calibração: nenhum behavior decide nada
        self.assertEqual(situacoes, {"sem_medidos"})
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM person_level WHERE observed_level IS NOT "
                                       "NULL"), [(0,)])

    def test_janela_conta_pela_judged_conversation(self):
        """Retorno da orquestradora na 1c: a conversa sem ocorrência confirmada fica fora da `person_behavior_observation`, mas
        conta na janela do nível, como na sessão."""
        import contract as contrato
        from sources import synthetic as sintetico
        linhas = sintetico.generate(5, 1)
        primeira = next(l["conversation_id"] for l in linhas if l["type"] == "conversation")
        for l in linhas:
            if l["type"] == "occurrence" and l["conversation_id"] == primeira:
                l["confirmed"] = False
        entrada = contrato.write_jsonl(linhas, self.pasta / "uma.jsonl")
        self.rodar(input_path=entrada)
        esperado = len({l["conversation_id"] for l in linhas if l["type"] == "conversation" and "2026-09-01" <= l["day"] <= EM})
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM person_behavior_observation WHERE conversation_id = '"
                                       + primeira + "'"), [(0,)])
        self.assertEqual(self.consulta("SELECT conversations_in_window FROM person_level"), [(esperado,)])

    def test_entrada_nova_retira_o_que_saiu(self):
        """C1 da 7a: retirar uma conversa ou uma pessoa é mandar a entrada sem ela. A conversa sai da
        `judged_conversation`, da `person_behavior_observation` e do nível; a pessoa que sai inteira não deixa linha."""
        import contract as contrato
        from sources import synthetic as sintetico
        linhas = sintetico.generate(5, 2)
        conversas = [l["person_id"] for l in linhas if l["type"] == "conversation"]
        p1, p2 = sorted(set(conversas), key=lambda p: (-conversas.count(p), p))  # p1 com mais conversas
        self.assertGreater(conversas.count(p1), 1)
        sai = max((l["day"], l["conversation_id"]) for l in linhas if l["type"] == "conversation" and l["person_id"] == p1)[1]
        self.rodar(input_path=contrato.write_jsonl(linhas, self.pasta / "a.jsonl"))
        (antes,), = self.consulta(f"SELECT conversations_in_window FROM person_level WHERE person_id = '{p1}'")
        nova = [l for l in linhas if l["conversation_id"] != sai and l["person_id"] != p2]
        self.rodar(input_path=contrato.write_jsonl(nova, self.pasta / "b.jsonl"))
        for tabela in ("judged_conversation", "person_behavior_observation"):
            self.assertEqual(self.consulta(f"SELECT COUNT(*) FROM {tabela} WHERE conversation_id = '{sai}'"), [(0,)])
        self.assertEqual(self.consulta(f"SELECT conversations_in_window FROM person_level WHERE person_id = "
                                       f"'{p1}'"), [(antes - 1,)])
        for tabela in ("person", "judged_conversation", "person_behavior_observation", "person_level"):
            self.assertEqual(self.consulta(f"SELECT COUNT(*) FROM {tabela} WHERE person_id = '{p2}'"), [(0,)], tabela)

    def test_data_invalida_falha_antes_de_gravar(self):
        with self.assertRaises(ValueError):
            job.run(self.destino(), synthetic_spec="1:1", as_of="30/11/2026", loaded_at=AGORA)
        self.assertFalse(self.arquivo.exists())

    def test_sintetico_mal_escrito(self):
        for errado in ("7", "a:b", "7:0", "7:5000"):
            with self.subTest(errado), self.assertRaises(ValueError):
                job.seed_and_people(errado)

    def test_linha_de_comando_so_contagens(self):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = job.main(["--destination", f"sqlite:{self.arquivo}", "--synthetic", "7:5", "--input",
                               str(ENTRADA), "--as-of", EM])
        self.assertEqual(codigo, 0)
        texto = saida.getvalue()
        self.assertIsNone(HEX64.search(texto))
        self.assertEqual(json.loads(texto)["people"], 7)

    def test_linha_de_comando_falha_sem_texto(self):
        erro = io.StringIO()
        with contextlib.redirect_stderr(erro), contextlib.redirect_stdout(io.StringIO()):
            codigo = job.main(["--destination", f"sqlite:{self.arquivo}", "--input",
                               str(self.pasta / "nao-existe.jsonl"), "--as-of", EM])
        self.assertEqual(codigo, 2)
        self.assertNotIn("nao-existe", erro.getvalue())

    def test_o_destino_da_linha_de_comando_e_um_adaptador(self):
        """Fase 3 (nomes fora do núcleo): o destino local vem por nome, de adapters/; o job não importa nenhum."""
        for errado in ("sem-dois-pontos", "nao_existe:x.db", "origem_github:x.db", ":x.db"):
            with self.subTest(errado):
                erro = io.StringIO()
                with contextlib.redirect_stderr(erro), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(job.main(["--destination", errado, "--synthetic", "7:5", "--as-of", EM]), 2)
                self.assertNotIn("x.db", erro.getvalue())
        self.assertFalse(self.arquivo.exists())


class EntradaDaPlataforma(unittest.TestCase):
    """O ponto de entrada do job na plataforma, com um executor que só anota (sem Spark)."""

    def test_falha_so_com_o_tipo(self):
        from adapters import databricks_job

        class Quebra:
            def sql(self, texto, parametros=None):
                raise RuntimeError("valor-cru-de-teste")

            def temp_view(self, *a):
                raise RuntimeError("valor-cru-de-teste")

        a = databricks_job.parse_args(["--catalog", "c", "--schema", "s", "--synthetic", "1:1", "--as-of", EM])
        r = databricks_job.run(a, Quebra())
        self.assertIn("failure", r)
        self.assertNotIn("valor-cru-de-teste", r["failure"])
        # o DestinationError diz a operação que caiu (retorno da primeira rodada na plataforma)
        self.assertEqual(r["failure"], "carga: DestinationError: preparar: as colunas de behavior_catalog: a "
                                     "plataforma recusou (RuntimeError)")

    def test_texto_livre_so_nao(self):
        from adapters import databricks_job
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            databricks_job.parse_args(["--catalog", "c", "--schema", "s", "--free-text", "sim"])

    def test_parametros_do_3b_vazios_valem_o_padrao(self):
        """O job passa o parâmetro vazio quando ninguém o preenche: vale o padrão, nunca um erro."""
        from adapters import databricks, databricks_job
        a = databricks_job.parse_args(["--catalog", "c", "--schema", "s", "--restricted", "",
                                       "--history-retention-hours", "", "--rejudge", "no"])
        self.assertEqual(a.history_retention_hours, databricks.DEFAULT_RETENTION_HOURS)
        self.assertFalse(a.restricted)
        self.assertEqual(databricks_job._config(a), {})

    def test_parametros_do_3b_chegam_ao_destino_e_ao_job(self):
        from adapters import databricks_job
        a = databricks_job.parse_args(["--catalog", "c", "--schema", "s", "--history-retention-hours", "720",
                                       "--cap-per-person", "3", "--conversation-budget", "40"])
        self.assertEqual(a.history_retention_hours, 720)
        self.assertEqual(databricks_job._config(a), {"cap_per_person": 3, "conversation_budget": 40})
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            databricks_job.parse_args(["--catalog", "c", "--schema", "s", "--history-retention-hours", "-1"])

    def test_parametros_do_custo(self):
        """3b-custo: vazios valem o padrão; os preços vêm de um arquivo e passam pela conferência do prices/1."""
        from adapters import databricks_job
        a = databricks_job.parse_args(["--catalog", "c", "--schema", "s", "--prices", "", "--grace-days", "",
                                       "--divergence-threshold", ""])
        self.assertEqual(databricks_job._config(a), {})
        self.assertIsNone(databricks_job.read_prices(a.prices))
        a = databricks_job.parse_args(["--catalog", "c", "--schema", "s", "--grace-days", "3",
                                       "--divergence-threshold", "0.25"])
        self.assertEqual(databricks_job._config(a), {"grace_days": 3, "divergence_threshold": 0.25})
        pasta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, pasta, True)
        arquivo = pasta / "precos.json"
        arquivo.write_bytes(json.dumps({"schema": "prices/1", "version": 1, "currency": "USD", "exchange_rate_brl": "A_CONFIRMAR",
                                        "models": {}}).encode("utf-8"))
        self.assertEqual(databricks_job.read_prices(str(arquivo))["version"], 1)
        arquivo.write_bytes(b'{"schema": "outro"}')
        with self.assertRaises(ValueError):
            databricks_job.read_prices(str(arquivo))
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            databricks_job.parse_args(["--catalog", "c", "--schema", "s", "--divergence-threshold", "-0.1"])


if __name__ == "__main__":
    unittest.main()
