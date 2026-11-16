"""F3 do juiz novo (D55): o adaptador de exemplo (`plataforma/monitoramento/adaptadores/langfuse.py`) contra um
servidor dublê local (`http.server` numa thread, em 127.0.0.1). Nenhuma ferramenta real; a credencial é de mentira e
vem do ambiente por nomes de variável próprios do teste.

O formato das respostas do dublê imita a API pública de leitura da ferramenta do exemplo, como o adaptador a
descreve; que ela responda assim é NÃO CONFIRMADO (a sessão 2 confere).
"""

from __future__ import annotations

import base64
import contextlib
import io
import json
import logging
import os
import subprocess
import sys
import threading
import traceback
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock
from urllib.parse import parse_qs, urlparse

from apoio import RAIZ

PLATAFORMA = RAIZ / "plataforma"
sys.path.insert(0, str(PLATAFORMA))
from monitoramento import buscar_conversa, para_jsonl  # noqa: E402
from monitoramento.adaptadores import langfuse  # noqa: E402
from monitoramento.interface import ErroDeAutenticacao, ErroDeFonte, RespostaForaDoFormato  # noqa: E402

S = "7d2e9c41-5a3b-4f80-9e16-2b4c8d0a6e73"
INI, FIM = "2026-11-21T10:00:00Z", "2026-11-21T12:00:00Z"
PUB, SEC = "pk-dubleteste", "sk-segredo-que-nao-pode-vazar-qx"
VARS = {"var_chave_publica": "BEP_TESTE_MON_PUB", "var_chave_secreta": "BEP_TESTE_MON_SEC",
        "var_endereco": "BEP_TESTE_MON_END"}


def obs(oid: str, evento: str, minuto: int, seq: int, **atributos) -> dict:
    return {"id": oid, "name": f"claude_code.{evento}", "startTime": f"2026-11-21T11:{minuto:02d}:00.000Z",
            "metadata": {"attributes": {"session.id": S, "service.name": "claude-code", "event.name": evento,
                                        "event.sequence": str(seq), **atributos}},
            "input": None, "output": None}


COM_CONTEUDO = {
    "t1": [obs("o1", "user_prompt", 1, 1, prompt="Preciso do resumo das vendas."),
           obs("o2", "assistant_response", 2, 2, response="Vou ler a planilha e te mostro."),
           obs("o3", "tool_result", 3, 3, tool_name="Read", success="true", tool_use_id="tu3",
               tool_input=json.dumps({"file_path": "vendas.csv"}), tool_output="loja;total")],
    "t2": [obs("o4", "assistant_response", 4, 4, response="Aqui está o resumo: ..."),
           obs("o5", "api_request", 4, 5, model="m")],
}
SEM_CONTEUDO = {"t9": [obs("o9", "user_prompt", 1, 1, prompt_length="31"),
                       obs("o10", "tool_result", 2, 2, tool_name="Read", success="true")]}


class Duble:
    """O servidor dublê. `modo`: normal | auth | lixo | sem_data | obs_sem_id | obs_sem_hora | outra_sessao |
    sem_meta | sem_sessao | redireciona (302 para `self.destino`)."""

    def __init__(self, traces: dict):
        self.traces, self.modo, self.pedidos, self.destino = traces, "normal", [], None
        duble = self

        class Tratador(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                url = urlparse(self.path)
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                duble.pedidos.append((url.path, q, self.headers.get("Authorization")))
                if duble.modo == "redireciona":
                    self.send_response(302)
                    self.send_header("Location", duble.destino + self.path)
                    self.end_headers()
                    return
                status, corpo = duble.responder(url.path, q, self.headers.get("Authorization"))
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(corpo)

        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Tratador)
        self.endereco = f"http://127.0.0.1:{self.servidor.server_address[1]}"
        self.fio = threading.Thread(target=self.servidor.serve_forever, daemon=True)
        self.fio.start()

    def fechar(self):
        self.servidor.shutdown()
        self.servidor.server_close()

    def responder(self, caminho, q, auth):
        esperado = "Basic " + base64.b64encode(f"{PUB}:{SEC}".encode()).decode()
        if self.modo == "auth" or auth != esperado:
            return 401, json.dumps({"message": "Invalid credentials"}).encode()
        if self.modo == "lixo":
            return 200, b"<html>erro</html>"
        if self.modo == "sem_data":
            return 200, json.dumps({"items": []}).encode()
        pagina = int(q.get("page", "1"))
        if caminho == "/api/public/traces":
            ids = list(self.traces) if q.get("sessionId") == S else []
            sessao = "outra" if self.modo == "outra_sessao" else S
            dados = [{"id": t, "sessionId": sessao} for t in ids]
            if self.modo == "sem_sessao":
                dados = [{"id": t} for t in self.traces]  # a ferramenta ignorou o filtro e não diz a sessão
            return 200, json.dumps({"data": dados, "meta": {"page": 1, "totalPages": 1}}).encode()
        if caminho == "/api/public/observations":
            todas = [json.loads(json.dumps(o)) for o in self.traces.get(q.get("traceId"), [])]
            if self.modo == "obs_sem_id" and todas:
                todas[0].pop("id")
            if self.modo == "obs_sem_hora" and todas:
                todas[0]["startTime"] = None
                todas[0]["metadata"] = {"attributes": {"event.name": "user_prompt"}}
            if self.modo == "sem_sessao":
                for o in todas:
                    o["metadata"]["attributes"].pop("session.id")
            # duas observações por página, para o teste passar pela paginação
            paginas = [todas[i:i + 2] for i in range(0, len(todas), 2)] or [[]]
            corpo = {"data": paginas[pagina - 1] if pagina <= len(paginas) else [],
                     "meta": {"page": pagina, "totalPages": len(paginas)}}
            if self.modo == "sem_meta":
                corpo.pop("meta")
            return 200, json.dumps(corpo).encode()
        return 404, b"{}"


class ComDuble(unittest.TestCase):
    traces = COM_CONTEUDO

    def setUp(self):
        self.duble = Duble(self.traces)
        self.addCleanup(self.duble.fechar)
        amb = {VARS["var_chave_publica"]: PUB, VARS["var_chave_secreta"]: SEC,
               VARS["var_endereco"]: self.duble.endereco}
        p = mock.patch.dict(os.environ, amb)
        p.start()
        self.addCleanup(p.stop)
        self.adaptador = langfuse.Adaptador(**VARS, tempo_limite=5)

    def buscar(self, superficie="code"):
        return buscar_conversa(self.adaptador, S, INI, FIM, superficie)


class SessaoAchada(ComDuble):
    def test_eventos_na_ordem_com_paginacao(self):
        r = self.buscar()
        self.assertEqual([e["tipo"] for e in r["eventos"]], [
            "mensagem_pessoa", "mensagem_condutor", "ferramenta", "ferramenta_resultado", "mensagem_condutor"])
        self.assertEqual(r["nivel"], "N3", "sem subagente pedido, a conversa está completa (FORMATO.md)")
        self.assertEqual(r["faltou"], [])
        self.assertEqual(r["eventos"][0]["fonte"], {"linha": None, "uuid": "t1/o1"})
        self.assertEqual(r["cabecalho"]["origem"]["leitor"], "monitoramento:langfuse")
        self.assertEqual(r["registros"]["ignorados"], {"api_request": 1})
        obs_t1 = [q for c, q, _ in self.duble.pedidos if c == "/api/public/observations" and q["traceId"] == "t1"]
        self.assertEqual([q["page"] for q in obs_t1], ["1", "2"])
        self.assertTrue(para_jsonl(r).startswith(b'{"esquema": "conversa/1"'))

    def test_o_pedido_leva_sessao_janela_e_credencial(self):
        self.buscar()
        caminho, q, auth = self.duble.pedidos[0]
        self.assertEqual(caminho, "/api/public/traces")
        self.assertEqual((q["sessionId"], q["fromTimestamp"], q["toTimestamp"]), (S, INI, FIM))
        self.assertEqual(auth, "Basic " + base64.b64encode(f"{PUB}:{SEC}".encode()).decode())

    def test_trace_de_outra_sessao_falha_alto(self):
        self.duble.modo = "outra_sessao"
        with self.assertRaises(RespostaForaDoFormato):
            self.buscar()

    def test_sem_confirmacao_da_sessao_falha_alto(self):
        # I5: a ferramenta ignorou o filtro, o trace não diz a sessão e os registros também não.
        self.duble.modo = "sem_sessao"
        with self.assertRaises(RespostaForaDoFormato):
            self.buscar()

    def test_paginacao_sem_metadados_falha_alto(self):
        # I6: sem meta.totalPages, não dá para saber se a lista acabou.
        self.duble.modo = "sem_meta"
        with self.assertRaises(RespostaForaDoFormato):
            self.buscar()

    def test_pagina_vazia_antes_do_fim_falha_alto(self):
        respostas = iter([b'{"data": [{"id": "t1", "sessionId": "%s"}], "meta": {"totalPages": 1}}' % S.encode(),
                          b'{"data": [], "meta": {"totalPages": 3}}'])
        a = langfuse.Adaptador(**VARS, transporte=lambda url, c, t: (200, next(respostas)))
        with self.assertRaises(RespostaForaDoFormato):
            buscar_conversa(a, S, INI, FIM)


class Redirecionamento(ComDuble):
    """I4: a credencial nunca sai do endereço configurado."""

    def test_nao_segue_o_redirecionamento(self):
        outro = Duble(COM_CONTEUDO)
        self.addCleanup(outro.fechar)
        self.duble.modo, self.duble.destino = "redireciona", outro.endereco
        with self.assertRaises(ErroDeFonte) as ctx:
            self.buscar()
        self.assertIn("redirecionamento recusado", str(ctx.exception))
        self.assertEqual(outro.pedidos, [], "o outro endereço não recebeu nada, nem a credencial")

    def test_http_fora_da_maquina_recusado_sem_rede(self):
        chamadas = []
        a = langfuse.Adaptador(**VARS, transporte=lambda url, c, t: chamadas.append(url) or (200, b"{}"))
        for endereco in ("http://monitor.invalid", "http://10.0.0.5:3000", "ftp://127.0.0.1"):
            with self.subTest(endereco=endereco), mock.patch.dict(os.environ, {VARS["var_endereco"]: endereco}):
                with self.assertRaises(ErroDeFonte):
                    buscar_conversa(a, S, INI, FIM)
        self.assertEqual(chamadas, [])

    def test_https_fora_da_maquina_e_http_local_aceitos(self):
        chamadas = []
        resposta = b'{"data": [], "meta": {"totalPages": 0}}'
        a = langfuse.Adaptador(**VARS, transporte=lambda url, c, t: chamadas.append(url) or (200, resposta))
        for endereco in ("https://monitor.invalid", "http://localhost:3000"):
            with mock.patch.dict(os.environ, {VARS["var_endereco"]: endereco}):
                self.assertIsNone(buscar_conversa(a, S, INI, FIM)["nivel"])
        self.assertEqual([u.split("/api")[0] for u in chamadas], ["https://monitor.invalid", "http://localhost:3000"])


class SemConteudo(ComDuble):
    traces = SEM_CONTEUDO

    def test_n1_e_o_que_faltou(self):
        r = self.buscar()
        self.assertEqual(r["nivel"], "N1")
        self.assertEqual([e["tipo"] for e in r["eventos"]], ["ferramenta"])
        self.assertEqual(r["faltou"][0]["codigo"], "sem_conteudo")


class JanelaVazia(ComDuble):
    traces = {}

    def test_nada_na_janela(self):
        r = self.buscar(superficie=None)
        self.assertIsNone(r["nivel"])
        self.assertEqual(r["eventos"], [])
        self.assertEqual([f["codigo"] for f in r["faltou"]], ["nada_na_janela"])
        self.assertEqual([c for c, _, _ in self.duble.pedidos], ["/api/public/traces"])


class Credencial(ComDuble):
    def sem_vazamento(self, faz):
        log, saida, erro = io.StringIO(), io.StringIO(), io.StringIO()
        manipulador = logging.StreamHandler(log)
        raiz = logging.getLogger()
        nivel = raiz.level
        raiz.addHandler(manipulador)
        raiz.setLevel(logging.DEBUG)
        try:
            with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(erro):
                try:
                    faz()
                except ErroDeFonte as e:
                    pego = e
                else:
                    self.fail("devia falhar")
        finally:
            raiz.removeHandler(manipulador)
            raiz.setLevel(nivel)
        rastro = "".join(traceback.format_exception(type(pego), pego, pego.__traceback__))
        for texto in (str(pego), repr(pego), rastro, repr(self.adaptador), str(vars(self.adaptador)), log.getvalue(),
                      saida.getvalue(), erro.getvalue()):
            self.assertNotIn(SEC, texto)
            self.assertNotIn(base64.b64encode(f"{PUB}:{SEC}".encode()).decode(), texto)
        return pego

    def test_credencial_recusada(self):
        self.duble.modo = "auth"
        e = self.sem_vazamento(self.buscar)
        self.assertIsInstance(e, ErroDeAutenticacao)
        self.assertIn("HTTP 401", str(e))

    def test_credencial_ausente_nem_chama_a_rede(self):
        with mock.patch.dict(os.environ, {VARS["var_chave_secreta"]: ""}):
            e = self.sem_vazamento(self.buscar)
        self.assertIsInstance(e, ErroDeAutenticacao)
        self.assertIn(VARS["var_chave_secreta"], str(e), "diz o nome da variável, nunca o valor")
        self.assertEqual(self.duble.pedidos, [])

    def test_endereco_fora_de_http(self):
        with mock.patch.dict(os.environ, {VARS["var_endereco"]: "file:///etc/passwd"}):
            self.sem_vazamento(self.buscar)
        self.assertEqual(self.duble.pedidos, [])

    def test_a_credencial_nao_fica_no_objeto(self):
        self.buscar()
        self.assertNotIn(SEC, str(vars(self.adaptador)))


class ForaDoFormato(ComDuble):
    def test_falha_alto(self):
        for modo in ("lixo", "sem_data", "obs_sem_id", "obs_sem_hora"):
            with self.subTest(modo=modo):
                self.duble.modo = modo
                with self.assertRaises(RespostaForaDoFormato):
                    self.buscar()

    def test_transporte_injetado(self):
        chamadas = []

        def transporte(url, cabecalhos, tempo):
            chamadas.append(url)
            return 200, b'{"data": "nao e lista"}'

        a = langfuse.Adaptador(**VARS, transporte=transporte)
        with self.assertRaises(RespostaForaDoFormato):
            buscar_conversa(a, S, INI, FIM)
        self.assertEqual(len(chamadas), 1)

    def test_erro_do_servidor(self):
        a = langfuse.Adaptador(**VARS, transporte=lambda url, c, t: (500, b""))
        with self.assertRaises(ErroDeFonte) as ctx:
            buscar_conversa(a, S, INI, FIM)
        self.assertNotIsInstance(ctx.exception, (ErroDeAutenticacao, RespostaForaDoFormato))


class LinhaDeComando(ComDuble):
    SCRIPT = PLATAFORMA / "monitoramento" / "buscar.py"

    def rodar(self, *args, **amb):
        env = {**os.environ, "LANGFUSE_PUBLIC_KEY": PUB, "LANGFUSE_SECRET_KEY": SEC,
               "LANGFUSE_HOST": self.duble.endereco, **amb}
        return subprocess.run([sys.executable, "-I", str(self.SCRIPT), *args], capture_output=True, env=env,
                              timeout=60)

    def test_jsonl(self):
        p = self.rodar("--adaptador", "langfuse", "--sessao", S, "--inicio", INI, "--fim", FIM, "--superficie",
                       "code", "--jsonl")
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace"))
        linhas = p.stdout.decode("utf-8").split("\n")
        self.assertEqual(json.loads(linhas[0])["chave"]["nivel_fonte"], "N3")
        self.assertEqual(len([x for x in linhas[1:] if x]), 5)

    def test_recusa_sem_vazar(self):
        self.duble.modo = "auth"
        p = self.rodar("--adaptador", "langfuse", "--sessao", S, "--inicio", INI, "--fim", FIM)
        self.assertEqual(p.returncode, 3)
        self.assertNotIn(SEC.encode(), p.stderr + p.stdout)

    def test_adaptador_inexistente(self):
        for nome in ("nao_existe", "../x"):
            p = self.rodar("--adaptador", nome, "--sessao", S, "--inicio", INI, "--fim", FIM)
            self.assertEqual(p.returncode, 2, nome)


if __name__ == "__main__":
    unittest.main()
