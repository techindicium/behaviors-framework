"""Adaptador da chamada de modelo na Messages API da Anthropic (`provedor: anthropic`; M26, frente 3b, e fase 4).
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
- **a saída estruturada (fase 4):** com o `esquema` da chamada, o corpo leva `output_config.format` (`json_schema`), e o
  modelo responde só o JSON. A configuração a desliga (`saida_estruturada: false`); o código confere a resposta de
  qualquer jeito. `esforco` (`low` a `max`) vai em `output_config.effort`; sem ele, vale o padrão do modelo. Sem
  `temperature`, `top_p` nem `top_k` (a versão da API os recusa) e sem `thinking` (o padrão do modelo, adaptativo);
- **erros:** o status HTTP, a recusa e o corte por `max_tokens` viram `ErroDoServico` com texto fixo. Nunca o corpo da
  resposta, o pedido nem a credencial. Na recusa e no corte, o serviço cobrou: a exceção leva o uso (sem texto) e o
  motivo, e o `modelo.Modelo` os passa adiante (crítica da fase 7);
- **nenhum teste usa a rede:** `enviar_http` é injetável, e o padrão (`_enviar_urllib`) só roda na Instalação.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

URL = "https://api.anthropic.com/v1/messages"
# N6 da 7a: os dois valores abaixo batem com a referência da API conferida na fase 4 (2026-11-25: a versão 2026-10-21,
# o recuo `fallbacks: "default"` com esse beta, o `claude-sonnet-5-5`); ficam A_CONFIRMAR até a primeira chamada real
# (fase 8, com o OK do dono do produto). Com valor errado, o serviço responde 400, e o erro sai com texto fixo
VERSAO_API = "2026-10-21"
BETA_RECUO = "server-side-fallback-2026-07-01"
MODELO_PADRAO = "claude-sonnet-5-5"  # o modelo do juiz (pecas.md [time])
MAX_TOKENS = 16000
ESFORCOS = ("low", "medium", "high", "xhigh", "max")
TEMPO_SEGUNDOS = 600
_MODELO = re.compile(r"[a-z0-9][a-z0-9.-]{0,63}")


class ErroDoServico(Exception):
    """O serviço não respondeu como devia. A mensagem é fixa: nunca o corpo da resposta nem a credencial. Na resposta
    cortada ou recusada, o serviço cobrou: `uso` leva o modelo e os tokens (sem texto) e `motivo` (`cortada` ou
    `recusada`), para o `modelo.Modelo` somar ao custo e marcar a conversa (crítica da fase 7)."""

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
        if sistema:  # a descoberta manda a instrução no pedido, sem sistema: o serviço recusa o bloco de texto vazio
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
        # a recusa e o corte vêm depois do uso: o serviço cobrou, e o uso segue na exceção (crítica da fase 7)
        if parada == "refusal":
            raise ErroDoServico("o modelo recusou o pedido", saida, "recusada")
        if parada == "max_tokens":
            raise ErroDoServico("a resposta foi cortada no limite de tokens", saida, "cortada")
        saida["texto"] = "".join(b.get("text", "") for b in blocos
                                 if isinstance(b, dict) and b.get("type") == "text")
        return saida
