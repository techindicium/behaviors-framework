"""M26, 3b: a semântica das tabelas de pessoas inteira (D64, D-P23) e o que cada medida não mede (D-P17). A cobertura
fina (chave, relações, a ordem das colunas) é do `semantica.conferir`, que o `test_m26_tabelas_pessoas` exercita; aqui
ficam a lista inteira, os dois idiomas e as medidas. Nada de rede, nada de relógio."""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "plataforma" / "pessoas"))

import semantica  # noqa: E402
import tabelas_pessoas as tp  # noqa: E402

SEM = semantica.carregar()
GRUPOS = {"individuais.json": tp.INDIVIDUAIS + tp.INDIVIDUAIS_DESCOBERTA, "agregados.json": tp.AGREGADOS,
          "controle.json": tp.CONTROLE, "descoberta.json": tp.DESCOBERTA}
# onde há medida: os agregados da empresa, o nível observado e a contagem por forma da descoberta (D122); as de
# controle contam a carga, não a pessoa
COM_MEDIDA = tp.DA_EMPRESA + ("pessoa_nivel_observado", "descoberta_forma")


def textos(peca: dict):
    """Cada texto bilíngue da peça: a descrição, o grão e, por coluna, a descrição e o `nao_mede`."""
    yield "descricao", peca["descricao"]
    yield "grao", peca["grao"]
    for c, d in peca["colunas"].items():
        yield f"{c}.descricao", d["descricao"]
        if "nao_mede" in d:
            yield f"{c}.nao_mede", d["nao_mede"]


def parece_medida(coluna: dict) -> bool:
    """Um número que se lê como resultado: inteiro ou a faixa da supressão (R5)."""
    return coluna["formato"].startswith("inteiro") or "(R5)" in coluna["formato"]


class Inteira(unittest.TestCase):
    def test_toda_tabela_e_toda_coluna_no_arquivo_certo(self):
        self.assertEqual(semantica.conferir(tp.TABELAS, SEM, GRUPOS), [])
        self.assertEqual(set(SEM["pecas"]), set(tp.TABELAS))

    def test_as_do_3b_estao_la(self):
        for nome in ("capacitacao_exclusao_registro", "capacitacao_acesso_individual_registro",
                     "capacitacao_carga_custo"):
            self.assertEqual(SEM["arquivo_da_peca"][nome], "controle.json", nome)
        # 2026-11-25: sem aceite, a `pessoa` leva o início da observação, e nenhuma coluna do aceite
        self.assertIn("observada_desde", SEM["pecas"]["pessoa"]["colunas"])
        self.assertFalse([c for c in SEM["pecas"]["pessoa"]["colunas"] if "aceite" in c or "revogado" in c])

    def test_pt_preenchido_e_en_pronto(self):
        for nome, peca in SEM["pecas"].items():
            self.assertIsInstance(peca["relacoes"], list, nome)
            self.assertTrue(peca["chave"], nome)
            for onde, t in textos(peca):
                with self.subTest(f"{nome}.{onde}"):
                    self.assertTrue(semantica.texto(t, "pt").strip())
                    self.assertIn("en", t)

    def test_d122_a_descoberta_forma_traz_o_en_e_as_relacoes(self):
        peca = SEM["pecas"]["descoberta_forma"]
        self.assertEqual(SEM["arquivo_da_peca"]["descoberta_forma"], "descoberta.json")
        for onde, t in textos(peca):
            with self.subTest(onde):
                self.assertTrue(semantica.texto(t, "en").strip())
        self.assertEqual({r["peca"] for r in peca["relacoes"]}, {"descoberta_candidato", "descoberta_variante"})
        self.assertEqual(peca["colunas"]["recorte"]["valores"], ["mes", "janela"])
        self.assertEqual(peca["colunas"]["motivo_supressao"]["valores"], ["protecao"])


class OQueNaoMede(unittest.TestCase):
    """D-P17: toda medida diz que não é proficiência testada, desempenho nem valor de negócio."""

    def test_todo_numero_de_resultado_e_medida(self):
        faltam = [f"{n}.{c}" for n in COM_MEDIDA for c, d in SEM["pecas"][n]["colunas"].items()
                  if parece_medida(d) and not d.get("medida")]
        self.assertEqual(faltam, [])

    def test_ha_medidas_e_cada_uma_diz_o_que_nao_mede(self):
        medidas = [(n, c, d) for n, p in SEM["pecas"].items() for c, d in p["colunas"].items() if d.get("medida")]
        self.assertGreaterEqual(len(medidas), 15)
        for n, c, d in medidas:
            with self.subTest(f"{n}.{c}"):
                nao = semantica.texto(d["nao_mede"]).lower()
                for t in semantica.NAO_MEDE:
                    self.assertIn(t, nao)
                self.assertIn("Não mede:", semantica.comentario_da_coluna(SEM, n, c))

    def test_medida_so_onde_ha_resultado(self):
        fora = [f"{n}.{c}" for n, p in SEM["pecas"].items() if n not in COM_MEDIDA
                for c, d in p["colunas"].items() if d.get("medida")]
        self.assertEqual(fora, [])

    def test_conferir_cobra(self):
        casos = {
            "não diz o que não mede": lambda c: c.pop("nao_mede"),
            "medida só aceita true": lambda c: c.update(medida="sim"),
        }
        for pedaco, mexer in casos.items():
            with self.subTest(pedaco):
                sem = copy.deepcopy(SEM)
                mexer(sem["pecas"]["capacitacao_pratica"]["colunas"]["taxa_pessoas"])
                self.assertTrue(any(pedaco in e for e in semantica.conferir(tp.TABELAS, sem)), pedaco)
        sem = copy.deepcopy(SEM)
        sem["pecas"]["capacitacao_nivel"]["colunas"]["movimento_trimestre"]["nao_mede"]["pt"] = "não é desempenho."
        self.assertTrue(any("não diz o que não mede" in e for e in semantica.conferir(tp.TABELAS, sem)))


if __name__ == "__main__":
    unittest.main()
