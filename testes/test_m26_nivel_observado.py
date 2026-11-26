"""M26, frente 1c: a regra do nível observado (D-P24), pelos 11 casos da spec, §3.1, "A regra do nível observado, em
casos". P, V e Q são os três do nível 1; D, C, A e O, os quatro do nível 2. Todos `medido` aqui (no catálogo de hoje
estão em calibração), e nada conduzido, salvo quando o caso diz. Nenhuma data vem do relógio."""

from __future__ import annotations

import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "plataforma" / "pessoas"))

import catalogo  # noqa: E402
import nivel_observado  # noqa: E402

P, V, Q = "pessoa-protege-dado-sensivel", "pessoa-ve-antes-de-mandar-agir", "pessoa-pede-o-porque-quando-quer-aprender"
D, C = "pessoa-descreve-o-pedido", "pessoa-confere-antes-de-usar"
A, O = "pessoa-aponta-o-erro", "pessoa-orienta-a-correcao"
TESTA, DIVIDE = "pessoa-testa-o-que-vai-reusar", "pessoa-divide-e-acompanha-o-delegado"
EM = "2026-10-30"
# uma segunda-feira por semana ISO, a partir de 2026-10-05; duas conversas por semana
SEGUNDA = date(2026, 10, 5)


def cat(**estados) -> dict:
    """O catálogo real, com todos `medido`, salvo os que o caso troca."""
    return {c["name"]: {"nivel_esperado": c["nivel_esperado"], "estado": estados.get(c["name"], "medido")}
            for c in catalogo.carregar()}


def dias(n: int, semanas: int) -> list[str]:
    """`n` dias de conversa espalhados por `semanas` semanas ISO, todos antes de `EM`."""
    return [(SEGUNDA + timedelta(weeks=i % semanas, days=i // semanas)).isoformat() for i in range(n)]


def linha(conversa: int, dia: str, behavior: str, veredito: str, conduzida: bool = False) -> dict:
    return {"conversa": f"c{conversa:02d}", "em": dia, "behavior": behavior, "veredito": veredito,
            "conduzida": conduzida, "confirmada": True}


def caso3(dd: list[str]) -> list[dict]:
    """6 conversas; P e Q `true` em 3 de 3; V com gatilho em 1; as outras só com `na`."""
    ls = [linha(i, dd[i], P, "true") for i in range(3)] + [linha(i, dd[i], Q, "true") for i in range(3)]
    ls.append(linha(0, dd[0], V, "true"))
    ls += [linha(i, dd[i], A, "na") for i in range(6)]
    return ls


def caso4(dd: list[str], conduzida_d: bool = False) -> list[dict]:
    ls = caso3(dd)
    ls += [linha(i, dd[i], D, "true", conduzida_d) for i in range(3, 6)]
    ls += [linha(3, dd[3], C, "true"), linha(4, dd[4], C, "true"), linha(5, dd[5], C, "false")]
    return ls


def para_tabela(ls: list[dict]) -> list[dict]:
    """As mesmas linhas, no formato de `person_behavior_observation` (só as confirmadas chegam à tabela). Os 11 casos não têm
    linha não confirmada: ali as duas formas dão o mesmo sem a `judged_conversation`."""
    nome = {"true": "practiced", "false": "missed", "na": "na"}
    return [{"conversation_id": x["conversa"], "day": x["em"], "behavior": x["behavior"],
             "verdict": nome[x["veredito"]], "guided": x["conduzida"]} for x in ls if x["confirmada"]]


class Casos(unittest.TestCase):
    def conferir(self, ls, catal, situacao, valor):
        for entrada in (ls, para_tabela(ls)):
            res = nivel_observado.calcular(entrada, catal, EM)
            self.assertEqual((res["situacao"], res["valor"]), (situacao, valor))
        return res

    def test_01_uma_conversa(self):
        self.conferir([linha(0, "2026-10-20", P, "true")], cat(), "poucos_dados", None)

    def test_02_sem_medidos_vence(self):
        dd = dias(8, 4)
        ls = [linha(i, dd[i], P, "true") for i in range(8)] + [linha(i, dd[i], Q, "true") for i in range(8)]
        todos_em_calibracao = {b: "em_calibracao" for b in cat()}
        self.conferir(ls, cat(**todos_em_calibracao), "sem_medidos", None)

    def test_03_completa_1(self):
        res = self.conferir(caso3(dias(6, 3)), cat(), "completa", 1)
        self.assertFalse(res["por_behavior"][V]["contado"])

    def test_04_completa_2(self):
        self.conferir(caso4(dias(6, 3)), cat(), "completa", 2)

    def test_05_p_nao_praticado(self):
        dd = dias(6, 3)
        ls = [x for x in caso4(dd) if x["behavior"] != P]
        ls += [linha(i, dd[i], P, "true") for i in range(2)] + [linha(i, dd[i], P, "false") for i in range(2, 5)]
        res = self.conferir(ls, cat(), "completa", None)
        self.assertTrue(res["por_behavior"][P]["contado"])
        self.assertFalse(res["por_behavior"][P]["praticado"])

    def test_06_seis_em_duas_semanas_e_parcial(self):
        res = self.conferir(caso4(dias(6, 2)), cat(), "parcial", 2)
        self.assertIsNone(nivel_observado.valor_para_subida(res))

    def test_07_duas_conversas(self):
        dd = dias(2, 1)
        ls = [linha(i, dd[i], P, "true") for i in range(2)] + [linha(i, dd[i], Q, "true") for i in range(2)]
        self.conferir(ls, cat(), "parcial", 1)

    def test_08_d_conduzida_nao_conta(self):
        res = self.conferir(caso4(dias(6, 3), conduzida_d=True), cat(), "completa", 1)
        self.assertFalse(res["por_behavior"][D]["contado"])

    def test_09_c_em_calibracao_nao_conta(self):
        res = self.conferir(caso4(dias(6, 3)), cat(**{C: "em_calibracao"}), "completa", 1)
        self.assertNotIn(C, res["por_behavior"])

    def test_10_tres_conversas_fora_da_janela(self):
        dd = dias(6, 3)
        velho = (date.fromisoformat(EM) - timedelta(days=100)).isoformat()
        # as conversas 0 a 2 ficam na janela; das 3 a 5, as ocorrências passam a ser de 100 dias atrás
        ls = [linha(i, dd[i], P, "true") for i in range(3)] + [linha(i, dd[i], Q, "true") for i in range(3)]
        ls += [linha(i, velho, A, "na") for i in range(3, 6)] + [linha(i, velho, P, "false") for i in range(3, 6)]
        res = self.conferir(ls, cat(), "parcial", 1)
        self.assertEqual(res["conversas_na_janela"], 3)

    def test_11_nunca_passa_de_2(self):
        dd = dias(6, 3)
        ls = caso4(dd) + [linha(i, dd[i], b, "true") for i in range(5) for b in (TESTA, DIVIDE)]
        self.conferir(ls, cat(), "completa", 2)


class Regras(unittest.TestCase):
    def test_parcial_so_se_mostra(self):
        self.assertIsNone(nivel_observado.valor_para_subida({"situacao": "parcial", "valor": 1}))
        self.assertEqual(nivel_observado.valor_para_subida({"situacao": "completa", "valor": 2}), 2)

    def test_nao_confirmada_nao_conta(self):
        dd = dias(6, 3)
        ls = caso4(dd)
        for x in ls:
            if x["behavior"] == D:
                x["confirmada"] = False
        self.assertEqual(nivel_observado.calcular(ls, cat(), EM)["valor"], 1)

    def test_oportunidade_sustentada_derruba_o_nivel(self):
        dd = dias(6, 3)
        ls = caso4(dd) + [linha(i, dd[i], V, "false") for i in range(3, 6)]
        res = nivel_observado.calcular(ls, cat(), EM)
        self.assertTrue(res["por_behavior"][V]["oportunidade_sustentada"])
        self.assertIsNone(res["valor"])

    def test_false_isolado_de_nao_contado_nao_derruba(self):
        """N1 (decisão da orquestradora, aperta a letra da §3.1): a sustentada vale só no behavior contado. O caso 3
        com V `false` na única conversa dele continua 1, nas duas formas; com V em 3 conversas, derruba."""
        dd = dias(6, 3)
        ls = [x if x["behavior"] != V else {**x, "veredito": "false"} for x in caso3(dd)]
        res = Casos.conferir(self, ls, cat(), "completa", 1)
        self.assertFalse(res["por_behavior"][V]["contado"])
        self.assertFalse(res["por_behavior"][V]["oportunidade_sustentada"])
        ls += [linha(i, dd[i], V, "false") for i in (1, 2)]
        self.assertIsNone(nivel_observado.calcular(ls, cat(), EM)["valor"])

    def test_no_parcial_a_sustentada_pede_duas_conversas(self):
        dd = dias(2, 1)
        ls = [linha(i, dd[i], P, "true") for i in range(2)] + [linha(i, dd[i], Q, "true") for i in range(2)]
        um = nivel_observado.calcular(ls + [linha(0, dd[0], V, "false")], cat(), EM)
        self.assertEqual((um["situacao"], um["valor"]), ("parcial", 1))
        dois = nivel_observado.calcular(ls + [linha(i, dd[i], V, "false") for i in range(2)], cat(), EM)
        self.assertTrue(dois["por_behavior"][V]["oportunidade_sustentada"])
        self.assertIsNone(dois["valor"])

    def test_conduzida_e_calibracao_contam_como_judged_conversation(self):
        """E4 da 7a: a conversa julgada conta as linhas conduzidas e as de behavior em calibração; é o que decide
        entre `completa` e `parcial`. Aqui, 3 conversas só com P e Q, e 3 só com linhas que não contam ao behavior."""
        dd = dias(6, 3)
        ls = [linha(i, dd[i], P, "true") for i in range(3)] + [linha(i, dd[i], Q, "true") for i in range(3)]
        ls += [linha(3, dd[3], D, "true", conduzida=True), linha(4, dd[4], C, "false"), linha(5, dd[5], C, "true")]
        res = nivel_observado.calcular(ls, cat(**{C: "em_calibracao"}), EM)
        self.assertEqual((res["conversas_na_janela"], res["situacao"], res["valor"]), (6, "completa", 1))
        self.assertEqual(res["por_behavior"][D]["conversas_com_gatilho"], 0)

    def test_sessao_e_modulo_contam_a_mesma_janela(self):
        """Retorno da orquestradora na 1c: a conversa julgada só com ocorrências não confirmadas conta nos dois lados.
        Na sessão, o `pratica/1` traz as linhas; no módulo, a `person_behavior_observation` não as tem, e a janela conta pela
        `judged_conversation`."""
        dd = dias(6, 3)
        ls = caso3(dd)
        for x in ls:
            if x["behavior"] == A and x["conversa"] in ("c03", "c04", "c05"):
                x["confirmada"] = False
        julgadas = [{"conversa_id": f"c{i:02d}", "dia": dd[i]} for i in range(6)]
        sessao = nivel_observado.calcular(ls, cat(), EM)
        modulo = nivel_observado.calcular(para_tabela(ls), cat(), EM, conversas=julgadas)
        self.assertEqual((sessao["situacao"], sessao["valor"], sessao["conversas_na_janela"]), ("completa", 1, 6))
        self.assertEqual(modulo, sessao)
        # sem a judged_conversation, o módulo veria só 3 conversas: é a divergência que o parâmetro fecha
        self.assertEqual(nivel_observado.calcular(para_tabela(ls), cat(), EM)["situacao"], "parcial")

    def test_judged_conversation_fora_da_janela_nao_conta(self):
        julgadas = [{"conversa_id": "velha", "dia": "2026-01-01"}]
        res = nivel_observado.calcular([linha(0, "2026-10-20", P, "true")], cat(), EM, conversas=julgadas)
        self.assertEqual(res["conversas_na_janela"], 1)

    def test_aceita_a_lista_do_catalogo(self):
        lista = [dict(c, estado="medido") for c in catalogo.carregar()]
        res = nivel_observado.calcular(caso4(dias(6, 3)), lista, EM)
        self.assertEqual((res["situacao"], res["valor"]), ("completa", 2))

    def test_campos_e_versao(self):
        res = nivel_observado.calcular(caso3(dias(6, 3)), cat(), EM)
        self.assertEqual(set(res), {"valor", "situacao", "calculado_em", "regra_versao", "conversas_na_janela",
                                    "semanas", "por_behavior"})
        self.assertEqual((res["calculado_em"], res["regra_versao"]), (EM, nivel_observado.REGRA_VERSAO))


if __name__ == "__main__":
    unittest.main()
