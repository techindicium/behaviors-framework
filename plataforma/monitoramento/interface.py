"""Monitoring connection module (D55, front F3 of the new judge): the agnostic interface.

A **Platform** piece, outside the plugin: it runs with no open session, with the company credential (an accepted
exception to D42). It does not go into `bep/` nor into the package. It only reads; it writes nothing to disk nor to
the tool.

What it does: it receives the Claude session id, the time window and, if known, the surface; it asks the monitoring
tool, through an adapter, for the telemetry records of that conversation; and it returns the conversation events in
the F1 `conversa/1` format (`ferramentas/juiz_medidor/FORMATO.md`, branch `juiz-medidor`), the source level (N1 to
N3, as there) and what was missing. It never invents an event: each event carries in `fonte.uuid` the `ref` of the
record it came from.

How to write a new adapter (D4: the tool name only appears in the adapter and in the examples):
1. a file in `adaptadores/<nome>.py`, with an `Adaptador(Fonte)` class;
2. `buscar_registros(sessao_claude, inicio, fim, superficie)` returns a list of records, each a dict
   `{"evento", "em", "atributos", "ref", "sequencia", "sessao"}` (see `conferir_registro`):
   - `evento`: the event name in the Claude telemetry (`user_prompt`, `claude_code.tool_result` etc.);
   - `em`: the event time, ISO 8601 with time zone;
   - `atributos`: the event attributes as the tool stored them (dict);
   - `ref`: the record id in the tool, so the citation leads back to the place;
   - `sequencia`: the `event.sequence`, or None;
   - `sessao` (optional): the session the tool gives the record (the trace session id, for example), never the
     requested session copied. The core only accepts the record with a positive confirmation: the `session.id` in the
     attributes or this one; with none, or with another, the record stays out, and if only that is left the fetch
     fails loudly;
   - `recebido_em` (optional): when the tool received the record, ISO 8601 with time zone, if it stores it. The usage
     (`uso.py`) carries it, so an already published month recognizes usage that arrived later (X2 of 7a);
3. the credential comes from the environment, by variable name, read on each call; never from a file, never stored
   in the object, never in an error message nor in a log;
4. network only through the standard library (`urllib`), with an injectable transport for the test with a double;
   without following redirects (the credential would go to another address) and with `http://` only for a local
   address;
5. pagination to the end: without the page metadata, it fails loudly; it never returns only the first page;
6. a credential error becomes `ErroDeAutenticacao`; a response without the expected format becomes
   `RespostaForaDoFormato` (fails loudly, never returns a partial list); the rest, `ErroDeFonte`;
7. optional (D107): `listar_registros_por_evento(evento, inicio, fim)` returns the records of one event from **all**
   sessions in the window, in the same contract, for `uso.chamadas_de_skill`. Without it, the operation comes out as
   `sem_dado`;
8. the second operation of every adapter (framework phase 3): `listar_sessoes_do_usuario(identidade, inicio, fim)`
   returns the sessions of **one** person that have records in the window, `[{sessao, identidade, superficie, inicio,
   fim}]`, without content. The `identidade` of each session is the owner the tool states (never the requested
   identity copied); a session with two owners comes out with a null `identidade`, and the core leaves it out. It is
   the registry filter: the people source (`plataforma/pessoas/fontes/telemetria.py`) only asks for the sessions of
   those in the registry.

Today's adapters: one for an LLM tracing tool (through the API), `otlp_arquivo` (the OpenTelemetry export in JSON, in
files) and `generico` (JSON or JSONL files guided by a mapping; a new destination is solved with configuration).
The file ones read only the folder the configuration gives them, and no credential; the core still reads no file.

The usage operations (`uso.py`): `uso` (a session's requests to the model, D106) and `chamadas_de_skill` (D107).
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

ESQUEMA = "monitoramento-conversa/1"
SUPERFICIES = ("code", "cowork")
SESSAO_VALIDA = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?(Z|[+-]\d{2}:?\d{2})?")


class ErroDeFonte(Exception):
    """The tool did not respond as it should. The message never carries a credential."""


class ErroDeAutenticacao(ErroDeFonte):
    """Credential missing from the environment, or refused by the tool."""


class RespostaForaDoFormato(ErroDeFonte):
    """The response does not have the format the adapter or the core expect. Fails loudly: nothing is returned."""


class Fonte:
    """Base of the adapters. `nome` identifies the adapter in the output; the core does not interpret it."""

    nome = ""

    def buscar_registros(self, sessao_claude: str, inicio: datetime, fim: datetime,
                         superficie: str | None) -> list:
        raise NotImplementedError

    def listar_sessoes_do_usuario(self, identidade: str, inicio: datetime, fim: datetime) -> list:
        """A person's sessions in the window, without content (rule 8 above)."""
        raise NotImplementedError


def lista_por_usuario(fonte) -> bool:
    """Whether the adapter actually has the per-person listing: the method exists and is not the base one, which only
    refuses."""
    metodo = getattr(fonte if isinstance(fonte, type) else type(fonte), "listar_sessoes_do_usuario", None)
    return callable(metodo) and metodo is not Fonte.listar_sessoes_do_usuario


def chave_de_identidade(valor) -> str | None:
    """The comparable identity: no spaces at the ends and in lowercase (the same rule as the registry); empty becomes
    None."""
    if not isinstance(valor, str) or not valor.strip():
        return None
    return valor.strip().lower()


def ler_hora(valor, onde: str = "hora") -> datetime:
    """ISO 8601 (with `Z`, with a time zone or with a fraction of up to 9 digits) to datetime in UTC. Without a time
    zone, refuses: a time without a zone cannot be placed in the window. Works on Python 3.9, whose `fromisoformat`
    does not parse `Z`."""
    if isinstance(valor, datetime):
        if valor.tzinfo is None:
            raise ValueError(f"{onde}: hora sem fuso")
        return valor.astimezone(timezone.utc)
    m = _ISO.fullmatch(str(valor).strip()) if isinstance(valor, str) else None
    if not m or not m.group(8):
        raise ValueError(f"{onde}: hora fora do formato ISO 8601 com fuso ({valor!r})")
    ano, mes, dia, h, mi, s = (int(m.group(i)) for i in range(1, 7))
    micro = int((m.group(7) or "0")[:6].ljust(6, "0"))
    fuso = m.group(8)
    if fuso == "Z":
        tz = timezone.utc
    else:
        sinal = -1 if fuso[0] == "-" else 1
        hh, mm = int(fuso[1:3]), int(fuso[-2:])
        tz = timezone(sinal * timedelta(hours=hh, minutes=mm))
    return datetime(ano, mes, dia, h, mi, s, micro, tzinfo=tz).astimezone(timezone.utc)


def hora_iso(d: datetime) -> str:
    """The single time form in the output: UTC, seconds, `Z` (the same as the `date-time` of the registry schemas)."""
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def conferir_registro(r, i: int) -> None:
    """The contract between the adapter and the core. Outside it, fails loudly."""
    onde = f"registro {i}"
    if not isinstance(r, dict):
        raise RespostaForaDoFormato(f"{onde}: não é um objeto")
    falta = [c for c in ("evento", "em", "atributos", "ref") if c not in r]
    if falta:
        raise RespostaForaDoFormato(f"{onde}: falta {', '.join(falta)}")
    if not isinstance(r["evento"], str) or not r["evento"].strip():
        raise RespostaForaDoFormato(f"{onde}: evento sem nome")
    if not isinstance(r["atributos"], dict):
        raise RespostaForaDoFormato(f"{onde}: atributos não são um objeto")
    if not isinstance(r["ref"], str) or not r["ref"]:
        raise RespostaForaDoFormato(f"{onde}: sem ref")
    if r.get("sessao") is not None and not isinstance(r["sessao"], str):
        raise RespostaForaDoFormato(f"{onde}: sessão não é texto")
    if r.get("recebido_em") is not None:
        try:
            ler_hora(r["recebido_em"], f"{onde}: recebido_em")
        except ValueError as e:
            raise RespostaForaDoFormato(str(e)) from None
    seq = r.get("sequencia")
    if seq is not None and (isinstance(seq, bool) or not isinstance(seq, int)):
        raise RespostaForaDoFormato(f"{onde}: sequência não é inteira")
    try:
        ler_hora(r["em"], onde)
    except ValueError as e:
        raise RespostaForaDoFormato(str(e)) from None


def buscar_conversa(fonte: Fonte, sessao_claude: str, inicio, fim, superficie: str | None = None) -> dict:
    """The interface: the events of a Claude conversation, through the monitoring tool.

    Input: the adapter (`Fonte`), the Claude session id (the telemetry `session.id`), the start and the end of the
    window (ISO 8601 with time zone, or datetime with time zone) and, optionally, the surface (`code` or `cowork`).

    Output (dict, schema `monitoramento-conversa/1`):
      - `cabecalho`: line 1 of the F1 `conversa/1` (`ferramentas/juiz_medidor/FORMATO.md`), with the D53 key;
      - `eventos`: the `conversa/1` events, in conversation order;
      - `nivel`: None (nothing found), "N1", "N2" or "N3" (the same as `cabecalho.chave.nivel_fonte`);
      - `faltou`: the same `cabecalho.faltou`, `[{codigo, quantos, de, detalhe}]`, with the codes from the closed list
        of the FORMATO (`sem_conteudo`, `sem_subagentes`, `resposta_do_widget_ausente`, `fala_cortada`...); the level
        comes only from them (`telemetria.nivel_pelas_faltas`). Outside the FORMATO, only here: `nada_na_janela`,
        with level None;
      - `janela_pedida` {inicio, fim}, `adaptador` and `registros` {lidos, usados, fora_da_janela, ignorados}.
    `para_jsonl` writes this as the `conversa/1` file.
    """
    if not isinstance(sessao_claude, str) or not SESSAO_VALIDA.fullmatch(sessao_claude):
        raise ValueError("id da sessão do Claude vazio ou fora do formato")
    if superficie is not None and superficie not in SUPERFICIES:
        raise ValueError(f"superfície {superficie!r} fora de {SUPERFICIES}")
    ini, fi = ler_hora(inicio, "início da janela"), ler_hora(fim, "fim da janela")
    if fi <= ini:
        raise ValueError("a janela termina antes de começar")
    registros = fonte.buscar_registros(sessao_claude, ini, fi, superficie)
    if not isinstance(registros, list):
        raise RespostaForaDoFormato("o adaptador não devolveu uma lista de registros")
    for i, r in enumerate(registros, 1):
        conferir_registro(r, i)
    from . import telemetria
    nome = str(fonte.nome or "")
    corpo = telemetria.montar(registros, sessao_claude, ini, fi, superficie, nome)
    return {"esquema": ESQUEMA, "cabecalho": corpo["cabecalho"], "eventos": corpo["eventos"],
            "nivel": corpo["cabecalho"]["chave"]["nivel_fonte"], "faltou": corpo["faltou"],
            "janela_pedida": {"inicio": hora_iso(ini), "fim": hora_iso(fi)}, "adaptador": nome,
            "registros": corpo["registros"]}


def para_jsonl(resultado: dict) -> bytes:
    """The `conversa/1` file: the header on line 1 and one event per line, UTF-8, LF line endings (bytes, so the line
    ending does not depend on the system). Without a level (nothing found) or without a surface, refuses: `conversa/1`
    requires both in the key, and an empty file would pass for a conversation with nothing to judge."""
    chave = resultado["cabecalho"]["chave"]
    if chave.get("nivel_fonte") is None or not resultado["eventos"]:
        raise ValueError("nada achado na janela, ou nenhum evento: conversa sem eventos não é conversa/1")
    if chave.get("superficie") not in SUPERFICIES:
        raise ValueError("superfície desconhecida: diga a superfície na busca")
    import json
    linhas = [resultado["cabecalho"], *resultado["eventos"]]
    return b"".join(json.dumps(x, ensure_ascii=False).encode("utf-8") + b"\n" for x in linhas)
