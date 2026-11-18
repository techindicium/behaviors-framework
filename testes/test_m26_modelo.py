"""M26, frente 3b, etapa 3: a chamada de modelo (`modelo.py`) e o adaptador do serviço, só com dublês.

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
PESSOAS = RAIZ / "plataforma" / "pessoas"
sys.path.insert(0, str(PESSOAS))

import modelo  # noqa: E402
from adaptadores import modelo_anthropic  # noqa: E402

CREDENCIAL = "credencial-falsa-de-teste-0000"
SISTEMA = "Instruções fixas do juiz de pessoas (inventadas)."


class Transporte:
    """Responde com tokens fixos e anota cada chamada. `respostas` são os textos, na ordem."""

    def __init__(self, respostas=("ok",), tokens=None, modelo_id="modelo-a"):
        self.respostas, self.chamadas = list(respostas), []
        self.tokens = tokens or {"tokens_entrada": 60, "tokens_saida": 20, "tokens_cache_lido": 15,
                                 "tokens_cache_gravado_5m": 5}
        self.modelo_id = modelo_id

    def enviar(self, credencial, sistema, pedido):
        self.chamadas.append((credencial, sistema, pedido))
        texto = self.respostas.pop(0) if len(self.respostas) > 1 else self.respostas[0]
        return {"texto": texto, "modelo": self.modelo_id, **self.tokens}


class Base(unittest.TestCase):
    def setUp(self):
        def recusa(*_a, **_k):
            raise AssertionError("o teste do modelo não usa rede")
        for alvo in (mock.patch.object(socket, "socket", recusa),
                     mock.patch.dict(os.environ, {modelo.VARIAVEL_CREDENCIAL: CREDENCIAL})):
            alvo.start()
            self.addCleanup(alvo.stop)


class Chamar(Base):
    def test_o_transporte_recebe_a_credencial_do_ambiente(self):
        t = Transporte()
        r = modelo.Modelo(t).chamar(SISTEMA, "o dossiê")
        self.assertEqual(t.chamadas, [(CREDENCIAL, SISTEMA, "o dossiê")])
        self.assertEqual(r, {"texto": "ok", "modelo": "modelo-a", "tokens_entrada": 60, "tokens_saida": 20,
                             "tokens_cache_lido": 15, "tokens_cache_gravado_5m": 5, "tokens_cache_gravado_1h": 0})

    def test_a_credencial_e_lida_a_cada_chamada(self):
        t = Transporte()
        m = modelo.Modelo(t)
        m.chamar(SISTEMA, "um")
        with mock.patch.dict(os.environ, {modelo.VARIAVEL_CREDENCIAL: "outra-falsa"}):
            m.chamar(SISTEMA, "dois")
        self.assertEqual([c[0] for c in t.chamadas], [CREDENCIAL, "outra-falsa"])

    def test_sem_credencial_nada_e_chamado(self):
        t = Transporte()
        with mock.patch.dict(os.environ, {}, clear=True), self.assertRaises(modelo.ModeloSemCredencial) as e:
            modelo.Modelo(t).chamar(SISTEMA, "o dossiê")
        self.assertEqual(str(e.exception), modelo.SEM_CREDENCIAL)
        self.assertEqual(t.chamadas, [])

    def test_o_erro_do_transporte_nao_leva_a_credencial(self):
        class Vaza:
            def enviar(self, credencial, sistema, pedido):
                raise RuntimeError(f"falhou com a chave {credencial} no pedido {pedido}")

        with self.assertRaises(modelo.ModeloFalhou) as e:
            modelo.Modelo(Vaza()).chamar(SISTEMA, "texto-do-dossie")
        self.assertEqual(str(e.exception), "a chamada ao modelo falhou (RuntimeError)")
        self.assertIsNone(e.exception.__cause__)
        self.assertTrue(e.exception.__suppress_context__)

    def test_resposta_fora_do_formato(self):
        for ruim in ({"texto": "x"}, {"texto": "x", "modelo": "m", "tokens_saida": -1},
                     {"texto": "x", "modelo": "m", "tokens_entrada": True}, None):
            with self.subTest(ruim), self.assertRaises(modelo.ModeloFalhou):
                modelo.normalizar(ruim)
        # sem separação por prazo, o cache gravado vai inteiro no de 5 minutos
        r = modelo.normalizar({"texto": "x", "modelo": "m", "tokens_cache_gravado": 40})
        self.assertEqual((r["tokens_cache_gravado_5m"], r["tokens_cache_gravado_1h"], r["tokens_entrada"]), (40, 0, 0))


DOSSIES = "comunicacao\tR/P/a.md\n\nlinha-sem-tab\nautonomia\tR/P/b.md\n"
TEXTOS = {"R/P/a.md": "dossiê A", "R/P/b.md": "dossiê B"}


class Dossies(Base):
    def julgar(self, transporte, validar=lambda t: [], orcamento=None, dossies=DOSSIES):
        return modelo.julgar_dossies(dossies, modelo.Modelo(transporte), validar, orcamento, SISTEMA,
                                     ler=TEXTOS.__getitem__)

    def test_um_por_linha_do_dossies_txt(self):
        t = Transporte()
        r = self.julgar(t)
        self.assertEqual([c[2] for c in t.chamadas], ["dossiê A", "dossiê B"])
        self.assertEqual([(j["dimensao"], j["voltas"]) for j in r["julgados"]], [("comunicacao", 1), ("autonomia", 1)])
        self.assertEqual((r["resumo"]["dossies"], r["resumo"]["malformadas"], r["resumo"]["julgados"]), (2, 1, 2))

    def test_duas_voltas_no_maximo(self):
        t = Transporte(respostas=("ruim", "boa", "ruim"))
        r = self.julgar(t, validar=lambda texto: [] if texto == "boa" else ["falta o campo veredito"])
        self.assertEqual(len(t.chamadas), 4)  # A: ruim, boa; B: ruim, ruim
        self.assertIn(modelo.NOTA_DA_SEGUNDA_VOLTA, t.chamadas[1][2])
        self.assertIn("- falta o campo veredito", t.chamadas[1][2])
        self.assertTrue(t.chamadas[1][2].startswith("dossiê A"))
        resumo = r["resumo"]
        self.assertEqual((resumo["julgados"], resumo["segunda_volta"], resumo["recusados"]), (1, 1, 1))
        self.assertEqual(r["julgados"][0]["voltas"], 2)

    def test_o_orcamento_para_sem_erro_e_conta_o_que_ficou(self):
        cinco = "".join(f"d{i}\tR/P/a.md\n" for i in range(5))
        t = Transporte()  # 100 tokens por chamada
        r = self.julgar(t, orcamento=250, dossies=cinco)
        self.assertEqual(len(t.chamadas), 3)
        self.assertEqual((r["resumo"]["julgados"], r["resumo"]["fora_por_orcamento"], r["resumo"]["tokens"]),
                         (3, 2, 300))
        r = self.julgar(Transporte(), orcamento=0, dossies=cinco)
        self.assertEqual((r["resumo"]["julgados"], r["resumo"]["fora_por_orcamento"]), (0, 5))
        with self.assertRaises(ValueError):
            self.julgar(Transporte(), orcamento=-1)

    def test_o_orcamento_que_acaba_entre_as_voltas(self):
        t = Transporte(respostas=("ruim",))
        r = self.julgar(t, validar=lambda texto: ["errado"], orcamento=100)
        self.assertEqual(len(t.chamadas), 1)
        self.assertEqual((r["resumo"]["recusados"], r["resumo"]["fora_por_orcamento"]), (0, 2))

    def test_a_falha_de_um_dossie_nao_para_os_outros(self):
        class Uma(Transporte):
            def enviar(self, credencial, sistema, pedido):
                if pedido == "dossiê A":
                    raise TimeoutError("sem resposta")
                return super().enviar(credencial, sistema, pedido)

        r = self.julgar(Uma())
        self.assertEqual((r["resumo"]["falhas"], r["resumo"]["julgados"]), (1, 1))

    def test_sem_credencial_a_rodada_para(self):
        with mock.patch.dict(os.environ, {}, clear=True), self.assertRaises(modelo.ModeloSemCredencial):
            self.julgar(Transporte())

    def test_o_uso_sai_por_dimensao_e_modelo_sem_pessoa(self):
        r = self.julgar(Transporte(tokens={"tokens_entrada": 10, "tokens_saida": 2, "tokens_cache_gravado_1h": 7}))
        self.assertEqual(r["uso"], [
            {"dimensao": "autonomia", "modelo": "modelo-a", "chamadas": 1, "tokens_entrada": 10, "tokens_saida": 2,
             "tokens_cache_lido": 0, "tokens_cache_gravado_5m": 0, "tokens_cache_gravado_1h": 7},
            {"dimensao": "comunicacao", "modelo": "modelo-a", "chamadas": 1, "tokens_entrada": 10, "tokens_saida": 2,
             "tokens_cache_lido": 0, "tokens_cache_gravado_5m": 0, "tokens_cache_gravado_1h": 7}])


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
        r = modelo.Modelo(modelo_anthropic.Adaptador({}, enviar_http=http)).chamar(SISTEMA, "o dossiê")
        url, cab, corpo = http.pedidos[0]
        self.assertEqual(url, modelo_anthropic.URL)
        self.assertEqual((cab["x-api-key"], cab["anthropic-version"], cab["anthropic-beta"]),
                         (CREDENCIAL, "2026-10-21", modelo_anthropic.BETA_RECUO))
        self.assertEqual(corpo["system"], [{"type": "text", "text": SISTEMA, "cache_control": {"type": "ephemeral"}}])
        self.assertEqual(corpo["messages"], [{"role": "user", "content": "o dossiê"}])
        self.assertEqual((corpo["model"], corpo["fallbacks"]), ("claude-sonnet-5-5", "default"))
        for proibido in ("temperature", "top_p", "top_k"):
            self.assertNotIn(proibido, corpo)
        self.assertEqual(r, {"texto": "veredito", "modelo": "claude-sonnet-5-5", "tokens_entrada": 30,
                             "tokens_saida": 9, "tokens_cache_lido": 1200, "tokens_cache_gravado_5m": 50,
                             "tokens_cache_gravado_1h": 30})

    def test_sem_prazo_na_resposta_vai_no_de_5_minutos(self):
        http = Http(corpo=resposta({"input_tokens": 1, "output_tokens": 1, "cache_creation_input_tokens": 80}))
        r = modelo.Modelo(modelo_anthropic.Adaptador({"cache_ttl": "1h", "fallbacks": None},
                                                     enviar_http=http)).chamar(SISTEMA, "x")
        self.assertEqual((r["tokens_cache_gravado_5m"], r["tokens_cache_gravado_1h"]), (80, 0))
        _, cab, corpo = http.pedidos[0]
        self.assertEqual(corpo["system"][0]["cache_control"], {"type": "ephemeral", "ttl": "1h"})
        self.assertNotIn("fallbacks", corpo)
        self.assertNotIn("anthropic-beta", cab)

    def test_o_modelo_que_respondeu_e_o_da_resposta(self):
        http = Http(corpo=resposta({"input_tokens": 1, "output_tokens": 1}, modelo_id="outro-modelo"))
        r = modelo.Modelo(modelo_anthropic.Adaptador({}, enviar_http=http)).chamar(SISTEMA, "x")
        self.assertEqual(r["modelo"], "outro-modelo")

    def test_erros_com_texto_fixo(self):
        casos = ((Http(status=401, corpo=CREDENCIAL.encode()), "a chamada ao modelo falhou (ErroDoServico)"),
                 (Http(corpo=resposta({"input_tokens": 1, "output_tokens": 1}, stop="refusal")), None),
                 (Http(corpo=resposta({"input_tokens": 1, "output_tokens": 1}, stop="max_tokens")), None),
                 (Http(corpo=b"nao-e-json " + CREDENCIAL.encode()), None))
        for http, texto in casos:
            with self.subTest(http.status), self.assertRaises(modelo.ModeloFalhou) as e:
                modelo.Modelo(modelo_anthropic.Adaptador({}, enviar_http=http)).chamar(SISTEMA, "x")
            self.assertNotIn(CREDENCIAL, str(e.exception))
            if texto:
                self.assertEqual(str(e.exception), texto)
        with self.assertRaises(modelo_anthropic.ErroDoServico) as e:
            modelo_anthropic.Adaptador({}, enviar_http=Http(status=500, corpo=b"corpo-secreto")).enviar(
                CREDENCIAL, SISTEMA, "x")
        self.assertEqual(str(e.exception), "o serviço respondeu HTTP 500")

    def test_configuracao(self):
        for ruim in ({"modelo": "Modelo Com Espaço"}, {"cache_ttl": "2h"}, {"max_tokens": 0},
                     {"fallbacks": ["um"]}):
            with self.subTest(ruim), self.assertRaises(ValueError):
                modelo_anthropic.Adaptador(ruim, enviar_http=Http())


if __name__ == "__main__":
    unittest.main()
