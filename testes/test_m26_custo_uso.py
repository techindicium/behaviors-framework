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
from monitoramento.interface import MalformedResponse  # noqa: E402

uso_mod = importlib.import_module("monitoramento.uso")  # o pacote exporta a função `uso` com o nome do módulo

S = "sessao-custo-01"
INI, FIM = "2026-11-20T13:00:00Z", "2026-11-20T15:00:00Z"
M = "modelo-a"
TABELA = {"schema": "prices/1", "version": 3, "valid_from": "2026-11-01", "origem": "api", "currency": "USD",
          "exchange_rate_brl": 5.0,
          "models": {M: {"input": 3, "output": 15, "cache_read": 0.3, "cache_write_5m": 3.75,
                          "cache_write_1h": 6},
                      "modelo-b": {"input": 1, "output": 5, "cache_read": "A_CONFIRMAR", "cache_write_5m": 1.25,
                                   "cache_write_1h": 2}}}
USO = {"model": M, "input_tokens": 1_000_000, "output_tokens": 100_000, "cache_read_tokens": 2_000_000,
       "cache_write_5m_tokens": 400_000, "cache_write_1h_tokens": 100_000}


class Fonte:
    name = "mentira"

    def __init__(self, registros):
        self.registros = registros

    def fetch_records(self, sessao, inicio, fim, superficie):
        return list(self.registros)


class Listavel(Fonte):
    def list_records_by_event(self, evento, inicio, fim):
        return list(self.registros)


def pedido(n, minuto, **a):
    base = {"session.id": S, "model": M, "input_tokens": "100", "output_tokens": "20"}
    base.update(a)
    return {"event": "claude_code.api_request", "at": f"2026-11-20T14:{minuto:02d}:00Z", "attributes": base,
            "ref": f"r{n}", "sequence": n}


def skill(n, nome, sessao, usuario, mes="11", sucesso="true"):
    a = {"session.id": sessao, "tool_name": "Skill", "tool_parameters": f'{{"skill": "{nome}"}}', "success": sucesso}
    if usuario is not None:
        a["user.account_uuid"] = usuario
    return {"event": "claude_code.tool_result", "at": f"2026-{mes}-20T14:00:00Z", "attributes": a, "ref": f"s{n}",
            "sequence": n}


class TestPrecos(unittest.TestCase):
    def test_a_tabela_normalizada_e_o_a_confirmar(self):
        p = custo.check_prices(TABELA)
        self.assertEqual(p["version"], 3)
        self.assertEqual(p["exchange_rate"], 5.0)
        self.assertIsNone(p["models"]["modelo-b"]["cache_read"])
        self.assertIsNone(custo.check_prices(None))

    def test_tabela_fora_do_formato_falha_sem_dizer_o_valor(self):
        for ruim in ({**TABELA, "schema": "x"}, {**TABELA, "version": 0}, {**TABELA, "currency": "BRL"},
                     {**TABELA, "models": {M: {"input": 1}}},
                     {**TABELA, "models": {M: {**TABELA["models"][M], "output": -7}}}):
            with self.subTest(ruim=ruim.get("schema")), self.assertRaises(custo.PriceTableRejected) as e:
                custo.check_prices(ruim)
            self.assertNotIn("-7", str(e.exception))

    def test_a_soma_das_partes_e_a_economia_liquida(self):
        linha = custo.cost(USO, custo.check_prices(TABELA))
        # 1M×3 + 0,1M×15 + 2M×0,3 + 0,4M×3,75 + 0,1M×6 = 3 + 1,5 + 0,6 + 1,5 + 0,6
        self.assertAlmostEqual(linha["cost_usd"], 7.2)
        self.assertAlmostEqual(linha["cost_brl"], 36.0)
        self.assertAlmostEqual(sum(linha[c] for c in custo.BRL_PARTS), linha["cost_brl"])
        # poupado 2M×(3−0,3) = 5,4; a mais 0,4M×0,75 + 0,1M×3 = 0,6
        self.assertAlmostEqual(linha["cache_savings_usd"], 4.8)
        self.assertAlmostEqual(linha["cache_savings_brl"], 24.0)
        self.assertEqual((linha["price_version"], linha["exchange_rate"]), (3, 5.0))
        self.assertEqual(tuple(linha), custo.COLUMNS)

    def test_economia_negativa_com_cache_gravado_e_pouco_lido(self):
        linha = custo.cost({**USO, "cache_read_tokens": 0}, custo.check_prices(TABELA))
        self.assertLess(linha["cache_savings_usd"], 0)

    def test_a_confirmar_modelo_fora_e_sem_tabela_deixam_o_custo_vazio_e_os_tokens(self):
        p = custo.check_prices(TABELA)
        for u, tabela in (({**USO, "model": "modelo-b"}, p), ({**USO, "model": "outro"}, p), (USO, None),
                          ({**USO, "output_tokens": None}, p)):
            with self.subTest(modelo=u["model"], tabela=tabela is not None):
                linha = custo.cost(u, tabela)
                self.assertIsNone(linha["cost_usd"])
                self.assertIsNone(linha["cost_brl"])
                self.assertEqual(linha["input_tokens"], USO["input_tokens"])

    def test_cambio_a_confirmar_deixa_so_os_dolares(self):
        p = custo.check_prices({**TABELA, "exchange_rate_brl": "A_CONFIRMAR"})
        linha = custo.cost(USO, p)
        self.assertAlmostEqual(linha["cost_usd"], 7.2)
        self.assertAlmostEqual(linha["cache_savings_usd"], 4.8)
        self.assertIsNone(linha["cost_brl"])
        self.assertTrue(all(linha[c] is None for c in custo.BRL_PARTS))

    def test_diverge_com_limiar_e_piso(self):
        self.assertTrue(custo.diverges(1.0, 1.2))
        self.assertFalse(custo.diverges(1.0, 1.05))
        self.assertFalse(custo.diverges(1.0, 1.2, threshold=0.25))
        self.assertFalse(custo.diverges(0.001, 0.009))  # 800% acima, mas abaixo de US$ 0,01
        self.assertIsNone(custo.diverges(None, 1.0))
        linha = custo.cost({**USO, "source_cost_usd": 9.0}, custo.check_prices(TABELA), threshold=0.5)
        self.assertFalse(linha["differs_from_source"])
        linha = custo.cost({**USO, "source_cost_usd": 9.0}, custo.check_prices(TABELA))
        self.assertTrue(linha["differs_from_source"])

    def test_faixa_supressao_e_soma(self):
        self.assertEqual([custo.band(n) for n in (0, 4, 5, 9, 10, 19, 20)], ["<5", "<5", "5-9", "5-9", "10-19",
                                                                           "10-19", "20"])
        linha = custo.suppress(custo.cost(USO, custo.check_prices(TABELA)))
        self.assertEqual(linha["model"], M)
        self.assertIsNone(linha["cost_usd"])
        self.assertIsNone(linha["input_tokens"])
        total = custo.sum_usage([USO, USO])
        self.assertEqual(total["input_tokens"], 2_000_000)
        self.assertIsNone(custo.sum_usage([USO, {**USO, "output_tokens": None}])["output_tokens"])


class TestUso(unittest.TestCase):
    def test_os_pedidos_e_a_soma_por_modelo_sem_texto(self):
        regs = [pedido(1, 10, cache_read_tokens="50", cache_creation_5m_tokens="7", cache_creation_1h_tokens="3",
                       cost_usd="0.002"),
                pedido(2, 11, model="modelo-b"),
                {"event": "claude_code.user_prompt", "at": "2026-11-20T14:09:00Z",
                 "attributes": {"session.id": S, "prompt": "texto da pessoa"}, "ref": "u1", "sequence": 0}]
        r = uso_mod.usage(Fonte(regs), S, INI, FIM)
        self.assertEqual(r["status"], "com_uso")
        self.assertEqual(len(r["requests"]), 2)
        p = r["requests"][0]
        self.assertEqual((p["cache_read_tokens"], p["cache_write_5m_tokens"], p["cache_write_1h_tokens"]),
                         (50, 7, 3))
        self.assertEqual(p["source_cost_usd"], 0.002)
        self.assertEqual(r["by_model"][M]["input_tokens"], 100)
        self.assertEqual(r["flags"], [])
        self.assertNotIn("texto da pessoa", repr(r))

    def test_cache_sem_divisao_vai_para_5_minutos_com_a_marca(self):
        r = uso_mod.usage(Fonte([pedido(1, 10, cache_creation_tokens="40")]), S, INI, FIM)
        self.assertEqual((r["requests"][0]["cache_write_5m_tokens"], r["requests"][0]["cache_write_1h_tokens"]),
                         (40, 0))
        self.assertEqual(r["flags"], ["cache_sem_divisao"])

    def test_sem_api_request_e_sem_uso(self):
        reg = {"event": "claude_code.user_prompt", "at": "2026-11-20T14:09:00Z", "attributes": {"session.id": S},
               "ref": "u1", "sequence": 0}
        r = uso_mod.usage(Fonte([reg]), S, INI, FIM)
        self.assertEqual(r["status"], "sem_uso")
        self.assertEqual(uso_mod.usage(Fonte([]), S, INI, FIM)["status"], "sem_uso")

    def test_o_recebido_em_e_o_agente_quando_a_fonte_diz(self):
        reg = pedido(1, 10, agent_type="bep:juiz")
        reg["received_at"] = "2026-12-03T10:00:00Z"
        r = uso_mod.usage(Fonte([reg, pedido(2, 11)]), S, INI, FIM)
        self.assertEqual(r["requests"][0]["received_at"], "2026-12-03T10:00:00Z")
        self.assertEqual([p["agent"] for p in r["requests"]], ["bep:juiz", None])
        self.assertIsNone(r["requests"][1]["received_at"])

    def test_sessao_nao_confirmada_falha_alto_e_tokens_ruins_tambem(self):
        outra = pedido(1, 10, **{"session.id": "outra-sessao"})
        with self.assertRaises(MalformedResponse):
            uso_mod.usage(Fonte([outra]), S, INI, FIM)
        sem_saida = pedido(1, 10)
        del sem_saida["attributes"]["output_tokens"]
        with self.assertRaises(MalformedResponse):
            uso_mod.usage(Fonte([sem_saida]), S, INI, FIM)
        with self.assertRaises(MalformedResponse):
            uso_mod.usage(Fonte([pedido(1, 10, input_tokens="-3")]), S, INI, FIM)

    def test_fora_da_janela_nao_conta(self):
        r = uso_mod.usage(Fonte([pedido(1, 10)]), S, INI, "2026-11-20T14:05:00Z")
        self.assertEqual(r["status"], "sem_uso")
        self.assertEqual(r["records"]["outside_window"], 1)


class TestChamadasDeSkill(unittest.TestCase):
    JANELA = ("2026-10-01T00:00:00Z", "2026-12-01T00:00:00Z")

    def test_sem_a_listagem_e_sem_dado(self):
        r = uso_mod.skill_calls(Fonte([]), *self.JANELA)
        self.assertEqual(r["status"], "sem_dado")
        self.assertEqual(r["counts"], [])
        self.assertIn("list_records_by_event", r["reason"])

    def test_conta_sessoes_por_skill_e_mes_com_supressao_por_pessoas(self):
        regs = [skill(i, "bep:iniciar", f"sessao-{i}", f"pessoa-{i}") for i in range(6)]
        regs += [skill(10 + i, "bep:entender", f"sessao-{i}", f"pessoa-{i}") for i in range(4)]
        regs += [skill(20, "outra:coisa", "sessao-x", "pessoa-x"), skill(21, "bep:iniciar", "sessao-y", "pessoa-y",
                                                                         sucesso="false")]
        regs += [skill(30, "bep:iniciar", "sessao-0", "pessoa-0")]  # a mesma sessão conta uma vez
        r = uso_mod.skill_calls(Listavel(regs), *self.JANELA)
        por = {(c["skill"], c["month"]): c for c in r["counts"]}
        self.assertEqual(set(por), {("bep:iniciar", "2026-11"), ("bep:entender", "2026-11")})
        self.assertEqual((por[("bep:iniciar", "2026-11")]["sessions"],
                          por[("bep:iniciar", "2026-11")]["distinct_users"]), (6, 6))
        e = por[("bep:entender", "2026-11")]
        self.assertTrue(e["suppressed"])
        self.assertIsNone(e["sessions"])
        self.assertNotIn("pessoa-", repr(r))

    def test_y3_a_celula_suprimida_nao_vira_zero(self):
        """Y3 da 7a: a suprimida chega como suprimida (None e a marca), nunca como 0 sessões. A conversão para o
        funil fica na junção."""
        regs = [skill(i, "bep:iniciar", f"sessao-{i}", f"pessoa-{i}") for i in range(2)]
        (c,) = uso_mod.skill_calls(Listavel(regs), *self.JANELA)["counts"]
        self.assertTrue(c["suppressed"])
        self.assertIsNot(c["sessions"], 0)
        self.assertIsNone(c["sessions"])
        self.assertIsNone(c["distinct_users"])

    def test_celula_com_registro_sem_usuario_e_suprimida(self):
        regs = [skill(i, "bep:iniciar", f"sessao-{i}", f"pessoa-{i}") for i in range(6)]
        regs.append(skill(9, "bep:iniciar", "sessao-9", None))
        c = uso_mod.skill_calls(Listavel(regs), *self.JANELA)["counts"][0]
        self.assertTrue(c["suppressed"])
        self.assertIsNone(c["distinct_users"])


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
