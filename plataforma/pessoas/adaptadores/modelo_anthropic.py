"""Adaptador da chamada de modelo na Messages API da Anthropic (exemplo da Instalação da Indicium; M26, frente 3b).
Só biblioteca padrão: a requisição sai por HTTP cru (`urllib`), porque o módulo não instala pacote.

- **O transporte do `modelo.Modelo`:** `enviar(credencial, sistema, pedido)` devolve {texto, modelo, os tokens}. A
  credencial chega a cada chamada (o `Modelo` a lê do ambiente) e só vai no cabeçalho `x-api-key`;
- **o cache do prefixo:** o `sistema` (as instruções do juiz, iguais em toda chamada) vai com `cache_control`, e o
  dossiê, que muda, vai depois dele. O prazo do cache é da configuração (`cache_ttl`: `5m` ou `1h`);
- **o uso:** `usage.input_tokens`, `output_tokens`, `cache_read_input_tokens` e o cache gravado por prazo
  (`usage.cache_creation.ephemeral_5m_input_tokens` e `ephemeral_1h_input_tokens`); quando a resposta não separa o
  prazo, vai tudo em `tokens_cache_gravado`, e o `modelo.normalizar` o põe no de 5 minutos. O `modelo` é o da
  resposta: com o recuo (`fallbacks`), é o modelo que respondeu, e todos os tokens da chamada vão para ele;
- **o recuo na recusa:** `fallbacks: "default"`, com o cabeçalho beta, ligado por padrão; a configuração o desliga
  (`fallbacks: null`);
- **erros:** o status HTTP, a recusa e o corte por `max_tokens` viram `ErroDoServico` com texto fixo. Nunca o corpo da
  resposta, o pedido nem a credencial;
- **nenhum teste usa a rede:** `enviar_http` é injetável, e o padrão (`_enviar_urllib`) só roda na Instalação.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

URL = "https://api.anthropic.com/v1/messages"
# N6 da 7a: os dois valores abaixo são A_CONFIRMAR até a primeira chamada real (da orquestradora, com o OK do dono do produto);
# com valor errado, o serviço responde 400, e o erro sai com texto fixo
VERSAO_API = "2026-10-21"
BETA_RECUO = "server-side-fallback-2026-07-01"
MODELO_PADRAO = "claude-sonnet-5-5"  # o modelo do juiz (pecas.md [time])
MAX_TOKENS = 16000
TEMPO_SEGUNDOS = 600
_MODELO = re.compile(r"[a-z0-9][a-z0-9.-]{0,63}")


class ErroDoServico(Exception):
    """O serviço não respondeu como devia. A mensagem é fixa: nunca o corpo da resposta nem a credencial."""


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
        self._enviar_http = enviar_http or _enviar_urllib

    def corpo(self, sistema: str, pedido: str) -> dict:
        controle = {"type": "ephemeral"} if self.cache_ttl == "5m" else {"type": "ephemeral", "ttl": "1h"}
        c = {"model": self.modelo, "max_tokens": self.max_tokens,
             "system": [{"type": "text", "text": sistema, "cache_control": controle}],
             "messages": [{"role": "user", "content": pedido}]}
        if self.fallbacks:
            c["fallbacks"] = self.fallbacks
        return c

    def cabecalhos(self, credencial: str) -> dict:
        cab = {"x-api-key": credencial, "anthropic-version": VERSAO_API, "content-type": "application/json"}
        if self.fallbacks:
            cab["anthropic-beta"] = BETA_RECUO
        return cab

    def enviar(self, credencial: str, sistema: str, pedido: str) -> dict:
        status, bruto = self._enviar_http(URL, self.cabecalhos(credencial),
                                          json.dumps(self.corpo(sistema, pedido), ensure_ascii=False).encode("utf-8"))
        if status != 200:
            raise ErroDoServico(f"o serviço respondeu HTTP {int(status)}")
        try:
            r = json.loads(bruto.decode("utf-8"))
            parada = r.get("stop_reason")
            usos = r["usage"]
            blocos = r["content"]
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ErroDoServico("a resposta do serviço está fora do formato") from None
        if parada == "refusal":
            raise ErroDoServico("o modelo recusou o pedido")
        if parada == "max_tokens":
            raise ErroDoServico("a resposta foi cortada no limite de tokens")
        texto = "".join(b.get("text", "") for b in blocos if isinstance(b, dict) and b.get("type") == "text")
        saida = {"texto": texto, "modelo": r.get("model") or self.modelo,
                 "tokens_entrada": usos.get("input_tokens"), "tokens_saida": usos.get("output_tokens"),
                 "tokens_cache_lido": usos.get("cache_read_input_tokens")}
        por_prazo = usos.get("cache_creation")
        if isinstance(por_prazo, dict) and ("ephemeral_5m_input_tokens" in por_prazo
                                            or "ephemeral_1h_input_tokens" in por_prazo):
            saida["tokens_cache_gravado_5m"] = por_prazo.get("ephemeral_5m_input_tokens")
            saida["tokens_cache_gravado_1h"] = por_prazo.get("ephemeral_1h_input_tokens")
        else:
            saida["tokens_cache_gravado"] = usos.get("cache_creation_input_tokens")
        return saida
