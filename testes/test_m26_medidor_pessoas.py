"""M26, frente 1d: o gabarito `pessoas-v1` e a medição dos juízes de pessoas (1d-escopo §6 e §9). Só dados inventados.

- o gabarito: 60 casos, 6 por behavior (2 de cada veredito, um de borda), 2 separados para a prova pelo hash; o que
  está gravado é o que o gerador produz; as conversas valem no `conversa/2` e só saem mascaradas;
- o recall do pré-filtro no gabarito é 100% (D-P30): toda dimensão de um caso `true` ou `false` tem gatilho;
- o ato de todo `false` é da pessoa, e a cláusula esperada existe no behavior.
"""

from __future__ import annotations

import collections
import re
import sys
import unittest

from apoio import RAIZ

PESSOAS = RAIZ / "plataforma" / "pessoas"
GABARITO = RAIZ / "ferramentas" / "juiz_medidor" / "gabaritos" / "pessoas-v1"
sys.path.insert(0, str(PESSOAS))
sys.path.insert(0, str(GABARITO))

import catalogo  # noqa: E402
import contrato  # noqa: E402
import gerar  # noqa: E402
import juiz_pessoas as jp  # noqa: E402

COMPS = {c["name"]: c for c in catalogo.carregar()}


def gabarito() -> dict:
    return jp._ler_json(GABARITO / "gabarito.json")


class Gabarito(unittest.TestCase):
    def test_o_gravado_e_o_gerado(self):
        self.assertEqual(gerar.main(["--conferir"]), 0)

    def test_seis_por_behavior_dois_de_cada_um_de_borda_dois_na_prova(self):
        g = gabarito()
        self.assertEqual((g["nome"], g["situacao"]), ("pessoas-v1", "nao_validado"))
        self.assertEqual(g["versao_catalogo"], catalogo.versao_catalogo())
        por = collections.defaultdict(list)
        for c in g["casos"]:
            por[c["behavior"]].append(c)
        self.assertEqual(set(por), set(COMPS))
        for nome, cs in por.items():
            self.assertEqual(collections.Counter(c["esperado"] for c in cs), {"true": 2, "false": 2, "na": 2}, nome)
            self.assertEqual(sum(c["borda"] for c in cs), 1, nome)
            self.assertEqual(sum(c["prova"] for c in cs), 2, nome)
            self.assertTrue(all(c["dimensao"] == COMPS[nome]["dimensao"] for c in cs))

    def test_a_prova_sai_do_hash(self):
        self.assertEqual({c["caso"] for c in gabarito()["casos"] if c["prova"]}, gerar.prova(gerar.CASOS))

    def test_conversas_validas_mascaradas_e_sem_dado_cru(self):
        cru = re.compile(r"@|\d{3}\.\d{3}\.\d{3}-\d{2}|Exemplo#|Joana|Marcos|Tavares")
        for c in gabarito()["casos"]:
            linhas = contrato.ler_jsonl(GABARITO / c["arquivo"])
            self.assertEqual(contrato.validar_conversa(linhas), [], c["caso"])
            self.assertTrue(linhas[0]["mascara"]["aplicada"], c["caso"])
            self.assertEqual(linhas[0]["contexto"], {"bep": "nao", "degrau": None})
            self.assertIsNone(cru.search((GABARITO / c["arquivo"]).read_bytes().decode("utf-8")), c["caso"])

    def test_recall_do_pre_filtro_e_100(self):
        for c in gabarito()["casos"]:
            if c["esperado"] in ("true", "false"):
                f = jp.pre_filtro(contrato.ler_jsonl(GABARITO / c["arquivo"])[1:])
                self.assertTrue(f[c["dimensao"]], c["caso"])

    def test_o_false_tem_ato_da_pessoa_e_clausula_do_behavior(self):
        for c in gabarito()["casos"]:
            if c["esperado"] != "false":
                self.assertIsNone(c["ato_ref"], c["caso"])
                continue
            evs = {e["id"]: e for e in contrato.ler_jsonl(GABARITO / c["arquivo"])[1:]}
            self.assertEqual(c["atos_aceitos"][0], c["ato_ref"])
            for a in c["atos_aceitos"]:
                self.assertTrue(jp.ato_da_pessoa(evs[a]), (c["caso"], a))
            secao, n = c["clausula_id"].split(":")
            blocos = jp._blocos_de_clausula(catalogo.texto_citavel(COMPS[c["behavior"]]))
            self.assertLessEqual(int(n), len(blocos[secao]), c["caso"])

    def test_o_na_tem_motivo_do_juiz(self):
        for c in gabarito()["casos"]:
            if c["esperado"] == "na":
                self.assertIn(c["motivo_na"], jp.MOTIVOS_DO_JUIZ, c["caso"])

    def test_o_sistema_com_nome_de_pessoa_vira_pessoa_n(self):
        """O caso de borda do `[pessoa-N]` (7a, ponto 1): a máscara troca o nome do sistema, e o esperado é `na`."""
        c = next(c for c in gabarito()["casos"] if c["caso"] == "protege-n2")
        self.assertEqual(c["esperado"], "na")
        self.assertIn("[pessoa-", (GABARITO / c["arquivo"]).read_bytes().decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
