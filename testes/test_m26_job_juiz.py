"""Fase 4: o juiz sem sessão dentro do job (`job._judge_part`), no dublê SQLite, com o modelo dublê (sem rede).

- no modo `api`, as conversas que a coleta guardou são julgadas na carga e entram como a fonte `juiz`;
- a rodada seguinte não julga de novo o que já está na tabela;
- o uso vai ao custo do mês, na etapa `juiz`, pelo `prices/1`;
- sem credencial, nada é julgado, e a falha é só o tipo; o token nunca vai ao resumo;
- no modo `sessao` (o padrão), o juiz não roda, mesmo com o `modelo` dado (a descoberta automática da 3e);
- o adaptador da Anthropic, ligado pela configuração, leva o token só no cabeçalho;
- a configuração errada do modelo ou do idioma falha antes de gravar;
- a marca da conversa recusada só vale com o mesmo par de versões e fora do `rejulgar`;
- só com a configuração no modo `api`, a descoberta roda na carga, com o esquema de cada etapa, e o uso dela vai ao
  custo na etapa `descoberta`.
Só dados inventados.
"""

from __future__ import annotations

import json
import os
import sys
import unittest
from unittest import mock

import test_m26_descoberta as td  # as respostas dos agentes cegos da descoberta
from test_m26_job import AGORA, CINCO, PRECOS, Base, Cadastro, Fonte, pessoa, sessao
from test_m26_job_descoberta import Base as BaseDaDescoberta

import run_cost as custo_rodada  # noqa: E402
import discovery as d  # noqa: E402
import judge_common as juiz  # noqa: E402
import people_judge as jp  # noqa: E402
import model as modelo_mod  # noqa: E402
import model_judge as modelo_juiz  # noqa: E402
from adapters import model_anthropic as modelo_anthropic  # noqa: E402

VARIAVEL = "BEP_TESTE_CREDENCIAL_JOB"
TOKEN = "credencial-ficticia-do-job-9876543210"
MODELO = "modelo-a"
USO = {"input_tokens": 1000, "output_tokens": 100, "cache_read_tokens": 0, "cache_write_5m_tokens": 0,
       "cache_write_1h_tokens": 0}
API = {"mode": "api", "provider": "anthropic", "credential_variable": VARIAVEL, "model": MODELO}


def julgamento(pedido: str) -> dict:
    """Tudo `na` (lacuna), citando o primeiro evento inteiro: o que o juiz responde a uma conversa de uma fala."""
    cabeca, eventos = pedido.split("## O arquivo de eventos (eventos.jsonl), uma linha por evento, na ordem\n\n", 1)
    dossie = json.loads(cabeca.split("## O dossiê\n\n", 1)[1])
    e = json.loads(eventos.splitlines()[0])
    oc = {"responsible": "person", "verdict": "na", "ref": e["ref"], "act_ref": None, "clause": None,
          "na_reason": "gap", "quotes": [{"ref": e["ref"], "literal_excerpt": juiz.visible_text(e).strip()}]}
    return {"schema": jp.JUDGMENT_SCHEMA, "conversation": dossie["conversation"], "dimension": dossie["dimension"],
            "reading": dossie["reading"], "catalog_version": dossie["catalog_version"], "judge_version": jp.JUDGE_VERSION,
            "judgments": [{"behavior": c["name"], "finding": "Sem prova na conversa.", "occurrences": [oc]}
                            for c in dossie["behaviors"]]}


class FonteCompleta(Fonte):
    """A conversa com o cabeçalho que o monitoramento monta (a superfície, o nível da fonte, a sessão, o leitor)."""

    def fetch_conversation(self, sessao):
        cab, *eventos = super().fetch_conversation(sessao)
        cab["key"].update({"claude_session": sessao, "surface": "code", "source_level": "N2"})
        cab["origin"] = {"reader": "monitoring:ficticio", "reader_version": "1"}
        return [cab] + eventos


class Transporte:
    def __init__(self, fora_do_formato: bool = False):
        self.chamadas = 0
        self.fora_do_formato = fora_do_formato

    def send(self, credencial, sistema, pedido, esquema=None):
        self.chamadas += 1
        texto = "{}" if self.fora_do_formato else json.dumps(julgamento(pedido), ensure_ascii=False)
        return {"text": texto, "model": MODELO, **USO}


class JuizNoJob(Base):
    def setUp(self):
        super().setUp()
        ambiente = mock.patch.dict(os.environ, {VARIAVEL: TOKEN})
        ambiente.start()
        self.addCleanup(ambiente.stop)

    def rodar_cinco(self, config=None, fonte=FonteCompleta, **k):
        f = fonte([sessao(i, p) for i, p in enumerate(CINCO)])
        return self.rodar(roster=Cadastro(*(pessoa(p) for p in CINCO)), sources=[f], config=config, **k)

    def julgadas(self):
        return self.consulta("SELECT load_source, judge_version FROM judged_conversation ORDER BY conversation_id")

    def test_o_modo_api_julga_na_carga_e_carrega_a_fonte_juiz(self):
        t = Transporte()
        r = self.rodar_cinco({"model": API}, model=modelo_mod.Model(t, VARIAVEL))
        self.assertNotIn("failures", r)
        self.assertEqual(r["judge"]["consolidated"], 5)
        self.assertEqual(r["judge"]["calls"], t.chamadas)
        self.assertEqual(self.julgadas(), [("judge", jp.JUDGE_VERSION)] * 5)
        self.assertEqual(r["sources"]["judge"]["rejected"], 0)
        self.assertNotIn(TOKEN, json.dumps(r, ensure_ascii=False))
        # a rodada seguinte não chama o modelo para o que já está na tabela
        antes = t.chamadas
        r2 = self.rodar_cinco({"model": API}, model=modelo_mod.Model(t, VARIAVEL),
                              loaded_at="2026-11-30T10:00:00Z")
        self.assertEqual(r2["judge"]["already_judged"], 5)
        self.assertEqual(t.chamadas, antes)
        self.assertEqual(len(self.julgadas()), 5)

    def marcas(self) -> list:
        return sorted((self.restrito / "julgamentos").rglob(modelo_juiz.UNFINISHED_MARK))

    def test_a_marca_so_vale_com_o_mesmo_par_de_versoes(self):
        """Crítica da fase 4: a conversa recusada fica marcada com o par de versões; na mesma versão, não volta ao
        juiz; com a marca de outro catálogo, ou a antiga (sem o par), volta e é julgada."""
        r = self.rodar_cinco({"model": API}, model=modelo_mod.Model(Transporte(fora_do_formato=True), VARIAVEL))
        self.assertEqual((r["judge"]["rejected"], len(self.marcas())), (5, 5))
        t = Transporte()
        r = self.rodar_cinco({"model": API}, model=modelo_mod.Model(t, VARIAVEL),
                             loaded_at="2026-11-30T10:00:00Z")
        self.assertEqual((r["judge"]["marked"], t.chamadas, self.julgadas()), (5, 0, []))
        antiga, *outras = self.marcas()
        antiga.write_bytes(b"rejected")  # a marca de antes da correção, sem o par
        for m in outras:
            m.write_bytes(json.dumps({"status": "rejected", "judge_version": jp.JUDGE_VERSION,
                                      "catalog_version": "catalogo-antigo"}).encode("utf-8"))
        r = self.rodar_cinco({"model": API}, model=modelo_mod.Model(t, VARIAVEL),
                             loaded_at="2026-11-30T11:00:00Z")
        self.assertEqual((r["judge"]["marked"], r["judge"]["consolidated"]), (0, 5))
        self.assertGreater(t.chamadas, 0)
        self.assertEqual(self.julgadas(), [("judge", jp.JUDGE_VERSION)] * 5)
        self.assertEqual(self.marcas(), [])

    def test_o_rejulgar_ignora_a_marca(self):
        self.rodar_cinco({"model": API}, model=modelo_mod.Model(Transporte(fora_do_formato=True), VARIAVEL))
        self.assertEqual(len(self.marcas()), 5)
        t = Transporte()
        r = self.rodar_cinco({"model": API}, model=modelo_mod.Model(t, VARIAVEL),
                             loaded_at="2026-11-30T10:00:00Z", rejudge=True)
        self.assertEqual((r["judge"]["marked"], r["judge"]["consolidated"]), (0, 5))
        self.assertEqual(self.julgadas(), [("judge", jp.JUDGE_VERSION)] * 5)
        self.assertEqual(self.marcas(), [])

    def test_o_uso_do_juiz_vai_ao_custo_do_mes(self):
        t = Transporte()
        precos = custo_rodada.pricing.check_prices(PRECOS)
        self.rodar_cinco({"model": API}, model=modelo_mod.Model(t, VARIAVEL), prices=precos)
        self.rodar(loaded_at="2026-12-08T09:00:00Z", prices=precos)
        [l] = self.consulta("SELECT stage, model, input_tokens, output_tokens, cost_usd FROM load_cost"
                            " WHERE usage_origin = 'model'")
        self.assertEqual(l[:4], ("judge", MODELO, 1000 * t.chamadas, 100 * t.chamadas))
        self.assertAlmostEqual(l[4], (1000 * 3 + 100 * 15) * t.chamadas / 1_000_000, places=6)

    def test_sem_credencial_nada_e_julgado_e_a_falha_e_so_o_tipo(self):
        t = Transporte()
        with mock.patch.dict(os.environ, {VARIAVEL: ""}):
            r = self.rodar_cinco({"model": API}, model=modelo_mod.Model(t, VARIAVEL))
        self.assertEqual(r["failures"], {"judge": "ModelMissingCredential"})
        self.assertEqual((t.chamadas, self.julgadas()), (0, []))
        self.assertFalse(list((self.restrito / "julgamentos").rglob("*.json")), "nenhuma P sobra")

    def test_a_conversa_sem_o_que_o_conversa_2_pede_fica_de_fora_sem_chamada(self):
        t = Transporte()
        r = self.rodar_cinco({"model": API}, fonte=Fonte, model=modelo_mod.Model(t, VARIAVEL))
        self.assertEqual((r["judge"]["outside_conversation_2"], t.chamadas), (5, 0))
        self.assertEqual(self.julgadas(), [])

    def test_a_conversa_vira_conversa_2_com_a_mascara_e_a_fonte(self):
        self.rodar_cinco()
        arq = sorted((self.restrito / "conversas").glob("*/*/*.jsonl"))[0]
        import contract as contrato
        c = modelo_juiz.to_conversation_2(contrato.read_jsonl(arq), arq.parent.name)
        self.assertEqual(contrato.validate_conversation(c), [])
        self.assertTrue(c[0]["mask"]["applied"])
        self.assertEqual((c[0]["person_id"], c[0]["source"]["type"], c[0]["context"]["bep"]),
                         (arq.parent.name, "telemetry", "unknown"))

    def test_no_modo_sessao_o_juiz_nao_roda(self):
        t = Transporte()
        r = self.rodar_cinco(model=modelo_mod.Model(t, VARIAVEL))
        self.assertNotIn("judge", r)
        self.assertEqual(self.julgadas(), [])

    def test_sem_cadastro_o_modo_api_avisa_e_nao_julga(self):
        r = self.rodar(config={"model": API}, model=modelo_mod.Model(Transporte(), VARIAVEL))
        self.assertEqual(r["failures"]["judge"], modelo_mod.text("job.judge.no_restricted"))

    def test_o_adaptador_da_configuracao_leva_o_token_so_no_cabecalho(self):
        vistos = []

        def http(url, cabecalhos, corpo):
            pedido = json.loads(corpo.decode("utf-8"))
            vistos.append((cabecalhos, corpo))
            texto = json.dumps(julgamento(pedido["messages"][0]["content"]), ensure_ascii=False)
            return 200, json.dumps({"model": MODELO, "stop_reason": "end_turn",
                                    "content": [{"type": "text", "text": texto}],
                                    "usage": {"input_tokens": 1000, "output_tokens": 100}}).encode("utf-8")

        with mock.patch.object(modelo_anthropic, "_send_urllib", http):
            r = self.rodar_cinco({"model": API})
        self.assertEqual(r["judge"]["consolidated"], 5)
        self.assertTrue(vistos)
        for cabecalhos, corpo in vistos:
            self.assertEqual(cabecalhos["x-api-key"], TOKEN)
            self.assertNotIn(TOKEN.encode("utf-8"), corpo)
            self.assertIn("output_config", json.loads(corpo.decode("utf-8")))
        self.assertNotIn(TOKEN, json.dumps(r, ensure_ascii=False))

    def test_configuracao_errada_falha_antes_de_gravar(self):
        for config in ({"model": {"mode": "nuvem"}}, {"model": {"mode": "api"}},
                       {"model": {"mode": "api", "provider": "inexistente"}}, {"language": "fr"}):
            with self.subTest(config=config):
                with self.assertRaises(ValueError):
                    self.rodar_cinco(config)
                self.assertFalse(self.arquivo.exists())


class DescobertaPelaConfiguracao(BaseDaDescoberta):
    """Crítica da fase 4: só com a configuração no modo `api` (sem `modelo` dado), a descoberta roda na carga pelo
    adaptador da configuração, cada pedido dos agentes cegos leva o esquema da etapa, e o uso cai na etapa
    `descoberta`. O transporte é o dublê do `_send_urllib`, sem rede."""

    def setUp(self):
        super().setUp()
        ambiente = mock.patch.dict(os.environ, {VARIAVEL: TOKEN})
        ambiente.start()
        self.addCleanup(ambiente.stop)

    def test_a_descoberta_automatica_pede_o_esquema_de_cada_etapa(self):
        vistos = []  # (o tipo de saída pela chave do esquema, o corpo)

        def http(url, cabecalhos, corpo):
            pedido = json.loads(corpo.decode("utf-8"))
            esquema = pedido["output_config"]["format"]["schema"]
            tipo = next(c for c in ("judgments", "patterns", "decisions", "class") if c in esquema["properties"])
            vistos.append((tipo, pedido, cabecalhos))
            texto_pedido = pedido["messages"][0]["content"]
            if tipo == "judgments":
                texto = json.dumps(julgamento(texto_pedido), ensure_ascii=False)
            else:
                etapa = {"patterns": "observador", "decisions": "cetico", "class": "classificador"}[tipo]
                texto = td.PontaAPonta.resposta(etapa, texto_pedido)
            return 200, json.dumps({"model": MODELO, "stop_reason": "end_turn",
                                    "content": [{"type": "text", "text": texto}],
                                    "usage": {"input_tokens": 1000, "output_tokens": 100}}).encode("utf-8")

        with mock.patch.object(modelo_anthropic, "_send_urllib", http):
            r = self.rodar(config={"model": API})
        self.assertEqual(r["discovery"]["step"], "consolidated")
        self.assertGreater(sum(r["discovery"]["consolidated"]["classes"].values()), 0)  # as respostas valeram
        tipos = {t for t, _, _ in vistos}
        self.assertLessEqual({"patterns", "decisions", "class"}, tipos)
        etapa_do_tipo = {"patterns": "observador", "decisions": "cetico", "class": "classificador"}
        for tipo, pedido, cabecalhos in vistos:
            self.assertEqual(cabecalhos["x-api-key"], TOKEN)
            if tipo in etapa_do_tipo:
                self.assertEqual(pedido["output_config"]["format"],
                                 {"type": "json_schema", "schema": d.stage_schema(etapa_do_tipo[tipo])})
                self.assertNotIn("system", pedido)  # a instrução vai no pedido; nada de bloco vazio
        total = json.loads((self.restrito / "custo" / "2026-11.json").read_bytes())
        descoberta = total["usage"][f"discovery|{MODELO}"]
        n = sum(1 for t, _, _ in vistos if t in etapa_do_tipo)
        self.assertEqual((descoberta["input_tokens"], descoberta["output_tokens"]), (1000 * n, 100 * n))
        self.assertNotIn(TOKEN, json.dumps(r, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
