"""3b-custo (D106, D107): a conta de preço (`plataforma/monitoramento/custo.py`) e as operações de uso
(`plataforma/monitoramento/uso.py`), com a fonte de mentira e sem rede. Preços e tokens inventados."""

from __future__ import annotations

import ast
import importlib
import sys
import unittest

from apoio import RAIZ

PLATAFORMA = RAIZ / "plataforma"
sys.path.insert(0, str(PLATAFORMA))
from monitoramento import custo  # noqa: E402
from monitoramento.interface import RespostaForaDoFormato  # noqa: E402

uso_mod = importlib.import_module("monitoramento.uso")  # o pacote exporta a função `uso` com o nome do módulo

S = "sessao-custo-01"
INI, FIM = "2026-11-20T13:00:00Z", "2026-11-20T15:00:00Z"
M = "modelo-a"
TABELA = {"esquema": "precos/1", "versao": 3, "vigencia": "2026-11-01", "origem": "api", "moeda": "USD",
          "cambio_brl": 5.0,
          "modelos": {M: {"entrada": 3, "saida": 15, "cache_lido": 0.3, "cache_gravado_5m": 3.75,
                          "cache_gravado_1h": 6},
                      "modelo-b": {"entrada": 1, "saida": 5, "cache_lido": "A_CONFIRMAR", "cache_gravado_5m": 1.25,
                                   "cache_gravado_1h": 2}}}
USO = {"modelo": M, "tokens_entrada": 1_000_000, "tokens_saida": 100_000, "tokens_cache_lido": 2_000_000,
       "tokens_cache_gravado_5m": 400_000, "tokens_cache_gravado_1h": 100_000}


class Fonte:
    nome = "mentira"

    def __init__(self, registros):
        self.registros = registros

    def buscar_registros(self, sessao, inicio, fim, superficie):
        return list(self.registros)


class Listavel(Fonte):
    def listar_registros_por_evento(self, evento, inicio, fim):
        return list(self.registros)


def pedido(n, minuto, **a):
    base = {"session.id": S, "model": M, "input_tokens": "100", "output_tokens": "20"}
    base.update(a)
    return {"evento": "claude_code.api_request", "em": f"2026-11-20T14:{minuto:02d}:00Z", "atributos": base,
            "ref": f"r{n}", "sequencia": n}


def skill(n, nome, sessao, usuario, mes="11", sucesso="true"):
    a = {"session.id": sessao, "tool_name": "Skill", "tool_parameters": f'{{"skill": "{nome}"}}', "success": sucesso}
    if usuario is not None:
        a["user.account_uuid"] = usuario
    return {"evento": "claude_code.tool_result", "em": f"2026-{mes}-20T14:00:00Z", "atributos": a, "ref": f"s{n}",
            "sequencia": n}


class TestPrecos(unittest.TestCase):
    def test_a_tabela_normalizada_e_o_a_confirmar(self):
        p = custo.conferir_precos(TABELA)
        self.assertEqual(p["versao"], 3)
        self.assertEqual(p["cambio"], 5.0)
        self.assertIsNone(p["modelos"]["modelo-b"]["cache_lido"])
        self.assertIsNone(custo.conferir_precos(None))

    def test_tabela_fora_do_formato_falha_sem_dizer_o_valor(self):
        for ruim in ({**TABELA, "esquema": "x"}, {**TABELA, "versao": 0}, {**TABELA, "moeda": "BRL"},
                     {**TABELA, "modelos": {M: {"entrada": 1}}},
                     {**TABELA, "modelos": {M: {**TABELA["modelos"][M], "saida": -7}}}):
            with self.subTest(ruim=ruim.get("esquema")), self.assertRaises(custo.TabelaRecusada) as e:
                custo.conferir_precos(ruim)
            self.assertNotIn("-7", str(e.exception))

    def test_a_soma_das_partes_e_a_economia_liquida(self):
        linha = custo.custo(USO, custo.conferir_precos(TABELA))
        # 1M×3 + 0,1M×15 + 2M×0,3 + 0,4M×3,75 + 0,1M×6 = 3 + 1,5 + 0,6 + 1,5 + 0,6
        self.assertAlmostEqual(linha["custo_usd"], 7.2)
        self.assertAlmostEqual(linha["custo_brl"], 36.0)
        self.assertAlmostEqual(sum(linha[c] for c in custo.PARTES_BRL), linha["custo_brl"])
        # poupado 2M×(3−0,3) = 5,4; a mais 0,4M×0,75 + 0,1M×3 = 0,6
        self.assertAlmostEqual(linha["economia_cache_usd"], 4.8)
        self.assertAlmostEqual(linha["economia_cache_brl"], 24.0)
        self.assertEqual((linha["precos_versao"], linha["cambio"]), (3, 5.0))
        self.assertEqual(tuple(linha), custo.COLUNAS)

    def test_economia_negativa_com_cache_gravado_e_pouco_lido(self):
        linha = custo.custo({**USO, "tokens_cache_lido": 0}, custo.conferir_precos(TABELA))
        self.assertLess(linha["economia_cache_usd"], 0)

    def test_a_confirmar_modelo_fora_e_sem_tabela_deixam_o_custo_vazio_e_os_tokens(self):
        p = custo.conferir_precos(TABELA)
        for u, tabela in (({**USO, "modelo": "modelo-b"}, p), ({**USO, "modelo": "outro"}, p), (USO, None),
                          ({**USO, "tokens_saida": None}, p)):
            with self.subTest(modelo=u["modelo"], tabela=tabela is not None):
                linha = custo.custo(u, tabela)
                self.assertIsNone(linha["custo_usd"])
                self.assertIsNone(linha["custo_brl"])
                self.assertEqual(linha["tokens_entrada"], USO["tokens_entrada"])

    def test_cambio_a_confirmar_deixa_so_os_dolares(self):
        p = custo.conferir_precos({**TABELA, "cambio_brl": "A_CONFIRMAR"})
        linha = custo.custo(USO, p)
        self.assertAlmostEqual(linha["custo_usd"], 7.2)
        self.assertAlmostEqual(linha["economia_cache_usd"], 4.8)
        self.assertIsNone(linha["custo_brl"])
        self.assertTrue(all(linha[c] is None for c in custo.PARTES_BRL))

    def test_diverge_com_limiar_e_piso(self):
        self.assertTrue(custo.diverge(1.0, 1.2))
        self.assertFalse(custo.diverge(1.0, 1.05))
        self.assertFalse(custo.diverge(1.0, 1.2, limiar=0.25))
        self.assertFalse(custo.diverge(0.001, 0.009))  # 800% acima, mas abaixo de US$ 0,01
        self.assertIsNone(custo.diverge(None, 1.0))
        linha = custo.custo({**USO, "custo_usd_fonte": 9.0}, custo.conferir_precos(TABELA), limiar=0.5)
        self.assertFalse(linha["diverge_da_fonte"])
        linha = custo.custo({**USO, "custo_usd_fonte": 9.0}, custo.conferir_precos(TABELA))
        self.assertTrue(linha["diverge_da_fonte"])

    def test_faixa_supressao_e_soma(self):
        self.assertEqual([custo.faixa(n) for n in (0, 4, 5, 9, 10, 19, 20)], ["<5", "<5", "5-9", "5-9", "10-19",
                                                                           "10-19", "20"])
        linha = custo.suprimir(custo.custo(USO, custo.conferir_precos(TABELA)))
        self.assertEqual(linha["modelo"], M)
        self.assertIsNone(linha["custo_usd"])
        self.assertIsNone(linha["tokens_entrada"])
        total = custo.somar([USO, USO])
        self.assertEqual(total["tokens_entrada"], 2_000_000)
        self.assertIsNone(custo.somar([USO, {**USO, "tokens_saida": None}])["tokens_saida"])


class TestUso(unittest.TestCase):
    def test_os_pedidos_e_a_soma_por_modelo_sem_texto(self):
        regs = [pedido(1, 10, cache_read_tokens="50", cache_creation_5m_tokens="7", cache_creation_1h_tokens="3",
                       cost_usd="0.002"),
                pedido(2, 11, model="modelo-b"),
                {"evento": "claude_code.user_prompt", "em": "2026-11-20T14:09:00Z",
                 "atributos": {"session.id": S, "prompt": "texto da pessoa"}, "ref": "u1", "sequencia": 0}]
        r = uso_mod.uso(Fonte(regs), S, INI, FIM)
        self.assertEqual(r["situacao"], "com_uso")
        self.assertEqual(len(r["pedidos"]), 2)
        p = r["pedidos"][0]
        self.assertEqual((p["tokens_cache_lido"], p["tokens_cache_gravado_5m"], p["tokens_cache_gravado_1h"]),
                         (50, 7, 3))
        self.assertEqual(p["custo_usd_fonte"], 0.002)
        self.assertEqual(r["por_modelo"][M]["tokens_entrada"], 100)
        self.assertEqual(r["marcas"], [])
        self.assertNotIn("texto da pessoa", repr(r))

    def test_cache_sem_divisao_vai_para_5_minutos_com_a_marca(self):
        r = uso_mod.uso(Fonte([pedido(1, 10, cache_creation_tokens="40")]), S, INI, FIM)
        self.assertEqual((r["pedidos"][0]["tokens_cache_gravado_5m"], r["pedidos"][0]["tokens_cache_gravado_1h"]),
                         (40, 0))
        self.assertEqual(r["marcas"], ["cache_sem_divisao"])

    def test_sem_api_request_e_sem_uso(self):
        reg = {"evento": "claude_code.user_prompt", "em": "2026-11-20T14:09:00Z", "atributos": {"session.id": S},
               "ref": "u1", "sequencia": 0}
        r = uso_mod.uso(Fonte([reg]), S, INI, FIM)
        self.assertEqual(r["situacao"], "sem_uso")
        self.assertEqual(uso_mod.uso(Fonte([]), S, INI, FIM)["situacao"], "sem_uso")

    def test_o_recebido_em_e_o_agente_quando_a_fonte_diz(self):
        reg = pedido(1, 10, agent_type="bep:juiz")
        reg["recebido_em"] = "2026-12-03T10:00:00Z"
        r = uso_mod.uso(Fonte([reg, pedido(2, 11)]), S, INI, FIM)
        self.assertEqual(r["pedidos"][0]["recebido_em"], "2026-12-03T10:00:00Z")
        self.assertEqual([p["agente"] for p in r["pedidos"]], ["bep:juiz", None])
        self.assertIsNone(r["pedidos"][1]["recebido_em"])

    def test_sessao_nao_confirmada_falha_alto_e_tokens_ruins_tambem(self):
        outra = pedido(1, 10, **{"session.id": "outra-sessao"})
        with self.assertRaises(RespostaForaDoFormato):
            uso_mod.uso(Fonte([outra]), S, INI, FIM)
        sem_saida = pedido(1, 10)
        del sem_saida["atributos"]["output_tokens"]
        with self.assertRaises(RespostaForaDoFormato):
            uso_mod.uso(Fonte([sem_saida]), S, INI, FIM)
        with self.assertRaises(RespostaForaDoFormato):
            uso_mod.uso(Fonte([pedido(1, 10, input_tokens="-3")]), S, INI, FIM)

    def test_fora_da_janela_nao_conta(self):
        r = uso_mod.uso(Fonte([pedido(1, 10)]), S, INI, "2026-11-20T14:05:00Z")
        self.assertEqual(r["situacao"], "sem_uso")
        self.assertEqual(r["registros"]["fora_da_janela"], 1)


class TestChamadasDeSkill(unittest.TestCase):
    JANELA = ("2026-10-01T00:00:00Z", "2026-12-01T00:00:00Z")

    def test_sem_a_listagem_e_sem_dado(self):
        r = uso_mod.chamadas_de_skill(Fonte([]), *self.JANELA)
        self.assertEqual(r["situacao"], "sem_dado")
        self.assertEqual(r["contagens"], [])
        self.assertIn("listar_registros_por_evento", r["motivo"])

    def test_conta_sessoes_por_skill_e_mes_com_supressao_por_pessoas(self):
        regs = [skill(i, "bep:iniciar", f"sessao-{i}", f"pessoa-{i}") for i in range(6)]
        regs += [skill(10 + i, "bep:entender", f"sessao-{i}", f"pessoa-{i}") for i in range(4)]
        regs += [skill(20, "outra:coisa", "sessao-x", "pessoa-x"), skill(21, "bep:iniciar", "sessao-y", "pessoa-y",
                                                                         sucesso="false")]
        regs += [skill(30, "bep:iniciar", "sessao-0", "pessoa-0")]  # a mesma sessão conta uma vez
        r = uso_mod.chamadas_de_skill(Listavel(regs), *self.JANELA)
        por = {(c["skill"], c["mes"]): c for c in r["contagens"]}
        self.assertEqual(set(por), {("bep:iniciar", "2026-11"), ("bep:entender", "2026-11")})
        self.assertEqual((por[("bep:iniciar", "2026-11")]["sessoes"],
                          por[("bep:iniciar", "2026-11")]["usuarios_distintos"]), (6, 6))
        e = por[("bep:entender", "2026-11")]
        self.assertTrue(e["suprimida"])
        self.assertIsNone(e["sessoes"])
        self.assertNotIn("pessoa-", repr(r))

    def test_y3_a_celula_suprimida_nao_vira_zero(self):
        """Y3 da 7a: a suprimida chega como suprimida (None e a marca), nunca como 0 sessões. A conversão para o
        funil fica na junção."""
        regs = [skill(i, "bep:iniciar", f"sessao-{i}", f"pessoa-{i}") for i in range(2)]
        (c,) = uso_mod.chamadas_de_skill(Listavel(regs), *self.JANELA)["contagens"]
        self.assertTrue(c["suprimida"])
        self.assertIsNot(c["sessoes"], 0)
        self.assertIsNone(c["sessoes"])
        self.assertIsNone(c["usuarios_distintos"])

    def test_celula_com_registro_sem_usuario_e_suprimida(self):
        regs = [skill(i, "bep:iniciar", f"sessao-{i}", f"pessoa-{i}") for i in range(6)]
        regs.append(skill(9, "bep:iniciar", "sessao-9", None))
        c = uso_mod.chamadas_de_skill(Listavel(regs), *self.JANELA)["contagens"][0]
        self.assertTrue(c["suprimida"])
        self.assertIsNone(c["usuarios_distintos"])


class TestGuarda(unittest.TestCase):
    def test_custo_e_uso_sem_rede_nem_arquivo(self):
        for nome in ("custo.py", "uso.py"):
            arvore = ast.parse((PLATAFORMA / "monitoramento" / nome).read_text(encoding="utf-8"))
            importados = {(n.module or "") for n in ast.walk(arvore) if isinstance(n, ast.ImportFrom)}
            importados |= {a.name for n in ast.walk(arvore) if isinstance(n, ast.Import) for a in n.names}
            with self.subTest(nome=nome):
                self.assertFalse({"urllib", "socket", "http", "os"} & {i.split(".")[0] for i in importados})


if __name__ == "__main__":
    unittest.main()
