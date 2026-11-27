"""M26, frente 3b, etapa 3: a chamada de modelo (`model.py`) e o adaptador do serviço, só com dublês.

- o transporte injetado; a credencial falsa vem do ambiente a cada chamada e nunca aparece em erro;
- as duas voltas, os dossiês do `dossies.txt` e o orçamento em tokens que para sem erro;
- o uso por dimensão × modelo, com o cache gravado nos dois prazos;
- o adaptador: o corpo com o cache do prefixo, a versão da API, o uso lido da resposta e os erros de texto fixo;
- nenhuma rede."""

from __future__ import annotations

import json
import os
import socket
import sys
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "platform" / "people"
sys.path.insert(0, str(PESSOAS))

import model as modelo  # noqa: E402
from adapters import model_anthropic as modelo_anthropic  # noqa: E402

CREDENCIAL = "credencial-falsa-de-teste-0000"
SISTEMA = "Instruções fixas do juiz de pessoas (inventadas)."


class Transporte:
    """Responde com tokens fixos e anota cada chamada. `respostas` são os textos, na ordem."""

    def __init__(self, respostas=("ok",), tokens=None, modelo_id="modelo-a"):
        self.respostas, self.chamadas = list(respostas), []
        self.tokens = tokens or {"input_tokens": 60, "output_tokens": 20, "cache_read_tokens": 15,
                                 "cache_write_5m_tokens": 5}
        self.modelo_id = modelo_id

    def send(self, credencial, sistema, pedido):
        self.chamadas.append((credencial, sistema, pedido))
        texto = self.respostas.pop(0) if len(self.respostas) > 1 else self.respostas[0]
        return {"text": texto, "model": self.modelo_id, **self.tokens}


class Base(unittest.TestCase):
    def setUp(self):
        def recusa(*_a, **_k):
            raise AssertionError("o teste do modelo não usa rede")
        for alvo in (mock.patch.object(socket, "socket", recusa),
                     mock.patch.dict(os.environ, {modelo.CREDENTIAL_VARIABLE: CREDENCIAL})):
            alvo.start()
            self.addCleanup(alvo.stop)


class Chamar(Base):
    def test_o_transporte_recebe_a_credencial_do_ambiente(self):
        t = Transporte()
        r = modelo.Model(t).call(SISTEMA, "o dossiê")
        self.assertEqual(t.chamadas, [(CREDENCIAL, SISTEMA, "o dossiê")])
        self.assertEqual(r, {"text": "ok", "model": "modelo-a", "input_tokens": 60, "output_tokens": 20,
                             "cache_read_tokens": 15, "cache_write_5m_tokens": 5, "cache_write_1h_tokens": 0})

    def test_a_credencial_e_lida_a_cada_chamada(self):
        t = Transporte()
        m = modelo.Model(t)
        m.call(SISTEMA, "um")
        with mock.patch.dict(os.environ, {modelo.CREDENTIAL_VARIABLE: "outra-falsa"}):
            m.call(SISTEMA, "dois")
        self.assertEqual([c[0] for c in t.chamadas], [CREDENCIAL, "outra-falsa"])

    def test_sem_credencial_nada_e_chamado(self):
        t = Transporte()
        with mock.patch.dict(os.environ, {}, clear=True), self.assertRaises(modelo.ModelMissingCredential) as e:
            modelo.Model(t).call(SISTEMA, "o dossiê")
        self.assertEqual(str(e.exception), modelo.NO_CREDENTIAL)
        self.assertEqual(t.chamadas, [])

    def test_o_erro_do_transporte_nao_leva_a_credencial(self):
        class Vaza:
            def send(self, credencial, sistema, pedido):
                raise RuntimeError(f"falhou com a chave {credencial} no pedido {pedido}")

        with self.assertRaises(modelo.ModelFailed) as e:
            modelo.Model(Vaza()).call(SISTEMA, "texto-do-dossie")
        self.assertEqual(str(e.exception), "a chamada ao modelo falhou (RuntimeError)")
        self.assertIsNone(e.exception.__cause__)
        self.assertTrue(e.exception.__suppress_context__)

    def test_resposta_fora_do_formato(self):
        for ruim in ({"text": "x"}, {"text": "x", "model": "m", "output_tokens": -1},
                     {"text": "x", "model": "m", "input_tokens": True}, None):
            with self.subTest(ruim), self.assertRaises(modelo.ModelFailed):
                modelo.normalize(ruim)
        # sem separação por prazo, o cache gravado vai inteiro no de 5 minutos
        r = modelo.normalize({"text": "x", "model": "m", "cache_write_tokens": 40})
        self.assertEqual((r["cache_write_5m_tokens"], r["cache_write_1h_tokens"], r["input_tokens"]), (40, 0, 0))


DOSSIES = "comunicacao\tR/P/a.md\n\nlinha-sem-tab\nautonomia\tR/P/b.md\n"
TEXTOS = {"R/P/a.md": "dossiê A", "R/P/b.md": "dossiê B"}


class Dossies(Base):
    def julgar(self, transporte, validar=lambda t: [], orcamento=None, dossies=DOSSIES):
        return modelo.judge_dossiers(dossies, modelo.Model(transporte), validar, orcamento, SISTEMA,
                                     read=TEXTOS.__getitem__)

    def test_um_por_linha_do_dossies_txt(self):
        t = Transporte()
        r = self.julgar(t)
        self.assertEqual([c[2] for c in t.chamadas], ["dossiê A", "dossiê B"])
        self.assertEqual([(j["dimension"], j["rounds"]) for j in r["judged"]], [("comunicacao", 1), ("autonomia", 1)])
        self.assertEqual((r["summary"]["dossiers"], r["summary"]["malformed"], r["summary"]["judged"]), (2, 1, 2))

    def test_duas_voltas_no_maximo(self):
        t = Transporte(respostas=("ruim", "boa", "ruim"))
        r = self.julgar(t, validar=lambda texto: [] if texto == "boa" else ["falta o campo veredito"])
        self.assertEqual(len(t.chamadas), 4)  # A: ruim, boa; B: ruim, ruim
        self.assertIn(modelo.SECOND_ROUND_NOTE, t.chamadas[1][2])
        self.assertIn("- falta o campo veredito", t.chamadas[1][2])
        self.assertTrue(t.chamadas[1][2].startswith("dossiê A"))
        resumo = r["summary"]
        self.assertEqual((resumo["judged"], resumo["second_round"], resumo["rejected"]), (1, 1, 1))
        self.assertEqual(r["judged"][0]["rounds"], 2)

    def test_o_orcamento_para_sem_erro_e_conta_o_que_ficou(self):
        cinco = "".join(f"d{i}\tR/P/a.md\n" for i in range(5))
        t = Transporte()  # 100 tokens por chamada
        r = self.julgar(t, orcamento=250, dossies=cinco)
        self.assertEqual(len(t.chamadas), 3)
        self.assertEqual((r["summary"]["judged"], r["summary"]["over_budget"], r["summary"]["tokens"]),
                         (3, 2, 300))
        r = self.julgar(Transporte(), orcamento=0, dossies=cinco)
        self.assertEqual((r["summary"]["judged"], r["summary"]["over_budget"]), (0, 5))
        with self.assertRaises(ValueError):
            self.julgar(Transporte(), orcamento=-1)

    def test_o_orcamento_que_acaba_entre_as_voltas(self):
        t = Transporte(respostas=("ruim",))
        r = self.julgar(t, validar=lambda texto: ["errado"], orcamento=100)
        self.assertEqual(len(t.chamadas), 1)
        self.assertEqual((r["summary"]["rejected"], r["summary"]["over_budget"]), (0, 2))

    def test_a_falha_de_um_dossie_nao_para_os_outros(self):
        class Uma(Transporte):
            def send(self, credencial, sistema, pedido):
                if pedido == "dossiê A":
                    raise TimeoutError("sem resposta")
                return super().send(credencial, sistema, pedido)

        r = self.julgar(Uma())
        self.assertEqual((r["summary"]["failures"], r["summary"]["judged"]), (1, 1))

    def test_sem_credencial_a_rodada_para(self):
        with mock.patch.dict(os.environ, {}, clear=True), self.assertRaises(modelo.ModelMissingCredential):
            self.julgar(Transporte())

    def test_o_uso_sai_por_dimensao_e_modelo_sem_pessoa(self):
        r = self.julgar(Transporte(tokens={"input_tokens": 10, "output_tokens": 2, "cache_write_1h_tokens": 7}))
        self.assertEqual(r["usage"], [
            {"dimension": "autonomia", "model": "modelo-a", "calls": 1, "input_tokens": 10, "output_tokens": 2,
             "cache_read_tokens": 0, "cache_write_5m_tokens": 0, "cache_write_1h_tokens": 7},
            {"dimension": "comunicacao", "model": "modelo-a", "calls": 1, "input_tokens": 10, "output_tokens": 2,
             "cache_read_tokens": 0, "cache_write_5m_tokens": 0, "cache_write_1h_tokens": 7}])


def resposta(usage, stop="end_turn", modelo_id="claude-sonnet-5-5"):
    return json.dumps({"model": modelo_id, "stop_reason": stop, "usage": usage,
                       "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "veredito"}]}
                      ).encode("utf-8")


class Http:
    def __init__(self, status=200, corpo=b""):
        self.status, self.corpo, self.pedidos = status, corpo, []

    def __call__(self, url, cabecalhos, corpo):
        self.pedidos.append((url, cabecalhos, json.loads(corpo.decode("utf-8"))))
        return self.status, self.corpo


class AdaptadorDoServico(Base):
    def test_o_corpo_tem_o_cache_do_prefixo_e_a_versao(self):
        http = Http(corpo=resposta({"input_tokens": 30, "output_tokens": 9, "cache_read_input_tokens": 1200,
                                    "cache_creation_input_tokens": 80,
                                    "cache_creation": {"ephemeral_5m_input_tokens": 50,
                                                       "ephemeral_1h_input_tokens": 30}}))
        r = modelo.Model(modelo_anthropic.Adapter({}, send_http=http)).call(SISTEMA, "o dossiê")
        url, cab, corpo = http.pedidos[0]
        self.assertEqual(url, modelo_anthropic.URL)
        self.assertEqual((cab["x-api-key"], cab["anthropic-version"], cab["anthropic-beta"]),
                         (CREDENCIAL, "2026-10-21", modelo_anthropic.BETA_FALLBACK))
        self.assertEqual(corpo["system"], [{"type": "text", "text": SISTEMA, "cache_control": {"type": "ephemeral"}}])
        self.assertEqual(corpo["messages"], [{"role": "user", "content": "o dossiê"}])
        self.assertEqual((corpo["model"], corpo["fallbacks"]), ("claude-sonnet-5-5", "default"))
        for proibido in ("temperature", "top_p", "top_k"):
            self.assertNotIn(proibido, corpo)
        self.assertEqual(r, {"text": "veredito", "model": "claude-sonnet-5-5", "input_tokens": 30,
                             "output_tokens": 9, "cache_read_tokens": 1200, "cache_write_5m_tokens": 50,
                             "cache_write_1h_tokens": 30})

    def test_sem_prazo_na_resposta_vai_no_de_5_minutos(self):
        http = Http(corpo=resposta({"input_tokens": 1, "output_tokens": 1, "cache_creation_input_tokens": 80}))
        r = modelo.Model(modelo_anthropic.Adapter({"cache_ttl": "1h", "fallbacks": None},
                                                     send_http=http)).call(SISTEMA, "x")
        self.assertEqual((r["cache_write_5m_tokens"], r["cache_write_1h_tokens"]), (80, 0))
        _, cab, corpo = http.pedidos[0]
        self.assertEqual(corpo["system"][0]["cache_control"], {"type": "ephemeral", "ttl": "1h"})
        self.assertNotIn("fallbacks", corpo)
        self.assertNotIn("anthropic-beta", cab)

    def test_o_modelo_que_respondeu_e_o_da_resposta(self):
        http = Http(corpo=resposta({"input_tokens": 1, "output_tokens": 1}, modelo_id="outro-modelo"))
        r = modelo.Model(modelo_anthropic.Adapter({}, send_http=http)).call(SISTEMA, "x")
        self.assertEqual(r["model"], "outro-modelo")

    def test_erros_com_texto_fixo(self):
        casos = ((Http(status=401, corpo=CREDENCIAL.encode()), "a chamada ao modelo falhou (ServiceError)"),
                 (Http(corpo=resposta({"input_tokens": 1, "output_tokens": 1}, stop="refusal")), None),
                 (Http(corpo=resposta({"input_tokens": 1, "output_tokens": 1}, stop="max_tokens")), None),
                 (Http(corpo=b"nao-e-json " + CREDENCIAL.encode()), None))
        for http, texto in casos:
            with self.subTest(http.status), self.assertRaises(modelo.ModelFailed) as e:
                modelo.Model(modelo_anthropic.Adapter({}, send_http=http)).call(SISTEMA, "x")
            self.assertNotIn(CREDENCIAL, str(e.exception))
            if texto:
                self.assertEqual(str(e.exception), texto)
        with self.assertRaises(modelo_anthropic.ServiceError) as e:
            modelo_anthropic.Adapter({}, send_http=Http(status=500, corpo=b"corpo-secreto")).send(
                CREDENCIAL, SISTEMA, "x")
        self.assertEqual(str(e.exception), "o serviço respondeu HTTP 500")

    def test_sem_sistema_o_corpo_nao_leva_o_bloco_vazio(self):
        """A descoberta chama sem sistema (a instrução vai no pedido): o serviço recusa o bloco de texto vazio."""
        http = Http(corpo=resposta({"input_tokens": 1, "output_tokens": 1}))
        modelo.Model(modelo_anthropic.Adapter({}, send_http=http)).call("", "x")
        self.assertNotIn("system", http.pedidos[0][2])

    def test_configuracao(self):
        for ruim in ({"model": "Modelo Com Espaço"}, {"cache_ttl": "2h"}, {"max_tokens": 0},
                     {"fallbacks": ["um"]}, {"structured_output": "sim"}, {"effort": "altissimo"}):
            with self.subTest(ruim), self.assertRaises(ValueError):
                modelo_anthropic.Adapter(ruim, send_http=Http())

    def test_o_esquema_vai_como_saida_estruturada(self):
        """Fase 4: o JSON Schema da chamada vai em `output_config.format`, com o esforço quando configurado; sem
        esquema ou com a saída estruturada desligada, nada de `format`."""
        esquema = {"type": "object", "additionalProperties": False, "required": ["a"],
                   "properties": {"a": {"type": "string"}}}
        http = Http(corpo=resposta({"input_tokens": 1, "output_tokens": 1}))
        modelo.Model(modelo_anthropic.Adapter({"effort": "medium"}, send_http=http)).call(
            SISTEMA, "x", esquema)
        self.assertEqual(http.pedidos[0][2]["output_config"],
                         {"format": {"type": "json_schema", "schema": esquema}, "effort": "medium"})
        http = Http(corpo=resposta({"input_tokens": 1, "output_tokens": 1}))
        modelo.Model(modelo_anthropic.Adapter({}, send_http=http)).call(SISTEMA, "x")
        self.assertNotIn("output_config", http.pedidos[0][2])
        http = Http(corpo=resposta({"input_tokens": 1, "output_tokens": 1}))
        modelo.Model(modelo_anthropic.Adapter({"structured_output": False}, send_http=http)).call(
            SISTEMA, "x", esquema)
        self.assertNotIn("output_config", http.pedidos[0][2])


ENDPOINT = "https://workspace-ficticio.exemplo.invalid/serving-endpoints/claude-ficticio/invocations"


def resposta_chat(conteudo="veredito", fim="stop", usage=None):
    return json.dumps({"model": "claude-ficticio", "choices": [
        {"index": 0, "finish_reason": fim, "message": {"role": "assistant", "content": conteudo}}],
        "usage": usage if usage is not None else {"prompt_tokens": 120, "completion_tokens": 30,
                                                  "prompt_tokens_details": {"cached_tokens": 100}}}).encode("utf-8")


class AdaptadorDaPlataformaDeDados(Base):
    """Fase 4: o Claude servido pela plataforma de dados, por HTTP com o token no cabeçalho, sem rede no teste."""

    def adaptador(self, http, **config):
        from adapters import model_databricks as modelo_databricks
        return modelo_databricks.Adapter({"endpoint": ENDPOINT, **config}, send_http=http)

    def test_o_corpo_o_token_e_o_uso(self):
        http = Http(corpo=resposta_chat())
        r = modelo.Model(self.adaptador(http)).call(SISTEMA, "o dossiê", {"type": "object"})
        url, cab, corpo = http.pedidos[0]
        self.assertEqual(url, ENDPOINT)
        self.assertEqual(cab["Authorization"], f"Bearer {CREDENCIAL}")
        self.assertEqual(corpo["messages"], [{"role": "system", "content": SISTEMA},
                                             {"role": "user", "content": "o dossiê"}])
        self.assertNotIn("response_format", corpo)  # desligada por padrão até a fase 8 confirmar
        # o modelo é o id da tabela de preços, e o cache lido sai da entrada
        self.assertEqual(r, {"text": "veredito", "model": "claude-sonnet-5-5", "input_tokens": 20,
                             "output_tokens": 30, "cache_read_tokens": 100, "cache_write_5m_tokens": 0,
                             "cache_write_1h_tokens": 0})

    def test_sem_sistema_so_a_mensagem_da_pessoa(self):
        http = Http(corpo=resposta_chat())
        modelo.Model(self.adaptador(http)).call("", "o pedido")
        self.assertEqual(http.pedidos[0][2]["messages"], [{"role": "user", "content": "o pedido"}])

    def test_a_saida_estruturada_ligada_e_o_conteudo_em_blocos(self):
        http = Http(corpo=resposta_chat(conteudo=[{"type": "text", "text": "{\"a\": "}, {"type": "text", "text": "1}"}],
                                        usage={"prompt_tokens": 5, "completion_tokens": 2}))
        r = modelo.Model(self.adaptador(http, structured_output=True, model="claude-opus-5-5")).call(
            SISTEMA, "x", {"type": "object"})
        self.assertEqual(http.pedidos[0][2]["response_format"]["json_schema"]["schema"], {"type": "object"})
        self.assertEqual((r["text"], r["model"], r["input_tokens"], r["cache_read_tokens"]),
                         ('{"a": 1}', "claude-opus-5-5", 5, 0))

    def test_erros_com_texto_fixo_e_sem_o_token(self):
        from adapters import model_databricks as modelo_databricks
        casos = (Http(status=403, corpo=CREDENCIAL.encode()), Http(corpo=resposta_chat(fim="length")),
                 Http(corpo=resposta_chat(fim="content_filter")), Http(corpo=b"<html>" + CREDENCIAL.encode()),
                 Http(corpo=json.dumps({"choices": []}).encode()))
        for http in casos:
            with self.subTest(http.status), self.assertRaises(modelo.ModelFailed) as e:
                modelo.Model(self.adaptador(http)).call(SISTEMA, "x")
            self.assertEqual(str(e.exception), "a chamada ao modelo falhou (ServiceError)")
        with self.assertRaises(modelo_databricks.ServiceError) as e:
            self.adaptador(Http(status=401, corpo=CREDENCIAL.encode())).send(CREDENCIAL, SISTEMA, "x")
        self.assertEqual(str(e.exception), "o serviço respondeu HTTP 401")

    def test_configuracao(self):
        from adapters import model_databricks as modelo_databricks
        for ruim in ({}, {"endpoint": "http://sem-tls/serving-endpoints/x/invocations"},
                     {"endpoint": ENDPOINT + "?token=x"}, {"endpoint": ENDPOINT, "max_tokens": True},
                     {"endpoint": ENDPOINT, "structured_output": 1}, {"endpoint": ENDPOINT, "model": "A B"}):
            with self.subTest(ruim), self.assertRaises(ValueError):
                modelo_databricks.Adapter(ruim, send_http=Http())


class Configuracao(Base):
    """Fase 4: a chave `modo` escolhe `api` ou `session`; o provedor é o nome do adaptador; a credencial só pelo nome da
    variável; os erros vêm do arquivo de textos, sem o valor."""

    def test_o_padrao_e_a_sessao(self):
        self.assertIsNone(modelo.connect(None))
        self.assertIsNone(modelo.connect({"mode": "session"}))
        self.assertEqual(modelo.check_config({})["judges"], 1)

    def test_api_liga_o_adaptador_do_provedor(self):
        m = modelo.connect({"mode": "api", "provider": "anthropic", "model": "claude-sonnet-5-5", "cache_ttl": "1h"})
        self.assertIsInstance(m.transport, modelo_anthropic.Adapter)
        self.assertEqual((m.transport.cache_ttl, m.variable), ("1h", modelo.CREDENTIAL_VARIABLE))
        m = modelo.connect({"mode": "api", "provider": "databricks", "endpoint": ENDPOINT,
                          "credential_variable": "OUTRA_VARIAVEL"})
        self.assertEqual((type(m.transport).__name__, m.variable), ("Adapter", "OUTRA_VARIAVEL"))
        self.assertEqual(m.transport.endpoint, ENDPOINT)

    def test_configuracao_errada_com_texto_fixo(self):
        casos = (([], "model.config.not_an_object"), ({"mode": "auto"}, "model.config.mode"),
                 ({"mode": "api"}, "model.config.provider"), ({"mode": "api", "provider": "../fora"},
                                                               "model.config.provider"),
                 ({"mode": "api", "provider": "nenhum_assim"}, "model.config.provider_without_adapter"),
                 ({"credential_variable": "chave-em-texto"}, "model.config.credential_variable"),
                 ({"judges": 2}, "model.config.judges"), ({"judges": True}, "model.config.judges"),
                 ({"judge_token_budget": 0}, "model.config.budget"))
        for config, chave in casos:
            with self.subTest(config), self.assertRaises(ValueError) as e:
                modelo.connect(config)
            self.assertEqual(str(e.exception), modelo.text(chave))

    def test_os_textos_caem_no_portugues(self):
        self.assertEqual(modelo.text("model.config.mode", "en"), "model.mode: api or session")
        self.assertEqual(modelo.text("model.config.mode"), "model.mode: api ou session")
        with self.assertRaises(KeyError):
            modelo.text("modelo.nao_existe")

    def test_somar_uso_por_modelo_na_etapa(self):
        usos = [{"dimension": "todas", "model": "m", "calls": 2, "input_tokens": 10, "output_tokens": 1},
                {"dimension": "todas", "model": "m", "calls": 1, "input_tokens": 5, "cache_read_tokens": 7},
                {"dimension": "x", "model": "n", "calls": 1, "output_tokens": 3}]
        self.assertEqual(modelo.sum_usage(usos, "juiz"), [
            {"stage": "juiz", "model": "m", "calls": 3, "input_tokens": 15, "output_tokens": 1,
             "cache_read_tokens": 7, "cache_write_5m_tokens": 0, "cache_write_1h_tokens": 0},
            {"stage": "juiz", "model": "n", "calls": 1, "input_tokens": 0, "output_tokens": 3,
             "cache_read_tokens": 0, "cache_write_5m_tokens": 0, "cache_write_1h_tokens": 0}])


if __name__ == "__main__":
    unittest.main()
