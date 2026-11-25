"""Adaptador do export OpenTelemetry em arquivos: os logs (eventos) OTLP em JSON, como a telemetria do Claude os emite.

Fontes lidas em 2026-11-25:
- a telemetria do Claude Code: https://code.claude.com/docs/en/monitoring-usage (os eventos `claude_code.user_prompt`,
  `claude_code.assistant_response`, `claude_code.tool_result`, `claude_code.tool_decision`, `claude_code.api_request`
  e `claude_code.subagent_completed`; os atributos padrão `session.id`, `user.email`, `user.account_uuid`,
  `user.account_id`, `event.timestamp` e `event.sequence`; o `service.name` `claude-code`, e `claude-code-desktop`
  na aba Code do app);
- a do Cowork: https://claude.com/docs/cowork/monitoring.md (os mesmos eventos, sem o prefixo; o `service.name`
  `cowork`; o `enduser.id` no lugar das contas nas implantações de terceiros);
- o formato OTLP em JSON: https://opentelemetry.io/docs/specs/otlp/#json-protobuf-encoding (`resourceLogs` →
  `scopeLogs` → `logRecords`; cada atributo é `{key, value}`, com o valor num `AnyValue`: `stringValue`, `intValue`
  em texto, `boolValue`, `doubleValue`, `arrayValue`, `kvlistValue`, `bytesValue`; a hora em `timeUnixNano`, texto).

**O texto da conversa não vem por padrão.** Sem as opções de conteúdo, o `prompt` não existe e o `response` chega como
`<REDACTED>`; a sonda do texto (`plataforma/pessoas/fontes/sonda.py`) diz qual ligar:
- no Code: `OTEL_LOG_USER_PROMPTS=1` traz a fala da pessoa (e, sem `OTEL_LOG_ASSISTANT_RESPONSES`, também a resposta);
  `OTEL_LOG_ASSISTANT_RESPONSES=1` traz a resposta; `OTEL_LOG_TOOL_DETAILS=1` traz a entrada das ferramentas;
- no Cowork: a chave gerenciada `otlpContentCapture` com `userPrompts` (e `assistantResponses`; `toolDetails` para as
  ferramentas).

Como lê: a pasta que a configuração dá (o exportador de arquivo de um coletor, ou um export para um storage), os
arquivos `*.json`, `*.jsonl` e `*.ndjson`; cada valor JSON é um `ExportLogsServiceRequest` (`{"resourceLogs": [...]}`).
O que não é log (`resourceSpans`, `resourceMetrics`) fica de fora. Cada registro de log vira um registro da interface:
o evento é o atributo `event.name` (ou o corpo, se for texto), a hora é `event.timestamp` (ou `timeUnixNano`), os
atributos são os do recurso mais os do registro (os do registro valem), e o `ref` é o arquivo, a linha e a posição.
A pessoa é `user.email`, `user.account_uuid`, `user.account_id` ou `enduser.id` (a lista se troca no parâmetro
`campos_pessoa`); o `user.id` é um id anônimo do aparelho e não conta.

O resto (a pasta, a listagem por pessoa, a busca, as regras de leitura) é o do adaptador genérico (`generico.py`).
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone

from ..interface import RespostaForaDoFormato
from . import generico

PESSOA_PADRAO = ("user.email", "user.account_uuid", "user.account_id", "enduser.id")
SUPERFICIE_DO_SERVICO = {"claude-code": "code", "claude-code-desktop": "code", "cowork": "cowork"}
OUTROS_SINAIS = ("resourceSpans", "resourceMetrics", "resourceProfiles")


def valor(v):
    """O `AnyValue` do OTLP em JSON para o valor Python. Vazio vira None."""
    if not isinstance(v, dict):
        raise RespostaForaDoFormato("valor de atributo fora do AnyValue do OTLP")
    if "stringValue" in v:
        return v["stringValue"]
    if "boolValue" in v:
        return bool(v["boolValue"])
    if "intValue" in v:
        try:
            return int(v["intValue"])
        except (TypeError, ValueError):
            raise RespostaForaDoFormato("intValue que não é inteiro") from None
    if "doubleValue" in v:
        return v["doubleValue"]
    if "arrayValue" in v:
        return [valor(x) for x in (v["arrayValue"] or {}).get("values") or []]
    if "kvlistValue" in v:
        return atributos((v["kvlistValue"] or {}).get("values") or [])
    if "bytesValue" in v:
        return base64.b64decode(v["bytesValue"]).hex() if isinstance(v["bytesValue"], str) else None
    return None


def atributos(lista) -> dict:
    """A lista `[{key, value}]` do OTLP para um dicionário."""
    if lista is None:
        return {}
    if not isinstance(lista, list):
        raise RespostaForaDoFormato("atributos do OTLP fora de uma lista")
    saida = {}
    for kv in lista:
        if not isinstance(kv, dict) or not isinstance(kv.get("key"), str):
            raise RespostaForaDoFormato("atributo do OTLP sem key")
        saida[kv["key"]] = valor(kv.get("value") or {})
    return saida


def _hora_do_nano(nano) -> str | None:
    if isinstance(nano, str) and nano.strip().isdigit():
        nano = int(nano.strip())
    if isinstance(nano, bool) or not isinstance(nano, int) or nano <= 0:
        return None
    d = datetime.fromtimestamp(nano // 1000 / 1_000_000, tz=timezone.utc)
    return generico.hora_iso_fina(d)


def mapeamento(campos_pessoa=PESSOA_PADRAO, arquivos: str = "*.json*") -> dict:
    """O mapeamento fixo do formato achatado que `itens` entrega."""
    return {"esquema": generico.ESQUEMA, "origem": {"arquivos": arquivos},
            "campos": {"sessao": "sessao", "pessoa": [f"atributos/{c}" for c in campos_pessoa], "hora": "hora",
                       "evento": "evento", "atributos": "atributos", "sequencia": "sequencia",
                       "superficie": "atributos/service.name"},
            "hora": "iso", "superficie": {"valores": dict(SUPERFICIE_DO_SERVICO)}}


class Adaptador(generico.Adaptador):
    nome = "otlp_arquivo"

    def __init__(self, pasta, campos_pessoa=PESSOA_PADRAO, arquivos: str = "*.json*"):
        if isinstance(campos_pessoa, str) or not campos_pessoa \
                or not all(isinstance(c, str) and c.strip() for c in campos_pessoa):
            raise generico.MapeamentoRecusado("campos_pessoa: uma lista de nomes de atributo")
        super().__init__(mapeamento(tuple(campos_pessoa), arquivos), pasta)

    def itens(self, obj, ref: str):
        """Cada registro de log de um `ExportLogsServiceRequest`, achatado: {evento, hora, atributos, sessao,
        sequencia}."""
        if not isinstance(obj, dict):
            raise RespostaForaDoFormato(f"{ref}: não é um objeto OTLP")
        if "resourceLogs" not in obj:
            if any(s in obj for s in OUTROS_SINAIS):
                return  # traços e métricas: outro sinal
            raise RespostaForaDoFormato(f"{ref}: não é um export de logs OTLP (falta resourceLogs)")
        if not isinstance(obj["resourceLogs"], list):
            raise RespostaForaDoFormato(f"{ref}: resourceLogs não é uma lista")
        n = 0
        for rl in obj["resourceLogs"]:
            recurso = atributos(((rl or {}).get("resource") or {}).get("attributes"))
            for sl in (rl or {}).get("scopeLogs") or []:
                for lr in (sl or {}).get("logRecords") or []:
                    n += 1
                    if not isinstance(lr, dict):
                        raise RespostaForaDoFormato(f"{ref}:{n}: registro de log fora do formato")
                    atrs = {**recurso, **atributos(lr.get("attributes"))}
                    corpo = lr.get("body")
                    corpo = valor(corpo) if isinstance(corpo, dict) else None
                    evento = atrs.get("event.name") or (corpo if isinstance(corpo, str) else None)
                    hora = atrs.get("event.timestamp") or _hora_do_nano(lr.get("timeUnixNano")) \
                        or _hora_do_nano(lr.get("observedTimeUnixNano"))
                    yield {"evento": evento, "hora": hora, "atributos": atrs, "sessao": atrs.get("session.id"),
                           "sequencia": atrs.get("event.sequence")}, f"{ref}:{n}"
