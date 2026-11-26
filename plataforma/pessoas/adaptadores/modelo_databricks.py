"""Adaptador da chamada de modelo no Claude servido pela plataforma de dados Databricks (`provedor: databricks`; fase 4).
Só biblioteca padrão: a requisição sai por HTTP cru (`urllib`), porque o módulo não instala pacote.

- **O endpoint** é o de serving do workspace, `https://<workspace>/serving-endpoints/<nome>/invocations`, no formato de
  chat (`messages`, com o `system` como a primeira mensagem). Vem da configuração (`endpoint`), nunca do código;
- **o token** (um token de acesso do workspace, ou o da identidade de serviço) chega a cada chamada pelo `modelo.Modelo`,
  que o lê da variável de ambiente, e só vai no cabeçalho `Authorization: Bearer`. Nunca na configuração nem no erro;
- **o modelo** (`modelo`) é o id que vai à tabela de preços (`precos/1`): o endpoint tem o nome do workspace, e o custo
  sai pelo preço do id. O preço da plataforma de dados é outro (cobrança por uso da própria plataforma): o custo
  calculado é uma estimativa pelo preço de API, A_CONFIRMAR na fase 8;
- **a saída estruturada:** com o `esquema` e `saida_estruturada: true`, o corpo leva `response_format` (`json_schema`).
  Desligada por padrão até a fase 8 confirmar que o endpoint a aceita; o código confere a resposta de qualquer jeito;
- **o uso:** `usage.prompt_tokens` e `completion_tokens`; o cache lido, quando vem (`prompt_tokens_details.cached_tokens`),
  sai da entrada e vai ao `tokens_cache_lido`. O cache gravado não vem: fica 0;
- **erros:** o status HTTP, o corte por tamanho (`finish_reason: length`) e o filtro (`content_filter`) viram
  `ErroDoServico` com texto fixo. Nunca o corpo da resposta, o pedido nem o token. No corte e no filtro, a exceção
  leva o uso (sem texto) e o motivo, que o `modelo.Modelo` passa adiante (crítica da fase 7);
- **nenhum teste usa a rede:** `enviar_http` é injetável, e o padrão (`_enviar_urllib`) só roda na Instalação.

A_CONFIRMAR na fase 8 (com o `get-open-api` do endpoint da Instalação): o formato exato da resposta do Claude servido
(o `content` em texto ou em blocos; os campos de cache no `usage`) e se o `response_format` é aceito.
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
    """O serviço não respondeu como devia. A mensagem é fixa: nunca o corpo da resposta nem o token. No corte e no
    filtro, o serviço cobrou: `uso` leva o modelo e os tokens (sem texto) e `motivo` (`cortada` ou `recusada`), para o
    `modelo.Modelo` somar ao custo e marcar a conversa (crítica da fase 7)."""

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
        # sem sistema (a descoberta manda a instrução no pedido), só a mensagem da pessoa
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
        # o corte e o filtro vêm depois do uso: o serviço cobrou, e o uso segue na exceção (crítica da fase 7)
        if fim == "length":
            raise ErroDoServico("a resposta foi cortada no limite de tokens", uso, "cortada")
        if fim == "content_filter":
            raise ErroDoServico("o modelo recusou o pedido", uso, "recusada")
        if isinstance(conteudo, list):  # em blocos: só os de texto
            texto = "".join(b.get("text", "") for b in conteudo if isinstance(b, dict) and b.get("type") == "text")
        elif isinstance(conteudo, str):
            texto = conteudo
        else:
            raise ErroDoServico("a resposta do serviço está fora do formato")
        return {"texto": texto, **uso}
