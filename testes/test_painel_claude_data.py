"""Fase 6: o painel c1 no Claude Data (`painel/`).

- cada consulta só cita tabelas e colunas que existem na camada semântica, e roda (num banco de teste, com o dialeto
  do teste) devolvendo as colunas que o painel espera;
- nenhuma consulta agregada lê tabela individual, nem agrega, nem faz conta: o painel lê as células como a tabela as
  publica, e nada soma faixa nem reconstrói uma contagem a partir de célula suprimida;
- nenhuma consulta lê versão antiga de tabela (o histórico da plataforma);
- as consultas individuais leem só as tabelas com trecho, dizem que exigem o grupo de leitura individual, não devolvem
  pessoa, conversa, time, dia nem evento, e só trazem trecho com 5 pessoas distintas ou mais;
- cada filtro tem um padrão que prende o valor;
- o HTML não usa rede nem `innerHTML`, está em dia com o `montar.py`, e os dados fictícios embutidos têm as colunas de
  saída de cada consulta;
- todo rótulo do HTML está no arquivo de textos.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sqlite3
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PAINEL = RAIZ / "painel"
PESSOAS = RAIZ / "plataforma" / "pessoas"
SEMANTICA = PESSOAS / "semantica"
TEXTOS = PESSOAS / "textos" / "pt.json"
DIALETO_EXEMPLO = RAIZ / "instalacao" / "exemplo-databricks" / "painel-dialeto.json"


def _carregar(nome: str, caminho: Path):
    spec = importlib.util.spec_from_file_location(nome, caminho)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


montar = _carregar("painel_montar", PAINEL / "montar.py")
if str(PESSOAS) not in sys.path:
    sys.path.insert(0, str(PESSOAS))
import tabelas_pessoas  # noqa: E402

AGREGADAS_PODEM_LER = set(tabelas_pessoas.AGGREGATE) | set(tabelas_pessoas.DISCOVERY) | {"load_cost"}
INDIVIDUAIS = (set(tabelas_pessoas.INDIVIDUAL) | set(tabelas_pessoas.DISCOVERY_INDIVIDUAL)
               | {"individual_access_log"})
INDIVIDUAIS_PODEM_LER = set(tabelas_pessoas.TABLES_WITH_TEXT)
NUNCA_NA_SAIDA_INDIVIDUAL = {"person_id", "conversation_id", "team_id_at_time", "day", "event_ref", "event_refs",
                             "variation_id", "loaded_at"}
AGREGACAO = re.compile(r"\b(SUM|AVG|COUNT|MIN|MAX|STDDEV\w*|VAR\w*|MEDIAN|PERCENTILE\w*|ANY_VALUE|FIRST_VALUE|"
                       r"LAST_VALUE|LAG|LEAD|COLLECT_\w+|ARRAY_AGG|STRING_AGG|LISTAGG|GROUP_CONCAT)\s*\(", re.I)
HISTORICO = re.compile(r"VERSION\s+AS\s+OF|TIMESTAMP\s+AS\s+OF|FOR\s+SYSTEM_TIME|\bHISTORY\b|table_changes|"
                       r"\bCHANGES\b|@v\d|\bAT\s*\(\s*(?:TIMESTAMP|OFFSET|STATEMENT)", re.I)
PARAMETRO = re.compile(r"\{\{([a-z_]+)\}\}")
PREFIXO_TABELA = re.compile(r"\{catalogo\}\.\{schema\}\.([a-z_]+)")
# a fonte de rede: só o espaço de nomes do SVG, que é texto e não carrega nada
REDE = re.compile(r"https?://(?!www\.w3\.org/2000/svg\")|\bfetch\s*\(|XMLHttpRequest|WebSocket|EventSource|"
                  r"sendBeacon|\bimport\s*\(|<link\b|<iframe\b|<img\b|\ssrc\s*=|@import|url\s*\(|navigator\.", re.I)
HTML_CRU = re.compile(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\s*\(|new\s+Function", re.I)
DADO_REAL = re.compile(r"R\$\s*\d|\b[\w.+-]+@[\w-]+\.[\w.]+\b")
FERRAMENTAS = re.compile(r"Databricks|Airflow|Jira|Atlassian|GitHub|GitLab|DADOS-\d|Snowflake|BigQuery|Redshift|"
                         r"Spark|Unity Catalog", re.I)


def semantica() -> dict:
    pecas = {}
    for arq in sorted(SEMANTICA.glob("*.json")):
        pecas.update(json.loads(arq.read_bytes().decode("utf-8"))["objects"])
    return pecas


SEM = semantica()
CONSULTAS = montar.ler_consultas()


def colunas(tabela: str) -> set:
    return set(SEM[tabela]["columns"])


def limpo(sql: str) -> str:
    """Sem comentários e sem o conteúdo dos textos entre aspas (fica `''`)."""
    return re.sub(r"'[^']*'", "''", montar.sem_comentarios(sql))


def faixas() -> set:
    """As colunas que a tabela publica em faixa (texto: <5, 5-9, 10-19, ...): nunca entram numa conta."""
    return {c for p in SEM.values() for c, d in p["columns"].items()
            if re.search(r"faixa|<5|\(R5\)", d.get("format", "") + " " + (d.get("description", {}).get("pt") or ""))}


def analisar(sql: str) -> dict:
    """As tabelas (alias → tabela), as CTEs (alias → cte), os nomes de saída e os problemas de citação."""
    s = limpo(sql)
    problemas = []
    tabelas, ctes, aliases_cte = {}, set(), {}
    for m in re.finditer(r"\{catalogo\}\.\{schema\}\.([a-z_]+)(\s+AS\s+([a-z_]+))?", s):
        if not m.group(3):
            problemas.append(f"tabela sem alias AS: {m.group(1)}")
        else:
            tabelas[m.group(3)] = m.group(1)
    ctes = set(re.findall(r"(?:\bWITH|,)\s*([a-z_]+)\s+AS\s*\(", s))
    for m in re.finditer(r"\b(?:FROM|JOIN)\s+([a-z_]+)\s+AS\s+([a-z_]+)", s):
        if m.group(1) not in ctes:
            problemas.append(f"FROM/JOIN de algo que não é tabela do módulo nem CTE: {m.group(1)}")
        aliases_cte[m.group(2)] = m.group(1)
    for m in re.finditer(r"\b(?:FROM|JOIN)\s+(\S+)", s):
        alvo = m.group(1)
        if not (alvo.startswith("{catalogo}.{schema}.") or alvo in ctes):
            problemas.append(f"FROM/JOIN fora do prefixo: {alvo}")
    saidas = set(re.findall(r"\bAS\s+([a-z_][a-z0-9_]*)", s))
    reais = set(tabelas.values())
    todas = set().union(*(colunas(t) for t in reais)) if reais else set()
    sem_tabelas = PREFIXO_TABELA.sub(" ", s)
    for m in re.finditer(r"\b([a-z_]+)\.([a-z_][a-z0-9_]*)", sem_tabelas):
        alias, col = m.group(1), m.group(2)
        if alias in tabelas:
            if col not in colunas(tabelas[alias]):
                problemas.append(f"{tabelas[alias]}.{col} não está na semântica")
        elif alias in aliases_cte:
            # a coluna de uma CTE é de uma tabela da consulta ou é calculada nela, com nome (AS), como a ordem dos
            # trechos de cada pessoa
            if col not in todas and col not in saidas:
                problemas.append(f"{alias}.{col}: coluna que nenhuma tabela da consulta tem")
        else:
            problemas.append(f"alias desconhecido: {alias}")
    soltos = re.sub(r"\b[a-z_]+\.[a-z_][a-z0-9_]*", " ", sem_tabelas)
    for nome in set(re.findall(r"\b[a-z_][a-z0-9_]*\b", soltos)):
        if nome not in tabelas and nome not in aliases_cte and nome not in ctes and nome not in saidas \
                and nome not in todas:
            problemas.append(f"nome solto que não é coluna, alias nem CTE: {nome}")
    return {"tabelas": tabelas, "reais": reais, "ctes": ctes, "problemas": problemas, "limpo": s}


class Manifesto(unittest.TestCase):
    def test_toda_consulta_esta_no_manifesto_e_vice_versa(self):
        nos_arquivos = {p.relative_to(PAINEL).as_posix() for p in (PAINEL / "consultas").rglob("*.sql")}
        self.assertEqual(nos_arquivos, {c["arquivo"] for c in CONSULTAS})
        ids = [c["id"] for c in CONSULTAS]
        self.assertEqual(len(ids), len(set(ids)))

    def test_o_cabecalho_diz_o_id_e_o_acesso_e_a_pasta_confere(self):
        for c in CONSULTAS:
            with self.subTest(c["id"]):
                self.assertIn(c["acesso"], ("agregado", "individual"))
                self.assertTrue(c["arquivo"].startswith(f"consultas/{c['acesso']}/"))
                self.assertIn(f"-- consulta: {c['id']}\n", c["sql"])
                self.assertIn(f"-- acesso: {c['acesso']}\n", c["sql"])
                self.assertRegex(c["sql"], r"-- visual: \S")

    def test_os_parametros_sao_os_do_manifesto_e_cada_um_tem_padrao_que_prende(self):
        man = montar.manifesto()["parametros"]
        for c in CONSULTAS:
            with self.subTest(c["id"]):
                usados = set(PARAMETRO.findall(c["sql"]))
                self.assertEqual(usados, set(c["parametros"]))
                for p in usados:
                    self.assertIn(p, man)
                    # o filtro só aparece entre aspas, como texto ou data
                    self.assertEqual(len(re.findall(r"\{\{" + p + r"\}\}", c["sql"])),
                                     len(re.findall(r"'\{\{" + p + r"\}\}'", c["sql"])))
        for nome, regra in man.items():
            with self.subTest(nome):
                padrao = re.compile(regra["padrao"])
                self.assertTrue(regra["padrao"].startswith("^") and regra["padrao"].endswith("$"))
                for ruim in ("x' OR '1'='1", "a\\b", "a b", "a;b", "", "2026-11-30'--"):
                    self.assertIsNone(padrao.fullmatch(ruim), ruim)

    def test_os_padroes_aceitam_os_valores_de_verdade(self):
        man = montar.manifesto()["parametros"]
        bons = {"month": "2026-11-30", "month_before": "2026-08-31", "month_start": "2026-06-30",
                "cost_month_start": "2026-09-01", "group_code": "outros_times",
                "behavior": "pessoa-protege-dado-sensivel", "new_behavior_id": "g-0123456789abcdef"}
        self.assertEqual(set(bons), set(man))
        for nome, valor in bons.items():
            self.assertRegex(valor, man[nome]["padrao"])

    def test_o_month_e_so_o_fim_do_mes(self):
        """Crítica da fase 7: a janela dos trechos não é um filtro livre. O month aceita só o último dia de um mês
        (duas rodadas não diferem de um dia, e a diferença não isola os trechos daquele dia), e o começo da janela sai
        dele na consulta, sem parâmetro."""
        import calendar
        padrao = re.compile(montar.manifesto()["parametros"]["month"]["padrao"])
        for ano in (2025, 2026, 2028, 2030, 2032, 2096):
            for mes in range(1, 13):
                ultimo = calendar.monthrange(ano, mes)[1]
                for dia in range(1, 32):
                    valor = f"{ano:04d}-{mes:02d}-{dia:02d}"
                    self.assertEqual(bool(padrao.fullmatch(valor)), dia == ultimo, valor)
        self.assertNotIn("window_start", montar.manifesto()["parametros"])
        for c in CONSULTAS:
            self.assertNotIn("{{window_start}}", c["sql"], c["id"])

    def test_cada_consulta_tem_titulo_e_descricao_no_arquivo_de_textos(self):
        tx = json.loads(TEXTOS.read_bytes().decode("utf-8"))["dashboard_queries"]
        for c in CONSULTAS:
            self.assertTrue(tx[c["id"]]["titulo"] and tx[c["id"]]["descricao"], c["id"])
        for c in CONSULTAS:
            if c["acesso"] == "individual":
                self.assertIn("grupo de leitura individual", tx[c["id"]]["descricao"])


class TabelasEColunas(unittest.TestCase):
    def test_so_cita_tabela_e_coluna_da_semantica(self):
        for c in CONSULTAS:
            with self.subTest(c["id"]):
                a = analisar(c["sql"])
                self.assertEqual(a["problemas"], [])
                self.assertTrue(a["reais"])
                for t in a["reais"]:
                    self.assertIn(t, SEM)
                    self.assertIn(t, tabelas_pessoas.TABLES)

    def test_a_semantica_das_tabelas_lidas_tem_as_colunas_da_tabela(self):
        lidas = set().union(*(analisar(c["sql"])["reais"] for c in CONSULTAS))
        for t in lidas:
            self.assertEqual(colunas(t), {n for n, _ in tabelas_pessoas.TABLES[t][0]}, t)

    def test_a_guarda_pega_coluna_inventada_e_tabela_de_fora(self):
        ruim = ("SELECT p.taxa_exata, nota FROM {catalogo}.{schema}.company_behavior_practice AS p "
                "JOIN outra_coisa AS o ON o.x = p.group_code")
        problemas = analisar(ruim)["problemas"]
        self.assertTrue(any("taxa_exata" in x for x in problemas))
        self.assertTrue(any("nota" in x for x in problemas))
        self.assertTrue(any("outra_coisa" in x for x in problemas))


class Supressao(unittest.TestCase):
    def agregadas(self):
        return [c for c in CONSULTAS if c["acesso"] == "agregado"]

    def test_nenhuma_agregada_le_tabela_individual(self):
        for c in self.agregadas():
            with self.subTest(c["id"]):
                reais = analisar(c["sql"])["reais"]
                self.assertEqual(reais & INDIVIDUAIS, set())
                self.assertTrue(reais <= AGREGADAS_PODEM_LER, reais - AGREGADAS_PODEM_LER)

    def test_nenhuma_agregada_agrega_nem_faz_conta(self):
        """Sem função de agregação, janela, GROUP BY ou operador: a célula sai como a tabela a publicou (a
        supressão é na escrita). É o que impede somar faixas ou tirar a célula escondida pela diferença."""
        for c in self.agregadas():
            with self.subTest(c["id"]):
                s = analisar(c["sql"])["limpo"]
                self.assertIsNone(AGREGACAO.search(s))
                self.assertNotRegex(s, r"\bGROUP\s+BY\b|\bHAVING\b|\bOVER\s*\(|\bUNION\b|\bEXCEPT\b|\bMINUS\b")
                self.assertNotRegex(s, r"[+*/%]|\s-\s|\|\|")

    def test_nenhuma_consulta_poe_faixa_numa_conta(self):
        fx = faixas()
        self.assertTrue({"eligible_people", "practicing_people", "people_observed", "distinct_people",
                         "people"} <= fx)
        for c in CONSULTAS:
            s = analisar(c["sql"])["limpo"]
            for m in AGREGACAO.finditer(s):
                dentro = s[m.end():s.index(")", m.end())]
                self.assertEqual(set(re.findall(r"[a-z_]+", dentro)) & fx - {"person_id"}, set(), c["id"])
            for col in fx:
                self.assertNotRegex(s, rf"[+*/-]\s*\w*\.?{col}\b|\b{col}\s*[+*/-]", c["id"])

    def test_nenhuma_consulta_le_versao_antiga_de_tabela(self):
        for c in CONSULTAS:
            self.assertIsNone(HISTORICO.search(montar.sem_comentarios(c["sql"])), c["id"])

    def test_a_guarda_da_conta_pega_a_soma_de_faixas(self):
        s = limpo("SELECT SUM(p.eligible_people) AS x FROM {catalogo}.{schema}.company_behavior_practice AS p")
        self.assertIsNotNone(AGREGACAO.search(s))
        self.assertIsNotNone(HISTORICO.search("SELECT * FROM t VERSION AS OF 3"))

    def test_a_celula_suprimida_vem_com_a_marca(self):
        """Quem lê a taxa lê também a supressão e o motivo: o painel não confunde oculta com zero."""
        for c in self.agregadas():
            saida = montar.colunas_de_saida(c["sql"])
            if "practice_rate" in saida:
                self.assertTrue({"suppressed", "suppression_reason", "catalog_version"} <= set(saida), c["id"])


class Individuais(unittest.TestCase):
    def individual_tables(self):
        return [c for c in CONSULTAS if c["acesso"] == "individual"]

    def test_existem_e_leem_so_as_tabelas_com_trecho(self):
        self.assertEqual({c["id"] for c in self.individual_tables()}, {"10_trechos_behavior", "11_trechos_shadow"})
        for c in self.individual_tables():
            self.assertTrue(analisar(c["sql"])["reais"] <= INDIVIDUAIS_PODEM_LER, c["id"])

    def test_dizem_que_exigem_o_grupo_de_leitura_individual(self):
        for c in self.individual_tables():
            self.assertIn("-- Exige o grupo de leitura individual", c["sql"], c["id"])
            self.assertIn("Nunca compartilhe esta consulta ao vivo", c["sql"], c["id"])

    def test_dizem_por_que_ficam_fora_do_registro_de_acessos(self):
        # a semântica da tabela lida diz as duas leituras; a consulta diz por que esta não entra no registro
        for c in self.individual_tables():
            self.assertIn("-- Fora do registro de acessos:", c["sql"], c["id"])
            self.assertIn("opção c", c["sql"], c["id"])
            for tabela in analisar(c["sql"])["reais"]:
                descricao = SEM[tabela]["description"]["pt"]
                self.assertIn("registro de acessos", descricao, tabela)
                self.assertIn("5 pessoas distintas ou mais com trecho", descricao, tabela)

    def test_nao_devolvem_pessoa_conversa_time_dia_nem_evento(self):
        for c in self.individual_tables():
            saida = set(montar.colunas_de_saida(c["sql"]))
            self.assertEqual(saida & NUNCA_NA_SAIDA_INDIVIDUAL, set(), c["id"])
            self.assertTrue({"evidence", "rationale"} <= saida, c["id"])

    def test_so_com_5_pessoas_distintas_e_sem_texto_vencido(self):
        for c in self.individual_tables():
            s = analisar(c["sql"])["limpo"]
            self.assertRegex(s, r"HAVING\s+COUNT\(DISTINCT\s+\w+\.person_id\)\s*>=\s*5", c["id"])
            self.assertRegex(s, r"\w+\.evidence\s+IS\s+NOT\s+NULL", c["id"])
            self.assertRegex(s, r"FETCH\s+FIRST\s+\d+\s+ROWS\s+ONLY", c["id"])
            # a conta das 5 pessoas é das que têm trecho: a linha sem trecho sai antes do HAVING, não depois
            filtro = re.search(r"\w+\.evidence\s+IS\s+NOT\s+NULL", s).start()
            self.assertLess(filtro, re.search(r"\bHAVING\b", s).start(), c["id"])


# ------------------------------------------------------------------------------------------------ rodar de verdade

DIALETO_TESTE = {"prefixo": "main", "trocas": [{"de": r"DATE '([^']*)' - INTERVAL '(\d+)' DAY",
                                                "para": r"date('\1', '-\2 days')"},
                                               {"de": r"DATE '([^']*)'", "para": r"'\1'"},
                                               {"de": r"FETCH FIRST (\d+) ROWS ONLY", "para": r"LIMIT \1"}]}
VALORES = {"month": "2026-11-30", "month_before": "2026-08-31", "month_start": "2026-06-30",
           "cost_month_start": "2026-09-01", "group_code": "empresa",
           "behavior": "pessoa-protege-dado-sensivel", "new_behavior_id": "g-0123456789abcdef"}
TIPO_SQLITE = {"text": "TEXT", "integer": "INTEGER", "boolean": "INTEGER", "date": "TEXT", "timestamp": "TEXT",
               "decimal": "REAL"}


def banco() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    for nome, (cols, _) in tabelas_pessoas.TABLES.items():
        con.execute(f"CREATE TABLE {nome} (" + ", ".join(f"{c} {TIPO_SQLITE[t]}" for c, t in cols) + ")")
    return con


def inserir(con, tabela: str, linha: dict) -> None:
    cols = [c for c, _ in tabelas_pessoas.TABLES[tabela][0]]
    con.execute(f"INSERT INTO {tabela} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                [linha.get(c) for c in cols])


def rodar(con, cid: str, valores=None) -> tuple[list[str], list[tuple]]:
    c = [x for x in CONSULTAS if x["id"] == cid][0]
    sql = montar.renderizar(c["sql"], "cat_teste", "sch_teste", DIALETO_TESTE)
    for k, v in (valores or VALORES).items():
        sql = sql.replace("{{" + k + "}}", v)
    cur = con.execute(sql)
    return [d[0] for d in cur.description], cur.fetchall()


def ocorrencia(num: int, pessoa: str, **mais) -> dict:
    base = {"conversation_id": f"{num:064x}", "behavior": "pessoa-protege-dado-sensivel", "n": 1, "person_id": pessoa,
            "team_id_at_time": "time-ficticio-1", "day": "2026-11-10", "dimension": "delegar",
            "verdict": "practiced", "guided": 0, "evidence": "Troquei o nome por [pessoa-1] antes de colar.",
            "rationale": "Tirou o dado sensível antes de mandar.", "loaded_at": "2026-11-30T00:00:00Z"}
    base.update(mais)
    return base


class Rodam(unittest.TestCase):
    def test_toda_consulta_roda_e_devolve_as_colunas_de_saida(self):
        con = banco()
        for c in CONSULTAS:
            with self.subTest(c["id"]):
                nomes, _ = rodar(con, c["id"])
                self.assertEqual(nomes, montar.colunas_de_saida(c["sql"]))

    def test_a_celula_suprimida_sai_sem_numero(self):
        con = banco()
        comum = {"group_type": "time", "item_type": "comportamento", "item": "pessoa-protege-dado-sensivel",
                 "month": "2026-11-30", "catalog_version": "693704dcc6e4", "measurement_status": "medido"}
        inserir(con, "company_behavior_practice", dict(comum, group_code="time-ficticio-1", practice_rate=70,
                                                 eligible_people="5-9", suppressed=0))
        inserir(con, "company_behavior_practice", dict(comum, group_code="outros_times", suppressed=1,
                                                 suppression_reason="protecao"))
        nomes, linhas = rodar(con, "08_detalhe_behavior")
        por_grupo = {l[nomes.index("group_code")]: dict(zip(nomes, l)) for l in linhas}
        self.assertEqual(por_grupo["time-ficticio-1"]["practice_rate"], 70)
        oculta = por_grupo["outros_times"]
        self.assertEqual([oculta[k] for k in ("practice_rate", "eligible_people", "practicing_people",
                                              "capped_triggers", "capped_practiced", "guided")], [None] * 6)
        self.assertEqual((oculta["suppressed"], oculta["suppression_reason"]), (1, "protecao"))

    def test_d122_a_contagem_por_variacao_le_so_a_janela_e_a_celula_oculta_sem_numero(self):
        con = banco()
        comum = {"new_behavior_id": "g-0123456789abcdef", "relation": "variation", "month": "2026-11-01"}
        inserir(con, "new_behavior_variation", dict(comum, variation_id="g-0123456789abcdef", relation="original",
                                                    slice="window", sampled_occurrences=12, pct_of_new_behavior=80,
                                                    distinct_people="5-9", suppressed=0))
        inserir(con, "new_behavior_variation", dict(comum, variation_id="g-0123456789abcdef", relation="original",
                                                    slice="month", sampled_occurrences=12, distinct_people="5-9",
                                                    suppressed=0))
        for n in (1, 2):
            inserir(con, "new_behavior_variation", dict(comum, variation_id=f"v-000000000000000{n}", slice="window",
                                                        suppressed=1, suppression_reason="protecao"))
        nomes, linhas = rodar(con, "07b_shadow_formas_contagem")
        por_variacao = [dict(zip(nomes, l)) for l in linhas]
        self.assertEqual(len(por_variacao), 3)  # só a janela
        self.assertEqual(por_variacao[0]["sampled_occurrences"], 12)
        for oculta in por_variacao[1:]:
            self.assertEqual([oculta[k] for k in ("sampled_occurrences", "pct_of_new_behavior", "distinct_people")],
                             [None] * 3)
            self.assertEqual((oculta["suppressed"], oculta["suppression_reason"]), (1, "protecao"))

    def test_trechos_so_com_5_pessoas_distintas(self):
        con = banco()
        for i in range(4):
            inserir(con, "person_behavior_observation", ocorrencia(i, f"{i:064x}"))
        inserir(con, "person_behavior_observation", ocorrencia(9, f"{0:064x}", n=2))  # a mesma pessoa de novo não conta
        self.assertEqual(rodar(con, "10_trechos_behavior")[1], [])
        inserir(con, "person_behavior_observation", ocorrencia(10, f"{10:064x}"))
        nomes, linhas = rodar(con, "10_trechos_behavior")
        self.assertEqual(len(linhas), 6)
        self.assertEqual(set(nomes), {"behavior", "verdict", "clause_id", "evidence", "rationale"})

    def test_trechos_sem_o_conduzido_o_vencido_e_fora_da_janela(self):
        con = banco()
        for i in range(5):
            inserir(con, "person_behavior_observation", ocorrencia(i, f"{i:064x}"))
        inserir(con, "person_behavior_observation", ocorrencia(20, f"{20:064x}", guided=1, evidence="guided"))
        inserir(con, "person_behavior_observation", ocorrencia(21, f"{21:064x}", evidence=None))
        inserir(con, "person_behavior_observation", ocorrencia(22, f"{22:064x}", day="2026-05-01", evidence="antiga"))
        inserir(con, "person_behavior_observation", ocorrencia(23, f"{23:064x}", verdict="na", evidence="na"))
        nomes, linhas = rodar(con, "10_trechos_behavior")
        textos = {l[nomes.index("evidence")] for l in linhas}
        self.assertEqual(len(linhas), 5)
        self.assertEqual(textos & {"guided", "antiga", "na", None}, set())

    def test_trechos_da_descoberta_so_com_5_pessoas(self):
        con = banco()
        for i in range(5):
            inserir(con, "new_behavior_observation", {"variation_id": "g-0123456789abcdef", "conversation_id": f"{i:064x}",
                                                   "new_behavior_id": "g-0123456789abcdef", "person_id": f"{i % 4:064x}",
                                                   "reason": "sample", "day": "2026-11-01",
                                                   "evidence": "Me dá duas formas.", "rationale": "Opções."})
        self.assertEqual(rodar(con, "11_trechos_shadow")[1], [])
        inserir(con, "new_behavior_observation", {"variation_id": "v-0123456789abcdef", "conversation_id": f"{7:064x}",
                                               "new_behavior_id": "g-0123456789abcdef", "person_id": f"{7:064x}",
                                               "reason": "sample", "day": "2026-11-02",
                                               "evidence": "Quais as alternativas?", "rationale": "Opções."})
        self.assertEqual(len(rodar(con, "11_trechos_shadow")[1]), 6)

    def test_trechos_contam_so_as_pessoas_com_trecho(self):
        # 4 pessoas com o texto vencido ou anulado e 1 com dois trechos: os trechos seriam dessa pessoa só
        con = banco()
        for i in range(4):
            inserir(con, "person_behavior_observation", ocorrencia(i, f"{i:064x}", evidence=None, rationale=None))
        inserir(con, "person_behavior_observation", ocorrencia(10, f"{10:064x}"))
        inserir(con, "person_behavior_observation", ocorrencia(11, f"{10:064x}", n=2))
        self.assertEqual(rodar(con, "10_trechos_behavior")[1], [])
        for i in range(20, 24):
            inserir(con, "person_behavior_observation", ocorrencia(i, f"{i:064x}"))
        self.assertEqual(len(rodar(con, "10_trechos_behavior")[1]), 6)

    def test_trechos_que_saem_vem_de_5_pessoas_ou_mais(self):
        """Crítica da fase 7: quatro pessoas com um trecho antigo e uma com 45 recentes. Antes, as 40 linhas eram
        todas dessa pessoa; agora cada pessoa dá no máximo 2 trechos, e as linhas que saem são de 5 pessoas ou mais.
        O trecho de cada pessoa leva a marca dela (só no teste), para contar de quantas pessoas são as linhas."""
        def de_quem(linhas, nomes):
            return [l[nomes.index("evidence")].split(":")[0] for l in linhas]

        con = banco()
        for i in range(4):
            inserir(con, "person_behavior_observation", ocorrencia(i, f"{i:064x}", day="2026-09-15", evidence=f"p{i}: antigo"))
        for k in range(45):
            inserir(con, "person_behavior_observation", ocorrencia(100 + k, f"{99:064x}", n=k + 1,
                                                         day=f"2026-11-{(k % 28) + 1:02d}", evidence=f"p99: {k}"))
        nomes, linhas = rodar(con, "10_trechos_behavior")
        pessoas = de_quem(linhas, nomes)
        self.assertGreaterEqual(len(set(pessoas)), 5, pessoas)
        self.assertLessEqual(max(pessoas.count(p) for p in set(pessoas)), 2)
        self.assertEqual(len(linhas), 6)
        # o mesmo na descoberta: uma pessoa com 25 trechos recentes num grupo de 5
        for i in range(4):
            inserir(con, "new_behavior_observation", {"variation_id": "g-0123456789abcdef", "conversation_id": f"{i:064x}",
                                                   "new_behavior_id": "g-0123456789abcdef", "person_id": f"{i:064x}",
                                                   "reason": "sample", "day": "2026-09-15",
                                                   "evidence": f"p{i}: antigo", "rationale": "Opções."})
        for k in range(25):
            inserir(con, "new_behavior_observation", {"variation_id": "g-0123456789abcdef",
                                                   "conversation_id": f"{200 + k:064x}", "new_behavior_id": "g-0123456789abcdef",
                                                   "person_id": f"{99:064x}", "reason": "sample",
                                                   "day": f"2026-11-{k + 1:02d}", "evidence": f"p99: {k}",
                                                   "rationale": "Opções."})
        nomes, linhas = rodar(con, "11_trechos_shadow")
        pessoas = de_quem(linhas, nomes)
        self.assertGreaterEqual(len(set(pessoas)), 5, pessoas)
        self.assertLessEqual(max(pessoas.count(p) for p in set(pessoas)), 2)

    def test_trechos_cheios_vem_de_muitas_pessoas(self):
        """Com muitas pessoas e muitos trechos, o corte de 40 linhas traz 20 pessoas ou mais (2 por pessoa)."""
        con = banco()
        for p in range(30):
            for k in range(5):
                inserir(con, "person_behavior_observation", ocorrencia(p * 10 + k, f"{p:064x}", n=k + 1,
                                                             day=f"2026-11-{k + 1:02d}", evidence=f"p{p}: {k}"))
        nomes, linhas = rodar(con, "10_trechos_behavior")
        pessoas = [l[nomes.index("evidence")].split(":")[0] for l in linhas]
        self.assertEqual(len(linhas), 40)
        self.assertGreaterEqual(len(set(pessoas)), 20)

    def test_trechos_a_janela_sai_do_month(self):
        """O começo da janela é 90 dias antes do month, na consulta: o dia 90 antes fica fora, o seguinte entra."""
        con = banco()
        for i in range(5):
            inserir(con, "person_behavior_observation", ocorrencia(i, f"{i:064x}", evidence=f"p{i}: dentro"))
        inserir(con, "person_behavior_observation", ocorrencia(50, f"{50:064x}", day="2026-09-01", evidence="no limite"))
        inserir(con, "person_behavior_observation", ocorrencia(51, f"{51:064x}", day="2026-09-02", evidence="um dia depois"))
        nomes, linhas = rodar(con, "10_trechos_behavior")
        textos = {l[nomes.index("evidence")] for l in linhas}
        self.assertNotIn("no limite", textos)
        self.assertIn("um dia depois", textos)

    def test_trechos_da_descoberta_contam_so_as_pessoas_com_trecho(self):
        # 4 pessoas só do fecho (sem os dois textos, por construção) e 1 do sorteio com trecho
        con = banco()

        def linha(num: int, pessoa: int, motivo: str, com_texto: bool) -> dict:
            return {"variation_id": "g-0123456789abcdef", "conversation_id": f"{num:064x}",
                    "new_behavior_id": "g-0123456789abcdef", "person_id": f"{pessoa:064x}", "reason": motivo,
                    "day": "2026-11-01", "evidence": "Me dá duas formas." if com_texto else None,
                    "rationale": "Opções." if com_texto else None}

        for i in range(4):
            inserir(con, "new_behavior_observation", linha(i, i, "closing", False))
        inserir(con, "new_behavior_observation", linha(9, 9, "sample", True))
        self.assertEqual(rodar(con, "11_trechos_shadow")[1], [])
        for i in range(20, 24):
            inserir(con, "new_behavior_observation", linha(i, i, "sample", True))
        self.assertEqual(len(rodar(con, "11_trechos_shadow")[1]), 5)


class Montar(unittest.TestCase):
    def test_renderizar_troca_os_nomes_e_recusa_nome_fora_do_formato(self):
        sql = montar.renderizar("SELECT 1 FROM {catalogo}.{schema}.person AS p FETCH FIRST 3 ROWS ONLY", "c1", "s_1",
                                json.loads(DIALETO_EXEMPLO.read_bytes().decode("utf-8")))
        self.assertEqual(sql, "SELECT 1 FROM c1.s_1.person AS p LIMIT 3")
        for ruim in ("c; DROP TABLE x", "c.d", "", "c-d"):
            with self.assertRaises(ValueError):
                montar.renderizar("SELECT 1", ruim, "s")
            with self.assertRaises(ValueError):
                montar.renderizar("SELECT 1", "c", ruim)

    def test_as_consultas_prontas_tem_os_filtros_e_nenhum_prefixo_sobrando(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(montar.main(["consultas", "--catalogo", "cat_x", "--schema", "sch_y", "--saida", d,
                                          "--dialeto", str(DIALETO_EXEMPLO)]), 0)
            lista = json.loads((Path(d) / "consultas-para-certificar.json").read_bytes().decode("utf-8"))
        self.assertEqual([c["id"] for c in lista], [c["id"] for c in CONSULTAS])
        for c in lista:
            self.assertNotIn("{catalogo}", c["sql"])
            self.assertNotIn("FETCH FIRST", c["sql"])
            self.assertEqual(set(PARAMETRO.findall(c["sql"])), set(c["filtros"]))
            for f in c["filtros"].values():
                self.assertIn(f["tipo"], ("text", "date", "number", "boolean"))

    def test_colunas_de_saida(self):
        self.assertEqual(montar.colunas_de_saida("WITH a AS (SELECT x.y FROM t AS x) SELECT a.y, b.z AS w, "
                                                 "CASE WHEN a.y IS NULL THEN 1 ELSE 0 END AS k FROM a"),
                         ["y", "w", "k"])


class Html(unittest.TestCase):
    def setUp(self):
        self.html = (PAINEL / "c1-behaviors.html").read_bytes().decode("utf-8").replace("\r\n", "\n")
        self.script = self.html.split("<script>")[-1]

    def test_sem_rede(self):
        sem_blocos = montar.embutir(self.html, {"textos": "{}", "dados": "{}"})
        self.assertEqual(REDE.findall(sem_blocos), [])
        self.assertIn("http://www.w3.org/2000/svg", self.script)  # o espaço de nomes, que não carrega nada

    def test_sem_innerhtml_com_dado(self):
        self.assertEqual(HTML_CRU.findall(montar.embutir(self.html, {"textos": "{}", "dados": "{}"})), [])
        self.assertIn("textContent", self.script)

    def test_as_guardas_pegam(self):
        self.assertTrue(REDE.search('<link rel="stylesheet" href="https://fonts.exemplo.invalid/x">'))
        self.assertTrue(REDE.search("fetch('/x')"))
        self.assertTrue(HTML_CRU.search("el.innerHTML = linha.evidencia"))

    def test_os_blocos_estao_em_dia_com_o_montar(self):
        self.assertEqual(montar.embutir(self.html, montar.blocos("pt")), self.html,
                         "rode: python -I painel/montar.py html")

    def test_os_dados_ficticios_tem_as_colunas_de_cada_consulta(self):
        dados = json.loads(montar.ler_bloco(self.html, "dados"))
        self.assertIs(dados["demo"], True)
        self.assertEqual(set(dados["consultas"]), {c["id"] for c in CONSULTAS})
        for c in CONSULTAS:
            bloco = dados["consultas"][c["id"]]
            with self.subTest(c["id"]):
                self.assertEqual(bloco["colunas"], montar.colunas_de_saida(c["sql"]))
                if "de" in bloco:
                    self.assertTrue(set(bloco["colunas"]) <= set(dados["consultas"][bloco["de"]]["colunas"]))
                else:
                    self.assertTrue(bloco["linhas"])
                    self.assertTrue(all(len(l) == len(bloco["colunas"]) for l in bloco["linhas"]))

    def test_os_dados_ficticios_respeitam_a_supressao(self):
        """Na célula suprimida da demonstração, nenhum número; e há célula suprimida para mostrar."""
        dados = json.loads(montar.ler_bloco(self.html, "dados"))["consultas"]["08_detalhe_behavior"]
        linhas = [dict(zip(dados["colunas"], l)) for l in dados["linhas"]]
        ocultas = [l for l in linhas if l["suppressed"]]
        self.assertTrue(ocultas)
        numeros = ("practice_rate", "eligible_people", "practicing_people", "capped_triggers", "capped_practiced",
                   "guided")
        self.assertTrue(all(l[k] is None for l in ocultas for k in numeros))

    def test_d122_as_formas_ficticias_respeitam_a_supressao(self):
        """Na demonstração, a variação oculta não tem número, e nenhum behavior novo tem uma oculta só (a soma a
        revelaria)."""
        dados = json.loads(montar.ler_bloco(self.html, "dados"))["consultas"]
        formas = [dict(zip(dados["07b_shadow_formas_contagem"]["colunas"], l))
                  for l in dados["07b_shadow_formas_contagem"]["linhas"]]
        ocultas = [f for f in formas if f["suppressed"]]
        self.assertTrue(ocultas)
        self.assertTrue(all(f[k] is None for f in ocultas for k in ("sampled_occurrences", "pct_of_new_behavior",
                                                                  "distinct_people")))
        for g in {f["new_behavior_id"] for f in formas}:
            self.assertNotEqual(sum(f["suppressed"] for f in formas if f["new_behavior_id"] == g), 1, g)
        variantes = {l[0] for l in dados["07_shadow_formas"]["linhas"]}
        grupos = {l[0] for l in dados["06_shadow"]["linhas"]}
        self.assertTrue(all(f["variation_id"] in variantes | grupos for f in formas))
        self.assertIn("contaForma(f.conta,false)", self.script)  # a seta do ranking
        self.assertIn("contaForma(f.conta,true)", self.script)   # as formas agrupadas do detalhe

    def test_todo_rotulo_esta_no_arquivo_de_textos(self):
        tx = json.loads(TEXTOS.read_bytes().decode("utf-8"))["dashboard"]
        usados = set(re.findall(r'\bT\("([a-z0-9_]+)"[,)]', self.script))
        self.assertEqual(sorted(usados - set(tx)), [])
        # as chaves montadas por prefixo: uma por valor que a tabela pode ter
        valores = {"dim_": ("delegar", "descrever", "verificar", "responder"),
                   "risco_": SEM["new_behavior"]["columns"]["risk_level"]["values"],
                   "risco_tipo_": SEM["new_behavior"]["columns"]["risk_type"]["values"],
                   "parece_": SEM["new_behavior"]["columns"]["side"]["values"],
                   "relacao_": SEM["new_behavior_variation"]["columns"]["relation"]["values"],
                   "motivo_": SEM["new_behavior_observation"]["columns"]["reason"]["values"],
                   # a dica de cada behavior do catálogo, no bloco "O que fazer agora" e no detalhe da área
                   "dica_": sorted(p.name for p in (PESSOAS / "catalogo").iterdir() if (p / "BEHAVIOR.md").is_file())}
        for prefixo in re.findall(r'\bT\("([a-z_]+_)"\+', self.script):
            self.assertIn(prefixo, valores)
            for v in valores[prefixo]:
                self.assertIn(prefixo + v, tx)
        for d in valores["dim_"]:
            self.assertIn(f"dim_{d}_desc", tx)
        self.assertEqual(json.loads(montar.ler_bloco(self.html, "textos")), tx)

    def test_o_que_fazer_agora_chaves(self):
        """Toda chave do bloco "O que fazer agora" está no arquivo de textos, e a sugestão de trilha (órfã) saiu. A
        trilha existe no módulo (o tipo de frente do painel da empresa); aqui a recomendação dá uma dica concreta."""
        tx = json.loads(TEXTOS.read_bytes().decode("utf-8"))["dashboard"]
        chaves = set(re.findall(r'"(rec_[a-z_]+)"', self.script))
        self.assertTrue({"rec_alerta", "rec_alerta_empresa", "rec_queda", "rec_baixo", "rec_shadow",
                         "rec_shadow_empresa", "rec_forte", "rec_sem_acao", "rec_nada"} <= chaves, chaves)
        self.assertEqual(sorted(chaves - set(tx)), [])
        self.assertNotIn("sugestao_trilha", tx)
        self.assertNotIn("sugestao_trilha", self.html)
        self.assertNotIn("cada vez mais", tx["rec_shadow"])  # o shadow é escolhido pelo volume, não pela tendência

    def _recomendacoes(self, casos: list) -> list:
        """Roda a função pura `recomendacoes` do HTML no node, com os limiares do próprio script, para cada caso
        [rows, top, al, daArea]; devolve a lista de chaves de cada caso."""
        import shutil
        import subprocess
        import tempfile
        node = shutil.which("node")
        if not node:
            self.skipTest("sem o node na máquina: a lógica do 'O que fazer agora' só roda com ele")
        limiares = re.search(r"var LIMIAR_FORTE=[^;]+;", self.script).group(0)
        ini = self.script.index("function recomendacoes(")
        nivel, fim = 0, None
        for i in range(self.script.index("{", ini), len(self.script)):
            nivel += {"{": 1, "}": -1}.get(self.script[i], 0)
            if nivel == 0:
                fim = i + 1
                break
        js = (limiares + "\n" + self.script[ini:fim] + "\nvar casos=" + json.dumps(casos) + ";\n"
              "process.stdout.write(JSON.stringify(casos.map(function(c){return recomendacoes(c[0],c[1],c[2],c[3])"
              ".map(function(r){return r[0]})})));\n")
        with tempfile.TemporaryDirectory() as d:
            arq = Path(d) / "rec.js"
            arq.write_bytes(js.encode("utf-8"))
            r = subprocess.run([node, str(arq)], capture_output=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
        return json.loads(r.stdout.decode("utf-8"))

    def test_o_que_fazer_agora_logica(self):
        """Crítica da fase 7: a escolha respeita os limiares e diz de quem é cada recomendação.
        - o exemplo (rec_forte) só com o behavior em 60% ou mais e diferente do mais fraco: uma linha só a 20% não vira
          exemplo;
        - o "para melhorar" (rec_baixo) só abaixo de 50%: com tudo acima de 80%, nenhum;
        - na visão de uma área, o alerta e o shadow dizem que são da empresa;
        - o shadow não some quando não há linha de behavior com número;
        - sem número, sem alerta e sem shadow: rec_nada; com número e nada a fazer: rec_sem_acao;
        - a queda de 8 p.p. ou mais vem primeiro, e o mesmo behavior não volta como "para melhorar"."""
        def r(b, s, d=None):
            return {"b": b, "s": s, "d": d}

        shadow = {"new_behavior_id": "g-0000000000000001"}
        casos = [
            [[r("a", 20)], None, 0, False],                               # uma linha só, a 20%
            [[r("a", 85), r("b", 90), r("c", 95)], None, 0, False],       # tudo acima de 80%
            [[r("a", 30), r("b", 70)], None, 0, False],                   # fraco abaixo de 50, forte acima de 60
            [[r("a", 55), r("b", 58)], None, 0, False],                   # nem fraco nem forte
            [[], shadow, 0, False],                                       # sem número, com shadow
            [[], None, 0, False],                                         # nada
            [[r("a", 30), r("b", 70)], shadow, 2, True],                  # visão de uma área
            [[r("a", 40, -12), r("b", 70)], None, 0, False],              # a queda do mais fraco
        ]
        saida = self._recomendacoes(casos)
        self.assertEqual(saida[0], ["rec_baixo"])
        self.assertEqual(saida[1], ["rec_forte"])
        self.assertEqual(saida[2], ["rec_baixo", "rec_forte"])
        self.assertEqual(saida[3], ["rec_sem_acao"])
        self.assertEqual(saida[4], ["rec_shadow"])
        self.assertEqual(saida[5], ["rec_nada"])
        self.assertEqual(saida[6], ["rec_alerta_empresa", "rec_baixo", "rec_shadow_empresa"])
        self.assertEqual(saida[7], ["rec_queda", "rec_forte"])
        self.assertTrue(all(len(x) <= 3 for x in saida))

    def test_nenhum_texto_de_rotulo_escrito_no_script(self):
        """Os textos que a pessoa lê vêm do arquivo de textos: o script não tem frase em português solta."""
        sem_comentarios = re.sub(r"/\*.*?\*/", "", self.script, flags=re.S)
        # fora: as classes de CSS (class:"card ins") e o "use strict"
        sem_classes = re.sub(r'\bclass:"[^"]*"', "", sem_comentarios).replace('"use strict"', "")
        frases = [t for t in re.findall(r'"([^"\\]*)"', sem_classes)
                  if re.search(r"[A-Za-zÀ-ú]{3,}\s+[A-Za-zÀ-ú]{3,}", t)]
        self.assertEqual(frases, [])


class Privacidade(unittest.TestCase):
    def arquivos(self):
        return [p for p in PAINEL.rglob("*") if p.is_file() and "__pycache__" not in p.parts] + [TEXTOS]

    def test_nenhum_dado_real(self):
        achados = [f"{p.name}: {m.group(0)[:3]}..." for p in self.arquivos()
                   for m in DADO_REAL.finditer(p.read_bytes().decode("utf-8"))]
        self.assertEqual(achados, [])

    def test_nenhum_nome_de_ferramenta_fora_do_exemplo_de_implantacao(self):
        achados = [f"{p.name}: {m.group(0)}" for p in self.arquivos()
                   for m in FERRAMENTAS.finditer(p.read_bytes().decode("utf-8"))]
        self.assertEqual(achados, [])

    @unittest.skipIf(sys.version_info < (3, 12), "as posições dentro do f-string só são exatas a partir do 3.12")
    def test_o_montar_roda_no_python_39(self):
        guarda = _carregar("guarda_py39", RAIZ / "testes" / "test_m26_python39.py")
        self.assertEqual(guarda.problemas(PAINEL / "montar.py"), [])


if __name__ == "__main__":
    unittest.main()
