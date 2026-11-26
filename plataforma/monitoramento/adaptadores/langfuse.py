"""Example adapter: Langfuse, through the public read API (D55; the tool name only here, D4).

The events and attributes are those of the Claude telemetry: https://code.claude.com/docs/en/monitoring-usage and
https://claude.com/docs/cowork/monitoring.md (read on 2026-11-25). The text of the person's words and of the answer
only comes with the content options turned on (in Code, `OTEL_LOG_USER_PROMPTS` and `OTEL_LOG_ASSISTANT_RESPONSES`;
in Cowork, `otlpContentCapture`).

The two operations: `buscar_registros` (a session's events) and `listar_sessoes_do_usuario` (a person's sessions,
through the traces with their `userId`).

The path, NOT CONFIRMED against a real instance (session 2 checks it):
1. `GET <endereço>/api/public/traces?sessionId=<sessão>&fromTimestamp=<início>&toTimestamp=<fim>&page=<n>&limit=<n>`
   returns `{"data": [traces], "meta": {"page", "totalPages"}}`; each trace has `id` and `sessionId`;
2. `GET <endereço>/api/public/observations?traceId=<id>&page=<n>&limit=<n>` returns the trace observations, each
   with `id`, `name`, `startTime`, `metadata` (the telemetry attributes, in `metadata.attributes` or directly in
   `metadata`), `input` and `output`;
3. each observation becomes an interface record: the event is `event.name` or the observation `name`; the time is
   `event.timestamp` or `startTime`; the sequence is `event.sequence`.
Also NOT CONFIRMED: that the Claude telemetry `session.id` arrives as the trace `sessionId`, and that the telemetry
log events (not only the spans) arrive as observations.

Credential: basic authentication with the public and the secret key, read from the environment on each call, by the
variable names (default: LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY and LANGFUSE_HOST). Never read from a file, never
stored in the object, never in an error message; this module writes no log and prints nothing. Network only through
`urllib`, without following redirects and with `http://` only for a local address. Pagination up to
`meta.totalPages`; without it, fails loudly. Each record carries the trace session (`sessionId`), which the core uses
as confirmation; the adapter does not copy it from the request.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from ..interface import ErroDeAutenticacao, ErroDeFonte, Fonte, RespostaForaDoFormato, hora_iso

POR_PAGINA = 100
MAX_PAGINAS = 50
LOCAIS = ("127.0.0.1", "localhost", "::1")


class _SemRedirecionar(urllib.request.HTTPRedirectHandler):
    """Does not follow redirects: `urllib` would resend the `Authorization` to the new address (I4 of the review). The
    3xx comes back as a status and becomes `ErroDeFonte`."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_ABRIDOR = urllib.request.build_opener(_SemRedirecionar)


def transporte_urllib(url: str, cabecalhos: dict, tempo_limite: float) -> tuple:
    """GET through the standard library, without following redirects. Returns (status, body in bytes). The error body
    is not read: it may echo the request."""
    pedido = urllib.request.Request(url, headers=cabecalhos, method="GET")
    try:
        with _ABRIDOR.open(pedido, timeout=tempo_limite) as resposta:
            return resposta.status, resposta.read()
    except urllib.error.HTTPError as e:
        e.close()
        return e.code, b""
    except (urllib.error.URLError, OSError) as e:
        motivo = getattr(e, "reason", None) or type(e).__name__
        raise ErroDeFonte(f"a ferramenta não respondeu ({motivo})") from None


class Adaptador(Fonte):
    nome = "langfuse"

    def __init__(self, var_chave_publica: str = "LANGFUSE_PUBLIC_KEY", var_chave_secreta: str = "LANGFUSE_SECRET_KEY",
                 var_endereco: str = "LANGFUSE_HOST", transporte=None, tempo_limite: float = 30.0):
        self.var_chave_publica = var_chave_publica
        self.var_chave_secreta = var_chave_secreta
        self.var_endereco = var_endereco
        self.transporte = transporte or transporte_urllib
        self.tempo_limite = tempo_limite

    def __repr__(self) -> str:
        return f"Adaptador({self.nome}, credencial em ${self.var_chave_publica} e ${self.var_chave_secreta})"

    def _ambiente(self, var: str) -> str:
        valor = os.environ.get(var, "")
        if not valor:
            raise ErroDeAutenticacao(f"credencial ausente: defina a variável de ambiente {var}")
        return valor

    def _get(self, caminho: str, parametros: dict) -> dict:
        endereco = self._ambiente(self.var_endereco).rstrip("/")
        partes = urllib.parse.urlsplit(endereco)
        if partes.scheme not in ("http", "https") or not partes.hostname:
            raise ErroDeFonte(f"o endereço em {self.var_endereco} não começa por http:// ou https://")
        if partes.scheme == "http" and partes.hostname not in LOCAIS:
            raise ErroDeFonte(f"o endereço em {self.var_endereco} usa http:// fora da máquina: a credencial iria em "
                              "claro; use https://")
        par = f"{self._ambiente(self.var_chave_publica)}:{self._ambiente(self.var_chave_secreta)}"
        cabecalhos = {"Authorization": "Basic " + base64.b64encode(par.encode("utf-8")).decode("ascii"),
                      "Accept": "application/json"}
        url = f"{endereco}{caminho}?{urllib.parse.urlencode(parametros)}"
        status, corpo = self.transporte(url, cabecalhos, self.tempo_limite)
        del cabecalhos, par
        if status in (401, 403):
            raise ErroDeAutenticacao(f"a ferramenta recusou a credencial (HTTP {status})")
        if 300 <= status < 400:
            raise ErroDeFonte(f"HTTP {status} em {caminho}: redirecionamento recusado (a credencial não sai do "
                              "endereço configurado)")
        if status != 200:
            raise ErroDeFonte(f"HTTP {status} em {caminho}")
        try:
            dado = json.loads(corpo.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise RespostaForaDoFormato(f"{caminho}: a resposta não é JSON") from None
        if not isinstance(dado, dict) or not isinstance(dado.get("data"), list):
            raise RespostaForaDoFormato(f"{caminho}: a resposta não tem a lista `data`")
        return dado

    def _todas(self, caminho: str, parametros: dict) -> list:
        """All pages, up to `meta.totalPages` (I6 of the review): without that number, fails loudly, because there is
        no way to know whether the list ended; an empty page before the end also fails loudly."""
        itens, pagina, total = [], 1, None
        while True:
            dado = self._get(caminho, {**parametros, "page": pagina, "limit": POR_PAGINA})
            t = (dado.get("meta") or {}).get("totalPages") if isinstance(dado.get("meta"), dict) else None
            if isinstance(t, bool) or not isinstance(t, int) or t < 0:
                raise RespostaForaDoFormato(f"{caminho}: a resposta não diz o total de páginas (meta.totalPages)")
            total = t if total is None else total
            if t != total:
                raise RespostaForaDoFormato(f"{caminho}: o total de páginas mudou no meio da leitura")
            if not dado["data"] and pagina < total:
                raise RespostaForaDoFormato(f"{caminho}: página {pagina} vazia antes da última ({total})")
            itens.extend(dado["data"])
            if pagina >= total:
                return itens
            pagina += 1
            if pagina > MAX_PAGINAS:
                raise ErroDeFonte(f"{caminho}: mais de {MAX_PAGINAS} páginas; estreite a janela")

    def buscar_registros(self, sessao_claude, inicio, fim, superficie) -> list:
        traces = self._todas("/api/public/traces", {"sessionId": sessao_claude, "fromTimestamp": hora_iso(inicio),
                                                    "toTimestamp": hora_iso(fim)})
        registros = []
        for t in traces:
            if not isinstance(t, dict) or not isinstance(t.get("id"), str) or not t["id"]:
                raise RespostaForaDoFormato("trace sem id")
            sessao = t.get("sessionId") if isinstance(t.get("sessionId"), str) else None
            for o in self._todas("/api/public/observations", {"traceId": t["id"]}):
                registros.append(self._registro(o, t["id"], sessao))
        return registros

    def listar_sessoes_do_usuario(self, identidade, inicio, fim) -> list:
        """A person's sessions: `GET /api/public/traces?userId=<identidade>&fromTimestamp&toTimestamp`, with
        pagination to the end, grouped by each trace's `sessionId`. The owner is the `userId` the tool returns in the
        trace (never the requested identity); a session with traces from two owners comes out without an owner. NOT
        CONFIRMED against a real instance: that the Claude telemetry identity arrives as the trace `userId` (it
        depends on how the collector stores it; the configuration checks it with the probe)."""
        traces = self._todas("/api/public/traces", {"userId": identidade, "fromTimestamp": hora_iso(inicio),
                                                    "toTimestamp": hora_iso(fim)})
        por_sessao: dict = {}
        for t in traces:
            if not isinstance(t, dict):
                raise RespostaForaDoFormato("trace fora do formato")
            sessao = t.get("sessionId")
            if not isinstance(sessao, str) or not sessao:
                continue  # trace without a session: it is not a conversation to fetch
            por_sessao.setdefault(sessao, []).append(t)
        saida = []
        for sessao, ts in sorted(por_sessao.items()):
            donos = {t["userId"].strip() for t in ts if isinstance(t.get("userId"), str) and t["userId"].strip()}
            horas = sorted(t["timestamp"] for t in ts if isinstance(t.get("timestamp"), str))
            saida.append({"sessao": sessao, "identidade": next(iter(donos)) if len(donos) == 1 else None,
                          "superficie": None, "inicio": horas[0] if horas else None,
                          "fim": horas[-1] if horas else None})
        return saida

    @staticmethod
    def _registro(o, trace_id: str, sessao) -> dict:
        if not isinstance(o, dict) or not isinstance(o.get("id"), str) or not o["id"]:
            raise RespostaForaDoFormato(f"trace {trace_id}: observação sem id")
        meta = o.get("metadata")
        meta = {} if meta is None else meta
        if not isinstance(meta, dict):
            raise RespostaForaDoFormato(f"observação {o['id']}: metadata não é um objeto")
        atributos = meta.get("attributes") if isinstance(meta.get("attributes"), dict) else meta
        atributos = dict(atributos)
        for campo in ("input", "output"):
            if o.get(campo) is not None and campo not in atributos:
                atributos[campo] = o[campo]
        evento = atributos.get("event.name") or o.get("name")
        seq = atributos.get("event.sequence")
        if isinstance(seq, str) and seq.isdigit():
            seq = int(seq)
        return {"evento": evento, "em": atributos.get("event.timestamp") or o.get("startTime"),
                "atributos": atributos, "ref": f"{trace_id}/{o['id']}", "sessao": sessao,
                "sequencia": seq if isinstance(seq, int) and not isinstance(seq, bool) else None}
