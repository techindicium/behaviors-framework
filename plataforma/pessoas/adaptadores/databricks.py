"""Adaptador do Databricks para as tabelas de pessoas (exemplo da Instalação da Indicium): Delta, por `MERGE`, no
Unity Catalog. Escrito de novo, sem importar de `plataforma/tabelas/` (D-P23).

- **Configuração da Instalação, nunca fixa aqui:** {"catalogo", "schema", "texto_livre" (só `nao`)}. O schema tem de
  existir: o adaptador cria as tabelas, nunca o catálogo nem o schema.
- **Executor injetável:** `sql(texto, parametros)` devolve as linhas, e `fonte_temporaria(nome, colunas, linhas)` põe
  as linhas numa visão temporária da sessão. No job, é o `ExecutorSpark`; no teste, um que só anota o SQL.
- **Sem dado no SQL:** as linhas entram por uma visão temporária, e os valores das consultas, por parâmetro. Os nomes
  passam por `nome_valido` e vão entre crases. O único texto nosso no SQL é o da semântica (`semantica/`).
- **Tabela com outras colunas:** a carga falha dizendo o nome, sem apagar nada. Sem a marca `bep.semantica.pessoas`,
  é de outro dono; com ela, é uma versão anterior da carga, que só se recria com o OK do admin (C4). Na fase 1 não há
  recriação.
- **Erros:** a mensagem leva o rótulo fixo da operação (o `MERGE` de uma tabela, uma retirada da C1, uma peça da
  semântica), o tipo da exceção e a classe de erro e o SQLSTATE da plataforma, quando há. Nunca o texto da exceção
  nem o SQL, que podem trazer um valor de linha.
- **Retiradas sem subconsulta:** o que sai (C1) é calculado em Python, de leituras simples de identificadores, e
  apagado por `MERGE ... WHEN MATCHED THEN DELETE` contra uma visão temporária.
- **Ordem da gravação:** a da interface (`tabelas_pessoas.py`): a fonte substitui o que trouxe antes (C1), as
  recusadas antigas da fonte saem, depois as tabelas, a pessoa sem conversa julgada sai e, por último, o estado. O Delta não tem transação de várias instruções; se cair no meio, a próxima
  rodada refaz a mesma carga (a marca só muda no fim), e o `MERGE` não duplica.
"""

from __future__ import annotations

import datetime as dt
import re

import semantica
from tabelas_pessoas import (COM_MES, DA_EMPRESA, DERIVADAS_DA_PESSOA, DESCOBERTA, DO_APAGAR, INDIVIDUAIS, ORIGENS_FASE_1, TABELAS,
                             TABELAS_COM_TEXTO, Destino, ErroDoDestino, conferir_config, de_versao_anterior, nome_valido,
                             tabelas_da_consulta)

TIPO = {"texto": "STRING", "inteiro": "BIGINT", "logico": "BOOLEAN", "data": "DATE", "data_hora": "TIMESTAMP",
        "decimal": "DOUBLE"}
PROPRIEDADE = "bep.semantica.pessoas"
DADOS = ("comportamento_catalogo", "pessoa", "conversa_julgada", "pessoa_ocorrencia")
ACESSOS = "capacitacao_acesso_individual_registro"
RETENCAO_PADRAO_HORAS = 168  # o padrão do Delta; a Instalação informa o seu
PROP_VETORES = "delta.enableDeletionVectors"
PROP_RETENCAO = "delta.deletedFileRetentionDuration"
# N4 da 7a: o log de transações guarda o mínimo e o máximo de cada coluna por arquivo (o `pessoa_id` também) pelo
# prazo dele, que o `VACUUM` não encurta; sem a propriedade, vale o padrão do Delta, 30 dias
PROP_LOG = "delta.logRetentionDuration"
RETENCAO_LOG_PADRAO_HORAS = 720
_INTERVALO = re.compile(r"(?:interval\s+)?(\d+)\s*(week|day|hour|minute|second)s?", re.I)
_HORAS_POR = {"week": 168, "day": 24, "hour": 1, "minute": 1 / 60, "second": 1 / 3600}


def horas_do_intervalo(texto) -> int | None:
    """`interval 7 days` → 168. Arredonda para cima; o que não se lê dá None (e vale a retenção da Instalação)."""
    m = _INTERVALO.fullmatch(str(texto or "").strip())
    if not m:
        return None
    horas = int(m.group(1)) * _HORAS_POR[m.group(2).lower()]
    return int(horas) if horas == int(horas) else int(horas) + 1


_CLASSE = re.compile(r"[A-Z][A-Z0-9_.]{0,119}")
_SQLSTATE = re.compile(r"[0-9A-Z]{5}")


def _tipo_do_erro(e: Exception) -> str:
    """O tipo da exceção, mais a classe de erro e o SQLSTATE da plataforma quando há (`getErrorClass`,
    `getCondition`, `getSqlState`, ou os atributos). Só códigos de forma fixa: o texto da exceção nunca sai."""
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
    """O Delta guarda as versões anteriores da tabela (viagem no tempo): a linha apagada se lê até o `VACUUM` tirar os
    arquivos que passaram da retenção da tabela (`delta.deletedFileRetentionDuration`, sete dias no padrão).

    Com vetores de exclusão (`delta.enableDeletionVectors`), o `DELETE` só marca a linha, e o arquivo que a contém
    continua sendo o atual: o `VACUUM` não o toca. Por isso a limpeza é `REORG TABLE … APPLY (PURGE)` nas tabelas que
    têm os vetores (lido da propriedade de cada uma), e depois o `VACUUM` (B2-b.1 da 7a).

    O adaptador nunca muda propriedade de tabela: nem os vetores, nem a retenção. A retenção que vale é a maior entre a
    que a Instalação informa (`retencao_historico_horas`), a dos arquivos da própria tabela (B2-b.3) e a do log de
    transações dela (N4)."""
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
        """A maior entre a retenção da Instalação, a `delta.deletedFileRetentionDuration` de cada tabela e a
        `delta.logRetentionDuration` dela (N4; sem a propriedade, ou ilegível, os 30 dias do padrão). Só lê as
        propriedades; nunca as muda."""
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
        """Em cada tabela: a purga, se ela tem vetores de exclusão, e depois o `VACUUM` sem `RETAIN` (vale a retenção
        da tabela, nunca zero)."""
        for t in tabelas:
            if self._propriedades(t).get(PROP_VETORES, "").strip().lower() == "true":
                self._sql(f"REORG TABLE {self._nome(t)} APPLY (PURGE)", rotulo=f"o apagar: purgar {t}")
            self._sql(f"VACUUM {self._nome(t)}", rotulo=f"o apagar: limpar o histórico de {t}")

    def _nome(self, logico: str) -> str:
        return f"`{self.catalogo}`.`{self.schema}`.`{nome_valido(logico)}`"

    def _sql(self, texto: str, parametros: dict | None = None, rotulo: str = "sql") -> list:
        """Roda uma instrução. Na falha, o `ErroDoDestino` diz o rótulo da operação (nosso, fixo), o tipo da exceção e a
        classe de erro da plataforma, quando há: nunca o texto da exceção nem o SQL, que podem trazer um valor."""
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
        """Apaga de `logico` as linhas com `coluna` em `valores`, por `MERGE ... WHEN MATCHED THEN DELETE` contra uma
        visão temporária (o `DELETE` com subconsulta numa visão temporária pode ser recusado pela plataforma)."""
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
        """Cria as tabelas que não existem; confere todas antes de criar qualquer uma."""
        for logico, (colunas, _) in TABELAS.items():
            tem = self._colunas_de(logico)
            if tem and tem != [c for c, _ in colunas]:
                # C4: uma versão anterior da própria carga (a marca, ou as colunas de uma versão anterior, D116)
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
        r = self._sql(f"SELECT marca FROM {self._nome('capacitacao_carga_estado')} WHERE fonte = :fonte",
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
        """A ordem da interface. As retiradas da C1 são calculadas aqui, de leituras simples (só identificadores, que
        não saem deste processo), e aplicadas por `MERGE ... DELETE`: nada de `DELETE` com subconsulta."""
        julgada = self._nome("conversa_julgada")
        novas = {l["conversa_id"] for l in dados.get("conversa_julgada", [])}
        troca = substituir and "conversa_julgada" in dados
        if troca:  # a fonte substitui o que trouxe antes (C1)
            antigas = self._sql(f"SELECT conversa_id, pessoa_id FROM {julgada} WHERE fonte_carga = :fonte",
                                {"fonte": fonte}, "C1: as conversas antigas da fonte")
            self._apagar("pessoa_nivel_observado", "pessoa_id", {p for c, p in antigas if c not in novas},
                         "C1: o nível de quem perde conversa")
            self._apagar("pessoa_ocorrencia", "conversa_id", {c for c, _ in antigas},
                         "C1: as ocorrências das conversas antigas")
            self._sql(f"DELETE FROM {julgada} WHERE fonte_carga = :fonte", {"fonte": fonte},
                      "C1: as conversas antigas")
        self._apagar("pessoa_ocorrencia", "conversa_id", novas, "as ocorrências antigas das conversas que chegam")
        self._sql(f"DELETE FROM {self._nome('capacitacao_carga_recusada')} WHERE fonte = :fonte", {"fonte": fonte},
                  "as recusadas antigas da fonte")
        for logico in DADOS:
            self._merge(logico, dados.get(logico, []))
        self._merge("capacitacao_carga_recusada", [{**r, "fonte": fonte, "marca": marca, "carregado_em": carregado_em}
                                                   for r in recusadas])
        if troca:  # a pessoa das fontes da fase 1 sem conversa julgada sai, com o nível; a do cadastro fica
            com_conversa = set(self._valores(f"SELECT DISTINCT pessoa_id FROM {julgada}", None,
                                             "C1: as pessoas com conversa"))
            da_fase_1 = set(self._valores(f"SELECT pessoa_id FROM {self._nome('pessoa')} WHERE origem_cadastro IN "
                                          "(:o1, :o2)", {"o1": ORIGENS_FASE_1[0], "o2": ORIGENS_FASE_1[1]},
                                          "C1: as pessoas das fontes da fase 1"))
            for logico in ("pessoa_nivel_observado", "pessoa"):
                self._apagar(logico, "pessoa_id", da_fase_1 - com_conversa,
                             f"C1: a pessoa sem conversa julgada, em {logico}")
        self._merge("capacitacao_carga_estado", [{
            "fonte": fonte, "marca": marca, "carregado_em": carregado_em, "recusadas": len(recusadas),
            "linhas": sum(len(dados.get(n, [])) for n in ("conversa_julgada", "pessoa_ocorrencia"))}])

    def ocorrencias(self, pessoas: list[str]) -> list[dict]:
        if not pessoas:
            return []
        colunas = [c for c, _ in TABELAS["pessoa_ocorrencia"][0]]
        self._temporaria("pessoas_carga_pessoas", (("pessoa_id", "texto"),), [{"pessoa_id": p} for p in pessoas],
                         "o nível: as pessoas (visão)")
        linhas = self._sql(f"SELECT {', '.join(colunas)} FROM {self._nome('pessoa_ocorrencia')} WHERE pessoa_id IN "
                           "(SELECT pessoa_id FROM pessoas_carga_pessoas) ORDER BY dia, conversa_id, comportamento, n",
                           rotulo="o nível: ler as ocorrências")
        return [{c: (v.isoformat() if isinstance(v, dt.date) else v) for c, v in zip(colunas, r)} for r in linhas]

    def conversas(self, pessoas: list[str]) -> list[dict]:
        if not pessoas:
            return []
        self._temporaria("pessoas_carga_pessoas", (("pessoa_id", "texto"),), [{"pessoa_id": p} for p in pessoas],
                         "o nível: as pessoas (visão)")
        linhas = self._sql(f"SELECT pessoa_id, conversa_id, dia FROM {self._nome('conversa_julgada')} WHERE pessoa_id "
                           "IN (SELECT pessoa_id FROM pessoas_carga_pessoas) ORDER BY dia, conversa_id",
                           rotulo="o nível: ler as conversas julgadas")
        return [{"pessoa_id": r[0], "conversa_id": r[1],
                 "dia": r[2].isoformat() if isinstance(r[2], dt.date) else r[2]} for r in linhas]

    def gravar_nivel(self, linhas: list[dict]) -> None:
        self._merge("pessoa_nivel_observado", linhas)

    def limpar_textos(self, antes_de: str) -> int:
        """D117 e D118: conta antes, e só muda (e limpa o histórico) a tabela que tem o que mudar."""
        onde = "WHERE dia < CAST(:antes AS DATE) AND (evidencia IS NOT NULL OR justificativa IS NOT NULL)"
        total, mudadas = 0, []
        for logico in TABELAS_COM_TEXTO:
            tabela = self._nome(logico)
            n = self._valores(f"SELECT COUNT(*) FROM {tabela} {onde}", {"antes": antes_de},
                              "a retenção dos textos: contar")
            n = int(n[0]) if n else 0
            if n:
                self._sql(f"UPDATE {tabela} SET evidencia = NULL, justificativa = NULL {onde}", {"antes": antes_de},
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
        self._merge("pessoa", linhas)

    def apagar_pessoas(self, pedidos: list[dict], executado_em: str) -> int:
        """Por pedido: lê quais tabelas têm a pessoa; grava o registro, se o pedido ainda não tem (N1: antes de apagar,
        para a retomada achar a exclusão pela metade); apaga por `DELETE` com parâmetro e tira o `pessoa_id` do
        registro de acessos (B1). No fim, a limpeza das tabelas afetadas: a purga e o `VACUUM` (B2-b.1). A confirmação
        do expurgo fica para o `limpar_pendentes`, quando a retenção tiver passado. Fase 7: as tabelas derivadas
        (`DERIVADAS_DA_PESSOA`, sem `pessoa_id`) entram no registro e na limpeza: a versão de antes da publicação que
        ainda contava a pessoa some com a retenção; a conta atual muda só na publicação seguinte."""
        registrados, limpar = 0, set()
        for p in pedidos:
            afetadas = [t for t in DO_APAGAR if self._sql(
                f"SELECT 1 FROM {self._nome(t)} WHERE pessoa_id = :p LIMIT 1", {"p": p["pessoa_id"]},
                f"o apagar: procurar em {t}")]
            if not afetadas:  # nada a apagar; o registro que caiu antes da marca a ganha agora (B5)
                self._marcar_apagadas(p["pedido_id"], executado_em)
                continue
            com_derivadas = afetadas + list(DERIVADAS_DA_PESSOA)
            if not self._sql(f"SELECT 1 FROM {self._nome('capacitacao_exclusao_registro')} WHERE pedido_id = :id "
                             "LIMIT 1", {"id": p["pedido_id"]}, "o apagar: o registro já existe"):
                self._merge("capacitacao_exclusao_registro", [{
                    "pedido_id": p["pedido_id"], "pedido_em": p["pedido_em"], "executado_em": executado_em,
                    "tabelas_afetadas": ",".join(com_derivadas), "linhas_apagadas_em": None,
                    "expurgo_ate": self.expurgo_ate(executado_em, self.retencao_horas(com_derivadas)),
                    "expurgo_confirmado_em": None}])
                registrados += 1
            for t in afetadas:
                if t == ACESSOS:
                    self._sql(f"UPDATE {self._nome(t)} SET pessoa_id = NULL WHERE pessoa_id = :p",
                              {"p": p["pessoa_id"]}, "o apagar: o registro de acessos")
                else:
                    self._sql(f"DELETE FROM {self._nome(t)} WHERE pessoa_id = :p", {"p": p["pessoa_id"]},
                              f"o apagar: em {t}")
            self._marcar_apagadas(p["pedido_id"], executado_em)
            limpar.update(com_derivadas)
        self.limpar_historico(sorted(limpar))
        return registrados

    def _marcar_apagadas(self, pedido_id: str, em: str) -> None:
        """B5: a marca de que todas as linhas do pedido saíram; só no registro que ainda não a tem."""
        self._sql(f"UPDATE {self._nome('capacitacao_exclusao_registro')} SET linhas_apagadas_em = "
                  "CAST(:em AS TIMESTAMP) WHERE pedido_id = :id AND linhas_apagadas_em IS NULL",
                  {"em": em, "id": pedido_id}, "o apagar: marcar as linhas apagadas")

    def pendentes_de_expurgo(self) -> list[dict]:
        return self._ler("capacitacao_exclusao_registro", "o expurgo: os pendentes",
                         "WHERE expurgo_confirmado_em IS NULL ORDER BY pedido_id")

    def confirmar_expurgo(self, pedido_ids: list[str], em: str) -> None:
        for p in pedido_ids:
            self._sql(f"UPDATE {self._nome('capacitacao_exclusao_registro')} SET expurgo_confirmado_em = "
                      "CAST(:em AS TIMESTAMP) WHERE pedido_id = :id", {"em": em, "id": p},
                      "o expurgo: confirmar")

    def individuais(self) -> dict[str, list[dict]]:
        return {t: self._ler(t, f"os agregados: ler {t}") for t in ("pessoa", "conversa_julgada", "pessoa_ocorrencia")}

    def gravar_agregados(self, meses: list[str], dados: dict[str, list[dict]]) -> None:
        for logico in DA_EMPRESA:
            if logico not in dados:
                continue
            if "mes_ref" in [c for c, _ in TABELAS[logico][0]]:
                for m in meses:
                    self._sql(f"DELETE FROM {self._nome(logico)} WHERE mes_ref = :mes", {"mes": m},
                              f"os agregados: tirar o mês de {logico}")
            else:
                self._sql(f"DELETE FROM {self._nome(logico)}", rotulo=f"os agregados: tirar {logico}")
            self._merge(logico, dados[logico])

    def meses_dos_agregados(self) -> list[str]:
        uniao = " UNION ".join(f"SELECT DISTINCT mes_ref FROM {self._nome(t)}" for t in COM_MES)
        return sorted({v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else str(v)[:10]
                       for v in self._valores(uniao, None, "os agregados: os meses publicados") if v is not None})

    def julgadas(self, conversa_ids: list[str]) -> dict[str, tuple]:
        if not conversa_ids:
            return {}
        self._temporaria("pessoas_carga_conversas", (("conversa_id", "texto"),),
                         [{"conversa_id": c} for c in conversa_ids], "a idempotência: as conversas (visão)")
        return {r[0]: (r[1], r[2]) for r in self._sql(
            f"SELECT conversa_id, versao_juiz, versao_catalogo FROM {self._nome('conversa_julgada')} WHERE conversa_id "
            "IN (SELECT conversa_id FROM pessoas_carga_conversas)", rotulo="a idempotência: as já julgadas")}

    def registrar_acesso(self, linha: dict) -> None:
        self._merge("capacitacao_acesso_individual_registro", [linha])

    def acessos(self, pessoa_id: str) -> list[dict]:
        return self._ler("capacitacao_acesso_individual_registro", "o retrato: os acessos",
                         "WHERE pessoa_id = :p ORDER BY em, acesso_id", {"p": pessoa_id})

    def ler_individual(self, pessoa_id: str, tabelas: list[str]) -> dict[str, list[dict]]:
        return {t: self._ler(t, f"a consulta individual: {t}", "WHERE pessoa_id = :p", {"p": pessoa_id})
                for t in tabelas_da_consulta(tabelas)}

    def gravar_custo(self, linhas: list[dict]) -> None:
        self._merge("capacitacao_carga_custo", linhas)

    # ---- 3e

    def gravar_ocorrencias_descoberta(self, linhas: list[dict]) -> None:
        self._merge("descoberta_ocorrencia", linhas)

    def ocorrencias_descoberta(self) -> list[dict]:
        return self._ler("descoberta_ocorrencia", "a descoberta: ler as ocorrências",
                         "ORDER BY candidato_id, conversa_id")

    def publicar_descoberta(self, dados: dict[str, list[dict]]) -> None:
        for logico in DESCOBERTA:
            self._sql(f"DELETE FROM {self._nome(logico)}", rotulo=f"a descoberta: tirar {logico}")
            self._merge(logico, dados.get(logico, []))

    def descoberta_do_enablement(self) -> dict[str, list[dict]]:
        return {l: self._ler(l, f"a descoberta: ler {l}", f"ORDER BY {TABELAS[l][1][0]}") for l in DESCOBERTA}

    def aplicar_semantica(self, sem: dict) -> list[str]:
        """O comentário de cada tabela e coluna, a chave primária e as estrangeiras (restrições informativas). Se a
        marca de alguma tabela não é a versão de hoje da semântica, reaplica em todas: tirar a chave primária de uma
        (`CASCADE`) tira as estrangeiras das outras que apontam para ela."""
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
        """[(rótulo, SQL)]: tirar as restrições antigas, os comentários, o NOT NULL e a chave primária, e por último as
        estrangeiras. O rótulo diz qual operação caiu, na falha."""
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
                if r.get("so_descritiva"):  # não cita a chave do destino: fica só no comentário
                    continue
                estrangeiras.append((f"semântica: a FK de {l} para {r['peca']}",
                                     f"ALTER TABLE {completo} ADD CONSTRAINT {fk} FOREIGN KEY "
                                     f"({', '.join(r['colunas'])}) REFERENCES {self._nome(r['peca'])} "
                                     f"({', '.join(r['colunas_da_peca'])})"))
        return tirar + chaves + estrangeiras


def _valor(tipo: str, v):
    """O texto ISO do núcleo no tipo do Spark: data vira `date`, data e hora vira `datetime` em UTC; o decimal vai
    como `float` (o `DOUBLE` não aceita `int`)."""
    if v is not None and tipo == "decimal":
        return float(v)
    if v is None or tipo not in ("data", "data_hora"):
        return v
    if tipo == "data":
        return dt.date.fromisoformat(str(v)[:10])
    return dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))


class ExecutorSpark:
    """O executor do job: a sessão Spark do próprio Databricks (a credencial é a do job, nunca de arquivo)."""

    def __init__(self, spark):
        self.spark = spark

    def sql(self, texto: str, parametros: dict | None = None) -> list:
        df = self.spark.sql(texto, args=parametros) if parametros else self.spark.sql(texto)
        return [tuple(r) for r in df.collect()]

    def fonte_temporaria(self, nome: str, colunas, linhas: list[dict]) -> None:
        dados = [tuple(_valor(t, l.get(c)) for c, t in colunas) for l in linhas]
        self.spark.createDataFrame(dados, schema=ddl(colunas)).createOrReplaceTempView(nome)
