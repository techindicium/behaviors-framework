"""Fase 3 do framework: o job monta a fonte pela configuração e lê o sal sempre que há pessoa a pseudonimizar.

- `job.rodar` sem `fontes` e com `config["telemetria"]` coleta pelo adaptador da configuração, só de quem está no
  cadastro (eventos fictícios no formato documentado da telemetria do Claude:
  https://code.claude.com/docs/en/monitoring-usage);
- a configuração da telemetria fora do formato falha só a coleta (`falhas.coleta`): o cadastro, o apagar e o expurgo
  rodam (crítica da fase 3); o idioma fora da lista recusa a rodada;
- o sal (pendência): lido do ambiente com o cadastro ou a prática; sem ele, o cadastro fecha;
- o ponto de entrada da plataforma: `--cadastro` e `--telemetria` ligam a coleta, o sal sai do cofre, e a telemetria
  sem o cadastro não liga.
Nada de rede, nada de relógio, só identidades inventadas.
"""

from __future__ import annotations

import json
import shutil
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "plataforma" / "pessoas"
sys.path.insert(0, str(PESSOAS))
sys.path.insert(0, str(RAIZ / "testes"))

import cadastro as cadastro_mod  # noqa: E402
import contrato  # noqa: E402
import job  # noqa: E402
from adaptadores import sqlite  # noqa: E402
from fontes import configuracao  # noqa: E402
from test_monitoramento_arquivos import A, B, FALA_DE_B, S1, S3, conversa_com_texto  # noqa: E402

SAL = b"sal-de-teste-do-job-da-telemetria"
EM = "2026-11-30"
AGORA = "2026-11-30T09:00:00Z"


def pessoa(identidade):
    return {"identidade": identidade, "outras": [], "time_id": "time-1", "desde": None, "apagar": None}


class Cadastro(cadastro_mod.Cadastro):
    def __init__(self, *pessoas):
        self.pessoas = list(pessoas)

    def ler(self):
        return [dict(p) for p in self.pessoas]


def sem_rede(*a, **k):
    raise AssertionError("o job tentou usar a rede")


class Base(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.pasta, True)
        p = mock.patch.object(socket, "socket", sem_rede)
        p.start()
        self.addCleanup(p.stop)
        self.eventos = self.pasta / "eventos"
        self.eventos.mkdir()
        (self.eventos / "logs.json").write_bytes(b"".join(
            json.dumps(l).encode("utf-8") + b"\n"
            for l in conversa_com_texto(S1, A) + conversa_com_texto(S3, B, 5, FALA_DE_B)))
        self.restrito = self.pasta / "restrito"
        self.arquivo = self.pasta / "t.db"
        self.conf = {"adaptador": "otlp_arquivo", "parametros": {"folder": str(self.eventos)}}

    def destino(self):
        return sqlite.Adaptador({"arquivo": self.arquivo, "texto_livre": "nao"})


class FontePelaConfiguracao(Base):
    def test_coleta_so_quem_esta_no_cadastro(self):
        r = job.rodar(self.destino(), em=EM, carregado_em=AGORA, sal=SAL, restrito=self.restrito,
                      cadastro=Cadastro(pessoa(A)), config={"telemetria": self.conf})
        resumo = r["coleta"]["fontes"]["coleta:telemetria"]
        self.assertEqual((resumo["coletadas"], r["coleta"]["para_o_juiz"]), (1, 1))
        arquivos = list(self.restrito.rglob("*.jsonl"))
        self.assertEqual([a.stem for a in arquivos], [contrato.conversa_id(S1, SAL)])
        conteudo = arquivos[0].read_bytes().decode("utf-8")
        self.assertNotIn(FALA_DE_B, conteudo)
        self.assertNotIn(A, conteudo)
        self.assertIn("mensagem_condutor", conteudo)
        self.assertNotIn(A, json.dumps(r))

    def test_as_fontes_dadas_valem_sobre_a_configuracao(self):
        r = job.rodar(self.destino(), em=EM, carregado_em=AGORA, sal=SAL, restrito=self.restrito,
                      cadastro=Cadastro(pessoa(A)), fontes=[], config={"telemetria": self.conf})
        self.assertIn("coleta:telemetria", r["coleta"]["fontes"])  # vazio = sem fontes dadas: vale a configuração

    def test_configuracao_fora_do_formato_falha_so_a_coleta(self):
        """Crítica da fase 3: a telemetria recusada não derruba a rodada; o cadastro, o apagar e o expurgo rodam."""
        for conf in ({"adaptador": "nao_existe"}, {"adaptador": "otlp_arquivo", "fora": 1},
                     {"adaptador": "generico", "mapeamento": str(self.pasta / "nao-existe.json")}):
            with self.subTest(conf=conf):
                r = job.rodar(self.destino(), em=EM, carregado_em=AGORA, sal=SAL, cadastro=Cadastro(pessoa(A)),
                              config={"telemetria": conf})
                self.assertIn(r["falhas"]["coleta"], ("ConfiguracaoRecusada", "FileNotFoundError"))
                self.assertNotIn("coleta", r)
                self.assertEqual(r["cadastro"]["no_escopo"], 1)
                self.assertIn("expurgo", r)
                self.assertNotIn(str(self.pasta), json.dumps(r))

    def test_o_apagar_roda_com_a_telemetria_recusada(self):
        job.rodar(self.destino(), em=EM, carregado_em=AGORA, sal=SAL, restrito=self.restrito,
                  cadastro=Cadastro(pessoa(A)), config={"telemetria": self.conf})
        pasta_de_a = self.restrito / "conversas" / EM / contrato.pessoa_id(A, SAL)
        self.assertTrue(pasta_de_a.is_dir())
        r = job.rodar(self.destino(), em=EM, carregado_em="2026-11-30T10:00:00Z", sal=SAL, restrito=self.restrito,
                      cadastro=Cadastro(dict(pessoa(A), apagar="2026-11-30")),
                      config={"telemetria": {"adaptador": "nao_existe"}})
        self.assertEqual(r["falhas"]["coleta"], "ConfiguracaoRecusada")
        self.assertEqual(r["cadastro"]["pedidos_de_apagar"], 1)
        self.assertGreaterEqual(r["cadastro"]["pastas_do_restrito_apagadas"], 1)
        self.assertFalse(pasta_de_a.exists())

    def test_idioma_fora_recusa(self):
        with self.assertRaises(ValueError):
            job.rodar(self.destino(), em=EM, carregado_em=AGORA, sal=SAL, cadastro=Cadastro(pessoa(A)),
                      config={"telemetria": self.conf, "idioma": "fr"})


class Sal(Base):
    def test_precisa_de_sal(self):
        self.assertTrue(job.precisa_de_sal(Cadastro(), None))
        self.assertTrue(job.precisa_de_sal(None, {"origem": object()}))
        self.assertFalse(job.precisa_de_sal(None, None))

    def test_o_sal_do_ambiente_com_o_cadastro(self):
        with mock.patch.dict("os.environ", {cadastro_mod.SAL_VARIAVEL: SAL.decode()}, clear=True):
            r = job.rodar(self.destino(), em=EM, carregado_em=AGORA, restrito=self.restrito,
                          cadastro=Cadastro(pessoa(A)), config={"telemetria": self.conf})
        self.assertEqual(r["coleta"]["fontes"]["coleta:telemetria"]["coletadas"], 1)
        self.assertTrue((self.restrito / "conversas" / EM / contrato.pessoa_id(A, SAL)).is_dir())

    def test_sem_sal_o_cadastro_fecha_e_nada_e_coletado(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            r = job.rodar(self.destino(), em=EM, carregado_em=AGORA, restrito=self.restrito,
                          cadastro=Cadastro(pessoa(A)), config={"telemetria": self.conf})
        self.assertEqual(r["falhas"]["cadastro"], "CadastroRecusado")
        self.assertNotIn("coleta", r)
        self.assertFalse(list(self.restrito.rglob("*.jsonl")))

    def test_sem_pessoa_o_sal_nao_e_lido(self):
        with mock.patch.object(cadastro_mod, "ler_sal", side_effect=AssertionError("não devia ler o sal")):
            r = job.rodar(self.destino(), em=EM, carregado_em=AGORA, sintetico_sp="7:3")
        self.assertNotIn("falhas", r)


class EntradaDaPlataforma(Base):
    def setUp(self):
        super().setUp()
        from adaptadores import databricks_job
        self.dj = databricks_job
        self.cadastro = self.pasta / "cadastro.json"
        self.cadastro.write_bytes(json.dumps([pessoa(A)]).encode("utf-8"))
        self.telemetria = self.pasta / "telemetria.json"
        self.telemetria.write_bytes(json.dumps({"telemetria": self.conf}).encode("utf-8"))

    def args(self, *extra):
        return self.dj.argumentos(["--catalogo", "c", "--schema", "s", *extra])

    @staticmethod
    def cofre(escopo, chave):
        return {"chave-s": "sal-do-cofre"}[chave]

    def test_vazios_deixam_a_coleta_fora(self):
        self.assertEqual(self.dj.ligar_coleta(self.args()), (None, None))

    def test_telemetria_sem_cadastro_nao_liga(self):
        with self.assertRaises(ValueError):
            self.dj.ligar_coleta(self.args("--telemetria", str(self.telemetria)))

    def test_o_mapeamento_relativo_parte_da_pasta_do_arquivo(self):
        self.telemetria.write_bytes(json.dumps({"adaptador": "generico", "mapeamento": "mapa.json"}).encode("utf-8"))
        conf = configuracao.ler(self.telemetria)
        self.assertEqual(Path(conf["mapeamento"]), self.pasta / "mapa.json")

    def test_o_cadastro_e_a_telemetria_chegam_ao_job_com_o_sal_do_cofre(self):
        visto = {}

        def carga(destino, **k):
            visto.update(sal=k["sal"], cadastro=k["cadastro"].ler(), telemetria=k["config"]["telemetria"])
            return {"ok": True}
        a = self.args("--cadastro", str(self.cadastro), "--telemetria", str(self.telemetria),
                      "--segredo-escopo", "cofre", "--segredo-sal", "chave-s")
        with mock.patch.object(self.dj.job, "rodar", carga), \
                mock.patch.object(self.dj.databricks, "Adaptador", lambda *x, **y: object()):
            r = self.dj.rodar(a, object(), self.cofre)
        self.assertEqual(r, {"ok": True})
        self.assertEqual(visto, {"sal": b"sal-do-cofre", "cadastro": [pessoa(A)], "telemetria": self.conf})
        self.assertNotIn("cadastro.json", repr(self.dj.cadastro_mod.AdaptadorArquivo(str(self.cadastro))))

    def test_o_cadastro_sem_o_cofre_falha_antes_de_ler(self):
        a = self.args("--cadastro", str(self.cadastro))
        with mock.patch.object(self.dj.job, "rodar", side_effect=AssertionError("não devia rodar")), \
                mock.patch.object(self.dj.databricks, "Adaptador", lambda *x, **y: object()):
            r = self.dj.rodar(a, object(), None)
        self.assertEqual(r, {"falha": "ligar a coleta: ValueError"})

    def test_o_cadastro_ilegivel_recusa_sem_o_caminho(self):
        self.cadastro.write_bytes(b"nao e json")
        with self.assertRaises(cadastro_mod.CadastroRecusado) as e:
            cadastro_mod.AdaptadorArquivo(str(self.cadastro)).ler()
        self.assertNotIn(str(self.pasta), str(e.exception))


if __name__ == "__main__":
    unittest.main()
