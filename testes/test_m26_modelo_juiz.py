"""Fase 4: o juiz de pessoas sem sessão (`platform/people/model_judge.py`), com um transporte dublê (sem rede).

- o pedido leva o dossiê e os eventos inteiros, e a chamada leva o esquema do `person-judgment/1`;
- a resposta certa é gravada, a segunda leitura roda, e a P consolida e exporta o `person-consolidated/1`;
- a resposta fora do esquema é recusada (nada gravado, a P marcada com o par de versões);
- a citação que não está no evento é recusada e volta uma vez com o erro, sem o trecho;
- o token nunca aparece no resultado, no erro nem na saída;
- o uso de cada chamada é somado por modelo, e o custo sai certo pelo `prices/1`.
Só dados inventados.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from apoio import FIXTURES, PESSOAS, RAIZ

sys.path.insert(0, str(PESSOAS))
sys.path.insert(0, str(RAIZ / "platform"))

import catalog as catalogo  # noqa: E402
import contract as contrato  # noqa: E402
import run_cost as custo_rodada  # noqa: E402
import judge_common as juiz  # noqa: E402
import people_judge as jp  # noqa: E402
import mask as mascara  # noqa: E402
import model as modelo_mod  # noqa: E402
import model_judge as mj  # noqa: E402

COMPS = {c["name"]: c for c in catalogo.load()}
VARIAVEL = "BEP_TESTE_CREDENCIAL_JUIZ"
TOKEN = "credencial-ficticia-do-teste-0123456789"
CID = "c" * 64  # o nome da P é o HMAC da conversa
PESSOA = "b" * 64
MODELO = "claude-sonnet-5-5"
ATO = "E0003"  # a fala da pessoa depois da primeira mensagem do assistente, na fixture
USO_POR_CHAMADA = {"input_tokens": 1000, "output_tokens": 200, "cache_read_tokens": 3000,
                   "cache_write_5m_tokens": 0, "cache_write_1h_tokens": 500}
PRECOS = {"schema": "prices/1", "version": 1, "valid_from": "2026-11-01", "origem": "api", "currency": "USD",
          "exchange_rate_brl": 5.0, "models": {MODELO: {"input": 2, "output": 10, "cache_read": 0.2,
                                                  "cache_write_5m": 2.5, "cache_write_1h": 4}}}


def conversa_mascarada() -> list[dict]:
    c = contrato.convert_1_to_2(contrato.read_jsonl(FIXTURES / "conversa1-projeto.jsonl"), {
        "bep": "yes", "rung": 2, "source": {"type": "telemetry", "adapter": "synthetic", "adapter_version": "1"}})
    return mascara.mask_conversation(c, names=[])


def clausula_de(comp: dict) -> str:
    return jp._clause_blocks(catalogo.citable_text(comp))["failure-modes"][0][:50]


def ler_pedido(pedido: str) -> tuple[dict, dict[str, dict]]:
    """(o dossiê, {ref: evento}) do pedido inline, como o modelo o leria."""
    cabeca, eventos = pedido.split("## The events file (eventos.jsonl), one line per event, in order\n\n", 1)
    dossie = json.loads(cabeca.split("## The dossier\n\n", 1)[1])
    por_ref = {}
    for l in eventos.split("\n\n" + modelo_mod.SECOND_ROUND_NOTE)[0].splitlines():
        if l.strip():
            e = json.loads(l)
            por_ref[e["ref"]] = e
    return dossie, por_ref


class Transporte:
    """O serviço dublê: responde pelo `modo`, guarda o que recebeu, e o uso é fixo por chamada."""

    def __init__(self, modo: str = "certo", falso: str | None = "person-points-out-the-error"):
        self.modo, self.falso = modo, falso
        self.pedidos, self.esquemas, self.credenciais = [], [], []

    def julgamento(self, pedido: str, inventar: bool = False) -> dict:
        dossie, eventos = ler_pedido(pedido)

        def trecho(ref):
            return "frase que não existe em evento nenhum" if inventar else \
                juiz.visible_text(eventos[ref]).strip()[:12]

        itens = []
        for c in dossie["behaviors"]:
            if c["name"] == self.falso:
                oc = {"responsible": "person", "verdict": "false", "ref": ATO, "act_ref": ATO,
                      "clause": clausula_de(COMPS[c["name"]]), "na_reason": None,
                      "quotes": [{"ref": ATO, "literal_excerpt": trecho(ATO)}]}
            else:
                oc = {"responsible": "person", "verdict": "na", "ref": "E0001", "act_ref": None, "clause": None,
                      "na_reason": "gap", "quotes": [{"ref": "E0001", "literal_excerpt": trecho("E0001")}]}
            itens.append({"behavior": c["name"], "finding": "A pessoa seguiu sem conferir o total.",
                          "occurrences": [oc]})
        return {"schema": jp.JUDGMENT_SCHEMA, "conversation": dossie["conversation"], "dimension": dossie["dimension"],
                "reading": dossie["reading"], "catalog_version": dossie["catalog_version"],
                "judge_version": jp.JUDGE_VERSION, "judgments": itens}

    def send(self, credencial, sistema, pedido, esquema=None):
        self.credenciais.append(credencial)
        self.pedidos.append(pedido)
        self.esquemas.append(esquema)
        if self.modo == "falha":
            raise RuntimeError(f"o serviço caiu com a credencial {credencial}")
        if self.modo == "fora_do_esquema":
            texto = json.dumps({"judgments": "nenhum", "credencial": "?"})
        elif self.modo == "citacao_inventada":
            texto = json.dumps(self.julgamento(pedido, inventar=True), ensure_ascii=False)
        elif self.modo == "citacao_inventada_uma_vez":
            texto = json.dumps(self.julgamento(pedido, inventar=modelo_mod.SECOND_ROUND_NOTE not in pedido),
                               ensure_ascii=False)
        else:
            texto = "```json\n" + json.dumps(self.julgamento(pedido), ensure_ascii=False) + "\n```"
        return {"text": texto, "model": MODELO, **USO_POR_CHAMADA}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="modelo-juiz-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.P = self.tmp / "julgamentos" / CID
        ambiente = mock.patch.dict(os.environ, {VARIAVEL: TOKEN})
        ambiente.start()
        self.addCleanup(ambiente.stop)

    def julgar(self, transporte: Transporte, **k) -> dict:
        self.saida = io.StringIO()
        with contextlib.redirect_stdout(self.saida), contextlib.redirect_stderr(self.saida):
            return mj.judge_conversation(conversa_mascarada(), self.P, CID,
                                      modelo_mod.Model(transporte, VARIAVEL), **k)

    def sem_token(self, *coisas):
        for c in coisas:
            self.assertNotIn(TOKEN, c if isinstance(c, str) else json.dumps(c, ensure_ascii=False, default=str))
        for p in self.tmp.rglob("*"):
            if p.is_file():
                self.assertNotIn(TOKEN.encode("utf-8"), p.read_bytes(), p.name)


class Pedido(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="modelo-juiz-pedido-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.P = self.tmp / "P"
        [self.arq] = jp.prepare(conversa_mascarada(), self.P, 1, CID)
        self.dossie = jp._read_json(self.arq)

    def test_o_pedido_leva_o_dossie_sem_caminho_e_os_eventos_inteiros(self):
        pedido = mj.dossier_prompt(self.P, self.dossie)
        dossie, eventos = ler_pedido(pedido)
        self.assertFalse(set(dossie) & set(mj._NO_PATH_KEYS))
        self.assertEqual(dossie["conversation"], CID)
        inteiros = {e["id"]: e for e in jp.read_events(self.P)}
        self.assertEqual(set(eventos), set(inteiros))
        for ref, e in eventos.items():
            self.assertNotIn("continues", e)
            self.assertEqual(juiz.visible_text(e), juiz.visible_text(inteiros[ref]))

    def test_o_sistema_e_o_juiz_da_sessao_com_o_preambulo_e_o_idioma(self):
        s = mj.judge_system_prompt()
        self.assertTrue(s.startswith(mj.PREAMBLE))
        self.assertIn(modelo_mod.text("model.judge.finding_language"), s)
        # o en muda só a linha do idioma do achado (en.json)
        self.assertEqual(mj.judge_system_prompt("en"),
                         s.replace(modelo_mod.text("model.judge.finding_language"),
                                   modelo_mod.text("model.judge.finding_language", "en")))
        self.assertNotEqual(mj.judge_system_prompt("en"), s)

    def test_o_esquema_fecha_os_nomes_e_os_vereditos(self):
        e = mj.judgment_json_schema(self.dossie)
        self.assertFalse(e["additionalProperties"])
        item = e["properties"]["judgments"]["items"]
        self.assertEqual(item["properties"]["behavior"]["enum"],
                         [c["name"] for c in self.dossie["behaviors"]])
        oc = item["properties"]["occurrences"]["items"]
        self.assertEqual(set(oc["required"]), set(jp.OCCURRENCE_FIELDS))
        self.assertEqual(oc["properties"]["verdict"]["enum"], list(contrato.VERDICTS))
        self.assertEqual(e["properties"]["conversation"]["enum"], [CID])

    def test_ler_resposta(self):
        self.assertEqual(mj.read_response('```json\n{"a": 1}\n```'), ({"a": 1}, []))
        self.assertEqual(mj.read_response("ok 1")[0], None)
        self.assertEqual(mj.read_response(None)[0], None)


class JulgarConversa(Base):
    def test_a_resposta_certa_consolida_com_a_segunda_leitura(self):
        t = Transporte()
        r = self.julgar(t)
        self.assertEqual(r["status"], "consolidated")
        self.assertEqual(r["calls"], 2, "a primeira leitura e a segunda")
        self.assertEqual(r["second_round"], 0)
        self.assertTrue(all(e is not None for e in t.esquemas), "toda chamada leva o esquema")
        self.assertTrue(all(c == TOKEN for c in t.credenciais))
        res = jp._read_json(self.P / jp.RESULT_FILE)
        self.assertTrue(res["complete"])
        [o] = [o for o in res["occurrences"] if o["behavior"] == "person-points-out-the-error"]
        self.assertEqual((o["verdict"], o["ref"], o["confirmed"]), ("false", ATO, True))
        self.assertFalse((self.P / mj.UNFINISHED_MARK).exists())
        self.sem_token(r, self.saida.getvalue())

    def test_as_linhas_da_pasta_sao_o_consolidado(self):
        self.julgar(Transporte())
        linhas = mj.rows_from_folder(self.P, PESSOA, "2026-11-30T09:00:00Z")
        self.assertEqual(linhas[0]["type"], "conversation")
        self.assertEqual(linhas[0]["conversation_id"], CID)
        self.assertEqual(contrato.validate_consolidated(linhas), [])
        [o] = [l for l in linhas if l.get("behavior") == "person-points-out-the-error"]
        self.assertEqual(o["rationale"], "A pessoa seguiu sem conferir o total.")
        self.assertTrue(o["evidence"])

    def test_resposta_fora_do_esquema_e_recusada(self):
        t = Transporte("fora_do_esquema")
        r = self.julgar(t)
        self.assertEqual(r["status"], "rejected")
        self.assertEqual(r["calls"], modelo_mod.ROUNDS)
        self.assertFalse(list(self.P.rglob(jp.JUDGMENT_FILE)), "nada gravado")
        versao = catalogo.catalog_version()
        self.assertEqual(json.loads((self.P / mj.UNFINISHED_MARK).read_bytes()),
                         {"status": "rejected", "judge_version": jp.JUDGE_VERSION, "catalog_version": versao})
        self.assertTrue(mj.mark_is_valid(self.P, versao))
        self.assertFalse(mj.mark_is_valid(self.P, "versao-de-outro-catalogo"))
        self.assertIn(modelo_mod.SECOND_ROUND_NOTE, t.pedidos[1])
        self.assertEqual(mj.rows_from_folder(self.P, PESSOA, "2026-11-30T09:00:00Z"), [])
        self.sem_token(r, self.saida.getvalue())

    def test_citacao_que_nao_esta_no_evento_e_recusada(self):
        t = Transporte("citacao_inventada")
        r = self.julgar(t)
        self.assertEqual(r["status"], "rejected")
        self.assertFalse(list(self.P.rglob(jp.JUDGMENT_FILE)))
        nota = t.pedidos[1].split(modelo_mod.SECOND_ROUND_NOTE, 1)[1]
        self.assertIn("(line 1 of eventos.jsonl)", nota, "o erro diz onde")
        self.assertNotIn("frase que não existe", nota, "o erro nunca traz o trecho")

    def test_a_citacao_corrigida_na_segunda_volta_passa(self):
        r = self.julgar(Transporte("citacao_inventada_uma_vez"))
        self.assertEqual(r["status"], "consolidated")
        self.assertEqual(r["second_round"], 2, "a primeira leitura e a segunda voltaram uma vez cada")
        self.assertEqual(r["calls"], 4)

    def test_a_falha_do_servico_nao_mostra_o_token_e_tenta_de_novo_depois(self):
        r = self.julgar(Transporte("falha"))
        self.assertEqual(r["status"], "failed")
        self.assertFalse(self.P.exists(), "a P sai: a próxima carga tenta de novo")
        self.sem_token(r, self.saida.getvalue())

    def test_sem_credencial_nada_roda_e_o_erro_e_o_texto_fixo(self):
        t = Transporte()
        with mock.patch.dict(os.environ, {VARIAVEL: ""}):
            with self.assertRaises(modelo_mod.ModelMissingCredential) as e:
                self.julgar(t)
        self.assertEqual(str(e.exception), modelo_mod.NO_CREDENTIAL)
        self.assertEqual(t.pedidos, [])

    def test_o_orcamento_para_antes_da_segunda_leitura(self):
        gasto = sum(USO_POR_CHAMADA.values())
        r = self.julgar(Transporte(), budget=gasto)
        self.assertEqual(r["status"], "over_budget")
        self.assertEqual(r["calls"], 1)
        self.assertFalse(self.P.exists())

    def test_a_p_de_antes_sai_e_e_refeita(self):
        self.P.mkdir(parents=True)
        (self.P / "sobra.txt").write_bytes(b"x")
        self.assertEqual(self.julgar(Transporte())["status"], "consolidated")
        self.assertFalse((self.P / "sobra.txt").exists())


class Custo(Base):
    def test_o_uso_e_somado_por_modelo_na_etapa_do_juiz(self):
        r = self.julgar(Transporte("citacao_inventada_uma_vez"))
        [u] = r["usage"]
        self.assertEqual((u["stage"], u["model"], u["calls"]), ("judge", MODELO, 4))
        for t, v in USO_POR_CHAMADA.items():
            self.assertEqual(u[t], 4 * v, t)
        self.assertEqual(r["tokens"], 4 * sum(USO_POR_CHAMADA.values()))

    def test_o_custo_do_mes_pelo_precos(self):
        r = self.julgar(Transporte())
        restrito = self.tmp / "restrito"
        pessoas = [f"{i:064x}" for i in range(5)]
        custo_rodada.accumulate(restrito, "2026-11-30T09:00:00Z", pessoas, {"conversas": 1}, r["usage"])
        linhas = custo_rodada.publish(restrito, "2026-12-08T09:00:00Z", custo_rodada.pricing.check_prices(PRECOS))
        [l] = [l for l in linhas if l["usage_origin"] == custo_rodada.MODEL]
        self.assertEqual((l["stage"], l["model"]), ("judge", MODELO))
        # duas chamadas: 2000 de entrada, 400 de saída, 6000 de cache lido e 1000 gravados por 1 hora
        esperado = (2000 * 2 + 400 * 10 + 6000 * 0.2 + 1000 * 4) / 1_000_000
        self.assertAlmostEqual(l["cost_usd"], esperado, places=6)
        self.assertAlmostEqual(l["cost_brl"], esperado * 5, places=5)
        self.assertEqual(l["input_tokens"], 2000)


if __name__ == "__main__":
    unittest.main()
