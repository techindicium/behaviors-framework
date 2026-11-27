"""M26, 3b: a semântica das tabelas de pessoas inteira (D64, D-P23) e o que cada medida não mede (D-P17). A cobertura
fina (chave, relações, a ordem das colunas) é do `semantics.conferir`, que o `test_m26_tabelas_pessoas` exercita; aqui
ficam a lista inteira, os dois idiomas e as medidas. Nada de rede, nada de relógio."""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "platform" / "people"))

import semantics as semantica  # noqa: E402
import people_tables as tp  # noqa: E402

SEM = semantica.load()
GRUPOS = {"individual.json": tp.INDIVIDUAL + tp.DISCOVERY_INDIVIDUAL, "aggregate.json": tp.AGGREGATE,
          "control.json": tp.CONTROL, "discovery.json": tp.DISCOVERY}
# onde há medida: os agregados da empresa, o nível observado e a contagem por variação da descoberta (D122); as de
# controle contam a carga, não a pessoa
COM_MEDIDA = tp.COMPANY + ("person_level", "new_behavior_variation")


def textos(peca: dict):
    """Cada texto bilíngue da peça: a descrição, o grão e, por coluna, a descrição e o `nao_mede`."""
    yield "description", peca["description"]
    yield "grain", peca["grain"]
    for c, d in peca["columns"].items():
        yield f"{c}.descricao", d["description"]
        if "does_not_measure" in d:
            yield f"{c}.nao_mede", d["does_not_measure"]


def parece_medida(coluna: dict) -> bool:
    """Um número que se lê como resultado: inteiro ou a faixa da supressão (R5)."""
    return coluna["format"].startswith("integer") or "(R5)" in coluna["format"]


class Inteira(unittest.TestCase):
    def test_toda_tabela_e_toda_coluna_no_arquivo_certo(self):
        self.assertEqual(semantica.check(tp.TABLES, SEM, GRUPOS), [])
        self.assertEqual(set(SEM["objects"]), set(tp.TABLES))

    def test_as_do_3b_estao_la(self):
        for nome in ("deletion_log", "individual_access_log",
                     "load_cost"):
            self.assertEqual(SEM["object_file"][nome], "control.json", nome)
        # 2026-11-25: sem aceite, a `person` leva o início da observação, e nenhuma coluna do aceite
        self.assertIn("observed_since", SEM["objects"]["person"]["columns"])
        self.assertFalse([c for c in SEM["objects"]["person"]["columns"] if "aceite" in c or "revogado" in c])

    def test_pt_preenchido_e_en_pronto(self):
        for nome, peca in SEM["objects"].items():
            self.assertIsInstance(peca["relations"], list, nome)
            self.assertTrue(peca["key"], nome)
            for onde, t in textos(peca):
                with self.subTest(f"{nome}.{onde}"):
                    self.assertTrue(semantica.text(t, "pt").strip())
                    self.assertIn("en", t)

    def test_d122_a_variacao_traz_o_en_e_as_relacoes(self):
        peca = SEM["objects"]["new_behavior_variation"]
        self.assertEqual(SEM["object_file"]["new_behavior_variation"], "discovery.json")
        for onde, t in textos(peca):
            with self.subTest(onde):
                self.assertTrue(semantica.text(t, "en").strip())
        self.assertEqual({r["object"] for r in peca["relations"]}, {"new_behavior"})
        self.assertEqual(peca["columns"]["slice"]["values"], ["month", "window"])
        self.assertEqual(peca["columns"]["suppression_reason"]["values"], ["protection"])


class OQueNaoMede(unittest.TestCase):
    """D-P17: toda medida diz que não é proficiência testada, desempenho nem valor de negócio."""

    def test_todo_numero_de_resultado_e_medida(self):
        faltam = [f"{n}.{c}" for n in COM_MEDIDA for c, d in SEM["objects"][n]["columns"].items()
                  if parece_medida(d) and not d.get("measure")]
        self.assertEqual(faltam, [])

    def test_ha_medidas_e_cada_uma_diz_o_que_nao_mede(self):
        medidas = [(n, c, d) for n, p in SEM["objects"].items() for c, d in p["columns"].items() if d.get("measure")]
        self.assertGreaterEqual(len(medidas), 15)
        for n, c, d in medidas:
            with self.subTest(f"{n}.{c}"):
                nao = semantica.text(d["does_not_measure"]).lower()
                for t in semantica.NOT_MEASURED:
                    self.assertIn(t, nao)
                self.assertIn("Não mede:", semantica.column_comment(SEM, n, c))

    def test_medida_so_onde_ha_resultado(self):
        fora = [f"{n}.{c}" for n, p in SEM["objects"].items() if n not in COM_MEDIDA
                for c, d in p["columns"].items() if d.get("measure")]
        self.assertEqual(fora, [])

    def test_conferir_cobra(self):
        casos = {
            "não diz o que não mede": lambda c: c.pop("does_not_measure"),
            "medida só aceita true": lambda c: c.update(measure="sim"),
        }
        for pedaco, mexer in casos.items():
            with self.subTest(pedaco):
                sem = copy.deepcopy(SEM)
                mexer(sem["objects"]["company_behavior_practice"]["columns"]["practice_rate"])
                self.assertTrue(any(pedaco in e for e in semantica.check(tp.TABLES, sem)), pedaco)
        sem = copy.deepcopy(SEM)
        sem["objects"]["company_level"]["columns"]["moved_up_quarter"]["does_not_measure"]["pt"] = "não é desempenho."
        self.assertTrue(any("não diz o que não mede" in e for e in semantica.check(tp.TABLES, sem)))


if __name__ == "__main__":
    unittest.main()
