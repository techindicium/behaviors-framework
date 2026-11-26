"""The people tables (M26, front 1c; architecture §6, D-P23): columns, keys, the load rows and the destination
interface. Agnostic: the data platform's name only appears in `adaptadores/`.

The module has the tables, the semantics reader and its adapters, and does not import from `plataforma/tabelas/`
(D-P23): the rules that apply there apply here, written again:
- **six neutral types** (`TIPOS`); the adapter stores each one in the platform's type. Lists go as comma-separated
  text;
- **names only through `nome_valido`**: no free text in the SQL;
- **idempotent:** the destination writes by `MERGE` on the key; running again does not duplicate;
- **table of another owner:** one with the same name and other columns does not belong to the load; the destination
  fails (`ErroDoDestino`) without deleting anything. One from a previous version of the load (`VERSOES_ANTERIORES`)
  also fails without deleting ("versão anterior da carga"): recreating it takes the admin's OK;
- **only the D117 text:** `judged_conversation` has no tokens nor text; `person_behavior_observation` has only the
  `evidence` (the judge's quote) and the `rationale` (its why), masked and checked again in the job, with restricted
  access (product decision, 2026-11-25), and never the person's level at the time (the observed level lives in its own
  table). The two texts expire by `day` (`limpar_textos`), and the row, with its closed values, stays;
- **names in English** (product decision, 2026-11-25): the tables, the columns and the column reading labels (the
  verdict, the side and the discovery statuses). The consolidated data and the restricted state keep the contract's
  names; the switch happens here (`linhas_da_carga`) and in the discovery publication.

**Rejected rows** (E1 of 7a): a consolidated line that does not pass `contrato.validar_consolidado` does not get in;
it goes to `load_rejected` with a **closed reason value** (`MOTIVOS`), never the validator's message, which may carry
the name of a key with text. An occurrence of a rejected conversation is rejected too (`conversa_recusada`).

How an adapter is built (`adaptadores/<nome>.py`, a class `Adaptador(Destino)` that receives the configuration):
1. `preparar()` creates the tables that do not exist and fails on one of another owner;
2. `ultima_marca(fonte)` returns the marker stored in `load_state`, or None;
3. `gravar(fonte, marca, carregado_em, dados, recusadas)`, in this order:
   - when `dados` carries `judged_conversation`, **the source replaces what it brought before** (C1): the observed
     level of the people who lose some conversation from the source goes (the job recomputes it at `em`), and the
     source's old conversations (`load_source`) go, with their occurrences. A conversation that no longer comes in the
     input leaves all tables;
   - the old occurrences of the incoming conversations and the source's old rejected rows go;
   - each table by `MERGE`;
   - a person from the phase 1 sources (`ORIGENS_FASE_1`) with no judged conversation goes, with their level; one
     from the roster stays, even without a conversation (3b);
   - last, the state.
   In a transaction, when the platform has one; without it, in this order (if it fails midway, the marker did not
   change and the next time redoes the load, without duplicating);
4. `ocorrencias(pessoas)` and `conversas(pessoas)` return the rows of `person_behavior_observation` and of
   `judged_conversation` (person, conversation and day) of the requested people; `gravar_nivel(linhas)` writes
   `person_level` by `MERGE`;
5. `aplicar_semantica(semantica)` does with the semantics whatever the platform supports (comments, keys);
6. does not accept `texto_livre` other than `nao` in the configuration (in phase 1, the module stores no text);
7. the credential comes from the platform environment, never from a file, never in an error message nor in a log.
"""

from __future__ import annotations

import hashlib
import re
from datetime import timedelta

import contrato

TIPOS = ("texto", "inteiro", "logico", "data", "data_hora", "decimal")
# `origem_cadastro` (§6.1): the roster (`instalacao`, `bep`) or the phase 1 sources (`sintetico`, `teste_r2`). Only a
# person from the phase 1 sources leaves the table when left with no judged conversation; one from the roster stays (3b)
ORIGENS_CADASTRO = ("instalacao", "bep")
ORIGENS_FASE_1 = ("sintetico", "teste_r2")
ORIGENS_PESSOA = ORIGENS_CADASTRO + ORIGENS_FASE_1
# the fictitious teams are uneven on purpose (3c): the aggregates need a large team, a small team (which goes to
# `outros_times`) and a team that barely exists. (team, share out of 100)
TIMES_FICTICIOS = (("time-ficticio-1", 45), ("time-ficticio-2", 30), ("time-ficticio-3", 15),
                   ("time-ficticio-4", 7), ("time-ficticio-5", 3))
# the verdict in the table, in English (product decision, 2026-11-25: the tables and the reading labels in English)
VEREDITO_DA_TABELA = {"true": "practiced", "false": "missed", "na": "na"}

# logical → (columns [(name, type)], key). The order is that of the columns in the table. Names in English since
# 2026-11-25 (product decision; the mapping from the earlier names is in `FORMATO.md`)
TABELAS = {
    "behavior_catalog": (
        (("behavior", "texto"), ("catalog_version", "texto"), ("title_pt", "texto"), ("title_en", "texto"),
         ("dimension", "texto"), ("expected_level", "inteiro"), ("study_pillar", "texto"), ("origin", "texto"),
         ("context", "texto"), ("guided_steps", "texto"), ("guided_rungs", "texto"),
         ("evidence_grade", "texto"), ("evidence_source", "texto"), ("evidence_type", "texto"),
         ("log_visibility", "texto"), ("measurement_status", "texto"), ("gold_set", "texto"),
         ("measured_on", "data")),
        ("behavior", "catalog_version")),
    # §6.1, no consent since 2026-11-25: those in the roster. `observed_since` is only the day (the instant identifies
    # more); the instant stays in the roster, in memory, for the collection. Whoever asked for deletion has no row
    "person": (
        (("person_id", "texto"), ("team_id", "texto"), ("observed_since", "data"), ("roster_origin", "texto"),
         ("updated_at", "data_hora")),
        ("person_id",)),
    "judged_conversation": (
        (("conversation_id", "texto"), ("person_id", "texto"), ("team_id_at_time", "texto"), ("source_type", "texto"),
         ("adapter", "texto"), ("surface", "texto"), ("bep_context", "texto"), ("rung", "inteiro"),
         ("source_level", "texto"), ("day", "data"), ("language", "texto"), ("status", "texto"),
         ("events", "inteiro"), ("triggered_dimensions", "texto"), ("judges", "inteiro"),
         ("judged_at", "data_hora"), ("judge_version", "texto"), ("catalog_version", "texto"),
         ("load_source", "texto"), ("loaded_at", "data_hora")),
        ("conversation_id",)),
    "person_behavior_observation": (
        (("conversation_id", "texto"), ("behavior", "texto"), ("n", "inteiro"), ("person_id", "texto"),
         ("team_id_at_time", "texto"), ("day", "data"), ("dimension", "texto"), ("verdict", "texto"),
         ("na_reason", "texto"), ("clause_id", "texto"), ("event_ref", "texto"), ("step", "inteiro"),
         ("guided", "logico"), ("judged_by", "texto"), ("evidence", "texto"), ("rationale", "texto"),
         ("loaded_at", "data_hora")),
        ("conversation_id", "behavior", "n")),
    "person_level": (
        (("person_id", "texto"), ("computed_on", "data"), ("observed_level", "inteiro"), ("sample_status", "texto"),
         ("conversations_in_window", "inteiro"), ("rule_version", "texto"), ("catalog_version", "texto"),
         ("team_id_at_time", "texto"), ("loaded_at", "data_hora")),
        ("person_id", "computed_on")),
    # the company aggregates (3c, `agregados.py`): without a person, with the groups already merged and the cells suppressed
    "company_behavior_practice": (
        (("group_type", "texto"), ("group_code", "texto"), ("item_type", "texto"), ("item", "texto"), ("month", "data"),
         ("window_start", "data"), ("catalog_version", "texto"), ("measurement_status", "texto"),
         ("eligible_people", "texto"), ("practicing_people", "texto"), ("practice_rate", "inteiro"),
         ("capped_triggers", "inteiro"), ("capped_practiced", "inteiro"), ("guided", "inteiro"),
         ("suppressed", "logico"), ("suppression_reason", "texto"), ("written_at", "data_hora")),
        ("group_type", "group_code", "item_type", "item", "month")),
    "company_level": (
        (("group_type", "texto"), ("group_code", "texto"), ("level_band", "texto"), ("month", "data"),
         ("people", "texto"), ("reassessed_quarter", "texto"), ("moved_up_quarter", "inteiro"),
         ("suppressed", "logico"), ("suppression_reason", "texto"), ("rule_version", "texto"),
         ("written_at", "data_hora")),
        ("group_type", "group_code", "level_band", "month")),
    "company_coverage": (
        (("group_type", "texto"), ("group_code", "texto"), ("month", "data"), ("window_start", "data"),
         ("people_in_roster", "texto"), ("people_observed", "texto"), ("judged_coverage", "inteiro"),
         ("unreliable", "inteiro"), ("sources", "texto"), ("guided", "inteiro"), ("suppressed", "logico"),
         ("written_at", "data_hora")),
        ("group_type", "group_code", "month")),
    "company_training_focus": (
        (("focus_id", "texto"), ("team_id", "texto"), ("focus_type", "texto"), ("target_type", "texto"),
         ("target", "texto"), ("starts_on", "data"), ("ends_on", "data"), ("status", "texto"), ("origin", "texto"),
         ("written_at", "data_hora")),
        ("focus_id", "team_id")),
    "load_state": (
        (("source", "texto"), ("mark", "texto"), ("rows_loaded", "inteiro"), ("rows_rejected", "inteiro"),
         ("loaded_at", "data_hora")),
        ("source",)),
    "load_rejected": (
        (("source", "texto"), ("mark", "texto"), ("line", "inteiro"), ("reason", "texto"),
         ("loaded_at", "data_hora")),
        ("source", "mark", "line")),
    # the 3b control (§6.4). Proof of deletion, without whom it was for; `purge_by` is the estimate of when the platform
    # history stops having the rows, and `purge_confirmed_at`, the proof (B2 and B2-b of 7a); `rows_deleted_at`
    # is only set after all the request's DELETEs, and without it there is no confirmation (B5)
    "deletion_log": (
        (("request_id", "texto"), ("requested_on", "data"), ("executed_at", "data_hora"), ("affected_tables", "texto"),
         ("rows_deleted_at", "data_hora"), ("purge_by", "data_hora"), ("purge_confirmed_at", "data_hora")),
        ("request_id",)),
    # each read of individual data by the enablement team, logged before reading
    "individual_access_log": (
        (("access_id", "texto"), ("person_id", "texto"), ("reader_role", "texto"), ("reader_ref", "texto"),
         ("reason", "texto"), ("request_ref", "texto"), ("tables_read", "texto"), ("accessed_at", "data_hora")),
        ("access_id",)),
    # the month's cost, without a person and without a run (D106, X5 and Y1 of 7a; `custo_rodada.py`). The cost columns
    # are those of `monitoramento/custo.py` (COLUNAS), in the same order, with the names of `custo_rodada.COLUNA_DA_TABELA`
    "load_cost": (
        (("loaded_at", "data_hora"), ("month", "data"), ("stage", "texto"),
         ("usage_origin", "texto"), ("people", "texto"), ("late", "logico"),
         ("conversations", "inteiro"), ("excluded_by_cap", "inteiro"), ("excluded_by_budget", "inteiro"),
         ("model", "texto"), ("input_tokens", "inteiro"), ("output_tokens", "inteiro"),
         ("cache_read_tokens", "inteiro"), ("cache_write_5m_tokens", "inteiro"),
         ("cache_write_1h_tokens", "inteiro"), ("cost_usd", "decimal"), ("input_cost_brl", "decimal"),
         ("output_cost_brl", "decimal"), ("cache_read_cost_brl", "decimal"), ("cache_write_cost_brl", "decimal"),
         ("cost_brl", "decimal"), ("cache_savings_usd", "decimal"), ("cache_savings_brl", "decimal"),
         ("price_version", "inteiro"), ("exchange_rate", "decimal"), ("source_cost_usd", "decimal"),
         ("differs_from_source", "logico")),
        ("month", "stage", "model")),
    # discovery (3e, `descoberta.py`; D108). What the enablement team reads: the published new behavior and its
    # variations, without a person or conversation (E1). The columns are those of `descoberta.COLUNAS_BEHAVIOR_NOVO`
    "new_behavior": (
        (("new_behavior_id", "texto"), ("published_as", "texto"), ("title", "texto"), ("description", "texto"),
         ("side", "texto"), ("status", "texto"), ("catalog_behavior", "texto"), ("risk_type", "texto"),
         ("risk_level", "texto"), ("sampled_occurrences", "inteiro"), ("signal_occurrences", "inteiro"),
         ("good_occurrences", "inteiro"), ("risky_occurrences", "inteiro"),
         ("critical_variations", "inteiro"), ("closing_occurrences", "inteiro"),
         ("closing_good_occurrences", "inteiro"), ("closing_risky_occurrences", "inteiro"),
         ("distinct_people", "texto"), ("distinct_teams", "texto"), ("first_month", "data"),
         ("since_month", "data"), ("last_month", "data"), ("decision_reason", "texto"), ("decided_on", "data"),
         ("in_review_since", "data")),
        ("new_behavior_id",)),
    # D122 and the merge of 2026-11-25 (the variant and the form in a single table): one row per variation and per slice
    # (each month and the window), with the description, the side, the risk and the count already suppressed
    # (`descoberta.contar_variacoes`). No person, area, team nor `event_ref`. The columns are those of
    # `descoberta.COLUNAS_VARIACAO`
    "new_behavior_variation": (
        (("new_behavior_id", "texto"), ("variation_id", "texto"), ("slice", "texto"), ("month", "data"),
         ("relation", "texto"), ("title", "texto"), ("description", "texto"), ("side", "texto"),
         ("risk_type", "texto"), ("first_month", "data"), ("fit_reason", "texto"), ("discovery_version", "texto"),
         ("sampled_occurrences", "inteiro"), ("pct_of_new_behavior", "inteiro"), ("distinct_people", "texto"),
         ("suppressed", "logico"), ("suppression_reason", "texto")),
        ("new_behavior_id", "variation_id", "slice", "month")),
    # individual (E1): the person and the conversation of each candidate; only the individual query reads it. D118
    # (product decision, following D117): the team on the conversation's day and the excerpt that supports the pattern,
    # with the short why
    "new_behavior_observation": (
        (("variation_id", "texto"), ("conversation_id", "texto"), ("new_behavior_id", "texto"), ("person_id", "texto"),
         ("team_id_at_time", "texto"), ("reason", "texto"), ("event_refs", "texto"), ("day", "data"),
         ("evidence", "texto"), ("rationale", "texto"), ("loaded_at", "data_hora")),
        ("variation_id", "conversation_id")),
}
# D117 and D118: the tables with the two texts (`evidence`, `rationale`), which expire by `retencao.textos_dias`
TABELAS_COM_TEXTO = ("person_behavior_observation", "new_behavior_observation")
CAMPOS_DE_TEXTO = ("evidence", "rationale")
# the `textos_individuais` key turned off (phase 5): `limpar_textos` with this day reaches every row
TODOS_OS_TEXTOS = "9999-12-31"


def sem_textos(linhas: list[dict]) -> int:
    """The `textos_individuais` key turned off: each row's `evidence` and `rationale` come out null. Changes the
    rows and returns how many texts it removed (the count only)."""
    n = 0
    for l in linhas:
        for campo in CAMPOS_DE_TEXTO:
            n += l.get(campo) is not None
            l[campo] = None
    return n
INDIVIDUAIS = ("person", "judged_conversation", "person_behavior_observation", "person_level")
# E1 of 7a: the discovery observation is individual, under the same regime as `judged_conversation` (semantics in
# `individuais.json`)
INDIVIDUAIS_DESCOBERTA = ("new_behavior_observation",)
# what the enablement team reads from discovery (`descoberta.json`)
DESCOBERTA = ("new_behavior", "new_behavior_variation")
AGREGADOS = ("behavior_catalog", "company_behavior_practice", "company_level", "company_coverage",
             "company_training_focus")
# the company tables (3c): none has `person_id`
DA_EMPRESA = AGREGADOS[1:]
# phase 7 ("limpar e atrasar"): the tables without `person_id` whose count includes the person (discovery and the
# aggregates with a month). Deletion purges their history right away and puts them in the log (`limpar_pendentes`
# keeps purging until confirmation); the job purges their history on every run, so the version before each
# publication disappears with retention. The current count only changes in the next publication
# (`job.meses_a_publicar`)
DERIVADAS_DA_PESSOA = DESCOBERTA + ("company_behavior_practice", "company_level", "company_coverage")
# the aggregates that have `month` (those that `meses_dos_agregados` reads)
COM_MES = ("company_behavior_practice", "company_level", "company_coverage")
CONTROLE = ("load_state", "load_rejected", "deletion_log", "individual_access_log", "load_cost")
# the log of reads of individual data
ACESSOS = "individual_access_log"
# deletion (§6.4): the tables where it looks for the person. N8 of 7a: every table with `person_id` must be here (there
# is a test); in the access log, `person_id` becomes null instead of the row going (B1)
DO_APAGAR = INDIVIDUAIS + INDIVIDUAIS_DESCOBERTA + (ACESSOS,)
# the columns of a previous version of the load: such a table is ours, and recreating it takes the admin's OK. The
# English names (2026-11-25) start with no previous version: the earlier tables have other names and do not mix with
# these (recreating them, and deleting the earlier ones, is in phase 8, with the product owner's OK)
VERSOES_ANTERIORES: dict = {}
# D116: the versions before the previous one, also ours (a table may have gone through more than one)
VERSOES_MAIS_ANTIGAS: dict = {}


def de_versao_anterior(nome: str, colunas) -> bool:
    """Are the columns those of a previous version of the load (`VERSOES_ANTERIORES` or `VERSOES_MAIS_ANTIGAS`)?"""
    tem = tuple(colunas)
    return tem == VERSOES_ANTERIORES.get(nome) or tem in VERSOES_MAIS_ANTIGAS.get(nome, ())
# the individual query (§6.4, §6.6 revised): the single reason and the tables that can be requested
MOTIVO_CONSULTA = "contestacao_a_pedido"
TABELAS_CONSULTA = ("person", "judged_conversation", "person_behavior_observation", "person_level",
                    "new_behavior_observation")
ETAPAS_CUSTO = ("juiz", "segunda_leitura", "descoberta")
# B5: a deletion request that started, did not finish and left the roster (the count in the summary; the job fails)
EXCLUSAO_INCOMPLETA = "exclusao_incompleta"

# E1: the closed reason values. Each `validar_consolidado` message becomes one of them by the fixed piece of text;
# one that no piece recognizes becomes `outro`. The value and the key name never go to the table.
MOTIVOS = ("nao_e_objeto", "tipo_desconhecido", "campo_proibido", "campo_fora_da_lista", "falta_campo",
           "fora_do_formato", "conversa_repetida", "sem_conversa", "pessoa_diferente", "ocorrencia_repetida",
           "false_sem_clausula", "na_sem_motivo", "motivo_fora_de_na", "conversa_recusada",
           "behavior_fora_do_catalogo", "sem_identidade", "identidade_diferente", "antes_do_inicio", "data_ilegivel",
           "fora_do_cadastro", "outro")
# `sem_identidade` (3a): a session listed by the source without an identity; `linha` is its position in the collection
# listing.
# `identidade_diferente` (F2 of 7a in 3a): the header of the fetched conversation names another owner; the conversation
# is left out.
# `antes_do_inicio` (F1-b): the start in the fetched header is before the person's observation start (the roster's
# `desde`, when there is one); the conversation is left out.
# `data_ilegivel` (3b): the start of the session or of the header is missing or does not read as an instant, with
# `desde` given; the conversation is left out.
# `fora_do_cadastro` (3b): with a roster, the conversation of someone not in it, or who asked for deletion; its
# occurrences, `conversa_recusada`
_MOTIVO_DA_MENSAGEM = (
    ("não é um objeto", "nao_e_objeto"), ("tipo deve ser", "tipo_desconhecido"), ("campo proibido", "campo_proibido"),
    ("campo fora da lista", "campo_fora_da_lista"), ("falta `", "falta_campo"), ("fora do formato", "fora_do_formato"),
    ("conversa repetida", "conversa_repetida"), ("sem a linha da conversa", "sem_conversa"),
    ("pessoa_id diferente", "pessoa_diferente"), ("ocorrência repetida", "ocorrencia_repetida"),
    ("`false` sem clausula_id", "false_sem_clausula"), ("`na` sem motivo_na", "na_sem_motivo"),
    ("motivo_na fora de `na`", "motivo_fora_de_na"))
_LINHA = re.compile(r"^linha (\d+): ")
_NOME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")


class ErroDoDestino(Exception):
    """The data platform did not write. The message never carries a credential nor a row value."""


def nome_valido(nome, onde: str = "nome") -> str:
    """A catalog, schema or table name coming from the configuration: only letters, digits and `_`."""
    if not isinstance(nome, str) or not _NOME.fullmatch(nome):
        raise ValueError(f"{onde}: nome inválido; só letras, dígitos e _")
    return nome


def tabelas_da_consulta(tabelas) -> list[str]:
    """R3 of 7a: the destination is the last gate of the individual query; it only reads the tables in
    `TABELAS_CONSULTA`."""
    if (not isinstance(tabelas, (list, tuple)) or not tabelas
            or any(not isinstance(t, str) or t not in TABELAS_CONSULTA for t in tabelas)):
        raise ErroDoDestino("ler_individual: só as tabelas individuais da lista; nada foi lido")
    return list(tabelas)


def codigo_do_motivo(mensagem: str) -> str:
    """The closed reason value of a `validar_consolidado` message (E1)."""
    for pedaco, codigo in _MOTIVO_DA_MENSAGEM:
        if pedaco in mensagem:
            return codigo
    return "outro"


def time_ficticio(pessoa_id: str) -> str:
    """The team of a synthetic person, by pseudonym, in the uneven shares of `TIMES_FICTICIOS`. A real person has no
    team in phase 1 (null)."""
    resto = int(pessoa_id[:8], 16) % 100
    for time_id, fatia in TIMES_FICTICIOS:
        if resto < fatia:
            return time_id
        resto -= fatia
    raise AssertionError("as fatias de TIMES_FICTICIOS somam 100")


def marca_de(conteudo: bytes) -> str:
    """The marker of an input: the sha256 of the content, in 16 hex digits. Same input, same marker."""
    return hashlib.sha256(conteudo).hexdigest()[:16]


def _recusas(linhas: list[dict], dimensao_de: dict[str, str], no_cadastro: dict | None = None) -> dict[int, str]:
    """{line number (from 1): reason value} of the rejected lines:
    - those that `validar_consolidado` rejects;
    - the whole repeated conversation (C2): the validator rejects the second line, and the first goes too;
    - an occurrence of a rejected conversation (`conversa_recusada`);
    - an occurrence whose (behavior, dimension) pair is not in the load's catalog (C3, `behavior_fora_do_catalogo`):
      `behavior` is the only text column without a closed list in the contract."""
    recusa: dict[int, str] = {}
    for erro in contrato.validar_consolidado(linhas):
        m = _LINHA.match(erro)
        if m:
            recusa.setdefault(int(m.group(1)), codigo_do_motivo(erro))

    def conversa(l):
        return isinstance(l, dict) and l.get("tipo") == "conversa"

    repetidas = {l.get("conversa_id") for i, l in enumerate(linhas, 1)
                 if conversa(l) and recusa.get(i) == "conversa_repetida"}
    for i, l in enumerate(linhas, 1):
        if i not in recusa and conversa(l) and l.get("conversa_id") in repetidas:
            recusa[i] = "conversa_repetida"
        # 3b: with a roster, only the conversation of someone in it gets in (with no deletion request)
        elif i not in recusa and conversa(l) and no_cadastro is not None and l.get("pessoa_id") not in no_cadastro:
            recusa[i] = "fora_do_cadastro"
    ruins ={l.get("conversa_id") for i, l in enumerate(linhas, 1) if i in recusa and conversa(l)}
    for i, l in enumerate(linhas, 1):
        if i in recusa or not isinstance(l, dict) or l.get("tipo") != "ocorrencia":
            continue
        if l.get("conversa_id") in ruins:
            recusa[i] = "conversa_recusada"
        elif dimensao_de.get(l.get("behavior")) != l.get("dimensao"):
            recusa[i] = "behavior_fora_do_catalogo"
    return recusa


def linhas_da_carga(consolidado: list, carregado_em: str, catalogo, fonte: str | None = None,
                    no_cadastro: dict | None = None) -> tuple[dict[str, list[dict]], list[dict]]:
    """({lógico: linhas} of `person`, `judged_conversation` and `person_behavior_observation`, [{line, reason}]) of a
    `consolidado-pessoa/1`. Only a confirmed occurrence goes to `person_behavior_observation`; an unconfirmed one is
    dropped silently (it is not an error). The catalog goes in separately (`job.py`); here, `catalogo` (the list from
    `catalogo.carregar`) only checks the behavior of each occurrence (C3). `fonte` goes to
    `judged_conversation.load_source`: the source replaces what it brought before (C1). Here the consolidated data
    (with the contract's names, in Portuguese) becomes the table rows (with the names in English).

    `no_cadastro` ({pessoa_id: time_id}, 3b) is the roster: the conversation of someone not in it is rejected
    (`fora_do_cadastro`, with no value), the team comes from it, and `person` comes out empty (the roster is what
    writes the person). The consolidated `aceite_ref`, when present, is ignored: the module has no consent."""
    recusa = _recusas(consolidado, {c["name"]: c["dimensao"] for c in catalogo}, no_cadastro)
    conversas = {l["conversa_id"]: l for i, l in enumerate(consolidado, 1)
                 if i not in recusa and l["tipo"] == "conversa"}
    pessoas: dict[str, dict] = {}
    julgadas, ocorrencias = [], []
    for c in conversas.values():
        sint = c["fonte_tipo"] == "sintetico"
        if no_cadastro is not None:
            time_id = no_cadastro[c["pessoa_id"]]
        else:
            time_id = time_ficticio(c["pessoa_id"]) if sint else None
        # the phase 1 sources, without a roster: the person gets in without the observation start
        pessoas[c["pessoa_id"]] = {"person_id": c["pessoa_id"], "team_id": time_id, "observed_since": None,
                                   "roster_origin": "sintetico" if sint else "teste_r2",
                                   "updated_at": carregado_em}
        julgadas.append({
            "conversation_id": c["conversa_id"], "person_id": c["pessoa_id"], "team_id_at_time": time_id,
            "source_type": c["fonte_tipo"], "adapter": c.get("adaptador"), "surface": c["superficie"],
            "bep_context": c["contexto_bep"], "rung": c["degrau"], "source_level": c.get("nivel_fonte"),
            "day": c["dia"], "language": c.get("idioma"), "status": c["estado"], "events": c["eventos"],
            "triggered_dimensions": ",".join(c["dimensoes_com_gatilho"]), "judges": c["juizes"],
            "judged_at": c["julgado_em"], "judge_version": c["versao_juiz"], "catalog_version": c["versao_catalogo"],
            "load_source": fonte, "loaded_at": carregado_em})
    for i, o in enumerate(consolidado, 1):
        if i in recusa or o["tipo"] != "ocorrencia" or not o["confirmada"]:
            continue
        c = pessoas[o["pessoa_id"]]
        ocorrencias.append({
            "conversation_id": o["conversa_id"], "behavior": o["behavior"], "n": o["n"], "person_id": o["pessoa_id"],
            "team_id_at_time": c["team_id"], "day": conversas[o["conversa_id"]]["dia"], "dimension": o["dimensao"],
            "verdict": VEREDITO_DA_TABELA[o["veredito"]], "na_reason": o.get("motivo_na"),
            "clause_id": o.get("clausula_id"), "event_ref": o["ref"], "step": o["etapa"], "guided": o["conduzida"],
            "judged_by": o.get("julgado_por"), "evidence": o.get("evidencia"),
            "rationale": o.get("justificativa"), "loaded_at": carregado_em})
    if no_cadastro is not None:
        pessoas = {}
    dados = {"person": sorted(pessoas.values(), key=lambda p: p["person_id"]), "judged_conversation": julgadas,
             "person_behavior_observation": ocorrencias}
    return dados, [{"line": i, "reason": m} for i, m in sorted(recusa.items())]


class Destino:
    """Base of the data platform adapters for the people tables. `nome` identifies the adapter."""

    nome = ""
    # B2 of 7a: if the platform keeps the table's previous versions, a deleted row can be read until the history is
    # purged. The adapter declares this and the deadline (the platform's retention, never forced to zero)
    guarda_historico = False
    retencao_historico_horas = 0

    def retencao_horas(self, tabelas) -> int:
        """The history retention that applies to the tables (B2-b.3: in an adapter with history, the larger of the
        Installation's and the tables' own)."""
        return self.retencao_historico_horas

    def expurgo_ate(self, executado_em: str, horas: int | None = None) -> str:
        """The estimate of when the history stops having the rows deleted at `executado_em`: the instant itself, without
        history; with it, the instant plus the retention plus one day, if the load runs every day. The proof is
        `purge_confirmed_at`."""
        agora = contrato.instante_utc(executado_em)
        if not self.guarda_historico:
            return contrato.texto_utc(agora)
        horas = self.retencao_historico_horas if horas is None else horas
        return contrato.texto_utc(agora + timedelta(hours=horas + 24))

    def limpar_historico(self, tabelas) -> None:
        """Purges the tables' history, with the platform's retention. Without history, nothing."""
        if self.guarda_historico:
            raise NotImplementedError

    def pendentes_de_expurgo(self) -> list[dict]:
        """The `deletion_log` rows without `purge_confirmed_at`."""
        raise NotImplementedError

    def confirmar_expurgo(self, pedido_ids: list[str], em: str) -> None:
        """Stores `purge_confirmed_at` = `em` in these requests."""
        raise NotImplementedError

    def limpar_pendentes(self, agora: str, pedidos_no_cadastro=()) -> dict:
        """B2-b.2: purging follows the deletion log, not the roster. While there is a request without
        `purge_confirmed_at`, every run purges the history of the affected tables, and confirms the request whose
        retention has already passed since the rows went: this run's purge is the one that removes its rows. A
        stopped load only delays the confirmation; it never happens earlier.

        B5 of 7a: only a request with `rows_deleted_at` is confirmed (all DELETEs finished). A request without it and
        outside `pedidos_no_cadastro` (the `request_id` values from this run's roster, which redoes the deletion) has no
        way to finish: it comes out as `exclusao_incompleta`, a count, and the job fails. With `pedidos_no_cadastro`
        None (the roster was not read in this run), it is unknown who left, and nothing is counted."""
        pendentes = self.pendentes_de_expurgo()
        if not pendentes:
            return {"pendentes": 0, "confirmados": 0}
        tabelas = sorted({t for p in pendentes for t in str(p["affected_tables"] or "").split(",") if t})
        self.limpar_historico(tabelas)
        horas = self.retencao_horas(tabelas)
        limite = contrato.instante_utc(agora) - timedelta(hours=horas)
        prontos = sorted(p["request_id"] for p in pendentes if p.get("rows_deleted_at")
                         and contrato.instante_utc(p["rows_deleted_at"]) <= limite)
        if prontos:
            self.confirmar_expurgo(prontos, agora)
        resumo = {"pendentes": len(pendentes) - len(prontos), "confirmados": len(prontos), "retencao_horas": horas}
        no_cadastro = None if pedidos_no_cadastro is None else set(pedidos_no_cadastro)
        incompletos = [] if no_cadastro is None else [p for p in pendentes if not p.get("rows_deleted_at")
                                                      and p["request_id"] not in no_cadastro]
        if incompletos:
            resumo[EXCLUSAO_INCOMPLETA] = len(incompletos)
        return resumo

    def preparar(self) -> None:
        raise NotImplementedError

    def ultima_marca(self, fonte: str) -> str | None:
        raise NotImplementedError

    def gravar(self, fonte: str, marca: str, carregado_em: str, dados: dict[str, list[dict]],
               recusadas: list[dict], substituir: bool = True) -> None:
        """With `substituir` (the default, C1), the source replaces what it brought before. Without it (the manual,
        incremental mode), rows only get in by `MERGE`, and nothing goes."""
        raise NotImplementedError

    # ---- 3b: the roster, deletion, the aggregates, idempotence, the individual query and the cost

    def gravar_pessoas(self, linhas: list[dict]) -> None:
        """The roster's `person` rows, by `MERGE`."""
        raise NotImplementedError

    def apagar_pessoas(self, pedidos: list[dict], executado_em: str) -> int:
        """Deletion (§5.2): `pedidos` = [{pessoa_id, pedido_id, pedido_em}]. Removes these people's rows from the four
        individual tables, including those from previous runs, and replaces `person_id` with null in
        `individual_access_log`, which stays as audit proof (B1 of 7a).
        The `deletion_log` entry (`request_id`, `requested_on`, `executed_at`, the affected tables,
        `purge_by`, `purge_confirmed_at`), without `person_id`, is written **before** deleting, for a request that
        found something and has no row yet (N1: `request_id` is deterministic, and a resume finds the half-done
        deletion). After all the request's DELETEs and UPDATE, the entry gets `rows_deleted_at` (B5); a request that
        finds nothing more and has the entry without it (it failed between the last DELETE and that marker) also
        gets it. With history, it finishes by purging it (`limpar_historico`) and leaves the confirmation to
        `limpar_pendentes`; without history, it confirms right away. Returns how many requests it logged now. Running
        again finds nothing and logs nothing."""
        raise NotImplementedError

    def individuais(self) -> dict[str, list[dict]]:
        """{`person`, `judged_conversation`, `person_behavior_observation`}: all rows, for the aggregates
        (3c)."""
        raise NotImplementedError

    def gravar_agregados(self, meses: list[str], dados: dict[str, list[dict]]) -> None:
        """Replaces, in the company tables, the rows of the `meses` (`month`) with those of `dados`;
        `company_training_focus`, which has no month, is replaced whole when present."""
        raise NotImplementedError

    def meses_dos_agregados(self) -> list[str]:
        """The `month` values (AAAA-MM-DD) that the company tables with a month (`COM_MES`) already have, without
        repeats, in order."""
        raise NotImplementedError

    def julgadas(self, conversa_ids: list[str]) -> dict[str, tuple]:
        """{conversation_id: (judge_version, catalog_version)} of those already in `judged_conversation`."""
        raise NotImplementedError

    def registrar_acesso(self, linha: dict) -> None:
        """Stores the row in `individual_access_log`. Fails with `ErroDoDestino`."""
        raise NotImplementedError

    def acessos(self, pessoa_id: str) -> list[dict]:
        """The person's `individual_access_log` rows, in `accessed_at` order."""
        raise NotImplementedError

    def ler_individual(self, pessoa_id: str, tabelas: list[str]) -> dict[str, list[dict]]:
        """The person's rows in each requested table, only from `TABELAS_CONSULTA` (`tabelas_da_consulta`)."""
        raise NotImplementedError

    def gravar_custo(self, linhas: list[dict]) -> None:
        """The `load_cost` rows, by `MERGE`."""
        raise NotImplementedError

    def ocorrencias(self, pessoas: list[str]) -> list[dict]:
        raise NotImplementedError

    def conversas(self, pessoas: list[str]) -> list[dict]:
        """[{person_id, conversation_id, day}] from `judged_conversation` of the requested people: the observed level
        window counts through here, including a conversation with no confirmed occurrence."""
        raise NotImplementedError

    def gravar_nivel(self, linhas: list[dict]) -> None:
        raise NotImplementedError

    def limpar_textos(self, antes_de: str) -> int:
        """D117 and D118: the retention of the two texts of `TABELAS_COM_TEXTO`. Sets to null the `evidence` and the
        `rationale` of rows with `day` before `antes_de` (AAAA-MM-DD) that still have text, and returns how many it
        changed, summing across tables. The row stays. With history on the platform, the old text disappears from it
        in `limpar_historico`."""
        raise NotImplementedError

    # ---- 3e: discovery

    def gravar_ocorrencias_descoberta(self, linhas: list[dict]) -> None:
        """The `new_behavior_observation` rows, by `MERGE`."""
        raise NotImplementedError

    def ocorrencias_descoberta(self) -> list[dict]:
        """All `new_behavior_observation` rows. Only the job reads them, to recount; the enablement team, never
        (E1)."""
        raise NotImplementedError

    def publicar_descoberta(self, dados: dict[str, list[dict]]) -> None:
        """Replaces the `DESCOBERTA` tables whole with the rows of `dados`."""
        raise NotImplementedError

    def descoberta_do_enablement(self) -> dict[str, list[dict]]:
        """What the enablement team role reads: only the `DESCOBERTA` tables (E1)."""
        raise NotImplementedError

    def aplicar_semantica(self, semantica: dict[str, dict]) -> list[str]:
        """Returns the logical names of the tables to which it applied something."""
        raise NotImplementedError


def conferir_config(config: dict) -> None:
    """What every adapter checks in the configuration: free text turned off (the module only stores the D117 text,
    the evidence and the rationale, masked by the job)."""
    if str(config.get("texto_livre", "nao")) != "nao":
        raise ValueError("texto_livre: na fase 1 as tabelas de pessoas não gravam texto; só `nao`")
