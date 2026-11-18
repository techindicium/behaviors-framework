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
- **Erros:** a mensagem leva só o tipo da exceção da plataforma, nunca o texto dela, que pode trazer um valor de linha.
- **Ordem da gravação:** a da interface (`tabelas_pessoas.py`): a fonte substitui o que trouxe antes (C1), as
  recusadas antigas da fonte saem, depois as tabelas, a pessoa sem conversa julgada sai e, por último, o estado. O Delta não tem transação de várias instruções; se cair no meio, a próxima
  rodada refaz a mesma carga (a marca só muda no fim), e o `MERGE` não duplica.
"""

from __future__ import annotations

import datetime as dt

import semantica
from tabelas_pessoas import TABELAS, Destino, ErroDoDestino, conferir_config, nome_valido

TIPO = {"texto": "STRING", "inteiro": "BIGINT", "logico": "BOOLEAN", "data": "DATE", "data_hora": "TIMESTAMP"}
PROPRIEDADE = "bep.semantica.pessoas"
DADOS = ("comportamento_catalogo", "pessoa", "conversa_julgada", "pessoa_ocorrencia")


def ddl(colunas) -> str:
    return ", ".join(f"{c} {TIPO[t]}" for c, t in colunas)


def merge(nome: str, fonte: str, colunas, chave) -> str:
    nomes = [c for c, _ in colunas]
    resto = [c for c in nomes if c not in chave]
    return (f"MERGE INTO {nome} AS t USING {fonte} AS s ON " + " AND ".join(f"t.{c} = s.{c}" for c in chave)
            + " WHEN MATCHED THEN UPDATE SET " + ", ".join(f"t.{c} = s.{c}" for c in resto)
            + f" WHEN NOT MATCHED THEN INSERT ({', '.join(nomes)}) VALUES ({', '.join(f's.{c}' for c in nomes)})")


class Adaptador(Destino):
    nome = "databricks"

    def __init__(self, config: dict, executor=None):
        conferir_config(config)
        self.catalogo, self.schema = (nome_valido(config.get(k), k) for k in ("catalogo", "schema"))
        self.executor = executor

    def _nome(self, logico: str) -> str:
        return f"`{self.catalogo}`.`{self.schema}`.`{nome_valido(logico)}`"

    def _sql(self, texto: str, parametros: dict | None = None) -> list:
        try:
            return self.executor.sql(texto, parametros)
        except ErroDoDestino:
            raise
        except Exception as e:
            raise ErroDoDestino(f"a plataforma recusou: {type(e).__name__}") from None

    def _temporaria(self, nome: str, colunas, linhas: list[dict]) -> None:
        try:
            self.executor.fonte_temporaria(nome, colunas, linhas)
        except Exception as e:
            raise ErroDoDestino(f"a plataforma recusou as linhas: {type(e).__name__}") from None

    def _colunas_de(self, logico: str) -> list[str]:
        return [str(r[0]).lower() for r in self._sql(
            f"SELECT column_name FROM `{self.catalogo}`.information_schema.columns WHERE lower(table_schema) = "
            ":schema AND lower(table_name) = :tabela ORDER BY ordinal_position",
            {"schema": self.schema.lower(), "tabela": logico})]

    def _marcada(self, logico: str) -> bool:
        return PROPRIEDADE in {r[0] for r in self._sql(f"SHOW TBLPROPERTIES {self._nome(logico)}")}

    def preparar(self) -> None:
        """Cria as tabelas que não existem; confere todas antes de criar qualquer uma."""
        for logico, (colunas, _) in TABELAS.items():
            tem = self._colunas_de(logico)
            if tem and tem != [c for c, _ in colunas]:
                if self._marcada(logico):  # C4: uma versão anterior da própria carga; o MERGE falharia no meio
                    raise ErroDoDestino(f"a tabela {logico} é de uma versão anterior da carga, com outras colunas: "
                                        "recriar com o OK do admin; nada foi apagado")
                raise ErroDoDestino(f"a tabela {logico} já existe com outras colunas e não é da carga: nada foi "
                                    "apagado")
        sem = semantica.carregar()
        for logico, (colunas, _) in TABELAS.items():
            self._sql(f"CREATE TABLE IF NOT EXISTS {self._nome(logico)} ({ddl(colunas)}) USING DELTA "
                      f"COMMENT '{semantica.comentario_da_peca(sem, logico)}'")

    def ultima_marca(self, fonte: str) -> str | None:
        r = self._sql(f"SELECT marca FROM {self._nome('capacitacao_carga_estado')} WHERE fonte = :fonte",
                      {"fonte": fonte})
        return r[0][0] if r else None

    def _merge(self, logico: str, linhas: list[dict]) -> None:
        if linhas:
            colunas, chave = TABELAS[logico]
            temp = f"pessoas_carga_{logico}"
            self._temporaria(temp, colunas, linhas)
            self._sql(merge(self._nome(logico), temp, colunas, chave))

    def gravar(self, fonte: str, marca: str, carregado_em: str, dados: dict[str, list[dict]],
               recusadas: list[dict]) -> None:
        conversas = [{"conversa_id": l["conversa_id"]} for l in dados.get("conversa_julgada", [])]
        julgada, ocorrencia = self._nome("conversa_julgada"), self._nome("pessoa_ocorrencia")
        if "conversa_julgada" in dados:  # a fonte substitui o que trouxe antes (C1); a visão vai mesmo vazia
            self._temporaria("pessoas_carga_conversas", (("conversa_id", "texto"),), conversas)
            self._sql(f"DELETE FROM {self._nome('pessoa_nivel_observado')} WHERE pessoa_id IN (SELECT j.pessoa_id "
                      f"FROM {julgada} AS j LEFT ANTI JOIN pessoas_carga_conversas AS n ON j.conversa_id = "
                      "n.conversa_id WHERE j.fonte_carga = :fonte)", {"fonte": fonte})
            self._sql(f"DELETE FROM {ocorrencia} WHERE conversa_id IN (SELECT conversa_id FROM {julgada} WHERE "
                      "fonte_carga = :fonte)", {"fonte": fonte})
            self._sql(f"DELETE FROM {julgada} WHERE fonte_carga = :fonte", {"fonte": fonte})
            self._sql(f"DELETE FROM {ocorrencia} WHERE conversa_id IN "
                      "(SELECT conversa_id FROM pessoas_carga_conversas)")
        self._sql(f"DELETE FROM {self._nome('capacitacao_carga_recusada')} WHERE fonte = :fonte", {"fonte": fonte})
        for logico in DADOS:
            self._merge(logico, dados.get(logico, []))
        self._merge("capacitacao_carga_recusada", [{**r, "fonte": fonte, "marca": marca, "carregado_em": carregado_em}
                                                   for r in recusadas])
        if "conversa_julgada" in dados:  # a pessoa sem conversa julgada sai, com o nível
            for logico in ("pessoa_nivel_observado", "pessoa"):
                self._sql(f"DELETE FROM {self._nome(logico)} WHERE pessoa_id NOT IN "
                          f"(SELECT pessoa_id FROM {julgada})")
        self._merge("capacitacao_carga_estado", [{
            "fonte": fonte, "marca": marca, "carregado_em": carregado_em, "recusadas": len(recusadas),
            "linhas": sum(len(dados.get(n, [])) for n in ("conversa_julgada", "pessoa_ocorrencia"))}])

    def ocorrencias(self, pessoas: list[str]) -> list[dict]:
        if not pessoas:
            return []
        colunas = [c for c, _ in TABELAS["pessoa_ocorrencia"][0]]
        self._temporaria("pessoas_carga_pessoas", (("pessoa_id", "texto"),), [{"pessoa_id": p} for p in pessoas])
        linhas = self._sql(f"SELECT {', '.join(colunas)} FROM {self._nome('pessoa_ocorrencia')} WHERE pessoa_id IN "
                           "(SELECT pessoa_id FROM pessoas_carga_pessoas) ORDER BY dia, conversa_id, comportamento, n")
        return [{c: (v.isoformat() if isinstance(v, dt.date) else v) for c, v in zip(colunas, r)} for r in linhas]

    def conversas(self, pessoas: list[str]) -> list[dict]:
        if not pessoas:
            return []
        self._temporaria("pessoas_carga_pessoas", (("pessoa_id", "texto"),), [{"pessoa_id": p} for p in pessoas])
        linhas = self._sql(f"SELECT pessoa_id, conversa_id, dia FROM {self._nome('conversa_julgada')} WHERE pessoa_id "
                           "IN (SELECT pessoa_id FROM pessoas_carga_pessoas) ORDER BY dia, conversa_id")
        return [{"pessoa_id": r[0], "conversa_id": r[1],
                 "dia": r[2].isoformat() if isinstance(r[2], dt.date) else r[2]} for r in linhas]

    def gravar_nivel(self, linhas: list[dict]) -> None:
        self._merge("pessoa_nivel_observado", linhas)

    def aplicar_semantica(self, sem: dict) -> list[str]:
        """O comentário de cada tabela e coluna, a chave primária e as estrangeiras (restrições informativas). Se a
        marca de alguma tabela não é a versão de hoje da semântica, reaplica em todas: tirar a chave primária de uma
        (`CASCADE`) tira as estrangeiras das outras que apontam para ela."""
        versao = sem["versao"]
        if all({r[0]: r[1] for r in self._sql(f"SHOW TBLPROPERTIES {self._nome(l)}")}.get(PROPRIEDADE) == versao
               for l in TABELAS):
            return []
        for texto in self.sql_da_semantica(sem, list(TABELAS)):
            self._sql(texto)
        for l in TABELAS:
            self._sql(f"ALTER TABLE {self._nome(l)} SET TBLPROPERTIES ('{PROPRIEDADE}' = '{versao}')")
        return list(TABELAS)

    def sql_da_semantica(self, sem: dict, logicos: list[str]) -> list[str]:
        tirar, chaves, estrangeiras = [], [], []
        for l in logicos:
            p, completo = sem["pecas"][l], self._nome(l)
            pk = nome_valido(f"pk_{l}")
            tirar.append(f"ALTER TABLE {completo} DROP CONSTRAINT IF EXISTS {pk} CASCADE")
            chaves.append(f"COMMENT ON TABLE {completo} IS '{semantica.comentario_da_peca(sem, l)}'")
            for c in p["colunas"]:
                chaves.append(f"ALTER TABLE {completo} ALTER COLUMN {c} COMMENT "
                              f"'{semantica.comentario_da_coluna(sem, l, c)}'")
            chaves += [f"ALTER TABLE {completo} ALTER COLUMN {c} SET NOT NULL" for c in p["chave"]]
            chaves.append(f"ALTER TABLE {completo} ADD CONSTRAINT {pk} PRIMARY KEY ({', '.join(p['chave'])})")
            for r in p.get("relacoes", []):
                fk = nome_valido(f"fk_{l}_{r['peca']}")
                tirar.insert(0, f"ALTER TABLE {completo} DROP CONSTRAINT IF EXISTS {fk}")
                estrangeiras.append(f"ALTER TABLE {completo} ADD CONSTRAINT {fk} FOREIGN KEY "
                                    f"({', '.join(r['colunas'])}) REFERENCES {self._nome(r['peca'])} "
                                    f"({', '.join(r['colunas_da_peca'])})")
        return tirar + chaves + estrangeiras


def _valor(tipo: str, v):
    """O texto ISO do núcleo no tipo do Spark: data vira `date`, data e hora vira `datetime` em UTC."""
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
