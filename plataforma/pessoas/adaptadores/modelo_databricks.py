"""Adapter for the model call on Claude served by the Databricks data platform (`provedor: databricks`; phase 4).
Standard library only: the request goes out over raw HTTP (`urllib`), because the module does not install packages.

- **The endpoint** is the workspace's serving one, `https://<workspace>/serving-endpoints/<nome>/invocations`, in chat
  format (`messages`, with the `system` as the first message). It comes from the configuration (`endpoint`), never
  from the code;
- **the token** (a workspace access token, or the service identity's) arrives on every call through `modelo.Modelo`,
  which reads it from the environment variable, and only goes in the `Authorization: Bearer` header. Never in the
  configuration or in the error;
- **the model** (`modelo`) is the id that goes to the price table (`prices/1`): the endpoint has the workspace's name,
  and the cost goes out at the id's price. The data platform's price is different (usage billing of the platform
  itself): the calculated cost is an estimate at the API price, A_CONFIRMAR in phase 8;
- **structured output:** with the `esquema` and `saida_estruturada: true`, the body carries `response_format`
  (`json_schema`). Off by default until phase 8 confirms the endpoint accepts it; the code checks the response either
  way;
- **the usage:** `usage.prompt_tokens` and `completion_tokens`; the cache read, when present
  (`prompt_tokens_details.cached_tokens`), comes out of the input and goes to `tokens_cache_lido`. The written cache
  does not come: it stays 0;
- **errors:** the HTTP status, the cut by length (`finish_reason: length`) and the filter (`content_filter`) become
  `ErroDoServico` with a fixed text. Never the response body, the request or the token. On the cut and the filter, the
  exception carries the usage (without text) and the reason, which `modelo.Modelo` passes on (phase 7 critique);
- **no test uses the network:** `enviar_http` is injectable, and the default (`_enviar_urllib`) only runs at the
  Installation.

A_CONFIRMAR in phase 8 (with the `get-open-api` of the Installation's endpoint): the exact response format of the
served Claude (the `content` as text or as blocks; the cache fields in `usage`) and whether `response_format` is accepted.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

MODELO_PADRAO = "claude-sonnet-5-5"
MAX_TOKENS = 16000
TEMPO_SEGUNDOS = 600
_ENDPOINT = re.compile(r"https://[A-Za-z0-9.-]+(?::\d{1,5})?/serving-endpoints/[A-Za-z0-9_.-]{1,128}/invocations")
_MODELO = re.compile(r"[a-z0-9][a-z0-9.-]{0,63}")


class ErroDoServico(Exception):
    """The service did not respond as it should. The message is fixed: never the response body or the token. On the
    cut and the filter, the service charged: `uso` carries the model and the tokens (without text) and `motivo`
    (`cortada` or `recusada`), for `modelo.Modelo` to add to the cost and mark the conversation (phase 7 critique)."""

    def __init__(self, mensagem: str, uso: dict | None = None, motivo: str | None = None):
        super().__init__(mensagem)
        self.uso, self.motivo = uso, motivo


def _enviar_urllib(url: str, cabecalhos: dict, corpo: bytes) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=corpo, headers=cabecalhos, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TEMPO_SEGUNDOS) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""


def _inteiro(v) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) else None


class Adaptador:
    NOME = "databricks"

    def __init__(self, config: dict | None = None, enviar_http=None):
        config = dict(config or {})
        self.endpoint = config.get("endpoint")
        if not isinstance(self.endpoint, str) or not _ENDPOINT.fullmatch(self.endpoint):
            raise ValueError("endpoint: https://<workspace>/serving-endpoints/<nome>/invocations")
        self.modelo = config.get("modelo", MODELO_PADRAO)
        if not isinstance(self.modelo, str) or not _MODELO.fullmatch(self.modelo):
            raise ValueError("modelo: o identificador do modelo na tabela de preços, só minúsculas, dígitos, ponto e "
                             "hífen")
        self.max_tokens = config.get("max_tokens", MAX_TOKENS)
        if isinstance(self.max_tokens, bool) or not isinstance(self.max_tokens, int) or not 1 <= self.max_tokens:
            raise ValueError("max_tokens: um inteiro de 1 em diante")
        self.saida_estruturada = config.get("saida_estruturada", False)
        if not isinstance(self.saida_estruturada, bool):
            raise ValueError("saida_estruturada: verdadeiro ou falso")
        self._enviar_http = enviar_http or _enviar_urllib

    def corpo(self, sistema: str, pedido: str, esquema: dict | None = None) -> dict:
        # without a system (discovery sends the instruction in the request), only the person's message
        c = {"messages": ([{"role": "system", "content": sistema}] if sistema else [])
             + [{"role": "user", "content": pedido}], "max_tokens": self.max_tokens}
        if esquema is not None and self.saida_estruturada:
            c["response_format"] = {"type": "json_schema",
                                    "json_schema": {"name": "saida", "schema": esquema, "strict": True}}
        return c

    @staticmethod
    def cabecalhos(token: str) -> dict:
        return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def enviar(self, credencial: str, sistema: str, pedido: str, esquema: dict | None = None) -> dict:
        status, bruto = self._enviar_http(self.endpoint, self.cabecalhos(credencial),
                                          json.dumps(self.corpo(sistema, pedido, esquema),
                                                     ensure_ascii=False).encode("utf-8"))
        if status != 200:
            raise ErroDoServico(f"o serviço respondeu HTTP {int(status)}")
        try:
            r = json.loads(bruto.decode("utf-8"))
            escolha = r["choices"][0]
            conteudo = escolha["message"]["content"]
            fim = escolha.get("finish_reason")
            usos = r["usage"]
            entrada, saida = usos.get("prompt_tokens"), usos.get("completion_tokens")
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            raise ErroDoServico("a resposta do serviço está fora do formato") from None
        detalhes = usos.get("prompt_tokens_details")
        lido = (_inteiro(detalhes.get("cached_tokens")) if isinstance(detalhes, dict) else None) or 0
        entrada = _inteiro(entrada)
        uso = {"modelo": self.modelo, "tokens_entrada": None if entrada is None else max(entrada - lido, 0),
               "tokens_saida": _inteiro(saida), "tokens_cache_lido": lido,
               "tokens_cache_gravado_5m": 0, "tokens_cache_gravado_1h": 0}
        # the cut and the filter come after the usage: the service charged, and the usage goes along in the exception (phase 7 critique)
        if fim == "length":
            raise ErroDoServico("a resposta foi cortada no limite de tokens", uso, "cortada")
        if fim == "content_filter":
            raise ErroDoServico("o modelo recusou o pedido", uso, "recusada")
        if isinstance(conteudo, list):  # in blocks: only the text ones
            texto = "".join(b.get("text", "") for b in conteudo if isinstance(b, dict) and b.get("type") == "text")
        elif isinstance(conteudo, str):
            texto = conteudo
        else:
            raise ErroDoServico("a resposta do serviço está fora do formato")
        return {"texto": texto, **uso}
