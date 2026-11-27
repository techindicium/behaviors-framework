"""M26, frente 1c: as guardas de privacidade e agnosticismo do módulo de pessoas (`platform/people/`).

- nenhum nome de ferramenta (com os fornecedores do modelo e da telemetria) no módulo, no núcleo do monitoramento, no
  painel, nas skills e no medidor, fora dos `adapters/`, dos `profiles/`, de `installation/` e das exceções com motivo
  ("Code" e "Cowork" são superfícies, e a lista de produtos da máscara é dado, não citação);
- nenhum nome do dono do produto nem o usuário local na árvore (pelo hash, sem o nome no teste);
- nenhum import de rede fora de `sources/` e `adapters/`;
- nenhum e-mail nem valor em reais (o `DADO_REAL`, copiado do registro do BEP) nas fixtures e no módulo, fora de
  `@exemplo.invalid`;
- D119: o módulo não importa nada de fora do repositório (o juiz de conduta, o registro, o pacote do BEP) nem monta
  caminho para a árvore do BEP; de `plataforma/tabelas/`, nada (D-P1, D-P23); as peças de código que o pacote do BEP
  leva importam só umas às outras, o `judge_common` e a biblioteca padrão;
- o bundle do job sobe só o módulo, o monitoramento e o validador do formato (E2 da 7a, revista na D119), pausado e
  com o texto livre desligado;
- nenhum `print` com identidade.
"""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "platform" / "people"
FIXTURES = RAIZ / "testes" / "fixtures" / "pessoas"
BUNDLE = RAIZ / "installation" / "example-databricks" / "databricks.yml"
# o mesmo do `registro.DADO_REAL` do BEP (bep/ferramentas/registro.py, 1a9a872)
DADO_REAL = re.compile(r"R\$\s*\d|\b[\w.+-]+@[\w-]+\.[\w.]+\b")
# o que é do BEP e não pode voltar ao módulo (D119)
DO_BEP = {"juiz", "registro", "registro_git", "pacote_fatia", "perfil", "checar_projeto", "frontmatter",
          "descoberta_sessao", "conversor", "anotador", "andamento", "conferir_base"}

# crítica da fase 7: mais os fornecedores do modelo e da telemetria (o "Delta" só com maiúscula, para não pegar o
# `timedelta` nem a "delta" de uma frente) e os produtos do assistente com nome composto ("Code" e "Cowork" sozinhos
# são superfícies, que a guarda dos perfis olha)
FERRAMENTAS = re.compile(r"Databricks|Airflow|Jira|Atlassian|GitHub|GitLab|DADOS-\d|Snowflake|BigQuery|Redshift|"
                         r"Spark|Unity Catalog|Anthropic|Langfuse|OpenTelemetry|\bOTEL|\bOTLP\b|(?-i:\bDelta\b)|"
                         r"Claude Data|Claude Code|claude[-_]code", re.I)
REDE = {"urllib", "http", "socket", "ssl", "requests", "ftplib", "smtplib", "httpx", "aiohttp"}
LIVRES = ("sources", "adapters")  # só para o import de rede: a fonte lê a telemetria
# onde a guarda de nomes olha (crítica da fase 7: antes, só platform/people, só cinco sufixos e com a sources/ livre)
ONDE_OLHAR = (PESSOAS, RAIZ / "platform" / "monitoring", RAIZ / "dashboard", RAIZ / "skills", RAIZ / "meter")
SUFIXOS = (".py", ".md", ".json", ".jsonl", ".yml", ".yaml", ".html", ".sql", ".txt", ".js", ".css")
# o lugar dos nomes: os adaptadores (de cada pasta) e os perfis do assistente e do consumidor (fase 3)
NOMES_LIVRES = ("adapters", "profiles")
# (arquivo, nome em minúsculas) → o motivo. O que existe hoje e o desenho aceita; uma exceção que deixa de existir faz
# o teste falhar (a lista não esconde nada que já saiu)
EXCECOES = {
    ("dashboard/README.md", "claude data"): "o destino do painel c1 (fase 6): o guia de quem o monta no assistente de "
                                         "dados da Instalação de teste",
    ("dashboard/c1-behaviors.html", "claude data"): "idem, no comentário da função consulta()",
    ("platform/monitoring/telemetry.py", "otel"): "nome do assistente e da telemetria no núcleo do "
                                                        "monitoramento: fica para depois (crítica da fase 7, anotado)",
    ("platform/monitoring/telemetry.py", "claude-code"): "idem",
    ("platform/monitoring/interface.py", "opentelemetry"): "idem",
    ("platform/monitoring/interface.py", "claude_code"): "idem",
    ("platform/people/FORMAT.md", "opentelemetry"): "o contrato de entrada descreve as fontes de telemetria de "
                                                        "hoje (o adaptador otlp_arquivo) e as opções do texto; vai "
                                                        "com os nomes do monitoramento",
    ("platform/people/FORMAT.md", "otlp"): "idem",
    ("platform/people/FORMAT.md", "otel"): "idem",
    ("platform/people/FORMAT.md", "claude code"): "idem",
    ("meter/FORMAT.md", "claude_code"): "a variável da sessão do Code no contrato conversation/1, que o medidor lê do "
                                           "anotador do BEP; vai com os nomes do monitoramento",
}
# as peças de código que o pacote leva (D76, prontidão ponto 3); a da 1d é conferida quando existir
# (`texts` entrou no estágio 3 da tradução: o people_judge lê dele os pedidos e as linhas fixas; vai com texts/*.json)
PECAS_DO_PACOTE = ("catalog", "contract", "people_judge", "observed_level", "judge_common", "texts")
DO_MODULO = {p.stem for p in PESSOAS.glob("*.py")} | {"sources", "adapters"}
STDLIB = {"__future__", "argparse", "ast", "collections", "contextlib", "copy", "dataclasses", "datetime",
          "functools", "hashlib", "hmac", "importlib", "io", "itertools", "json", "math", "os", "pathlib", "random",
          "re", "sqlite3", "string", "sys", "tempfile", "typing", "unicodedata"}
VALIDADOR = "references/agent-behavior/validator/validate_behaviors.py"


def arquivos(pasta: Path, sufixos=(".py", ".md", ".json", ".jsonl", ".yml")) -> list[Path]:
    return sorted(p for p in pasta.rglob("*") if p.is_file() and p.suffix in sufixos and "__pycache__" not in p.parts)


def texto(p: Path) -> str:
    return p.read_bytes().decode("utf-8")


def livre(p: Path) -> bool:
    return p.relative_to(PESSOAS).parts[0] in LIVRES


def imports(p: Path) -> list[tuple[str, int]]:
    """[(módulo de cima, nível)] de cada import do arquivo (nível > 0: relativo)."""
    return imports_de(texto(p))


def imports_de(fonte: str) -> list[tuple[str, int]]:
    saida = []
    for no in ast.walk(ast.parse(fonte)):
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


def nomes_de_ferramenta() -> set[tuple[str, str]]:
    """{(arquivo, nome em minúsculas)} de cada nome de ferramenta fora dos lugares dos nomes."""
    achados = set()
    for pasta in ONDE_OLHAR:
        for p in arquivos(pasta, SUFIXOS):
            if any(parte in NOMES_LIVRES for parte in p.relative_to(pasta).parts):
                continue
            t = texto(p)
            if p.name == "mask.py":  # a lista de produtos é dado da heurística, não citação
                t = re.sub(r"PRODUCTS = \{.*?\}", "", t, flags=re.S)
            achados |= {(p.relative_to(RAIZ).as_posix(), m.group(0).lower()) for m in FERRAMENTAS.finditer(t)}
    return achados


class Agnosticismo(unittest.TestCase):
    def test_nenhum_nome_de_ferramenta_fora_dos_adaptadores(self):
        """Em `platform/people/` (com a `sources/`, que é núcleo), no núcleo do monitoramento, no painel, nas skills e
        no medidor, em todo sufixo de texto; fora só os adaptadores, os perfis e as exceções, cada uma com o motivo."""
        achados = nomes_de_ferramenta()
        self.assertEqual(sorted(f"{a}: {n}" for a, n in achados - set(EXCECOES)), [])
        self.assertEqual(sorted(set(EXCECOES) - achados), [], "exceção que não existe mais")

    def test_a_guarda_pega(self):
        self.assertTrue(FERRAMENTAS.search("grava no databricks"))
        self.assertFalse(FERRAMENTAS.search("no Code e no Cowork"))
        for ruim in ("enviar ao Langfuse", "a conta da Anthropic", "o export OpenTelemetry",
                     "OTEL_EXPORTER_OTLP_ENDPOINT", "tabela Delta com VACUUM", "claude-code", "o Claude Data"):
            self.assertTrue(FERRAMENTAS.search(ruim), ruim)
        for bom in ("timedelta(days=1)", "o delta do time", "deltas"):
            self.assertFalse(FERRAMENTAS.search(bom), bom)
        olhados = {a for pasta in ONDE_OLHAR for a in arquivos(pasta, SUFIXOS)}
        for alvo in ("platform/people/sources/telemetry.py", "platform/monitoring/interface.py",
                     "dashboard/c1-behaviors.html", "dashboard/queries/individual/10_trechos_behavior.sql",
                     "meter/people_meter.py"):
            self.assertIn(RAIZ / alvo, olhados, alvo)

    def test_nenhum_import_de_rede_fora_de_fontes_e_adaptadores(self):
        ruins = [f"{p.relative_to(RAIZ)}: {m}" for p in arquivos(PESSOAS, (".py",)) if not livre(p)
                 for m, nivel in imports(p) if nivel == 0 and m in REDE]
        self.assertEqual(ruins, [])


# crítica da fase 7: o nome do dono do produto e o usuário local do Windows não voltam à árvore. O teste guarda só o
# sha256 de cada um (o primeiro nome e o usuário, em minúsculas e sem acento), para o nome não ficar escrito aqui. O
# hash de um nome comum se acha por dicionário: ele tira o nome do texto e da busca, e não é segredo
HASH_PRIMEIRO_NOME = {"1957b9981fc9cfa67abff7eb73045b55f99b9673f7637e138fd3f8c7a1313e94"}
HASH_USUARIO_LOCAL = {"beb270b457e906c956fe3d7bdc378b05b7ab9472688f75b281cabdc9c9c94562",
                      "2d68204edb255644c5d3e33bf9553a9ba9ba6958449977a91a9eb3ce87061182"}
# a lista de primeiros nomes da máscara é dado da heurística (todo nome comum está lá), não citação
NOMES_FORA = ("platform/people/first_names.py",)


def _sem_acento(t: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c)).lower()


def _hash(t: str) -> str:
    import hashlib
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


def nomes_proibidos_em(t: str) -> int:
    """Quantas palavras do texto são o primeiro nome ou o usuário local (pelo hash)."""
    t = _sem_acento(t)
    n = sum(1 for w in re.findall(r"[^\W\d_]+", t) if _hash(w) in HASH_PRIMEIRO_NOME)
    return n + sum(1 for w in re.findall(r"[\w.]+", t) if _hash(w.strip(".")) in HASH_USUARIO_LOCAL)


def arvore() -> list[Path]:
    """Todo arquivo da árvore, menos o `.git` (pasta ou, numa worktree, o arquivo que aponta para ela) e os caches."""
    return sorted(p for p in RAIZ.rglob("*") if p.is_file() and ".git" not in p.relative_to(RAIZ).parts
                  and "__pycache__" not in p.parts)


class Privacidade(unittest.TestCase):
    def test_nenhum_nome_do_dono_nem_o_usuario_local(self):
        achados = []
        for p in arvore():
            rel = p.relative_to(RAIZ).as_posix()
            if rel in NOMES_FORA or rel.startswith(".trabalho/"):
                continue  # .trabalho/ é estado de trabalho local, fora do git (.gitignore)
            try:
                t = p.read_bytes().decode("utf-8")
            except UnicodeDecodeError:
                continue  # binário
            if nomes_proibidos_em(rel + "\n" + t):
                achados.append(rel)
        self.assertEqual(achados, [], "nome do dono do produto ou usuário local: use o papel no lugar do nome")

    def test_a_guarda_do_nome_pega(self):
        """Sem escrever o nome: a guarda acha a palavra cujo hash está na lista (aqui, trocando a lista por um hash
        conhecido), com acento e maiúscula, e o usuário dentro de um caminho."""
        global HASH_PRIMEIRO_NOME, HASH_USUARIO_LOCAL
        antes = HASH_PRIMEIRO_NOME, HASH_USUARIO_LOCAL
        try:
            HASH_PRIMEIRO_NOME, HASH_USUARIO_LOCAL = {_hash("fulano")}, {_hash("fulano.tal_empresa")}
            self.assertEqual(nomes_proibidos_em("aprovado pelo Fulano em 2026"), 1)
            self.assertEqual(nomes_proibidos_em("aprovado pelo FULÂNO"), 1)
            self.assertEqual(nomes_proibidos_em("C:\\Users\\fulano.tal_empresa\\Desktop"), 2)
            self.assertEqual(nomes_proibidos_em("fulanos e beltranos"), 0)
        finally:
            HASH_PRIMEIRO_NOME, HASH_USUARIO_LOCAL = antes
        self.assertTrue((RAIZ / NOMES_FORA[0]).is_file())
        self.assertIn(RAIZ / "STATUS.md", arvore())
    def test_nenhum_dado_real_nas_fixtures_nem_no_modulo(self):
        achados = []
        for p in arquivos(FIXTURES) + arquivos(PESSOAS):
            for m in re.finditer(DADO_REAL, texto(p)):
                if not m.group(0).lower().endswith("@exemplo.invalid"):
                    achados.append(f"{p.relative_to(RAIZ)}: {m.group(0)[:3]}...")
        self.assertEqual(achados, [])

    def test_so_o_job_importa_o_retrato(self):
        """N5 da 7a: o retrato lê o individual sem registrar acesso, porque é a vista da própria pessoa. Quem o chama
        é só o job, para publicar no canal dela; nenhum outro código (o painel, uma consulta do time) o importa."""
        ruins = []
        for pasta in (RAIZ / "platform", RAIZ / "meter"):
            for p in arquivos(pasta, (".py",)):
                if p == PESSOAS / "job.py" or p == PESSOAS / "portrait.py":
                    continue
                if any(m == "portrait" for m, _ in imports(p)) or re.search(r"\bretrato_do_modulo\b", texto(p)):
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
    def test_nada_do_bep_nem_das_tabelas(self):
        """D119: o módulo vive sozinho. Nenhum import de peça do BEP, nenhum caminho montado para a árvore do BEP
        (`bep/`, `revisar-conduta`, `juiz_medidor`) nem para `plataforma/tabelas`."""
        de_tabelas = {"tabelas", "plataforma"}
        ruins = []
        for p in arquivos(PESSOAS, (".py",)) + arquivos(RAIZ / "meter", (".py",)):
            ruins += [f"{p.relative_to(RAIZ)}: {m}" for m, nivel in imports(p)
                      if nivel == 0 and m not in DO_MODULO and (m in DO_BEP or m in de_tabelas)]
            # as constantes de texto do código, fora das docstrings ("bep" sozinho é dado: o `contexto.bep` da conversa)
            ruins += [f"{p.relative_to(RAIZ)}: {c!r}" for c in constantes(p)
                      if c in ("tabelas", "revisar-conduta", "juiz_medidor") or "plataforma/tabelas" in c
                      or "plataforma.tabelas" in c or "revisar-conduta" in c]
        self.assertEqual(ruins, [])

    def test_a_guarda_pega_o_import_do_bep(self):
        self.assertIn("juiz", DO_BEP)
        self.assertEqual([m for m, _ in imports_de("import juiz\nimport catalogo\n") if m in DO_BEP], ["juiz"])

    def test_pecas_do_pacote_so_entre_si_e_biblioteca_padrao(self):
        permitidos = set(PECAS_DO_PACOTE) | STDLIB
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
    """E2 da 7a, revista na D119: o job sobe só o módulo, o monitoramento e o validador; falha alto se faltar algum."""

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

    def test_sobem_os_tres(self):
        """3b: o módulo, a interface de monitoramento (as fontes de telemetria a usam) e o validador do formato."""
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
        self.assertIn(VALIDADOR, fora)
        resto = fora - {VALIDADOR}
        self.assertTrue(resto, "a interface de monitoramento não sobe")
        self.assertEqual([c for c in sorted(resto) if not c.startswith("platform/monitoring/")], [])
        self.assertIn("../../platform/people", self.sync())
        self.assertIn("../../platform/monitoring", self.sync())
        self.assertEqual(len(self.sync()), 3)

    def test_o_monitoramento_que_sobe_e_o_que_as_fontes_usam(self):
        usados = {m for p in (PESSOAS / "sources").glob("*.py") for m, nivel in imports(p) if nivel == 0}
        self.assertIn("monitoring", usados)

    def test_o_validador_existe(self):
        self.assertTrue((RAIZ / VALIDADOR).is_file(), f"falta {VALIDADOR}: o job não roda")

    # D115 (a ponte de teste da prática, pedida pela orquestradora): o job passa a ler a branch da prática do registro,
    # só lendo, pela `origin_github.py` do módulo. A guarda E2 deixa de ser "nada do registro" e fica: as palavras só
    # nos parâmetros da prática, que sobem sem valor (o repositório, a branch, o cofre e as chaves vêm na rodada, com o
    # OK do dono do produto), e nada do registro.py nem de plataforma/tabelas no sync (o `test_sobem_os_cinco`)
    # O `pratica_aceite` saiu em 2026-11-25: o módulo não tem aceite
    PARAMETROS_DA_PRATICA = ("practice_repo", "practice_branch", "practice_accounts")
    # N1 da crítica da D115: os nomes do cofre são variáveis do bundle, fixas na implantação, e não da rodada
    # Junção das fases 3 a 6: a chave da credencial do modelo (fase 4) entra com as mesmas regras
    VARIAVEIS_DO_COFRE = ("secret_store", "token_key", "salt_key", "model_key")

    def test_o_registro_so_nos_parametros_da_pratica(self):
        t = texto(BUNDLE).replace("\r\n", "\n")
        codigo = [l for l in t.splitlines() if not l.lstrip().startswith("#")]
        nomes = "|".join(p.replace("_", "[_-]") for p in self.PARAMETROS_DA_PRATICA + self.VARIAVEIS_DO_COFRE)
        da_pratica = re.compile(r"^\s*(?:(?:- name: |- --|- \"\{\{job\.parameters\.|- \$\{var\.)(?:" + nomes
                                + r")(?:\}\}\"|\})?|(?:" + "|".join(self.VARIAVEIS_DO_COFRE) + r"):)\s*$")
        ruins = [l.strip() for l in codigo if re.search(r"registro|segredo|secret|token|repo|salt_key|model_key", l) and not da_pratica.match(l)]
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
        self.assertRegex(t, r"pause_status:\n\s+description: .+\n\s+default: PAUSED")
        self.assertIn("pause_status: ${var.pause_status}", t)
        self.assertRegex(t, r"- --free-text\n\s+- \"no\"\n")
        self.assertIn("max_concurrent_runs: 1", t)
        self.assertIn("python_file: ../../platform/people/adapters/databricks_job.py", t)


if __name__ == "__main__":
    unittest.main()
