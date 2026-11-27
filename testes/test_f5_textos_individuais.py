"""Fase 5: a chave dos textos individuais (decisão 4 do prompt do repositório; D117, D118) e o idioma das saídas.

Ligada (o padrão deste repositório), a `person_behavior_observation` e a `new_behavior_observation` levam o trecho (`evidencia`) e o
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
PESSOAS = RAIZ / "platform" / "people"
sys.path.insert(0, str(PESSOAS))

import catalog as catalogo  # noqa: E402
import contract as contrato  # noqa: E402
import discovery as d  # noqa: E402
import job  # noqa: E402
import people_tables as tp  # noqa: E402
import texts as textos  # noqa: E402
from adapters import databricks_job, sqlite  # noqa: E402

AGORA = "2026-11-30T09:00:00Z"
EM = "2026-11-30"
CAT = catalogo.load()
PID = "a" * 64
CID = "b" * 64


def conversa():
    return {"schema": contrato.CONSOLIDATED_SCHEMA, "type": "conversation", "conversation_id": CID, "person_id": PID,
            "surface": "cowork", "source_type": "ready_conversation", "adapter": None, "bep_context": "yes",
            "rung": 2, "events": 30, "triggered_dimensions": [CAT[0]["dimension"]],
            "judged_at": "2026-11-20T10:00:00Z", "day": "2026-11-20", "catalog_version": CAT[0]["catalog_version"],
            "judge_version": "pessoas-1.0", "judges": 1, "status": "judged"}


def ocorrencia(n, **troca):
    l = {"schema": contrato.CONSOLIDATED_SCHEMA, "type": "occurrence", "conversation_id": CID, "person_id": PID,
         "behavior": CAT[0]["name"], "dimension": CAT[0]["dimension"], "n": n, "verdict": "true", "na_reason": None,
         "clause_id": None, "ref": "E0003", "step": 2, "guided": False, "confirmed": True,
         "judged_by": "modelo"}
    l.update(troca)
    return l


class Carga(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.pasta, True)
        self.db = self.pasta / "t.db"
        self.entrada = self.pasta / "c.jsonl"
        linhas = [conversa(), ocorrencia(1, evidence="confere os totais", rationale="Conferiu antes."),
                  ocorrencia(2, evidence="pede a conta aberta", rationale="Pediu a conta.")]
        self.entrada.write_bytes("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in linhas).encode("utf-8"))

    def rodar(self, **k):
        return job.run(sqlite.Adapter({"file": self.db, "free_text": "no"}), as_of=EM, input_path=self.entrada,
                         loaded_at=AGORA, **k)

    def consultar(self, sql):
        c = sqlite3.connect(str(self.db))
        try:
            return c.execute(sql).fetchall()
        finally:
            c.close()

    def textos(self):
        return self.consultar("SELECT n, evidence, rationale FROM person_behavior_observation ORDER BY n")

    def test_ligada_por_padrao(self):
        self.assertIs(job.DEFAULTS["individual_texts"], True)
        self.rodar()
        self.assertEqual(self.textos(), [(1, "confere os totais", "Conferiu antes."),
                                         (2, "pede a conta aberta", "Pediu a conta.")])

    def test_desligada_os_dois_saem_nulos(self):
        r = self.rodar(config={"individual_texts": False})
        self.assertEqual(self.textos(), [(1, None, None), (2, None, None)])  # a linha fica, com os códigos
        self.assertEqual(r["texts"]["disabled"], 4)
        self.assertNotIn("confere", json.dumps(r))  # o resumo só tem contagens

    def test_desligar_depois_tira_o_que_ja_estava_gravado(self):
        self.rodar()
        r = self.rodar(config={"individual_texts": False})  # a mesma entrada: pulada, mas o texto antigo sai
        self.assertTrue(r["sources"]["input"]["skipped"])
        self.assertEqual(self.textos(), [(1, None, None), (2, None, None)])
        self.assertEqual(r["disabled_texts"], 2)
        self.assertNotIn("disabled_texts", self.rodar(config={"individual_texts": False}))  # nada mais a tirar

    def test_a_descoberta_sintetica_tambem(self):
        job.run(sqlite.Adapter({"file": self.db, "free_text": "no"}), as_of=EM, synthetic_spec="7:20",
                  loaded_at=AGORA, config={"individual_texts": False})
        n, com = self.consultar("SELECT COUNT(*), SUM(evidence IS NOT NULL OR rationale IS NOT NULL) "
                                "FROM new_behavior_observation")[0]
        self.assertGreater(n, 0)
        self.assertEqual(com or 0, 0)
        self.assertEqual(self.consultar("SELECT COUNT(*) FROM person_behavior_observation WHERE evidence IS NOT NULL "
                                        "OR rationale IS NOT NULL")[0][0], 0)

    def test_a_chave_e_um_logico(self):
        for ruim in ("no", 0, None, "false"):
            with self.subTest(ruim=ruim), self.assertRaises(ValueError):
                job._config({"individual_texts": ruim})
        self.assertIs(job._config({"individual_texts": False})["individual_texts"], False)


class Consolidar(unittest.TestCase):
    """A descoberta de verdade (`consolidate`) também respeita a chave."""

    class Destino:
        def __init__(self):
            self.occ, self.publicado = [], None

        def individual_tables(self):
            return {"person": [{"person_id": PID, "team_id": None}], "judged_conversation": []}

        def write_discovery_observations(self, linhas):
            self.occ += [dict(l) for l in linhas]

        def discovery_observations(self):
            return self.occ

        def publish_discovery(self, dados):
            self.publicado = dados

    def _rodada(self, base: Path) -> Path:
        rodada = base / "descoberta" / "rodadas" / EM
        (rodada / "respostas" / "classificador").mkdir(parents=True)
        cand = {"candidate_id": "c-1", "conversation_id": CID, "person_id": PID, "day": "2026-11-20", "reason": "sorteio",
                "event_refs": ["E0001"], "name": "pede-a-conta-aberta", "intent": "Pede a conta passo a passo.",
                "trigger": "Quando recebe um total.", "action": "Pede os passos.", "situation": "Um fechamento.",
                "mode": "Acerto: vê a conta. Prova: o pedido logo depois do total.", "side": "boa_pratica",
                "risk_type": "nenhum", "evidence": "me mostra a conta", "rationale": "Pediu a conta.",
                "similar": []}
        (rodada / "candidatos.json").write_bytes(json.dumps([cand]).encode("utf-8"))
        (rodada / "respostas" / "classificador" / "c-1.json").write_bytes(json.dumps(
            {"class": "novo", "target": None, "reason": "Pedir a conta aberta; nada da lista cobre."}).encode("utf-8"))
        return rodada

    def test_desligada_a_ocorrencia_sai_sem_os_textos(self):
        for ligada in (True, False):
            with self.subTest(ligada=ligada):
                base = Path(tempfile.mkdtemp())
                self.addCleanup(shutil.rmtree, base, True)
                destino = self.Destino()
                r = d.consolidate(self._rodada(base), destino, d.state_file(base), b"sal-de-teste", [], None,
                                 AGORA, individual_texts=ligada)
                (linha,) = destino.occ
                if ligada:
                    self.assertEqual((linha["evidence"], linha["rationale"]),
                                     ("me mostra a conta", "Pediu a conta."))
                    self.assertNotIn("disabled", r["texts"])
                else:
                    self.assertEqual((linha["evidence"], linha["rationale"]), (None, None))
                    self.assertEqual(r["texts"]["disabled"], 2)


class Tabelas(unittest.TestCase):
    def test_sem_textos(self):
        linhas = [{"evidence": "x", "rationale": None}, {"n": 1}]
        self.assertEqual(tp.without_texts(linhas), 1)
        self.assertEqual(linhas, [{"evidence": None, "rationale": None},
                                  {"n": 1, "evidence": None, "rationale": None}])
        self.assertEqual(tp.TEXT_FIELDS, ("evidence", "rationale"))


class Implantacao(unittest.TestCase):
    """As duas chaves são variáveis da implantação no exemplo de bundle, e o job as passa ao `job.rodar`."""

    def test_os_argumentos(self):
        base = ["--catalog", "c", "--schema", "s"]
        self.assertEqual(databricks_job._config(databricks_job.parse_args(base)), {})
        a = databricks_job.parse_args(base + ["--individual-texts", "no", "--language", "en"])
        self.assertEqual(databricks_job._config(a), {"individual_texts": False, "language": "en"})
        with self.assertRaises(SystemExit):
            databricks_job.parse_args(base + ["--individual-texts", "talvez"])

    def test_o_bundle(self):
        t = (RAIZ / "installation" / "example-databricks" / "databricks.yml").read_bytes().decode("utf-8")
        t = t.replace("\r\n", "\n")
        self.assertRegex(t, r"\n  individual_texts:\n\s+description: .+\n\s+default: \"yes\"\n")
        self.assertRegex(t, r"\n  language:\n\s+description: .+\n\s+default: pt\n")
        self.assertIn("- --individual-texts\n              - ${var.individual_texts}\n", t)
        self.assertIn("- --language\n              - ${var.language}\n", t)
        # crítica da fase 5: os termos proibidos da configuração, por um arquivo fora do git
        self.assertRegex(t, r"\n  forbidden_terms:\n\s+description: .+\n\s+default: \"\"\n")
        self.assertIn("- --forbidden-terms\n              - ${var.forbidden_terms}\n", t)
        self.assertEqual(databricks_job.parse_args(["--catalog", "c", "--schema", "s"]).forbidden_terms, "")
        self.assertEqual(databricks_job.read_terms(""), [])


class Idioma(unittest.TestCase):
    def test_a_chave_do_idioma(self):
        self.assertEqual(job.DEFAULTS["language"], "pt")
        self.assertEqual(job._config({"language": "en"})["language"], "en")
        with self.assertRaises(ValueError):
            job._config({"language": "fr"})

    def test_o_en_cai_no_pt(self):
        pt, en = textos.load("pt"), textos.load("en")
        self.assertTrue(pt)
        self.assertEqual(set(en), set(pt))  # a chave que falta no `en` vem do português
        if not (textos.DIR / "en.json").is_file():
            self.assertEqual(en, pt)
        self.assertEqual(textos.text("verify.failed", step=2), "Verificação: parou no passo 2.")
        with self.assertRaises(KeyError):
            textos.text("nao.existe")
        with self.assertRaises(ValueError):
            textos.load("fr")

    def test_os_textos_sao_limpos(self):
        """Nenhum texto de saída leva dado, nome de ferramenta nem chave sem texto."""
        import mask as mascara
        m = mascara.Mask()
        for chave, valor in textos.load("pt").items():
            with self.subTest(chave):
                self.assertTrue(valor.strip())
                self.assertEqual(m.text(valor), valor)


if __name__ == "__main__":
    unittest.main()
