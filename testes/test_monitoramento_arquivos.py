"""Fase 3 do framework: os adaptadores de arquivo do monitoramento e a listagem por pessoa.

- `otlp_arquivo`: o export OpenTelemetry (logs OTLP em JSON), com eventos fictícios no formato documentado da
  telemetria do Claude: https://code.claude.com/docs/en/monitoring-usage e https://claude.com/docs/cowork/monitoring.md
  (os eventos, os atributos padrão e o `service.name`), e https://opentelemetry.io/docs/specs/otlp/#json-protobuf-encoding
  (o envelope `resourceLogs` → `scopeLogs` → `logRecords` e o `AnyValue`). O texto só vem com as opções de conteúdo
  ligadas; sem elas, o `prompt` falta e o `response` é `<REDACTED>`;
- `generico`: arquivos JSON/JSONL guiados por um mapeamento (`telemetry-mapping/1`);
- o de tracing de LLM: a listagem das sessões de uma pessoa, com o transporte injetado (sem rede);
- todo adaptador tem as duas operações (listar as sessões de uma pessoa e buscar os eventos de uma sessão).
Só identidades inventadas (`@exemplo.invalid`), nada de rede.
"""

from __future__ import annotations

import importlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from apoio import RAIZ

PLATAFORMA = RAIZ / "plataforma"
sys.path.insert(0, str(PLATAFORMA))
from monitoramento import interface  # noqa: E402
from monitoramento.adaptadores import generico, langfuse, otlp_arquivo  # noqa: E402
from monitoramento.interface import MalformedResponse, fetch_conversation  # noqa: E402

A, B = "pessoa-a@exemplo.invalid", "pessoa-b@exemplo.invalid"
S1, S2, S3 = "5b1d2c3e-0000-4000-8000-0000000000a1", "5b1d2c3e-0000-4000-8000-0000000000a2", \
    "5b1d2c3e-0000-4000-8000-0000000000b1"
INI, FIM = "2026-11-20T00:00:00Z", "2026-11-21T00:00:00Z"
FALA_DE_B = "texto-que-so-a-pessoa-b-escreveu"


def kv(chave, valor):
    if isinstance(valor, bool):
        v = {"boolValue": valor}
    elif isinstance(valor, int):
        v = {"intValue": str(valor)}
    else:
        v = {"stringValue": valor}
    return {"key": chave, "value": v}


def log(evento, sessao, email, minuto, servico="claude-code", **atributos):
    """Um registro de log como a telemetria do Claude o exporta em OTLP/JSON (um `ExportLogsServiceRequest`)."""
    atrs = {"event.name": evento, "event.timestamp": f"2026-11-20T10:{minuto:02d}:00.000Z", "session.id": sessao,
            "user.email": email, "user.account_uuid": f"conta-{email[:8]}", "user.id": "aparelho-anonimo",
            "event.sequence": minuto, **atributos}
    return {"resourceLogs": [{"resource": {"attributes": [kv("service.name", servico)]},
                              "scopeLogs": [{"scope": {"name": "com.anthropic.claude_code.events"},
                                             "logRecords": [{"timeUnixNano": "1795168800000000000",
                                                             "body": {"stringValue": f"claude_code.{evento}"},
                                                             "attributes": [kv(k, v) for k, v in atrs.items()]}]}]}]}


def conversa_com_texto(sessao, email, minuto=1, fala="Quero um resumo semanal das vendas."):
    return [log("user_prompt", sessao, email, minuto, prompt=fala, prompt_length=len(fala)),
            log("assistant_response", sessao, email, minuto + 1, response="Entendi. Vou montar o resumo.",
                model="modelo-x"),
            log("api_request", sessao, email, minuto + 1, model="modelo-x", input_tokens=10, output_tokens=5)]


def conversa_redigida(sessao, email, minuto=20):
    """O padrão da telemetria: sem `OTEL_LOG_USER_PROMPTS`, o `prompt` não vem e o `response` é `<REDACTED>`."""
    return [log("user_prompt", sessao, email, minuto, prompt_length=30),
            log("assistant_response", sessao, email, minuto + 1, response="<REDACTED>", response_length=40)]


class Pasta(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.pasta, True)

    def gravar(self, nome, linhas, por_linha=True):
        dados = b"".join(json.dumps(l).encode("utf-8") + b"\n" for l in linhas) if por_linha \
            else json.dumps(linhas).encode("utf-8")
        (self.pasta / nome).write_bytes(dados)


class OtlpArquivo(Pasta):
    def setUp(self):
        super().setUp()
        self.gravar("logs.json", conversa_com_texto(S1, A) + conversa_redigida(S2, A)
                    + conversa_com_texto(S3, B, 5, FALA_DE_B))
        self.gravar("spans.jsonl", [{"resourceSpans": []}])  # outro sinal: fica de fora
        self.ad = otlp_arquivo.Adapter(str(self.pasta))

    def test_lista_so_as_sessoes_da_pessoa(self):
        sessoes = self.ad.list_user_sessions(A.upper(), interface.parse_time(INI), interface.parse_time(FIM))
        self.assertEqual([s["session"] for s in sessoes], sorted([S1, S2]))
        self.assertEqual({s["identity"] for s in sessoes}, {A})
        self.assertEqual({s["surface"] for s in sessoes}, {"code"})
        self.assertNotIn(FALA_DE_B, json.dumps(sessoes))
        self.assertEqual(self.ad.list_user_sessions("ninguem@exemplo.invalid", interface.parse_time(INI),
                                                           interface.parse_time(FIM)), [])

    def test_a_janela_corta_a_listagem(self):
        fora = self.ad.list_user_sessions(A, interface.parse_time("2026-11-22T00:00:00Z"),
                                                 interface.parse_time("2026-11-23T00:00:00Z"))
        self.assertEqual(fora, [])

    def test_outra_identidade_da_pessoa_tambem_lista(self):
        sessoes = self.ad.list_user_sessions(f"conta-{A[:8]}", interface.parse_time(INI),
                                                    interface.parse_time(FIM))
        self.assertEqual(len(sessoes), 2)

    def test_o_id_do_aparelho_nao_e_pessoa(self):
        self.assertEqual(self.ad.list_user_sessions("aparelho-anonimo", interface.parse_time(INI),
                                                           interface.parse_time(FIM)), [])

    def test_busca_a_conversa_com_a_fala_e_a_resposta(self):
        r = fetch_conversation(self.ad, S1, INI, FIM, "code")
        tipos = [(e["tipo"], e["texto"]) for e in r["events"]]
        self.assertEqual(tipos, [("mensagem_pessoa", "Quero um resumo semanal das vendas."),
                                 ("mensagem_condutor", "Entendi. Vou montar o resumo.")])
        self.assertEqual(r["level"], "N3")
        self.assertEqual(r["adapter"], "otlp_arquivo")
        self.assertTrue(all(e["fonte"]["uuid"].startswith("logs.json:") for e in r["events"]))

    def test_sem_as_opcoes_de_conteudo_e_n1(self):
        r = fetch_conversation(self.ad, S2, INI, FIM, "code")
        self.assertEqual(r["events"], [])
        self.assertEqual(r["level"], "N1")
        self.assertIn("sem_conteudo", {f["codigo"] for f in r["missing"]})

    def test_hora_pelo_time_unix_nano_e_cowork(self):
        registro = log("user_prompt", S1, A, 1, servico="cowork", prompt="oi")
        lr = registro["resourceLogs"][0]["scopeLogs"][0]["logRecords"][0]
        lr["attributes"] = [x for x in lr["attributes"] if x["key"] != "event.timestamp"]
        self.gravar("logs.json", [registro])
        ad = otlp_arquivo.Adapter(str(self.pasta))
        s, = ad.list_user_sessions(A, interface.parse_time(INI), interface.parse_time(FIM))
        self.assertEqual((s["surface"], s["start"]), ("cowork", "2026-11-20T10:00:00Z"))

    def test_sessao_com_dois_donos_sai_sem_dono(self):
        self.gravar("logs.json", conversa_com_texto(S1, A) + [log("user_prompt", S1, B, 9, prompt="x")])
        ad = otlp_arquivo.Adapter(str(self.pasta))
        s, = ad.list_user_sessions(A, interface.parse_time(INI), interface.parse_time(FIM))
        self.assertIsNone(s["identity"])

    def test_o_dono_olha_todos_os_campos_de_pessoa_juntos(self):
        """Crítica da fase 7: a pessoa A num campo e a B (fora do cadastro) só noutro, ou a fala da pessoa sem campo
        de pessoa, não são sessão de uma só. A mesma pessoa em dois campos ligados por um registro continua dona; a
        resposta sem campo de pessoa fica."""
        mapa = {"schema": "telemetry-mapping/1",
                "fields": {"session": "s", "person": ["email", "conta"], "time": "h", "role": "r", "text": "t"},
                "roles": {"pessoa": ["u"], "ia": ["a"]}, "surface": {"fixed": "code"}}

        def ev(minuto, papel, texto, **pessoa):
            return {"s": "s-1", "h": f"2026-11-20T10:{minuto:02d}:00Z", "r": papel, "t": texto, **pessoa}
        casos = {
            "outro campo": ([ev(1, "u", "pedido", email=A), ev(2, "a", "ok", email=A),
                             ev(3, "u", FALA_DE_B, conta="conta-de-b")], None),
            "fala sem pessoa": ([ev(1, "u", "pedido", email=A), ev(3, "u", FALA_DE_B)], None),
            "dois campos ligados": ([ev(1, "u", "pedido", email=A, conta="conta-de-a"),
                                     ev(2, "u", "mais", conta="conta-de-a"), ev(3, "a", "resposta sem pessoa")], A),
        }
        for caso, (linhas, dono) in casos.items():
            with self.subTest(caso):
                self.gravar("eventos.jsonl", linhas)
                ad = generico.Adapter(mapa, folder=str(self.pasta))
                s, = ad.list_user_sessions(A, interface.parse_time(INI), interface.parse_time(FIM))
                self.assertEqual(s["identity"], dono)

    def test_linha_que_nao_e_json_falha_alto_sem_o_conteudo(self):
        (self.pasta / "ruim.jsonl").write_bytes(b'{"resourceLogs": []}\n' + FALA_DE_B.encode() + b"\n")
        ad = otlp_arquivo.Adapter(str(self.pasta))
        with self.assertRaises(MalformedResponse) as e:
            ad.list_user_sessions(A, interface.parse_time(INI), interface.parse_time(FIM))
        self.assertNotIn(FALA_DE_B, str(e.exception))
        self.assertIn("ruim.jsonl:2", str(e.exception))

    def test_objeto_que_nao_e_otlp_falha_alto(self):
        self.gravar("x.jsonl", [{"outra": "coisa"}])
        with self.assertRaises(MalformedResponse):
            otlp_arquivo.Adapter(str(self.pasta)).fetch_records(S1, None, None, None)

    def test_os_registros_de_um_evento_de_todas_as_sessoes(self):
        regs = self.ad.list_records_by_event("api_request", interface.parse_time(INI), interface.parse_time(FIM))
        self.assertEqual(len(regs), 2)
        self.assertEqual({r["attributes"]["input_tokens"] for r in regs}, {10})

    def test_pasta_que_nao_existe(self):
        with self.assertRaises(interface.SourceError):
            otlp_arquivo.Adapter(str(self.pasta / "nao-ha")).fetch_records(S1, None, None, None)

    def test_any_value(self):
        self.assertEqual(otlp_arquivo.any_value({"arrayValue": {"values": [{"intValue": "3"}, {"boolValue": True}]}}),
                         [3, True])
        self.assertEqual(otlp_arquivo.any_value({"kvlistValue": {"values": [kv("a", "b")]}}), {"a": "b"})
        self.assertIsNone(otlp_arquivo.any_value({}))


MAPA = {"schema": "telemetry-mapping/1",
        "origin": {"files": "*.jsonl"},
        "fields": {"session": "conversa", "person": ["quem/email", "quem/conta"], "time": "quando",
                   "role": "papel", "text": "conteudo", "tool": "ferramenta/nome",
                   "input": "ferramenta/entrada", "extras": {"tool_use_id": "ferramenta/id"}},
        "roles": {"pessoa": ["user"], "ia": ["assistant"], "ferramenta": ["tool"]},
        "time": "unix_ms",
        "surface": {"fixed": "code"}}
MS = 1795168800000  # 2026-11-20T10:00:00Z


def evento(conversa, email, papel, n, conteudo=None, **extra):
    e = {"conversa": conversa, "quem": {"email": email}, "papel": papel, "quando": MS + n * 60000}
    if conteudo is not None:
        e["conteudo"] = conteudo
    e.update(extra)
    return e


class Generico(Pasta):
    def setUp(self):
        super().setUp()
        self.gravar("eventos.jsonl", [
            evento("c1", A, "user", 1, "Preciso conferir a planilha."),
            evento("c1", A, "assistant", 2, "Vou ler a planilha."),
            evento("c1", A, "tool", 3, ferramenta={"nome": "Read", "entrada": {"file_path": "dados.csv"},
                                                   "id": "t1"}),
            evento("c1", A, "system", 4, "aviso do sistema"),
            evento("c2", B, "user", 5, FALA_DE_B),
            {"metrica": 1},  # sem sessão: outro sinal
        ])
        self.ad = generico.Adapter(MAPA, folder=str(self.pasta))

    def test_lista_e_busca(self):
        s, = self.ad.list_user_sessions(A, interface.parse_time(INI), interface.parse_time(FIM))
        self.assertEqual((s["session"], s["identity"], s["surface"]), ("c1", A, "code"))
        r = fetch_conversation(self.ad, "c1", INI, FIM, s["surface"])
        self.assertEqual([e["tipo"] for e in r["events"]], ["mensagem_pessoa", "mensagem_condutor", "ferramenta"])
        self.assertEqual(r["events"][2]["resumo"], "arquivo: dados.csv")
        self.assertEqual(r["records"]["ignored"], {"outro": 1})
        self.assertNotIn(FALA_DE_B, json.dumps(r))

    def test_evento_ja_com_o_nome_da_telemetria(self):
        mapa = {"schema": "telemetry-mapping/1", "list": "dados",
                "fields": {"session": "atributos/session.id", "person": "atributos/user.email", "time": "hora",
                           "event": "nome", "attributes": "atributos"}}
        (self.pasta / "export.json").write_bytes(json.dumps({"dados": [
            {"nome": "user_prompt", "hora": "2026-11-20T10:00:00Z",
             "atributos": {"session.id": "s9", "user.email": A, "prompt": "oi, preciso de ajuda com o relatório"}},
            {"nome": "assistant_response", "hora": "2026-11-20T10:01:00Z",
             "atributos": {"session.id": "s9", "user.email": A, "response": "claro"}}]}).encode("utf-8"))
        mapa["origin"] = {"files": "*.json"}
        ad = generico.Adapter(mapa, folder=str(self.pasta))
        r = fetch_conversation(ad, "s9", INI, FIM, "code")
        self.assertEqual([e["tipo"] for e in r["events"]], ["mensagem_pessoa", "mensagem_condutor"])

    def test_hora_ilegivel_falha_alto_sem_o_valor(self):
        self.gravar("eventos.jsonl", [{"conversa": "c1", "quem": {"email": A}, "papel": "user",
                                       "quando": "ontem-a-tarde"}])
        with self.assertRaises(MalformedResponse) as e:
            generico.Adapter(MAPA, folder=str(self.pasta)).fetch_records("c1", None, None, None)
        self.assertNotIn("ontem-a-tarde", str(e.exception))

    def test_mapeamento_fora_do_formato(self):
        ruins = [
            {**MAPA, "schema": "outro"},
            {**MAPA, "fields": {k: v for k, v in MAPA["fields"].items() if k != "session"}},
            {**MAPA, "fields": {**MAPA["fields"], "event": "nome"}},
            {**MAPA, "roles": {"pessoa": ["user"], "ia": ["user"]}},
            {**MAPA, "roles": {"chefe": ["user"]}},
            {**MAPA, "origin": {"files": "../*.jsonl"}},
            {**MAPA, "time": "relativa"},
            {**MAPA, "surface": {"fixed": "outra"}},
            {**MAPA, "chave_nova": 1},
        ]
        for m in ruins:
            with self.subTest(m=m), self.assertRaises(generico.MappingRejected):
                generico.Adapter(m, folder=str(self.pasta))

    def test_sem_pasta_recusa(self):
        with self.assertRaises(generico.MappingRejected):
            generico.Adapter(MAPA)


class TracingDeLlm(unittest.TestCase):
    """A listagem por pessoa no adaptador de tracing, com o transporte injetado (sem rede)."""

    def test_lista_pelos_traces_da_pessoa(self):
        pedidos = []

        def transporte(url, cabecalhos, tempo):
            pedidos.append(url)
            dados = [{"id": "t1", "sessionId": "s1", "userId": A, "timestamp": "2026-11-20T10:00:00.000Z"},
                     {"id": "t2", "sessionId": "s1", "userId": A, "timestamp": "2026-11-20T10:30:00.000Z"},
                     {"id": "t3", "sessionId": "s2", "userId": A, "timestamp": "2026-11-20T11:00:00.000Z"},
                     {"id": "t4", "sessionId": "s2", "userId": B, "timestamp": "2026-11-20T11:05:00.000Z"},
                     {"id": "t5", "userId": A, "timestamp": "2026-11-20T12:00:00.000Z"}]
            return 200, json.dumps({"data": dados, "meta": {"page": 1, "totalPages": 1}}).encode()

        amb = {"BEP_TESTE_ARQ_PUB": "pk", "BEP_TESTE_ARQ_SEC": "sk", "BEP_TESTE_ARQ_END": "https://tracing.exemplo.invalid"}
        with mock.patch.dict(os.environ, amb):
            ad = langfuse.Adapter("BEP_TESTE_ARQ_PUB", "BEP_TESTE_ARQ_SEC", "BEP_TESTE_ARQ_END", transport=transporte)
            sessoes = ad.list_user_sessions(A, interface.parse_time(INI), interface.parse_time(FIM))
        self.assertIn("userId=pessoa-a%40exemplo.invalid", pedidos[0])
        self.assertEqual([(s["session"], s["identity"]) for s in sessoes], [("s1", A), ("s2", None)])
        self.assertEqual((sessoes[0]["start"], sessoes[0]["end"]),
                         ("2026-11-20T10:00:00.000Z", "2026-11-20T10:30:00.000Z"))


class AsDuasOperacoes(unittest.TestCase):
    def test_todo_adaptador_lista_por_pessoa_e_busca(self):
        pasta = PLATAFORMA / "monitoramento" / "adaptadores"
        vistos = []
        for p in sorted(pasta.glob("*.py")):
            if p.stem == "__init__":
                continue
            mod = importlib.import_module(f"monitoramento.adaptadores.{p.stem}")
            classe = mod.Adapter
            self.assertTrue(interface.lists_by_user(classe), p.stem)
            self.assertIsNot(classe.fetch_records, interface.MonitoringSource.fetch_records, p.stem)
            vistos.append(p.stem)
        self.assertEqual(set(vistos), {"generico", "langfuse", "otlp_arquivo"})

    def test_a_base_nao_conta_como_listagem(self):
        class SoBase(interface.MonitoringSource):
            def fetch_records(self, *a):
                return []
        self.assertFalse(interface.lists_by_user(SoBase()))

    def test_buscar_carrega_o_adaptador_com_parametros(self):
        from monitoramento import buscar
        with tempfile.TemporaryDirectory() as d:
            ad = buscar.load_adapter("otlp_arquivo", {"folder": d})
            self.assertEqual(ad.name, "otlp_arquivo")
        for ruim in ("_privado", "Maiuscula", "../x"):
            with self.subTest(ruim=ruim), self.assertRaises(ValueError):
                buscar.load_adapter(ruim)
        with self.assertRaises(ValueError):
            buscar.load_adapter("otlp_arquivo", {"nao_existe": 1})


if __name__ == "__main__":
    unittest.main()
