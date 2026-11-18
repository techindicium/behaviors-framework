"""M26, frente 1c: as tabelas de pessoas (D-P23), o dublê SQLite, o adaptador da plataforma (com um executor que só
anota o SQL) e a semântica do módulo. Nada de rede, nada de relógio."""

from __future__ import annotations

import copy
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "plataforma" / "pessoas"
sys.path.insert(0, str(PESSOAS))

import contrato  # noqa: E402
import semantica  # noqa: E402
import tabelas_pessoas as tp  # noqa: E402
from adaptadores import databricks, sqlite  # noqa: E402
from fontes import sintetico  # noqa: E402

AGORA = "2026-11-18T12:00:00Z"
CRU = "valor-cru-de-teste"


def consolidado():
    return sintetico.gerar(5, 3)


class Colunas(unittest.TestCase):
    def test_so_os_cinco_tipos(self):
        for nome, (colunas, chave) in tp.TABELAS.items():
            self.assertTrue({t for _, t in colunas} <= set(tp.TIPOS), nome)
            self.assertTrue(set(chave) <= {c for c, _ in colunas}, nome)

    PROIBIDAS = {"token", "tokens", "texto", "trecho", "achado", "citacoes", "conteudo", "nome", "email"}

    def partes(self, tabela) -> set[str]:
        """As partes dos nomes das colunas, separadas por `_` (`contexto_bep` não é `texto`)."""
        return {p for c, _ in tp.TABELAS[tabela][0] for p in c.split("_")}

    def test_conversa_julgada_sem_tokens_nem_texto(self):
        self.assertFalse(self.partes("conversa_julgada") & self.PROIBIDAS)

    def test_ocorrencia_sem_texto_livre_nem_nivel_no_momento(self):
        self.assertNotIn("nivel_no_momento", [c for c, _ in tp.TABELAS["pessoa_ocorrencia"][0]])
        self.assertFalse(self.partes("pessoa_ocorrencia") & self.PROIBIDAS)

    def test_listas_vao_como_texto_com_virgula(self):
        dados, _ = tp.linhas_da_carga(consolidado(), AGORA)
        tipo = dict(tp.TABELAS["conversa_julgada"][0])["dimensoes_com_gatilho"]
        self.assertEqual(tipo, "texto")
        for l in dados["conversa_julgada"]:
            self.assertIsInstance(l["dimensoes_com_gatilho"], str)
            self.assertTrue(set(l["dimensoes_com_gatilho"].split(",")) <= set(contrato.DIMENSOES))

    def test_vereditos_da_tabela_e_so_confirmadas(self):
        c = consolidado()
        dados, recusadas = tp.linhas_da_carga(c, AGORA)
        self.assertEqual(recusadas, [])
        self.assertEqual(len(dados["pessoa_ocorrencia"]),
                         sum(1 for l in c if l["tipo"] == "ocorrencia" and l["confirmada"]))
        self.assertTrue({l["veredito"] for l in dados["pessoa_ocorrencia"]} <= {"praticou", "oportunidade", "na"})


class Recusadas(unittest.TestCase):
    """E1 da 7a: o motivo é um código fechado, nunca a mensagem do validador."""

    def linha_ruim(self, mexer):
        c = consolidado()
        oc = next(l for l in c if l["tipo"] == "ocorrencia")
        mexer(c, oc)
        return tp.linhas_da_carga(c, AGORA)

    def test_campo_proibido_vira_codigo_sem_valor_nem_chave(self):
        dados, recusadas = self.linha_ruim(lambda c, oc: oc.update(texto=CRU))
        self.assertEqual([r["motivo"] for r in recusadas], ["campo_proibido"])
        self.assertNotIn(CRU, json.dumps([dados, recusadas]))

    def test_chave_desconhecida_nao_vai_a_tabela(self):
        _, recusadas = self.linha_ruim(lambda c, oc: oc.update({"nome_de_alguem_" + CRU: 1}))
        self.assertEqual([r["motivo"] for r in recusadas], ["campo_fora_da_lista"])
        self.assertNotIn(CRU, json.dumps(recusadas))

    def test_cada_mensagem_do_validador_tem_codigo(self):
        casos = {
            "nao_e_objeto": lambda c, oc: c.append(None),
            "tipo_desconhecido": lambda c, oc: oc.update(tipo="outro"),
            "falta_campo": lambda c, oc: oc.pop("ref"),
            "fora_do_formato": lambda c, oc: oc.update(ref="evento-1"),
            "sem_conversa": lambda c, oc: oc.update(conversa_id="e" * 64),
            "pessoa_diferente": lambda c, oc: oc.update(pessoa_id="d" * 64),
            "ocorrencia_repetida": lambda c, oc: c.append(dict(oc)),
            "false_sem_clausula": lambda c, oc: oc.update(veredito="false", clausula_id=None, motivo_na=None),
            "na_sem_motivo": lambda c, oc: oc.update(veredito="na", motivo_na=None, clausula_id=None),
            "motivo_fora_de_na": lambda c, oc: oc.update(veredito="true", motivo_na="escopo", clausula_id=None),
        }
        for codigo, mexer in casos.items():
            with self.subTest(codigo):
                _, recusadas = self.linha_ruim(mexer)
                self.assertIn(codigo, {r["motivo"] for r in recusadas})
                self.assertTrue({r["motivo"] for r in recusadas} <= set(tp.MOTIVOS))

    def test_conversa_repetida_e_ocorrencias_da_recusada(self):
        def mexer(c, oc):
            conv = next(l for l in c if l["tipo"] == "conversa" and l["conversa_id"] == oc["conversa_id"])
            c.append(dict(conv))
        dados, recusadas = self.linha_ruim(mexer)
        motivos = {r["motivo"] for r in recusadas}
        self.assertEqual(motivos, {"conversa_repetida", "conversa_recusada"})
        self.assertNotIn(next(l for l in consolidado() if l["tipo"] == "ocorrencia")["conversa_id"],
                         {l["conversa_id"] for l in dados["pessoa_ocorrencia"]})

    def test_mensagem_desconhecida_vira_outro(self):
        self.assertEqual(tp.codigo_do_motivo("linha 3: algo novo " + CRU), "outro")


class Sqlite(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.arquivo = self.pasta / "t.db"
        self.d = sqlite.Adaptador({"arquivo": self.arquivo, "texto_livre": "nao"})
        self.d.preparar()

    def tearDown(self):
        shutil.rmtree(self.pasta, ignore_errors=True)

    def contar(self) -> dict:
        c = sqlite3.connect(str(self.arquivo))
        try:
            return {n: c.execute(f"SELECT COUNT(*) FROM {n}").fetchone()[0] for n in tp.TABELAS}
        finally:
            c.close()

    def test_merge_idempotente(self):
        dados, recusadas = tp.linhas_da_carga(consolidado(), AGORA)
        self.d.gravar("sintetico", "m1", AGORA, dados, recusadas)
        antes = self.contar()
        self.d.gravar("sintetico", "m1", AGORA, copy.deepcopy(dados), recusadas)
        self.assertEqual(self.contar(), antes)
        self.assertEqual(antes["pessoa"], 3)
        self.assertEqual(self.d.ultima_marca("sintetico"), "m1")

    def test_ocorrencias_antigas_da_conversa_saem(self):
        dados, _ = tp.linhas_da_carga(consolidado(), AGORA)
        self.d.gravar("sintetico", "m1", AGORA, dados, [])
        alvo = dados["pessoa_ocorrencia"][0]["conversa_id"]
        dados["pessoa_ocorrencia"] = [o for o in dados["pessoa_ocorrencia"] if o["conversa_id"] != alvo]
        self.d.gravar("sintetico", "m2", AGORA, dados, [])
        self.assertEqual([o for o in self.d.ocorrencias([dados["pessoa"][0]["pessoa_id"]])
                          if o["conversa_id"] == alvo], [])

    def test_recusadas_da_fonte_sao_trocadas(self):
        self.d.gravar("entrada", "m1", AGORA, {}, [{"linha": 3, "motivo": "outro"}])
        self.d.gravar("entrada", "m2", AGORA, {}, [{"linha": 5, "motivo": "falta_campo"}])
        c = sqlite3.connect(str(self.arquivo))
        try:
            self.assertEqual(c.execute("SELECT marca, linha, motivo FROM capacitacao_carga_recusada").fetchall(),
                             [("m2", 5, "falta_campo")])
        finally:
            c.close()

    def test_tabela_de_outro_dono_falha_sem_apagar(self):
        c = sqlite3.connect(str(self.pasta / "outro.db"))
        with c:
            c.execute("CREATE TABLE pessoa (x TEXT)")
            c.execute("INSERT INTO pessoa VALUES ('dela')")
        c.close()
        d = sqlite.Adaptador({"arquivo": self.pasta / "outro.db"})
        with self.assertRaises(tp.ErroDoDestino):
            d.preparar()
        c = sqlite3.connect(str(self.pasta / "outro.db"))
        try:
            self.assertEqual(c.execute("SELECT x FROM pessoa").fetchall(), [("dela",)])
        finally:
            c.close()

    def test_nao_aceita_texto_livre(self):
        for valor in ("sim", "s", True):
            with self.assertRaises(ValueError):
                sqlite.Adaptador({"arquivo": self.arquivo, "texto_livre": valor})


class Anotador:
    """Executor que só anota o SQL e as visões temporárias; nenhuma tabela existe."""

    def __init__(self):
        self.sql_feito, self.temporarias = [], {}

    def sql(self, texto, parametros=None):
        self.sql_feito.append((texto, parametros))
        return []

    def fonte_temporaria(self, nome, colunas, linhas):
        self.temporarias[nome] = linhas


class Plataforma(unittest.TestCase):
    def setUp(self):
        self.ex = Anotador()
        self.d = databricks.Adaptador({"catalogo": "cat_teste", "schema": "sch_teste", "texto_livre": "nao"}, self.ex)

    def test_nao_aceita_texto_livre(self):
        with self.assertRaises(ValueError):
            databricks.Adaptador({"catalogo": "c", "schema": "s", "texto_livre": "sim"}, self.ex)

    def test_nomes_invalidos_recusados(self):
        with self.assertRaises(ValueError):
            databricks.Adaptador({"catalogo": "c; DROP", "schema": "s"}, self.ex)

    def test_nenhum_valor_de_linha_no_sql(self):
        self.d.preparar()
        dados, _ = tp.linhas_da_carga(consolidado(), AGORA)
        self.d.gravar("sintetico", "m1", AGORA, dados, [{"linha": 1, "motivo": "outro"}])
        texto = "\n".join(t for t, _ in self.ex.sql_feito)
        for l in dados["pessoa_ocorrencia"] + dados["conversa_julgada"]:
            self.assertNotIn(l["conversa_id"], texto)
            self.assertNotIn(l["pessoa_id"], texto)
        self.assertIn("MERGE INTO `cat_teste`.`sch_teste`.`pessoa_ocorrencia`", texto)
        self.assertEqual(len(self.ex.temporarias["pessoas_carga_pessoa_ocorrencia"]), len(dados["pessoa_ocorrencia"]))

    def test_ordem_da_gravacao_estado_por_ultimo(self):
        dados, _ = tp.linhas_da_carga(consolidado(), AGORA)
        self.d.gravar("sintetico", "m1", AGORA, dados, [])
        textos = [t for t, _ in self.ex.sql_feito]
        self.assertTrue(textos[0].startswith("DELETE FROM `cat_teste`.`sch_teste`.`pessoa_ocorrencia`"))
        self.assertIn("capacitacao_carga_estado", textos[-1])

    def test_erro_da_plataforma_so_com_o_tipo(self):
        def quebra(texto, parametros=None):
            raise RuntimeError("a linha " + CRU + " não entrou")
        self.ex.sql = quebra
        with self.assertRaises(tp.ErroDoDestino) as e:
            self.d.ultima_marca("sintetico")
        self.assertNotIn(CRU, str(e.exception))

    def test_semantica_aplica_comentario_e_chaves(self):
        self.d.aplicar_semantica(semantica.carregar())
        texto = "\n".join(t for t, _ in self.ex.sql_feito)
        for nome, (_, chave) in tp.TABELAS.items():
            self.assertIn(f"COMMENT ON TABLE `cat_teste`.`sch_teste`.`{nome}`", texto)
            self.assertIn(f"ADD CONSTRAINT pk_{nome} PRIMARY KEY ({', '.join(chave)})", texto)
        self.assertIn("FOREIGN KEY (pessoa_id) REFERENCES `cat_teste`.`sch_teste`.`pessoa`", texto)
        self.assertIn("bep.semantica.pessoas", texto)


class Semantica(unittest.TestCase):
    GRUPOS = {"individuais.json": tp.INDIVIDUAIS, "agregados.json": tp.AGREGADOS, "controle.json": tp.CONTROLE}

    def test_a_semantica_cobre_cada_tabela(self):
        self.assertEqual(semantica.conferir(tp.TABELAS, grupos=self.GRUPOS), [])

    def test_grupos_cobrem_todas(self):
        self.assertEqual(set(tp.INDIVIDUAIS + tp.AGREGADOS + tp.CONTROLE), set(tp.TABELAS))

    def test_motivo_na_aceita_desacordo(self):
        """F1 da crítica do escopo da 1d: a coluna `motivo_na` leva o `desacordo`, e a semântica lista os motivos do
        contrato."""
        c = consolidado()
        oc = next(l for l in c if l["tipo"] == "ocorrencia" and l["confirmada"])
        oc.update(veredito="na", motivo_na="desacordo", clausula_id=None)
        dados, recusadas = tp.linhas_da_carga(c, AGORA)
        self.assertEqual(recusadas, [])
        self.assertIn("desacordo", {l["motivo_na"] for l in dados["pessoa_ocorrencia"]})
        valores = semantica.carregar()["pecas"]["pessoa_ocorrencia"]["colunas"]["motivo_na"]["valores"]
        self.assertEqual(tuple(valores), contrato.MOTIVOS_NA)

    def test_os_valores_do_motivo_sao_os_codigos(self):
        sem = semantica.carregar()
        self.assertEqual(tuple(sem["pecas"]["capacitacao_carga_recusada"]["colunas"]["motivo"]["valores"]),
                         tp.MOTIVOS)

    def quebrada(self, mexer) -> list[str]:
        sem = copy.deepcopy(semantica.carregar())
        mexer(sem["pecas"])
        return semantica.conferir(tp.TABELAS, sem)

    def test_cobra_descricao_grao_chave_relacoes_e_colunas(self):
        casos = {
            "falta descricao": lambda p: p["pessoa"]["descricao"].update(pt=""),
            "falta grao": lambda p: p["pessoa"]["grao"].update(pt=""),
            "a chave": lambda p: p["pessoa"].update(chave=["aceite_ref"]),
            "não existe na fase": lambda p: p["pessoa_ocorrencia"]["relacoes"].append(
                {"colunas": ["pessoa_id"], "peca": "time", "colunas_da_peca": ["time_id"], "cardinalidade": "N:1"}),
            "falta descrição, formato": lambda p: p["conversa_julgada"]["colunas"]["dia"].pop("de_onde"),
            "as colunas não são": lambda p: p["conversa_julgada"]["colunas"].pop("dia"),
            "tabela sem semântica": lambda p: p.pop("pessoa_nivel_observado"),
        }
        for pedaco, mexer in casos.items():
            with self.subTest(pedaco):
                self.assertTrue(any(pedaco in e for e in self.quebrada(mexer)), pedaco)

    def test_comentario_sem_aspa_simples(self):
        sem = semantica.carregar()
        for nome in tp.TABELAS:
            self.assertNotIn("'", semantica.comentario_da_peca(sem, nome))
            for c in sem["pecas"][nome]["colunas"]:
                self.assertNotIn("'", semantica.comentario_da_coluna(sem, nome, c))


if __name__ == "__main__":
    unittest.main()
