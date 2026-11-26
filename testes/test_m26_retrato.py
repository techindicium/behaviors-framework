"""M26, frente 3b, etapa 3: o retrato de uma pessoa a partir das tabelas (`portrait.py`), no dublê SQLite.

`acessos` sem quem leu; a dimensão e o nível esperado em cada behavior; o observado no topo; nada de trecho, achado,
nome, pseudônimo, conversa nem nível do BEP. Dados inventados; nenhuma rede nem relógio."""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "platform" / "people"
sys.path.insert(0, str(PESSOAS))

import catalog as catalogo  # noqa: E402
import contract as contrato  # noqa: E402
import job  # noqa: E402
import report as relatorio  # noqa: E402
import portrait as retrato  # noqa: E402
import people_tables as tp  # noqa: E402
from adapters import sqlite  # noqa: E402
from sources import synthetic as sintetico  # noqa: E402

EM = "2026-11-30"
AGORA = "2026-11-30T09:00:00Z"
HEX = re.compile(r"[0-9a-f]{32,64}")
PROIBIDAS = {"trecho", "achado", "nome", "pessoa_id", "conversa_id", "degrau", "nivel_fonte", "leitor_ref",
             "contexto_bep", "texto"}


def chaves(x):
    if isinstance(x, dict):
        for k, v in x.items():
            yield k
            yield from chaves(v)
    elif isinstance(x, list):
        for v in x:
            yield from chaves(v)


class Retrato(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pasta = Path(tempfile.mkdtemp())
        linhas = sintetico.generate(11, 2)
        entrada = contrato.write_jsonl(linhas, cls.pasta / "e.jsonl")
        cls.d = sqlite.Adapter({"file": cls.pasta / "t.db", "free_text": "no"})
        job.run(cls.d, input_path=entrada, as_of=EM, loaded_at=AGORA)
        cls.p, cls.outra = sorted({l["person_id"] for l in linhas})
        cls.cat = catalogo.load(None)
        base = {"reader_role": "enablement", "reader_ref": "leitor-secreto-1", "reason": tp.QUERY_REASON,
                "request_ref": "contestacao-7", "tables_read": "person,judged_conversation"}
        cls.d.log_access({**base, "access_id": "a" * 32, "person_id": cls.p,
                                "accessed_at": "2026-11-20T10:00:00Z"})
        cls.d.log_access({**base, "access_id": "b" * 32, "person_id": cls.outra,
                                "accessed_at": "2026-11-21T10:00:00Z"})
        cls.r = retrato.module_portrait(cls.d, cls.p, cls.cat, EM)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.pasta, ignore_errors=True)

    def test_e_o_retrato_pessoa_1_com_o_observado_no_topo(self):
        self.assertEqual(self.r["schema"], relatorio.PORTRAIT_SCHEMA)
        self.assertEqual(set(self.r["observed_level"]),
                         {"value", "sample_status", "computed_on", "rule_version", "answer_key_not_validated"})
        gravado, = self.d.read_individual(self.p, ["person_level"])["person_level"]
        self.assertEqual(self.r["observed_level"]["sample_status"], gravado["sample_status"])

    def test_cada_behavior_com_a_dimensao_e_o_nivel_esperado(self):
        do_catalogo = {c["name"]: (c["dimension"], c["expected_level"]) for c in self.cat}
        self.assertEqual({i["behavior"]: (i["dimension"], i["expected_level"]) for i in self.r["behaviors"]},
                         do_catalogo)

    def test_conta_as_conversas_dela_e_so_dela(self):
        dela = self.d.read_individual(self.p, ["judged_conversation"])["judged_conversation"]
        inicio = "2026-09-01"
        self.assertEqual(self.r["coverage"]["conversations"],
                         len({o["conversation_id"] for o in self.d.observations([self.p]) if o["day"] >= inicio}))
        self.assertTrue(dela)
        self.assertEqual(self.r["coverage"]["sources"],
                         sorted({c["source_type"] for c in dela if c["conversation_id"] in
                                 {o["conversation_id"] for o in self.d.observations([self.p])}}))

    def test_acessos_sem_quem_leu(self):
        self.assertEqual(self.r["accesses"], [{"accessed_at": "2026-11-20T10:00:00Z", "reader_role": "enablement",
                                              "reason": tp.QUERY_REASON, "request_ref": "contestacao-7",
                                              "tables_read": "person,judged_conversation"}])
        self.assertNotIn("leitor-secreto-1", json.dumps(self.r))

    def test_nada_de_trecho_achado_nome_pseudonimo_nem_nivel_do_bep(self):
        self.assertEqual(set(chaves(self.r)) & PROIBIDAS, set())
        texto = json.dumps(self.r, ensure_ascii=False)
        self.assertIsNone(HEX.search(texto))
        self.assertNotIn(self.p, texto)

    def test_sem_conversa_o_retrato_sai_vazio_e_sem_erro(self):
        r = retrato.module_portrait(self.d, "c" * 64, self.cat, EM)
        self.assertEqual((r["coverage"]["conversations"], r["accesses"]), (0, []))


if __name__ == "__main__":
    unittest.main()
