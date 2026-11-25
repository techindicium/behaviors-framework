"""M26, frente 1c: as guardas de privacidade e agnosticismo do módulo de pessoas (`plataforma/pessoas/`).

- nenhum nome de ferramenta fora de `fontes/`, `adaptadores/` e `instalacao/` ("Code" e "Cowork" são superfícies, e a
  lista de produtos da máscara é dado, não citação);
- nenhum import de rede fora de `fontes/` e `adaptadores/`;
- nenhum e-mail nem valor em reais (o `DADO_REAL` do registro) nas fixtures e no módulo, fora de `@exemplo.invalid`;
- nenhuma fatia da lista `ENTRA` até a 14 leva nada de `plataforma/pessoas/`;
- de `bep/`, o módulo só importa o `juiz.py`; de `plataforma/tabelas/`, nada (D-P1, D-P23); as peças de código do
  pacote importam só umas às outras, o `juiz.py` e a biblioteca padrão;
- o bundle do job sobe só o módulo e os quatro arquivos do plugin (E2 da 7a), pausado e com o texto livre desligado;
- nenhum `print` com identidade.
"""

from __future__ import annotations

import ast
import re
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "plataforma" / "pessoas"
FIXTURES = RAIZ / "testes" / "fixtures" / "pessoas"
BUNDLE = RAIZ / "instalacao" / "capacitacao-carga" / "databricks.yml"
sys.path.insert(0, str(RAIZ / "bep" / "ferramentas"))
sys.path.insert(0, str(RAIZ / "ferramentas"))

import pacote_fatia  # noqa: E402
import registro  # noqa: E402

FERRAMENTAS = re.compile(r"Databricks|Airflow|Jira|Atlassian|GitHub|GitLab|DADOS-\d|Snowflake|BigQuery|Redshift|"
                         r"Spark|Unity Catalog", re.I)
REDE = {"urllib", "http", "socket", "ssl", "requests", "ftplib", "smtplib", "httpx", "aiohttp"}
LIVRES = ("fontes", "adaptadores")
# as peças de código que o pacote leva (D76, prontidão ponto 3); a da 1d é conferida quando existir
PECAS_DO_PACOTE = ("catalogo", "contrato", "juiz_pessoas", "nivel_observado")
DO_MODULO = {p.stem for p in PESSOAS.glob("*.py")} | {"fontes", "adaptadores"}
STDLIB = {"__future__", "argparse", "ast", "collections", "contextlib", "copy", "dataclasses", "datetime",
          "functools", "hashlib", "hmac", "io", "itertools", "json", "math", "os", "pathlib", "random", "re",
          "sqlite3", "string", "sys", "tempfile", "typing", "unicodedata"}
QUATRO = {"bep/skills/revisar-conduta/scripts/juiz.py", "bep/skills/revisar-conduta/scripts/validar_behaviors.py",
          "bep/skills/revisar-conduta/scripts/checar_projeto.py", "bep/ferramentas/frontmatter.py"}


def arquivos(pasta: Path, sufixos=(".py", ".md", ".json", ".jsonl", ".yml")) -> list[Path]:
    return sorted(p for p in pasta.rglob("*") if p.is_file() and p.suffix in sufixos and "__pycache__" not in p.parts)


def texto(p: Path) -> str:
    return p.read_bytes().decode("utf-8")


def livre(p: Path) -> bool:
    return p.relative_to(PESSOAS).parts[0] in LIVRES


def imports(p: Path) -> list[tuple[str, int]]:
    """[(módulo de cima, nível)] de cada import do arquivo (nível > 0: relativo)."""
    saida = []
    for no in ast.walk(ast.parse(texto(p))):
        if isinstance(no, ast.Import):
            saida += [(a.name.split(".")[0], 0) for a in no.names]
        elif isinstance(no, ast.ImportFrom):
            saida.append(((no.module or "").split(".")[0], no.level))
    return saida


def constantes(p: Path) -> list[str]:
    """As constantes de texto do código, sem as docstrings."""
    arvore = ast.parse(texto(p))
    docs = set()
    for no in ast.walk(arvore):
        if isinstance(no, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and no.body:
            primeiro = no.body[0]
            if isinstance(primeiro, ast.Expr) and isinstance(getattr(primeiro, "value", None), ast.Constant):
                docs.add(id(primeiro.value))
    return [no.value for no in ast.walk(arvore)
            if isinstance(no, ast.Constant) and isinstance(no.value, str) and id(no) not in docs]


class Agnosticismo(unittest.TestCase):
    def test_nenhum_nome_de_ferramenta_fora_dos_adaptadores(self):
        achados = []
        for p in arquivos(PESSOAS):
            if livre(p):
                continue
            t = texto(p)
            if p.name == "mascara.py":  # a lista de produtos é dado da heurística, não citação
                t = re.sub(r"PRODUTOS = \{.*?\}", "", t, flags=re.S)
            achados += [f"{p.relative_to(RAIZ)}: {m.group(0)}" for m in FERRAMENTAS.finditer(t)]
        self.assertEqual(achados, [])

    def test_a_guarda_pega(self):
        self.assertTrue(FERRAMENTAS.search("grava no databricks"))
        self.assertFalse(FERRAMENTAS.search("no Code e no Cowork"))

    def test_nenhum_import_de_rede_fora_de_fontes_e_adaptadores(self):
        ruins = [f"{p.relative_to(RAIZ)}: {m}" for p in arquivos(PESSOAS, (".py",)) if not livre(p)
                 for m, nivel in imports(p) if nivel == 0 and m in REDE]
        self.assertEqual(ruins, [])


class Privacidade(unittest.TestCase):
    def test_nenhum_dado_real_nas_fixtures_nem_no_modulo(self):
        achados = []
        for p in arquivos(FIXTURES) + arquivos(PESSOAS):
            for m in re.finditer(registro.DADO_REAL, texto(p)):
                if not m.group(0).lower().endswith("@exemplo.invalid"):
                    achados.append(f"{p.relative_to(RAIZ)}: {m.group(0)[:3]}...")
        self.assertEqual(achados, [])

    def test_so_o_job_importa_o_retrato(self):
        """N5 da 7a: o retrato lê o individual sem registrar acesso, porque é a vista da própria pessoa. Quem o chama
        é só o job, para publicar no canal dela; nenhum outro código (o painel, uma consulta do time) o importa."""
        ruins = []
        for pasta in (RAIZ / "plataforma", RAIZ / "ferramentas", RAIZ / "bep"):
            for p in arquivos(pasta, (".py",)):
                if p == PESSOAS / "job.py" or p == PESSOAS / "retrato.py":
                    continue
                if any(m == "retrato" for m, _ in imports(p)) or re.search(r"\bretrato_do_modulo\b", texto(p)):
                    ruins.append(p.relative_to(RAIZ).as_posix())
        self.assertEqual(ruins, [])

    def test_nenhum_print_com_identidade(self):
        ruins = []
        for p in arquivos(PESSOAS, (".py",)):
            for no in ast.walk(ast.parse(texto(p))):
                if isinstance(no, ast.Call) and getattr(no.func, "id", None) == "print":
                    trecho = ast.get_source_segment(texto(p), no) or ""
                    if re.search(r"pessoa_id|conversa_id|identificador|sessao|\bnome\b", trecho):
                        ruins.append(f"{p.relative_to(RAIZ)}:{no.lineno}")
        self.assertEqual(ruins, [])


class Pacote(unittest.TestCase):
    def test_nenhuma_fatia_ate_a_14_leva_o_modulo(self):
        ruins = [(f, k) for f, lista in pacote_fatia.ENTRA.items() if f <= 14 for k, v in lista.items()
                 if "pessoas" in str(k).replace("\\", "/") or "plataforma/pessoas" in str(v).replace("\\", "/")]
        self.assertEqual(ruins, [])
        self.assertTrue(pacote_fatia.ENTRA)

    def test_de_bep_so_o_juiz_e_nada_de_tabelas(self):
        de_bep = {p.stem for p in (RAIZ / "bep").rglob("*.py")} - {"juiz"}
        de_tabelas = {p.stem for p in (RAIZ / "plataforma" / "tabelas").rglob("*.py")} | {"tabelas", "interface",
                                                                                         "plataforma"}
        ruins = []
        for p in arquivos(PESSOAS, (".py",)):
            # o nome do módulo vence (`semantica` existe nas duas árvores; aqui é o de `plataforma/pessoas`)
            ruins += [f"{p.relative_to(RAIZ)}: {m}" for m, nivel in imports(p)
                      if nivel == 0 and m not in DO_MODULO and (m in de_bep or m in de_tabelas)]
            # nenhum caminho montado para a outra árvore: as constantes de texto do código, fora das docstrings
            ruins += [f"{p.relative_to(RAIZ)}: {c!r}" for c in constantes(p)
                      if c == "tabelas" or "plataforma/tabelas" in c or "plataforma.tabelas" in c]
        self.assertEqual(ruins, [])

    def test_pecas_do_pacote_so_entre_si_juiz_e_biblioteca_padrao(self):
        permitidos = set(PECAS_DO_PACOTE) | {"juiz"} | STDLIB
        vistas = 0
        for nome in PECAS_DO_PACOTE:
            p = PESSOAS / f"{nome}.py"
            if not p.is_file():
                continue  # a da 1d, quando existir
            vistas += 1
            ruins = [m for m, nivel in imports(p) if nivel == 0 and m not in permitidos]
            self.assertEqual(ruins, [], nome)
        self.assertGreaterEqual(vistas, 3)


class Bundle(unittest.TestCase):
    """E2 da 7a: o job sobe só o módulo, o monitoramento e os quatro arquivos do plugin; falha alto se faltar algum."""

    def sync(self) -> list[str]:
        linhas, dentro, paths = texto(BUNDLE).splitlines(), False, []
        for l in linhas:
            if l.strip() == "paths:":
                dentro = True
                continue
            if dentro:
                m = re.match(r"^\s+- (\S+)\s*$", l)
                if not m:
                    break
                paths.append(m.group(1))
        return paths

    def test_sobem_os_cinco(self):
        """3b: o módulo, a interface de monitoramento (as fontes de telemetria a usam) e os quatro do plugin."""
        pasta = BUNDLE.parent
        fora = set()
        for caminho in self.sync():
            alvo = (pasta / caminho).resolve()
            self.assertTrue(alvo.exists(), f"o sync aponta para o que não existe: {caminho}")
            if alvo == PESSOAS.resolve():
                continue
            achados = [alvo] if alvo.is_file() else [p for p in alvo.rglob("*")
                                                     if p.is_file() and "__pycache__" not in p.parts]
            fora |= {p.relative_to(RAIZ).as_posix() for p in achados}
        self.assertTrue(QUATRO <= fora, sorted(QUATRO - fora))
        resto = fora - QUATRO
        self.assertTrue(resto, "a interface de monitoramento não sobe")
        self.assertEqual([c for c in sorted(resto) if not c.startswith("plataforma/monitoramento/")], [])
        self.assertIn("../../plataforma/pessoas", self.sync())
        self.assertIn("../../plataforma/monitoramento", self.sync())
        self.assertEqual(len(self.sync()), 4)  # a pasta scripts leva três dos quatro

    def test_o_monitoramento_que_sobe_e_o_que_as_fontes_usam(self):
        usados = {m for p in (PESSOAS / "fontes").glob("*.py") for m, nivel in imports(p) if nivel == 0}
        self.assertIn("monitoramento", usados)

    def test_os_quatro_existem(self):
        for c in sorted(QUATRO):
            self.assertTrue((RAIZ / c).is_file(), f"falta {c}: o job não roda")

    # D115 (a ponte de teste da prática, pedida pela orquestradora): o job passa a ler a branch da prática do registro,
    # só lendo, pela `origem_github.py` do módulo. A guarda E2 deixa de ser "nada do registro" e fica: as palavras só
    # nos parâmetros da prática, que sobem sem valor (o repositório, a branch, o cofre e as chaves vêm na rodada, com o
    # OK do dono do produto), e nada do registro.py nem de plataforma/tabelas no sync (o `test_sobem_os_cinco`)
    PARAMETROS_DA_PRATICA = ("pratica_repo", "pratica_branch", "pratica_contas", "pratica_aceite")
    # N1 da crítica da D115: os nomes do cofre são variáveis do bundle, fixas na implantação, e não da rodada
    VARIAVEIS_DO_COFRE = ("segredo_escopo", "segredo_token", "segredo_sal")

    def test_o_registro_so_nos_parametros_da_pratica(self):
        t = texto(BUNDLE).replace("\r\n", "\n")
        codigo = [l for l in t.splitlines() if not l.lstrip().startswith("#")]
        nomes = "|".join(p.replace("_", "[_-]") for p in self.PARAMETROS_DA_PRATICA + self.VARIAVEIS_DO_COFRE)
        da_pratica = re.compile(r"^\s*(?:(?:- name: |- --|- \"\{\{job\.parameters\.|- \$\{var\.)(?:" + nomes
                                + r")(?:\}\}\"|\})?|(?:" + "|".join(self.VARIAVEIS_DO_COFRE) + r"):)\s*$")
        ruins = [l.strip() for l in codigo if re.search(r"registro|segredo|token|repo", l) and not da_pratica.match(l)]
        self.assertEqual(ruins, [])
        for p in self.PARAMETROS_DA_PRATICA:  # sobem sem valor: nada da Instalação no arquivo
            self.assertRegex(t, rf"- name: {p}\n\s+default: \"\"\n")
        for v in self.VARIAVEIS_DO_COFRE:
            self.assertRegex(t, rf"\n  {v}:\n\s+description: .+\n\s+default: \"\"\n")
            self.assertNotIn(f"job.parameters.{v}", t)
            self.assertNotIn(f"- name: {v}\n", t)
            self.assertIn(f"- ${{var.{v}}}\n", t)
        self.assertNotIn("registro.py", "\n".join(codigo))

    def test_pausado_e_texto_livre_desligado(self):
        t = texto(BUNDLE).replace("\r\n", "\n")  # o checkout no Windows o deixa em CRLF
        self.assertRegex(t, r"horario:\n\s+description: .+\n\s+default: PAUSED")
        self.assertIn("pause_status: ${var.horario}", t)
        self.assertRegex(t, r"- --texto-livre\n\s+- nao\n")
        self.assertIn("max_concurrent_runs: 1", t)
        self.assertIn("python_file: ../../plataforma/pessoas/adaptadores/databricks_job.py", t)


if __name__ == "__main__":
    unittest.main()
