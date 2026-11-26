"""Adapter for the model call on Anthropic's Messages API (`provedor: anthropic`; M26, front 3b, and phase 4).
Standard library only: the request goes out over raw HTTP (`urllib`), because the module does not install packages.

- **The `modelo.Modelo` transport:** `enviar(credencial, sistema, pedido)` returns {texto, modelo, the tokens}. The
  credential arrives on every call (the `Modelo` reads it from the environment) and only goes in the `x-api-key` header;
- **the prefix cache:** the `sistema` (the judge's instructions, the same on every call) goes with `cache_control`, and
  the dossier, which changes, goes after it. The cache duration comes from the configuration (`cache_ttl`: `5m` or `1h`);
- **the usage:** `usage.input_tokens`, `output_tokens`, `cache_read_input_tokens` and the written cache by duration
  (`usage.cache_creation.ephemeral_5m_input_tokens` and `ephemeral_1h_input_tokens`); when the response does not split
  the duration, everything goes in `tokens_cache_gravado`, and `modelo.normalizar` puts it in the 5-minute one. The
  `modelo` is the response's: with the fallback (`fallbacks`), it is the model that responded, and all the call's
  tokens go to it;
- **the fallback on refusal:** `fallbacks: "default"`, with the beta header, on by default; the configuration turns it
  off (`fallbacks: null`);
- **structured output (phase 4):** with the call's `esquema`, the body carries `output_config.format` (`json_schema`),
  and the model responds only with the JSON. The configuration turns it off (`saida_estruturada: false`); the code
  checks the response either way. `esforco` (`low` to `max`) goes in `output_config.effort`; without it, the model's
  default holds. No `temperature`, `top_p` or `top_k` (the API version refuses them) and no `thinking` (the model's
  default, adaptive);
- **errors:** the HTTP status, the refusal and the cut at `max_tokens` become `ErroDoServico` with a fixed text. Never
  the response body, the request or the credential. On refusal and cut, the service charged: the exception carries the
  usage (without text) and the reason, and `modelo.Modelo` passes them on (phase 7 critique);
- **no test uses the network:** `enviar_http` is injectable, and the default (`_enviar_urllib`) only runs at the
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
VERSAO_API = "2026-10-21"
BETA_RECUO = "server-side-fallback-2026-07-01"
MODELO_PADRAO = "claude-sonnet-5-5"  # the judge's model (pecas.md [time])
MAX_TOKENS = 16000
ESFORCOS = ("low", "medium", "high", "xhigh", "max")
TEMPO_SEGUNDOS = 600
_MODELO = re.compile(r"[a-z0-9][a-z0-9.-]{0,63}")


class ErroDoServico(Exception):
    """The service did not respond as it should. The message is fixed: never the response body or the credential. On a
    cut or refused response, the service charged: `uso` carries the model and the tokens (without text) and `motivo`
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


class Adaptador:
    NOME = "anthropic"

    def __init__(self, config: dict | None = None, enviar_http=None):
        config = dict(config or {})
        self.modelo = config.get("modelo", MODELO_PADRAO)
        if not isinstance(self.modelo, str) or not _MODELO.fullmatch(self.modelo):
            raise ValueError("modelo: o identificador do modelo, só minúsculas, dígitos, ponto e hífen")
        self.cache_ttl = config.get("cache_ttl", "5m")
        if self.cache_ttl not in ("5m", "1h"):
            raise ValueError("cache_ttl: 5m ou 1h")
        self.max_tokens = config.get("max_tokens", MAX_TOKENS)
        if isinstance(self.max_tokens, bool) or not isinstance(self.max_tokens, int) or not 1 <= self.max_tokens:
            raise ValueError("max_tokens: um inteiro de 1 em diante")
        self.fallbacks = config.get("fallbacks", "default")
        if self.fallbacks not in ("default", None):
            raise ValueError("fallbacks: default ou nulo")
        self.saida_estruturada = config.get("saida_estruturada", True)
        if not isinstance(self.saida_estruturada, bool):
            raise ValueError("saida_estruturada: verdadeiro ou falso")
        self.esforco = config.get("esforco")
        if self.esforco is not None and self.esforco not in ESFORCOS:
            raise ValueError("esforco: low, medium, high, xhigh, max ou nulo")
        self._enviar_http = enviar_http or _enviar_urllib

    def corpo(self, sistema: str, pedido: str, esquema: dict | None = None) -> dict:
        controle = {"type": "ephemeral"} if self.cache_ttl == "5m" else {"type": "ephemeral", "ttl": "1h"}
        c = {"model": self.modelo, "max_tokens": self.max_tokens,
             "messages": [{"role": "user", "content": pedido}]}
        if sistema:  # discovery sends the instruction in the request, without a system: the service refuses the empty text block
            c["system"] = [{"type": "text", "text": sistema, "cache_control": controle}]
        if self.fallbacks:
            c["fallbacks"] = self.fallbacks
        saida = {}
        if esquema is not None and self.saida_estruturada:
            saida["format"] = {"type": "json_schema", "schema": esquema}
        if self.esforco:
            saida["effort"] = self.esforco
        if saida:
            c["output_config"] = saida
        return c

    def cabecalhos(self, credencial: str) -> dict:
        cab = {"x-api-key": credencial, "anthropic-version": VERSAO_API, "content-type": "application/json"}
        if self.fallbacks:
            cab["anthropic-beta"] = BETA_RECUO
        return cab

    def enviar(self, credencial: str, sistema: str, pedido: str, esquema: dict | None = None) -> dict:
        status, bruto = self._enviar_http(URL, self.cabecalhos(credencial),
                                          json.dumps(self.corpo(sistema, pedido, esquema),
                                                     ensure_ascii=False).encode("utf-8"))
        if status != 200:
            raise ErroDoServico(f"o serviço respondeu HTTP {int(status)}")
        try:
            r = json.loads(bruto.decode("utf-8"))
            parada = r.get("stop_reason")
            usos = r["usage"]
            blocos = r["content"]
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ErroDoServico("a resposta do serviço está fora do formato") from None
        if not isinstance(usos, dict):
            raise ErroDoServico("a resposta do serviço está fora do formato")
        saida = {"modelo": r.get("model") or self.modelo,
                 "tokens_entrada": usos.get("input_tokens"), "tokens_saida": usos.get("output_tokens"),
                 "tokens_cache_lido": usos.get("cache_read_input_tokens")}
        por_prazo = usos.get("cache_creation")
        if isinstance(por_prazo, dict) and ("ephemeral_5m_input_tokens" in por_prazo
                                            or "ephemeral_1h_input_tokens" in por_prazo):
            saida["tokens_cache_gravado_5m"] = por_prazo.get("ephemeral_5m_input_tokens")
            saida["tokens_cache_gravado_1h"] = por_prazo.get("ephemeral_1h_input_tokens")
        else:
            saida["tokens_cache_gravado"] = usos.get("cache_creation_input_tokens")
        # the refusal and the cut come after the usage: the service charged, and the usage goes along in the exception (phase 7 critique)
        if parada == "refusal":
            raise ErroDoServico("o modelo recusou o pedido", saida, "recusada")
        if parada == "max_tokens":
            raise ErroDoServico("a resposta foi cortada no limite de tokens", saida, "cortada")
        saida["texto"] = "".join(b.get("text", "") for b in blocos
                                 if isinstance(b, dict) and b.get("type") == "text")
        return saida
