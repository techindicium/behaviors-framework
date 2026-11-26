"""Databricks adapter for the people tables (example from the Indicium Installation): Delta, via `MERGE`, in
Unity Catalog. Written anew, without importing from `plataforma/tabelas/` (D-P23).

- **Installation configuration, never fixed here:** {"catalogo", "schema", "texto_livre" (only `nao`)}. The schema must
  exist: the adapter creates the tables, never the catalog nor the schema.
- **Injectable executor:** `sql(texto, parametros)` returns the rows, and `fonte_temporaria(nome, colunas, linhas)`
  puts the rows in a session temporary view. In the job, it is `ExecutorSpark`; in the test, one that only records the
  SQL.
- **No data in the SQL:** the rows go in through a temporary view, and the query values, as parameters. The names
  go through `nome_valido` and are put between backticks. Our only text in the SQL is the semantics one (`semantica/`).
- **Table with other columns:** the load fails stating the name, without deleting anything. Without the
  `bep.semantica.pessoas` mark, it belongs to another owner; with it, it is an earlier version of the load, which is
  only recreated with the admin's OK (C4). In phase 1 there is no recreation.
- **Errors:** the message carries the fixed label of the operation (the `MERGE` of a table, a C1 removal, a piece of
  the semantics), the exception type and the platform error class and SQLSTATE, when present. Never the exception text
  nor the SQL, which may carry a row value.
- **Removals without subqueries:** what goes (C1) is computed in Python, from simple reads of identifiers, and
  deleted via `MERGE ... WHEN MATCHED THEN DELETE` against a temporary view.
- **Write order:** that of the interface (`tabelas_pessoas.py`): the source replaces what it brought before (C1), the
  source's old rejected rows are removed, then the tables, the person with no judged conversation is removed and,
  last, the state.
  Delta has no multi-statement transaction; if it fails midway, the next run redoes the same load (the mark only
  changes at the end), and `MERGE` does not duplicate.
"""

from __future__ import annotations

import datetime as dt
import re

import semantica
from tabelas_pessoas import (ACESSOS, COM_MES, DA_EMPRESA, DERIVADAS_DA_PESSOA, DESCOBERTA, DO_APAGAR, ORIGENS_FASE_1,
                             TABELAS, TABELAS_COM_TEXTO, Destino, ErroDoDestino, conferir_config, de_versao_anterior,
                             nome_valido, tabelas_da_consulta)

TIPO = {"texto": "STRING", "inteiro": "BIGINT", "logico": "BOOLEAN", "data": "DATE", "data_hora": "TIMESTAMP",
        "decimal": "DOUBLE"}
PROPRIEDADE = "bep.semantica.pessoas"
DADOS = ("behavior_catalog", "person", "judged_conversation", "person_behavior_observation")
RETENCAO_PADRAO_HORAS = 168  # the Delta default; the Installation reports its own
PROP_VETORES = "delta.enableDeletionVectors"
PROP_RETENCAO = "delta.deletedFileRetentionDuration"
# N4 of 7a: the transaction log keeps the min and max of each column per file (`person_id` too) for its own
# period, which `VACUUM` does not shorten; without the property, the Delta default applies, 30 days
PROP_LOG = "delta.logRetentionDuration"
RETENCAO_LOG_PADRAO_HORAS = 720
_INTERVALO = re.compile(r"(?:interval\s+)?(\d+)\s*(week|day|hour|minute|second)s?", re.I)
_HORAS_POR = {"week": 168, "day": 24, "hour": 1, "minute": 1 / 60, "second": 1 / 3600}


def horas_do_intervalo(texto) -> int | None:
    """`interval 7 days` → 168. Rounds up; what cannot be parsed gives None (and the Installation retention applies)."""
    m = _INTERVALO.fullmatch(str(texto or "").strip())
    if not m:
        return None
    horas = int(m.group(1)) * _HORAS_POR[m.group(2).lower()]
    return int(horas) if horas == int(horas) else int(horas) + 1


_CLASSE = re.compile(r"[A-Z][A-Z0-9_.]{0,119}")
_SQLSTATE = re.compile(r"[0-9A-Z]{5}")


def _tipo_do_erro(e: Exception) -> str:
    """The exception type, plus the platform error class and SQLSTATE when present (`getErrorClass`,
    `getCondition`, `getSqlState`, or the attributes). Only fixed-form codes: the exception text never comes out."""
    def chamar(*nomes):
        for nome in nomes:
            v = getattr(e, nome, None)
            try:
                v = v() if callable(v) else v
            except Exception:
                v = None
            if isinstance(v, str) and v:
                return v
        return None
    partes = [type(e).__name__]
    classe = chamar("getErrorClass", "getCondition", "errorClass", "error_class")
    if classe and _CLASSE.fullmatch(classe):
        partes.append(classe)
    estado = chamar("getSqlState", "sqlState", "sql_state")
    if estado and _SQLSTATE.fullmatch(estado):
        partes.append(f"SQLSTATE {estado}")
    return ", ".join(partes)


def ddl(colunas) -> str:
    return ", ".join(f"{c} {TIPO[t]}" for c, t in colunas)


def merge(nome: str, fonte: str, colunas, chave) -> str:
    nomes = [c for c, _ in colunas]
    resto = [c for c in nomes if c not in chave]
    return (f"MERGE INTO {nome} AS t USING {fonte} AS s ON " + " AND ".join(f"t.{c} = s.{c}" for c in chave)
            + " WHEN MATCHED THEN UPDATE SET " + ", ".join(f"t.{c} = s.{c}" for c in resto)
            + f" WHEN NOT MATCHED THEN INSERT ({', '.join(nomes)}) VALUES ({', '.join(f's.{c}' for c in nomes)})")


class Adaptador(Destino):
    """Delta keeps earlier versions of the table (time travel): a deleted row can be read until `VACUUM` removes the
    files past the table retention (`delta.deletedFileRetentionDuration`, seven days by default).

    With deletion vectors (`delta.enableDeletionVectors`), `DELETE` only marks the row, and the file containing it
    remains the current one: `VACUUM` does not touch it. So the cleanup is `REORG TABLE … APPLY (PURGE)` on the tables
    that have the vectors (read from each one's property), and then `VACUUM` (B2-b.1 of 7a).

    The adapter never changes a table property: neither the vectors nor the retention. The retention that applies is
    the largest among the one the Installation reports (`retencao_historico_horas`), that of the table's own files
    (B2-b.3) and that of its transaction log (N4)."""
    nome = "databricks"
    guarda_historico = True

    def __init__(self, config: dict, executor=None):
        conferir_config(config)
        self.catalogo, self.schema = (nome_valido(config.get(k), k) for k in ("catalogo", "schema"))
        horas = config.get("retencao_historico_horas", RETENCAO_PADRAO_HORAS)
        if isinstance(horas, bool) or not isinstance(horas, int) or horas < 1:
            raise ValueError("retencao_historico_horas: um inteiro de 1 em diante (a retenção da plataforma)")
        self.retencao_historico_horas = horas
        self.executor = executor

    def _propriedades(self, logico: str) -> dict[str, str]:
        return {str(r[0]): str(r[1]) for r in self._sql(f"SHOW TBLPROPERTIES {self._nome(logico)}",
                                                        rotulo=f"o apagar: as propriedades de {logico}")
                if len(r) > 1}

    def retencao_horas(self, tabelas) -> int:
        """The largest among the Installation retention, each table's `delta.deletedFileRetentionDuration` and its
        `delta.logRetentionDuration` (N4; without the property, or unreadable, the default 30 days). Only reads the
        properties; never changes them."""
        horas = [self.retencao_historico_horas]
        for t in tabelas:
            props = self._propriedades(t)
            h = horas_do_intervalo(props.get(PROP_RETENCAO))
            if h is not None:
                horas.append(h)
            log = horas_do_intervalo(props.get(PROP_LOG))
            horas.append(RETENCAO_LOG_PADRAO_HORAS if log is None else log)
        return max(horas)

    def limpar_historico(self, tabelas) -> None:
        """On each table: the purge, if it has deletion vectors, and then `VACUUM` without `RETAIN` (the table
        retention applies, never zero)."""
        for t in tabelas:
            if self._propriedades(t).get(PROP_VETORES, "").strip().lower() == "true":
                self._sql(f"REORG TABLE {self._nome(t)} APPLY (PURGE)", rotulo=f"o apagar: purgar {t}")
            self._sql(f"VACUUM {self._nome(t)}", rotulo=f"o apagar: limpar o histórico de {t}")

    def _nome(self, logico: str) -> str:
        return f"`{self.catalogo}`.`{self.schema}`.`{nome_valido(logico)}`"

    def _sql(self, texto: str, parametros: dict | None = None, rotulo: str = "sql") -> list:
        """Runs one statement. On failure, `ErroDoDestino` states the operation label (ours, fixed), the exception type
        and the platform error class, when present: never the exception text nor the SQL, which may carry a value."""
        try:
            return self.executor.sql(texto, parametros)
        except ErroDoDestino:
            raise
        except Exception as e:
            raise ErroDoDestino(f"{rotulo}: a plataforma recusou ({_tipo_do_erro(e)})") from None

    def _temporaria(self, nome: str, colunas, linhas: list[dict], rotulo: str | None = None) -> None:
        try:
            self.executor.fonte_temporaria(nome, colunas, linhas)
        except Exception as e:
            raise ErroDoDestino(f"{rotulo or 'visão temporária ' + nome}: a plataforma recusou as linhas "
                                f"({_tipo_do_erro(e)})") from None

    def _apagar(self, logico: str, coluna: str, valores, rotulo: str) -> None:
        """Deletes from `logico` the rows with `coluna` in `valores`, via `MERGE ... WHEN MATCHED THEN DELETE` against a
        temporary view (a `DELETE` with a subquery on a temporary view may be refused by the platform)."""
        valores = sorted(set(valores))
        if not valores:
            return
        temp = f"pessoas_apagar_{logico}"
        self._temporaria(temp, ((coluna, "texto"),), [{coluna: v} for v in valores], f"{rotulo} (visão)")
        self._sql(f"MERGE INTO {self._nome(logico)} AS t USING {temp} AS s ON t.{coluna} = s.{coluna} "
                  "WHEN MATCHED THEN DELETE", rotulo=rotulo)

    def _valores(self, texto: str, parametros: dict | None, rotulo: str) -> list:
        return [r[0] for r in self._sql(texto, parametros, rotulo)]

    def _colunas_de(self, logico: str) -> list[str]:
        return [str(r[0]).lower() for r in self._sql(
            f"SELECT column_name FROM `{self.catalogo}`.information_schema.columns WHERE lower(table_schema) = "
            ":schema AND lower(table_name) = :tabela ORDER BY ordinal_position",
            {"schema": self.schema.lower(), "tabela": logico}, f"preparar: as colunas de {logico}")]

    def _marcada(self, logico: str) -> bool:
        return PROPRIEDADE in {r[0] for r in self._sql(f"SHOW TBLPROPERTIES {self._nome(logico)}",
                                                       rotulo=f"preparar: a marca de {logico}")}

    def preparar(self) -> None:
        """Creates the tables that do not exist; checks all of them before creating any."""
        for logico, (colunas, _) in TABELAS.items():
            tem = self._colunas_de(logico)
            if tem and tem != [c for c, _ in colunas]:
                # C4: an earlier version of the load itself (the mark, or the columns of an earlier version, D116)
                if de_versao_anterior(logico, tem) or self._marcada(logico):
                    raise ErroDoDestino(f"a tabela {logico} é de uma versão anterior da carga, com outras colunas: "
                                        "recriar com o OK do admin; nada foi apagado")
                raise ErroDoDestino(f"a tabela {logico} já existe com outras colunas e não é da carga: nada foi "
                                    "apagado")
        sem = semantica.carregar()
        for logico, (colunas, _) in TABELAS.items():
            self._sql(f"CREATE TABLE IF NOT EXISTS {self._nome(logico)} ({ddl(colunas)}) USING DELTA "
                      f"COMMENT '{semantica.comentario_da_peca(sem, logico)}'", rotulo=f"preparar: criar {logico}")

    def ultima_marca(self, fonte: str) -> str | None:
        r = self._sql(f"SELECT mark FROM {self._nome('load_state')} WHERE source = :fonte",
                      {"fonte": fonte}, "a última marca da fonte")
        return r[0][0] if r else None

    def _merge(self, logico: str, linhas: list[dict]) -> None:
        if linhas:
            colunas, chave = TABELAS[logico]
            temp = f"pessoas_carga_{logico}"
            self._temporaria(temp, colunas, linhas, f"MERGE de {logico} (visão)")
            self._sql(merge(self._nome(logico), temp, colunas, chave), rotulo=f"MERGE de {logico}")

    def gravar(self, fonte: str, marca: str, carregado_em: str, dados: dict[str, list[dict]],
               recusadas: list[dict], substituir: bool = True) -> None:
        """The interface order. The C1 removals are computed here, from simple reads (identifiers only, which do not
        leave this process), and applied via `MERGE ... DELETE`: no `DELETE` with a subquery."""
        julgada = self._nome("judged_conversation")
        novas = {l["conversation_id"] for l in dados.get("judged_conversation", [])}
        troca = substituir and "judged_conversation" in dados
        if troca:  # the source replaces what it brought before (C1)
            antigas = self._sql(f"SELECT conversation_id, person_id FROM {julgada} WHERE load_source = :fonte",
                                {"fonte": fonte}, "C1: as conversas antigas da fonte")
            self._apagar("person_level", "person_id", {p for c, p in antigas if c not in novas},
                         "C1: o nível de quem perde conversa")
            self._apagar("person_behavior_observation", "conversation_id", {c for c, _ in antigas},
                         "C1: as ocorrências das conversas antigas")
            self._sql(f"DELETE FROM {julgada} WHERE load_source = :fonte", {"fonte": fonte},
                      "C1: as conversas antigas")
        self._apagar("person_behavior_observation", "conversation_id", novas,
                     "as ocorrências antigas das conversas que chegam")
        self._sql(f"DELETE FROM {self._nome('load_rejected')} WHERE source = :fonte", {"fonte": fonte},
                  "as recusadas antigas da fonte")
        for logico in DADOS:
            self._merge(logico, dados.get(logico, []))
        self._merge("load_rejected", [{**r, "source": fonte, "mark": marca, "loaded_at": carregado_em}
                                      for r in recusadas])
        if troca:  # a person from phase 1 sources with no judged conversation is removed, with the level; one from the registry stays
            com_conversa = set(self._valores(f"SELECT DISTINCT person_id FROM {julgada}", None,
                                             "C1: as pessoas com conversa"))
            da_fase_1 = set(self._valores(f"SELECT person_id FROM {self._nome('person')} WHERE roster_origin IN "
                                          "(:o1, :o2)", {"o1": ORIGENS_FASE_1[0], "o2": ORIGENS_FASE_1[1]},
                                          "C1: as pessoas das fontes da fase 1"))
            for logico in ("person_level", "person"):
                self._apagar(logico, "person_id", da_fase_1 - com_conversa,
                             f"C1: a pessoa sem conversa julgada, em {logico}")
        self._merge("load_state", [{
            "source": fonte, "mark": marca, "loaded_at": carregado_em, "rows_rejected": len(recusadas),
            "rows_loaded": sum(len(dados.get(n, [])) for n in ("judged_conversation", "person_behavior_observation"))}])

    def ocorrencias(self, pessoas: list[str]) -> list[dict]:
        if not pessoas:
            return []
        colunas = [c for c, _ in TABELAS["person_behavior_observation"][0]]
        self._temporaria("pessoas_carga_pessoas", (("person_id", "texto"),), [{"person_id": p} for p in pessoas],
                         "o nível: as pessoas (visão)")
        linhas = self._sql(f"SELECT {', '.join(colunas)} FROM {self._nome('person_behavior_observation')} WHERE "
                           "person_id IN (SELECT person_id FROM pessoas_carga_pessoas) "
                           "ORDER BY day, conversation_id, behavior, n",
                           rotulo="o nível: ler as ocorrências")
        return [{c: (v.isoformat() if isinstance(v, dt.date) else v) for c, v in zip(colunas, r)} for r in linhas]

    def conversas(self, pessoas: list[str]) -> list[dict]:
        if not pessoas:
            return []
        self._temporaria("pessoas_carga_pessoas", (("person_id", "texto"),), [{"person_id": p} for p in pessoas],
                         "o nível: as pessoas (visão)")
        linhas = self._sql(f"SELECT person_id, conversation_id, day FROM {self._nome('judged_conversation')} WHERE "
                           "person_id IN (SELECT person_id FROM pessoas_carga_pessoas) ORDER BY day, conversation_id",
                           rotulo="o nível: ler as conversas julgadas")
        return [{"person_id": r[0], "conversation_id": r[1],
                 "day": r[2].isoformat() if isinstance(r[2], dt.date) else r[2]} for r in linhas]

    def gravar_nivel(self, linhas: list[dict]) -> None:
        self._merge("person_level", linhas)

    def limpar_textos(self, antes_de: str) -> int:
        """D117 and D118: counts first, and only changes (and cleans the history of) a table that has something to change."""
        onde = "WHERE day < CAST(:antes AS DATE) AND (evidence IS NOT NULL OR rationale IS NOT NULL)"
        total, mudadas = 0, []
        for logico in TABELAS_COM_TEXTO:
            tabela = self._nome(logico)
            n = self._valores(f"SELECT COUNT(*) FROM {tabela} {onde}", {"antes": antes_de},
                              "a retenção dos textos: contar")
            n = int(n[0]) if n else 0
            if n:
                self._sql(f"UPDATE {tabela} SET evidence = NULL, rationale = NULL {onde}", {"antes": antes_de},
                          "a retenção dos textos")
                mudadas.append(logico)
                total += n
        if mudadas:
            self.limpar_historico(mudadas)
        return total

    # ---- 3b

    def _ler(self, logico: str, rotulo: str, onde: str = "", parametros: dict | None = None) -> list[dict]:
        colunas = TABELAS[logico][0]
        linhas = self._sql(f"SELECT {', '.join(c for c, _ in colunas)} FROM {self._nome(logico)} {onde}", parametros,
                           rotulo)
        return [{c: (v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else v)
                 for (c, _), v in zip(colunas, r)} for r in linhas]

    def gravar_pessoas(self, linhas: list[dict]) -> None:
        self._merge("person", linhas)

    def apagar_pessoas(self, pedidos: list[dict], executado_em: str) -> int:
        """Per request: reads which tables have the person; writes the log entry, if the request does not have one yet
        (N1: before deleting, so a resume finds a half-done deletion); deletes via `DELETE` with a parameter and removes
        `person_id` from the access log (B1). At the end, the cleanup of the affected tables: the purge and `VACUUM`
        (B2-b.1). The purge confirmation is left to `limpar_pendentes`, once the retention has passed. Phase 7: the
        derived tables (`DERIVADAS_DA_PESSOA`, without `person_id`) go into the log entry and the cleanup: the
        pre-publication version that still counted the person disappears with the retention; the current count only
        changes at the next publication."""
        registrados, limpar = 0, set()
        for p in pedidos:
            afetadas = [t for t in DO_APAGAR if self._sql(
                f"SELECT 1 FROM {self._nome(t)} WHERE person_id = :p LIMIT 1", {"p": p["pessoa_id"]},
                f"o apagar: procurar em {t}")]
            if not afetadas:  # nothing to delete; a log entry that failed before the mark gets it now (B5)
                self._marcar_apagadas(p["pedido_id"], executado_em)
                continue
            com_derivadas = afetadas + list(DERIVADAS_DA_PESSOA)
            if not self._sql(f"SELECT 1 FROM {self._nome('deletion_log')} WHERE request_id = :id "
                             "LIMIT 1", {"id": p["pedido_id"]}, "o apagar: o registro já existe"):
                self._merge("deletion_log", [{
                    "request_id": p["pedido_id"], "requested_on": p["pedido_em"], "executed_at": executado_em,
                    "affected_tables": ",".join(com_derivadas), "rows_deleted_at": None,
                    "purge_by": self.expurgo_ate(executado_em, self.retencao_horas(com_derivadas)),
                    "purge_confirmed_at": None}])
                registrados += 1
            for t in afetadas:
                if t == ACESSOS:
                    self._sql(f"UPDATE {self._nome(t)} SET person_id = NULL WHERE person_id = :p",
                              {"p": p["pessoa_id"]}, "o apagar: o registro de acessos")
                else:
                    self._sql(f"DELETE FROM {self._nome(t)} WHERE person_id = :p", {"p": p["pessoa_id"]},
                              f"o apagar: em {t}")
            self._marcar_apagadas(p["pedido_id"], executado_em)
            limpar.update(com_derivadas)
        self.limpar_historico(sorted(limpar))
        return registrados

    def _marcar_apagadas(self, pedido_id: str, em: str) -> None:
        """B5: the mark that all the request's rows are gone; only on a log entry that does not have it yet."""
        self._sql(f"UPDATE {self._nome('deletion_log')} SET rows_deleted_at = "
                  "CAST(:em AS TIMESTAMP) WHERE request_id = :id AND rows_deleted_at IS NULL",
                  {"em": em, "id": pedido_id}, "o apagar: marcar as linhas apagadas")

    def pendentes_de_expurgo(self) -> list[dict]:
        return self._ler("deletion_log", "o expurgo: os pendentes",
                         "WHERE purge_confirmed_at IS NULL ORDER BY request_id")

    def confirmar_expurgo(self, pedido_ids: list[str], em: str) -> None:
        for p in pedido_ids:
            self._sql(f"UPDATE {self._nome('deletion_log')} SET purge_confirmed_at = "
                      "CAST(:em AS TIMESTAMP) WHERE request_id = :id", {"em": em, "id": p},
                      "o expurgo: confirmar")

    def individuais(self) -> dict[str, list[dict]]:
        return {t: self._ler(t, f"os agregados: ler {t}")
                for t in ("person", "judged_conversation", "person_behavior_observation")}

    def gravar_agregados(self, meses: list[str], dados: dict[str, list[dict]]) -> None:
        for logico in DA_EMPRESA:
            if logico not in dados:
                continue
            if "month" in [c for c, _ in TABELAS[logico][0]]:
                for m in meses:
                    self._sql(f"DELETE FROM {self._nome(logico)} WHERE month = :mes", {"mes": m},
                              f"os agregados: tirar o mês de {logico}")
            else:
                self._sql(f"DELETE FROM {self._nome(logico)}", rotulo=f"os agregados: tirar {logico}")
            self._merge(logico, dados[logico])

    def meses_dos_agregados(self) -> list[str]:
        uniao = " UNION ".join(f"SELECT DISTINCT month FROM {self._nome(t)}" for t in COM_MES)
        return sorted({v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else str(v)[:10]
                       for v in self._valores(uniao, None, "os agregados: os meses publicados") if v is not None})

    def julgadas(self, conversa_ids: list[str]) -> dict[str, tuple]:
        if not conversa_ids:
            return {}
        self._temporaria("pessoas_carga_conversas", (("conversation_id", "texto"),),
                         [{"conversation_id": c} for c in conversa_ids], "a idempotência: as conversas (visão)")
        return {r[0]: (r[1], r[2]) for r in self._sql(
            f"SELECT conversation_id, judge_version, catalog_version FROM {self._nome('judged_conversation')} WHERE "
            "conversation_id IN (SELECT conversation_id FROM pessoas_carga_conversas)",
            rotulo="a idempotência: as já julgadas")}

    def registrar_acesso(self, linha: dict) -> None:
        self._merge(ACESSOS, [linha])

    def acessos(self, pessoa_id: str) -> list[dict]:
        return self._ler(ACESSOS, "o retrato: os acessos",
                         "WHERE person_id = :p ORDER BY accessed_at, access_id", {"p": pessoa_id})

    def ler_individual(self, pessoa_id: str, tabelas: list[str]) -> dict[str, list[dict]]:
        return {t: self._ler(t, f"a consulta individual: {t}", "WHERE person_id = :p", {"p": pessoa_id})
                for t in tabelas_da_consulta(tabelas)}

    def gravar_custo(self, linhas: list[dict]) -> None:
        self._merge("load_cost", linhas)

    # ---- 3e

    def gravar_ocorrencias_descoberta(self, linhas: list[dict]) -> None:
        self._merge("new_behavior_observation", linhas)

    def ocorrencias_descoberta(self) -> list[dict]:
        return self._ler("new_behavior_observation", "a descoberta: ler as ocorrências",
                         "ORDER BY variation_id, conversation_id")

    def publicar_descoberta(self, dados: dict[str, list[dict]]) -> None:
        for logico in DESCOBERTA:
            self._sql(f"DELETE FROM {self._nome(logico)}", rotulo=f"a descoberta: tirar {logico}")
            self._merge(logico, dados.get(logico, []))

    def descoberta_do_enablement(self) -> dict[str, list[dict]]:
        return {l: self._ler(l, f"a descoberta: ler {l}", "ORDER BY " + ", ".join(TABELAS[l][1])) for l in DESCOBERTA}

    def aplicar_semantica(self, sem: dict) -> list[str]:
        """The comment of each table and column, the primary key and the foreign keys (informational constraints). If
        the mark of any table is not today's semantics version, reapplies on all: dropping one table's primary key
        (`CASCADE`) drops the foreign keys of the others that point to it."""
        versao = sem["versao"]
        if all({r[0]: r[1] for r in self._sql(f"SHOW TBLPROPERTIES {self._nome(l)}",
                                              rotulo=f"semântica: a marca de {l}")}.get(PROPRIEDADE) == versao
               for l in TABELAS):
            return []
        for rotulo, texto in self.sql_da_semantica(sem, list(TABELAS)):
            self._sql(texto, rotulo=rotulo)
        for l in TABELAS:
            self._sql(f"ALTER TABLE {self._nome(l)} SET TBLPROPERTIES ('{PROPRIEDADE}' = '{versao}')",
                      rotulo=f"semântica: marcar {l}")
        return list(TABELAS)

    def sql_da_semantica(self, sem: dict, logicos: list[str]) -> list[tuple[str, str]]:
        """[(label, SQL)]: drop the old constraints, the comments, the NOT NULL and the primary key, and last the
        foreign keys. The label says which operation failed, on failure."""
        tirar, chaves, estrangeiras = [], [], []
        for l in logicos:
            p, completo = sem["pecas"][l], self._nome(l)
            pk = nome_valido(f"pk_{l}")
            tirar.append((f"semântica: tirar a chave de {l}",
                          f"ALTER TABLE {completo} DROP CONSTRAINT IF EXISTS {pk} CASCADE"))
            chaves.append((f"semântica: o comentário de {l}",
                           f"COMMENT ON TABLE {completo} IS '{semantica.comentario_da_peca(sem, l)}'"))
            for c in p["colunas"]:
                chaves.append((f"semântica: o comentário de {l}.{c}", f"ALTER TABLE {completo} ALTER COLUMN {c} "
                               f"COMMENT '{semantica.comentario_da_coluna(sem, l, c)}'"))
            chaves += [(f"semântica: NOT NULL em {l}.{c}", f"ALTER TABLE {completo} ALTER COLUMN {c} SET NOT NULL")
                       for c in p["chave"]]
            chaves.append((f"semântica: a chave primária de {l}",
                           f"ALTER TABLE {completo} ADD CONSTRAINT {pk} PRIMARY KEY ({', '.join(p['chave'])})"))
            for r in p.get("relacoes", []):
                fk = nome_valido(f"fk_{l}_{r['peca']}")
                tirar.insert(0, (f"semântica: tirar a FK de {l} para {r['peca']}",
                                 f"ALTER TABLE {completo} DROP CONSTRAINT IF EXISTS {fk}"))
                if r.get("so_descritiva"):  # does not reference the target key: stays only in the comment
                    continue
                estrangeiras.append((f"semântica: a FK de {l} para {r['peca']}",
                                     f"ALTER TABLE {completo} ADD CONSTRAINT {fk} FOREIGN KEY "
                                     f"({', '.join(r['colunas'])}) REFERENCES {self._nome(r['peca'])} "
                                     f"({', '.join(r['colunas_da_peca'])})"))
        return tirar + chaves + estrangeiras


def _valor(tipo: str, v):
    """The core ISO text in the Spark type: a date becomes `date`, a date-time becomes `datetime` in UTC; a decimal goes
    as `float` (`DOUBLE` does not accept `int`)."""
    if v is not None and tipo == "decimal":
        return float(v)
    if v is None or tipo not in ("data", "data_hora"):
        return v
    if tipo == "data":
        return dt.date.fromisoformat(str(v)[:10])
    return dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))


class ExecutorSpark:
    """The job executor: Databricks' own Spark session (the credential is the job's, never from a file)."""

    def __init__(self, spark):
        self.spark = spark

    def sql(self, texto: str, parametros: dict | None = None) -> list:
        df = self.spark.sql(texto, args=parametros) if parametros else self.spark.sql(texto)
        return [tuple(r) for r in df.collect()]

    def fonte_temporaria(self, nome: str, colunas, linhas: list[dict]) -> None:
        dados = [tuple(_valor(t, l.get(c)) for c, t in colunas) for l in linhas]
        self.spark.createDataFrame(dados, schema=ddl(colunas)).createOrReplaceTempView(nome)
