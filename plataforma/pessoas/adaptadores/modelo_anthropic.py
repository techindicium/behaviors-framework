"""Adapter for the model call on Anthropic's Messages API (`provider: anthropic`; M26, front 3b, and phase 4).
Standard library only: the request goes out over raw HTTP (`urllib`), because the module does not install packages.

- **The `modelo.Model` transport:** `send(credential, system, prompt)` returns {text, model, the tokens}. The
  credential arrives on every call (the `Model` reads it from the environment) and only goes in the `x-api-key` header;
- **the prefix cache:** the `system` (the judge's instructions, the same on every call) goes with `cache_control`, and
  the dossier, which changes, goes after it. The cache duration comes from the configuration (`cache_ttl`: `5m` or `1h`);
- **the usage:** `usage.input_tokens`, `output_tokens`, `cache_read_input_tokens` and the written cache by duration
  (`usage.cache_creation.ephemeral_5m_input_tokens` and `ephemeral_1h_input_tokens`); when the response does not split
  the duration, everything goes in `cache_write_tokens`, and `modelo.normalize` puts it in the 5-minute one. The
  `model` is the response's: with the fallback (`fallbacks`), it is the model that responded, and all the call's
  tokens go to it;
- **the fallback on refusal:** `fallbacks: "default"`, with the beta header, on by default; the configuration turns it
  off (`fallbacks: null`);
- **structured output (phase 4):** with the call's `schema`, the body carries `output_config.format` (`json_schema`),
  and the model responds only with the JSON. The configuration turns it off (`structured_output: false`); the code
  checks the response either way. `effort` (`low` to `max`) goes in `output_config.effort`; without it, the model's
  default holds. No `temperature`, `top_p` or `top_k` (the API version refuses them) and no `thinking` (the model's
  default, adaptive);
- **errors:** the HTTP status, the refusal and the cut at `max_tokens` become `ServiceError` with a fixed text. Never
  the response body, the request or the credential. On refusal and cut, the service charged: the exception carries the
  usage (without text) and the reason, and `modelo.Model` passes them on (phase 7 critique);
- **no test uses the network:** `send_http` is injectable, and the default (`_send_urllib`) only runs at the
  Installation.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

URL = "https://api.anthropic.com/v1/messages"
# N6 of 7a: the two values below match the API reference checked in phase 4 (2026-11-25: version 2026-10-21,
# the `fallbacks: "default"` fallback with that beta, `claude-sonnet-5-5`); they stay A_CONFIRMAR until the first real
# call (phase 8, with the product owner's OK). With a wrong value, the service responds 400, and the error goes out with a fixed text
API_VERSION = "2026-10-21"
BETA_FALLBACK = "server-side-fallback-2026-07-01"
DEFAULT_MODEL = "claude-sonnet-5-5"  # the judge's model (pecas.md [time])
MAX_TOKENS = 16000
EFFORTS = ("low", "medium", "high", "xhigh", "max")
TIMEOUT_SECONDS = 600
_MODEL = re.compile(r"[a-z0-9][a-z0-9.-]{0,63}")


class ServiceError(Exception):
    """The service did not respond as it should. The message is fixed: never the response body or the credential. On a
    cut or refused response, the service charged: `usage` carries the model and the tokens (without text) and `reason`
    (`cortada` or `recusada`), for `modelo.Model` to add to the cost and mark the conversation (phase 7 critique)."""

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


class Adapter:
    NAME = "anthropic"

    def __init__(self, config: dict | None = None, send_http=None):
        config = dict(config or {})
        self.model = config.get("model", DEFAULT_MODEL)
        if not isinstance(self.model, str) or not _MODEL.fullmatch(self.model):
            raise ValueError("model: o identificador do modelo, só minúsculas, dígitos, ponto e hífen")
        self.cache_ttl = config.get("cache_ttl", "5m")
        if self.cache_ttl not in ("5m", "1h"):
            raise ValueError("cache_ttl: 5m ou 1h")
        self.max_tokens = config.get("max_tokens", MAX_TOKENS)
        if isinstance(self.max_tokens, bool) or not isinstance(self.max_tokens, int) or not 1 <= self.max_tokens:
            raise ValueError("max_tokens: um inteiro de 1 em diante")
        self.fallbacks = config.get("fallbacks", "default")
        if self.fallbacks not in ("default", None):
            raise ValueError("fallbacks: default ou nulo")
        self.structured_output = config.get("structured_output", True)
        if not isinstance(self.structured_output, bool):
            raise ValueError("structured_output: verdadeiro ou falso")
        self.effort = config.get("effort")
        if self.effort is not None and self.effort not in EFFORTS:
            raise ValueError("effort: low, medium, high, xhigh, max ou nulo")
        self._send_http = send_http or _send_urllib

    def body(self, system: str, prompt: str, schema: dict | None = None) -> dict:
        cache_control = {"type": "ephemeral"} if self.cache_ttl == "5m" else {"type": "ephemeral", "ttl": "1h"}
        c = {"model": self.model, "max_tokens": self.max_tokens,
             "messages": [{"role": "user", "content": prompt}]}
        if system:  # discovery sends the instruction in the request, without a system: the service refuses the empty text block
            c["system"] = [{"type": "text", "text": system, "cache_control": cache_control}]
        if self.fallbacks:
            c["fallbacks"] = self.fallbacks
        out = {}
        if schema is not None and self.structured_output:
            out["format"] = {"type": "json_schema", "schema": schema}
        if self.effort:
            out["effort"] = self.effort
        if out:
            c["output_config"] = out
        return c

    def headers(self, credential: str) -> dict:
        hdrs = {"x-api-key": credential, "anthropic-version": API_VERSION, "content-type": "application/json"}
        if self.fallbacks:
            hdrs["anthropic-beta"] = BETA_FALLBACK
        return hdrs

    def send(self, credential: str, system: str, prompt: str, schema: dict | None = None) -> dict:
        status, raw = self._send_http(URL, self.headers(credential),
                                          json.dumps(self.body(system, prompt, schema),
                                                     ensure_ascii=False).encode("utf-8"))
        if status != 200:
            raise ServiceError(f"o serviço respondeu HTTP {int(status)}")
        try:
            r = json.loads(raw.decode("utf-8"))
            stop = r.get("stop_reason")
            usage_raw = r["usage"]
            blocks = r["content"]
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ServiceError("a resposta do serviço está fora do formato") from None
        if not isinstance(usage_raw, dict):
            raise ServiceError("a resposta do serviço está fora do formato")
        out = {"model": r.get("model") or self.model,
               "input_tokens": usage_raw.get("input_tokens"), "output_tokens": usage_raw.get("output_tokens"),
               "cache_read_tokens": usage_raw.get("cache_read_input_tokens")}
        by_duration = usage_raw.get("cache_creation")
        if isinstance(by_duration, dict) and ("ephemeral_5m_input_tokens" in by_duration
                                            or "ephemeral_1h_input_tokens" in by_duration):
            out["cache_write_5m_tokens"] = by_duration.get("ephemeral_5m_input_tokens")
            out["cache_write_1h_tokens"] = by_duration.get("ephemeral_1h_input_tokens")
        else:
            out["cache_write_tokens"] = usage_raw.get("cache_creation_input_tokens")
        # the refusal and the cut come after the usage: the service charged, and the usage goes along in the exception (phase 7 critique)
        if stop == "refusal":
            raise ServiceError("o modelo recusou o pedido", out, "recusada")
        if stop == "max_tokens":
            raise ServiceError("a resposta foi cortada no limite de tokens", out, "cortada")
        out["text"] = "".join(b.get("text", "") for b in blocks
                               if isinstance(b, dict) and b.get("type") == "text")
        return out
