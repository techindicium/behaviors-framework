"""Adapter for the model call on Claude served by the Databricks data platform (`provider: databricks`; phase 4).
Standard library only: the request goes out over raw HTTP (`urllib`), because the module does not install packages.

- **The endpoint** is the workspace's serving one, `https://<workspace>/serving-endpoints/<nome>/invocations`, in chat
  format (`messages`, with the `system` as the first message). It comes from the configuration (`endpoint`), never
  from the code;
- **or the Unity Gateway**, `https://<workspace>/ai-gateway/mlflow/v1/chat/completions`, in the same chat format,
  with the gateway's model service in the body (`"model"`). Its three-part name (`<catalog>.<schema>.<service>`)
  comes in `gateway_model`, required with this endpoint and refused with the serving one. The gateway may keep the
  requests and responses in its own payload table: that is the Installation's setting, outside the module;
- **the token** (a workspace access token, or the service identity's) arrives on every call through `model.Model`,
  which reads it from the environment variable, and only goes in the `Authorization: Bearer` header. Never in the
  configuration or in the error;
- **the model** (`model`) is the id that goes to the price table (`prices/1`): the endpoint has the workspace's name,
  and the cost goes out at the id's price. The data platform's price is different (usage billing of the platform
  itself): the calculated cost is an estimate at the API price, TO_CONFIRM in phase 8;
- **structured output:** with the `schema` and `structured_output: true`, the body carries `response_format`
  (`json_schema`). Off by default until phase 8 confirms the endpoint accepts it; the code checks the response either
  way;
- **the prompt cache** (`prompt_cache`, on by default with the gateway, off with the serving endpoint): the system
  goes as a text block marked `cache_control: ephemeral`, so the judge's instructions, the same on every call of the
  run, are read from the cache after the first one. The gateway passes the mark to the provider;
- **the usage:** `usage.prompt_tokens` and `completion_tokens`. The cache read (`cache_read_input_tokens`, or
  `prompt_tokens_details.cached_tokens`) and the cache written (`cache_creation_input_tokens`, split by duration in
  `cache_creation` when it comes) are inside `prompt_tokens`: they come out of the input and go to their own fields;
- **retries:** HTTP 429, 500, 502, 503, 504 and a network failure are tried again, up to `retries` times (default 4),
  waiting 2, 4, 8, 16... seconds (at most 60). Any other status fails at once;
- **errors:** the HTTP status, the cut by length (`finish_reason: length`) and the filter (`content_filter`) become
  `ServiceError` with a fixed text. Never the response body, the request or the token. On the cut and the filter, the
  exception carries the usage (without text) and the reason, which `model.Model` passes on (phase 7 critique);
- **no test uses the network:** `send_http` is injectable, and the default (`_send_urllib`) only runs at the
  Installation.

Confirmed on the gateway (2026-11-27): the system marked with `cache_control` is cached, and `usage` carries
`cache_read_input_tokens` and `cache_creation_input_tokens` (with `cache_creation`), both inside `prompt_tokens`.
TO_CONFIRM on a serving endpoint: the content format and whether `response_format` is accepted.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request

DEFAULT_MODEL = "claude-sonnet-5-5"
MAX_TOKENS = 16000
TIMEOUT_SECONDS = 600
RETRIES = 4
RETRY_STATUSES = (0, 429, 500, 502, 503, 504)  # 0: the network failed before any status
FIRST_WAIT_SECONDS, MAX_WAIT_SECONDS = 2, 60
_HOST = r"https://[A-Za-z0-9.-]+(?::\d{1,5})?"
_ENDPOINT = re.compile(_HOST + r"/serving-endpoints/[A-Za-z0-9_.-]{1,128}/invocations")
_GATEWAY = re.compile(_HOST + r"/ai-gateway/mlflow/v1/chat/completions")
_GATEWAY_MODEL = re.compile(r"[A-Za-z0-9_-]{1,255}\.[A-Za-z0-9_-]{1,255}\.[A-Za-z0-9_-]{1,255}")
_MODEL = re.compile(r"[a-z0-9][a-z0-9.-]{0,63}")


class ServiceError(Exception):
    """The service did not respond as it should. The message is fixed: never the response body or the token. On the
    cut and the filter, the service charged: `usage` carries the model and the tokens (without text) and `reason`
    (`truncated` or `refused`), for `model.Model` to add to the cost and mark the conversation (phase 7 critique)."""

    def __init__(self, message: str, usage: dict | None = None, reason: str | None = None):
        super().__init__(message)
        self.usage, self.reason = usage, reason


def _send_urllib(url: str, headers: dict, body: bytes) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return 0, b""


def _int(v) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) else None


class Adapter:
    NAME = "databricks"

    def __init__(self, config: dict | None = None, send_http=None, sleep=None):
        config = dict(config or {})
        self.endpoint = config.get("endpoint")
        is_gateway = isinstance(self.endpoint, str) and bool(_GATEWAY.fullmatch(self.endpoint))
        if not is_gateway and (not isinstance(self.endpoint, str) or not _ENDPOINT.fullmatch(self.endpoint)):
            raise ValueError("endpoint: https://<workspace>/serving-endpoints/<nome>/invocations or "
                             "https://<workspace>/ai-gateway/mlflow/v1/chat/completions")
        self.gateway_model = config.get("gateway_model")
        if is_gateway and (not isinstance(self.gateway_model, str) or not _GATEWAY_MODEL.fullmatch(self.gateway_model)):
            raise ValueError("gateway_model: the gateway's model service, <catalog>.<schema>.<service>")
        if not is_gateway and self.gateway_model is not None:
            raise ValueError("gateway_model: only with the gateway endpoint")
        self.model = config.get("model", DEFAULT_MODEL)
        if not isinstance(self.model, str) or not _MODEL.fullmatch(self.model):
            raise ValueError("model: o identificador do modelo na tabela de preços, só minúsculas, dígitos, ponto e "
                             "hífen")
        self.max_tokens = config.get("max_tokens", MAX_TOKENS)
        if isinstance(self.max_tokens, bool) or not isinstance(self.max_tokens, int) or not 1 <= self.max_tokens:
            raise ValueError("max_tokens: um inteiro de 1 em diante")
        self.structured_output = config.get("structured_output", False)
        if not isinstance(self.structured_output, bool):
            raise ValueError("structured_output: verdadeiro ou falso")
        self.prompt_cache = config.get("prompt_cache", is_gateway)
        if not isinstance(self.prompt_cache, bool):
            raise ValueError("prompt_cache: true or false")
        self.retries = config.get("retries", RETRIES)
        if isinstance(self.retries, bool) or not isinstance(self.retries, int) or not 0 <= self.retries <= 10:
            raise ValueError("retries: an integer from 0 to 10")
        self._send_http = send_http or _send_urllib
        self._sleep = sleep or time.sleep

    def body(self, system: str, prompt: str, schema: dict | None = None) -> dict:
        # without a system (discovery sends the instruction in the request), only the person's message
        system_content = ([{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
                          if self.prompt_cache else system)
        c = {"messages": ([{"role": "system", "content": system_content}] if system else [])
             + [{"role": "user", "content": prompt}], "max_tokens": self.max_tokens}
        if self.gateway_model is not None:
            c["model"] = self.gateway_model
        if schema is not None and self.structured_output:
            c["response_format"] = {"type": "json_schema",
                                    "json_schema": {"name": "output", "schema": schema, "strict": True}}
        return c

    @staticmethod
    def headers(token: str) -> dict:
        return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def send(self, credential: str, system: str, prompt: str, schema: dict | None = None) -> dict:
        data = json.dumps(self.body(system, prompt, schema), ensure_ascii=False).encode("utf-8")
        for attempt in range(self.retries + 1):
            status, raw = self._send_http(self.endpoint, self.headers(credential), data)
            if status not in RETRY_STATUSES or attempt == self.retries:
                break
            self._sleep(min(FIRST_WAIT_SECONDS * 2 ** attempt, MAX_WAIT_SECONDS))
        if status != 200:
            raise ServiceError(f"o serviço respondeu HTTP {int(status)}")
        try:
            r = json.loads(raw.decode("utf-8"))
            choice = r["choices"][0]
            content = choice["message"]["content"]
            finish = choice.get("finish_reason")
            usage_raw = r["usage"]
            input_tokens, out = usage_raw.get("prompt_tokens"), usage_raw.get("completion_tokens")
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            raise ServiceError("a resposta do serviço está fora do formato") from None
        details = usage_raw.get("prompt_tokens_details")
        cache_read = _int(usage_raw.get("cache_read_input_tokens"))
        if cache_read is None:
            cache_read = (_int(details.get("cached_tokens")) if isinstance(details, dict) else None) or 0
        cache_write = _int(usage_raw.get("cache_creation_input_tokens")) or 0
        split = usage_raw.get("cache_creation")
        write_1h = (_int(split.get("ephemeral_1h_input_tokens")) if isinstance(split, dict) else None) or 0
        write_1h = min(write_1h, cache_write)
        input_tokens = _int(input_tokens)
        # both cache counts are inside `prompt_tokens`: they come out of the input, so nothing is counted twice
        usage = {"model": self.model,
                 "input_tokens": None if input_tokens is None else max(input_tokens - cache_read - cache_write, 0),
                 "output_tokens": _int(out), "cache_read_tokens": cache_read,
                 "cache_write_5m_tokens": cache_write - write_1h, "cache_write_1h_tokens": write_1h}
        # the cut and the filter come after the usage: the service charged, and the usage goes along in the exception (phase 7 critique)
        if finish == "length":
            raise ServiceError("a resposta foi cortada no limite de tokens", usage, "truncated")
        if finish == "content_filter":
            raise ServiceError("o modelo recusou o pedido", usage, "refused")
        if isinstance(content, list):  # in blocks: only the text ones
            text = "".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
        elif isinstance(content, str):
            text = content
        else:
            raise ServiceError("a resposta do serviço está fora do formato")
        return {"text": text, **usage}
