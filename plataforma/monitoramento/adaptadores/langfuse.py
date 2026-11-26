"""Adaptador de exemplo: Langfuse, pela API pública de leitura (D55; o nome da ferramenta só aqui, D4).

Os eventos e atributos são os da telemetria do Claude: https://code.claude.com/docs/en/monitoring-usage e
https://claude.com/docs/cowork/monitoring.md (lidas em 2026-11-25). O texto da fala e da resposta só vem com as opções
de conteúdo ligadas (no Code, `OTEL_LOG_USER_PROMPTS` e `OTEL_LOG_ASSISTANT_RESPONSES`; no Cowork, `otlpContentCapture`).

As duas operações: `buscar_registros` (os eventos de uma sessão) e `listar_sessoes_do_usuario` (as sessões de uma
pessoa, pelos traces com o `userId` dela).

O caminho, NÃO CONFIRMADO contra uma instância real (a sessão 2 confere):
1. `GET <endereço>/api/public/traces?sessionId=<sessão>&fromTimestamp=<início>&toTimestamp=<fim>&page=<n>&limit=<n>`
   devolve `{"data": [traces], "meta": {"page", "totalPages"}}`; cada trace tem `id` e `sessionId`;
2. `GET <endereço>/api/public/observations?traceId=<id>&page=<n>&limit=<n>` devolve as observações do trace, cada
   uma com `id`, `name`, `startTime`, `metadata` (os atributos da telemetria, em `metadata.attributes` ou direto em
   `metadata`), `input` e `output`;
3. cada observação vira um registro da interface: o evento é `event.name` ou o `name` da observação; a hora é
   `event.timestamp` ou `startTime`; a sequência é `event.sequence`.
Também NÃO CONFIRMADO: que o `session.id` da telemetria do Claude chegue como `sessionId` do trace, e que os eventos
de log da telemetria (não só os spans) cheguem como observações.

Credencial: autenticação básica com a chave pública e a secreta, lidas do ambiente a cada chamada, pelos nomes das
variáveis (padrão: LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY e LANGFUSE_HOST). Nunca lidas de arquivo, nunca guardadas
no objeto, nunca em mensagem de erro; este módulo não escreve log nem imprime nada. Rede só por `urllib`, sem seguir
redirecionamento e com `http://` só para endereço local. Paginação até `meta.totalPages`; sem ele, falha alto. Cada
registro leva a sessão do trace (`sessionId`), que o núcleo usa como confirmação; o adaptador não a copia do pedido.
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
    """Não segue redirecionamento: o `urllib` reenviaria o `Authorization` ao endereço novo (I4 da crítica). O 3xx
    volta como status e vira `ErroDeFonte`."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_ABRIDOR = urllib.request.build_opener(_SemRedirecionar)


def transporte_urllib(url: str, cabecalhos: dict, tempo_limite: float) -> tuple:
    """GET pela biblioteca padrão, sem seguir redirecionamento. Devolve (status, corpo em bytes). O corpo de erro
    não é lido: pode ecoar o pedido."""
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
        """Todas as páginas, até `meta.totalPages` (I6 da crítica): sem esse número, falha alto, porque não há como
        saber se a lista acabou; página vazia antes do fim também falha alto."""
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
        """As sessões de uma pessoa: `GET /api/public/traces?userId=<identidade>&fromTimestamp&toTimestamp`, com a
        paginação até o fim, agrupadas pelo `sessionId` de cada trace. O dono é o `userId` que a ferramenta devolve no
        trace (nunca a identidade pedida); a sessão com traces de dois donos sai sem dono. NÃO CONFIRMADO contra uma
        instância real: que a identidade da telemetria do Claude chegue como `userId` do trace (depende de como o
        coletor grava; a configuração confere com a sonda)."""
        traces = self._todas("/api/public/traces", {"userId": identidade, "fromTimestamp": hora_iso(inicio),
                                                    "toTimestamp": hora_iso(fim)})
        por_sessao: dict = {}
        for t in traces:
            if not isinstance(t, dict):
                raise RespostaForaDoFormato("trace fora do formato")
            sessao = t.get("sessionId")
            if not isinstance(sessao, str) or not sessao:
                continue  # trace sem sessão: não é uma conversa que se busque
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
