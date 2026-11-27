"""Fase 3 do framework: o job monta a fonte pela configuração e lê o sal sempre que há pessoa a pseudonimizar.

- `job.rodar` sem `fontes` e com `config["telemetria"]` coleta pelo adaptador da configuração, só de quem está no
  cadastro (eventos fictícios no formato documentado da telemetria do Claude:
  https://code.claude.com/docs/en/monitoring-usage);
- a configuração da telemetria fora do formato falha só a coleta (`falhas.coleta`): o cadastro, o apagar e o expurgo
  rodam (crítica da fase 3); o idioma fora da lista recusa a rodada;
- o sal (pendência): lido do ambiente com o cadastro ou a prática; sem ele, o cadastro fecha;
- o ponto de entrada da plataforma: `--roster` e `--telemetry` ligam a coleta, o sal sai do cofre, e a telemetria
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
PESSOAS = RAIZ / "platform" / "people"
sys.path.insert(0, str(PESSOAS))
sys.path.insert(0, str(RAIZ / "testes"))

import roster as cadastro_mod  # noqa: E402
import contract as contrato  # noqa: E402
import job  # noqa: E402
from adapters import sqlite  # noqa: E402
from sources import config as configuracao  # noqa: E402
from test_monitoramento_arquivos import A, B, FALA_DE_B, S1, S3, conversa_com_texto  # noqa: E402

SAL = b"sal-de-teste-do-job-da-telemetria"
EM = "2026-11-30"
AGORA = "2026-11-30T09:00:00Z"


def pessoa(identidade):
    return {"identity": identidade, "other_identities": [], "team_id": "time-1", "since": None, "erase": None}


class Cadastro(cadastro_mod.Roster):
    def __init__(self, *pessoas):
        self.pessoas = list(pessoas)

    def read(self):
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
        self.conf = {"adapter": "otlp_file", "params": {"folder": str(self.eventos)}}

    def destino(self):
        return sqlite.Adapter({"file": self.arquivo, "free_text": "no"})


class FontePelaConfiguracao(Base):
    def test_coleta_so_quem_esta_no_cadastro(self):
        r = job.run(self.destino(), as_of=EM, loaded_at=AGORA, salt=SAL, restricted=self.restrito,
                      roster=Cadastro(pessoa(A)), config={"telemetry": self.conf})
        resumo = r["collection"]["sources"]["collection:telemetry"]
        self.assertEqual((resumo["collected"], r["collection"]["to_judge"]), (1, 1))
        arquivos = list(self.restrito.rglob("*.jsonl"))
        self.assertEqual([a.stem for a in arquivos], [contrato.conversation_id(S1, SAL)])
        conteudo = arquivos[0].read_bytes().decode("utf-8")
        self.assertNotIn(FALA_DE_B, conteudo)
        self.assertNotIn(A, conteudo)
        self.assertIn("assistant_message", conteudo)
        self.assertNotIn(A, json.dumps(r))

    def test_as_fontes_dadas_valem_sobre_a_configuracao(self):
        r = job.run(self.destino(), as_of=EM, loaded_at=AGORA, salt=SAL, restricted=self.restrito,
                      roster=Cadastro(pessoa(A)), sources=[], config={"telemetry": self.conf})
        self.assertIn("collection:telemetry", r["collection"]["sources"])  # vazio = sem fontes dadas: vale a configuração

    def test_configuracao_fora_do_formato_falha_so_a_coleta(self):
        """Crítica da fase 3: a telemetria recusada não derruba a rodada; o cadastro, o apagar e o expurgo rodam."""
        for conf in ({"adapter": "nao_existe"}, {"adapter": "otlp_file", "fora": 1},
                     {"adapter": "generic", "mapping": str(self.pasta / "nao-existe.json")}):
            with self.subTest(conf=conf):
                r = job.run(self.destino(), as_of=EM, loaded_at=AGORA, salt=SAL, roster=Cadastro(pessoa(A)),
                              config={"telemetry": conf})
                self.assertIn(r["failures"]["collection"], ("ConfigRejected", "FileNotFoundError"))
                self.assertNotIn("collection", r)
                self.assertEqual(r["roster"]["in_scope"], 1)
                self.assertIn("purge", r)
                self.assertNotIn(str(self.pasta), json.dumps(r))

    def test_o_apagar_roda_com_a_telemetria_recusada(self):
        job.run(self.destino(), as_of=EM, loaded_at=AGORA, salt=SAL, restricted=self.restrito,
                  roster=Cadastro(pessoa(A)), config={"telemetry": self.conf})
        pasta_de_a = self.restrito / "conversas" / EM / contrato.person_id(A, SAL)
        self.assertTrue(pasta_de_a.is_dir())
        r = job.run(self.destino(), as_of=EM, loaded_at="2026-11-30T10:00:00Z", salt=SAL, restricted=self.restrito,
                      roster=Cadastro(dict(pessoa(A), erase="2026-11-30")),
                      config={"telemetry": {"adapter": "nao_existe"}})
        self.assertEqual(r["failures"]["collection"], "ConfigRejected")
        self.assertEqual(r["roster"]["erase_requests"], 1)
        self.assertGreaterEqual(r["roster"]["restricted_folders_erased"], 1)
        self.assertFalse(pasta_de_a.exists())

    def test_idioma_fora_recusa(self):
        with self.assertRaises(ValueError):
            job.run(self.destino(), as_of=EM, loaded_at=AGORA, salt=SAL, roster=Cadastro(pessoa(A)),
                      config={"telemetry": self.conf, "language": "fr"})


class Sal(Base):
    def test_precisa_de_sal(self):
        self.assertTrue(job.needs_salt(Cadastro(), None))
        self.assertTrue(job.needs_salt(None, {"origin": object()}))
        self.assertFalse(job.needs_salt(None, None))

    def test_o_sal_do_ambiente_com_o_cadastro(self):
        with mock.patch.dict("os.environ", {cadastro_mod.SALT_VARIABLE: SAL.decode()}, clear=True):
            r = job.run(self.destino(), as_of=EM, loaded_at=AGORA, restricted=self.restrito,
                          roster=Cadastro(pessoa(A)), config={"telemetry": self.conf})
        self.assertEqual(r["collection"]["sources"]["collection:telemetry"]["collected"], 1)
        self.assertTrue((self.restrito / "conversas" / EM / contrato.person_id(A, SAL)).is_dir())

    def test_sem_sal_o_cadastro_fecha_e_nada_e_coletado(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            r = job.run(self.destino(), as_of=EM, loaded_at=AGORA, restricted=self.restrito,
                          roster=Cadastro(pessoa(A)), config={"telemetry": self.conf})
        self.assertEqual(r["failures"]["roster"], "RosterRejected")
        self.assertNotIn("collection", r)
        self.assertFalse(list(self.restrito.rglob("*.jsonl")))

    def test_sem_pessoa_o_sal_nao_e_lido(self):
        with mock.patch.object(cadastro_mod, "read_salt", side_effect=AssertionError("não devia ler o sal")):
            r = job.run(self.destino(), as_of=EM, loaded_at=AGORA, synthetic_spec="7:3")
        self.assertNotIn("failures", r)


class EntradaDaPlataforma(Base):
    def setUp(self):
        super().setUp()
        from adapters import databricks_job
        self.dj = databricks_job
        self.cadastro = self.pasta / "cadastro.json"
        self.cadastro.write_bytes(json.dumps([pessoa(A)]).encode("utf-8"))
        self.telemetria = self.pasta / "telemetria.json"
        self.telemetria.write_bytes(json.dumps({"telemetry": self.conf}).encode("utf-8"))

    def args(self, *extra):
        return self.dj.parse_args(["--catalog", "c", "--schema", "s", *extra])

    @staticmethod
    def cofre(escopo, chave):
        return {"chave-s": "sal-do-cofre"}[chave]

    def test_vazios_deixam_a_coleta_fora(self):
        self.assertEqual(self.dj.connect_collection(self.args()), (None, None))

    def test_telemetria_sem_cadastro_nao_liga(self):
        with self.assertRaises(ValueError):
            self.dj.connect_collection(self.args("--telemetry", str(self.telemetria)))

    def test_o_mapeamento_relativo_parte_da_pasta_do_arquivo(self):
        self.telemetria.write_bytes(json.dumps({"adapter": "generic", "mapping": "mapa.json"}).encode("utf-8"))
        conf = configuracao.read(self.telemetria)
        self.assertEqual(Path(conf["mapping"]), self.pasta / "mapa.json")

    def test_o_cadastro_e_a_telemetria_chegam_ao_job_com_o_sal_do_cofre(self):
        visto = {}

        def carga(destino, **k):
            visto.update(salt=k["salt"], roster=k["roster"].read(), telemetria=k["config"]["telemetry"])
            return {"ok": True}
        a = self.args("--roster", str(self.cadastro), "--telemetry", str(self.telemetria),
                      "--secret-store", "cofre", "--salt-key", "chave-s")
        with mock.patch.object(self.dj.job, "run", carga), \
                mock.patch.object(self.dj.databricks, "Adapter", lambda *x, **y: object()):
            r = self.dj.run(a, object(), self.cofre)
        self.assertEqual(r, {"ok": True})
        self.assertEqual(visto, {"salt": b"sal-do-cofre", "roster": [pessoa(A)], "telemetria": self.conf})
        self.assertNotIn("cadastro.json", repr(self.dj.roster_mod.FileRoster(str(self.cadastro))))

    def test_o_cadastro_sem_o_cofre_falha_antes_de_ler(self):
        a = self.args("--roster", str(self.cadastro))
        with mock.patch.object(self.dj.job, "run", side_effect=AssertionError("não devia rodar")), \
                mock.patch.object(self.dj.databricks, "Adapter", lambda *x, **y: object()):
            r = self.dj.run(a, object(), None)
        self.assertEqual(r, {"failure": "connect collection: ValueError"})

    def test_o_cadastro_ilegivel_recusa_sem_o_caminho(self):
        self.cadastro.write_bytes(b"nao e json")
        with self.assertRaises(cadastro_mod.RosterRejected) as e:
            cadastro_mod.FileRoster(str(self.cadastro)).read()
        self.assertNotIn(str(self.pasta), str(e.exception))


if __name__ == "__main__":
    unittest.main()
