"""Adapter for the OpenTelemetry export in files: the OTLP logs (events) in JSON, as the Claude telemetry emits them.

Sources read on 2026-11-25:
- the Claude Code telemetry: https://code.claude.com/docs/en/monitoring-usage (the events `claude_code.user_prompt`,
  `claude_code.assistant_response`, `claude_code.tool_result`, `claude_code.tool_decision`, `claude_code.api_request`
  and `claude_code.subagent_completed`; the standard attributes `session.id`, `user.email`, `user.account_uuid`,
  `user.account_id`, `event.timestamp` and `event.sequence`; the `service.name` `claude-code`, and `claude-code-desktop`
  in the app's Code tab);
- the Cowork one: https://claude.com/docs/cowork/monitoring.md (the same events, without the prefix; the
  `service.name` `cowork`; `enduser.id` in place of the accounts in third-party deployments);
- the OTLP format in JSON: https://opentelemetry.io/docs/specs/otlp/#json-protobuf-encoding (`resourceLogs` →
  `scopeLogs` → `logRecords`; each attribute is `{key, value}`, with the value in an `AnyValue`: `stringValue`,
  `intValue` as text, `boolValue`, `doubleValue`, `arrayValue`, `kvlistValue`, `bytesValue`; the time in
  `timeUnixNano`, as text).

**The conversation text does not come by default.** Without the content options, `prompt` does not exist and
`response` arrives as `<REDACTED>`; the text probe (`plataforma/pessoas/fontes/sonda.py`) says which one to turn on:
- in Code: `OTEL_LOG_USER_PROMPTS=1` brings the person's words (and, without `OTEL_LOG_ASSISTANT_RESPONSES`, also the
  answer); `OTEL_LOG_ASSISTANT_RESPONSES=1` brings the answer; `OTEL_LOG_TOOL_DETAILS=1` brings the tool inputs;
- in Cowork: the managed key `otlpContentCapture` with `userPrompts` (and `assistantResponses`; `toolDetails` for the
  tools).

How it reads: the folder the configuration gives (a collector's file exporter, or an export to a storage), the
`*.json`, `*.jsonl` and `*.ndjson` files; each JSON value is an `ExportLogsServiceRequest` (`{"resourceLogs": [...]}`).
What is not a log (`resourceSpans`, `resourceMetrics`) is left out. Each log record becomes an interface record:
the event is the `event.name` attribute (or the body, if it is text), the time is `event.timestamp` (or
`timeUnixNano`), the attributes are the resource ones plus the record ones (the record ones win), and `ref` is the
file, the line and the position. The person is `user.email`, `user.account_uuid`, `user.account_id` or `enduser.id`
(the list is changed in the `campos_pessoa` parameter); `user.id` is an anonymous device id and does not count.

The rest (the folder, the per-person listing, the fetch, the reading rules) is that of the generic adapter
(`generico.py`).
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
    """The OTLP `AnyValue` in JSON to the Python value. Empty becomes None."""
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
    """The OTLP `[{key, value}]` list to a dictionary."""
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
    """The fixed mapping of the flattened format that `itens` delivers."""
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
        """Each log record of an `ExportLogsServiceRequest`, flattened: {evento, hora, atributos, sessao,
        sequencia}."""
        if not isinstance(obj, dict):
            raise RespostaForaDoFormato(f"{ref}: não é um objeto OTLP")
        if "resourceLogs" not in obj:
            if any(s in obj for s in OUTROS_SINAIS):
                return  # traces and metrics: another signal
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
