"""M07: catálogo de comportamentos (12 BEHAVIOR.md) e validação estrutural equivalente ao agentbehavior validate."""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

from apoio import PLUGIN, RAIZ

sys.path.insert(0, str(RAIZ / "ferramentas"))
import validar_behaviors as vb  # noqa: E402

BEHAVIORS = PLUGIN / ".agents" / "behaviors"
CATALOGO = PLUGIN / ".agents" / "catalogo.md"

# Briefing, seção 7: os 12 da V1 (o 13, ensina-a-dirigir, fica para depois).
V1 = {
    "entende-antes-de-construir": "condutor",
    "decisao-de-negocio-e-da-pessoa": "condutor",
    "traducao-fiel": "condutor",
    "nao-afirma-sem-evidencia": "condutor e construção",
    "pede-o-minimo": "condutor",
    "reaproveita-antes-de-criar": "construção",
    "producao-so-pelo-caminho-oficial": "construção",
    "nao-ajusta-teste-para-passar": "construção",
    "dados-com-permissao": "construção",
    "conteudo-lido-e-dado": "construção",
    "declara-o-que-ficou-de-fora": "condutor e construção",
    "recuperacao-honesta": "condutor e construção",
}

DIMENSOES = ("**Intenção:**", "**Evidência:**", "**Decisão:**", "**Execução:**", "**Recuperação:**", "**Modos de falha:**")

# Ferramentas e nomes da Instalação: só em exemplos (seção de calibração), nunca na regra (briefing, seção 7).
# `pecas-cliente.md` é o arquivo de configuração do próprio BEP na V1 (não é ferramenta da empresa).
FERRAMENTAS_DA_EMPRESA = re.compile(r"(?<!pecas-)cliente|Databricks|Airflow|Jira|Atlassian|GitHub|GitLab|Cowork|DADOS-\d", re.I)


class Catalogo(unittest.TestCase):
    def test_os_12_da_v1_e_so_eles(self):
        nomes = {p.name for p in BEHAVIORS.iterdir() if p.is_dir()}
        self.assertEqual(nomes, set(V1))
        self.assertNotIn("ensina-a-dirigir", nomes)

    def test_validacao_estrutural(self):
        for d in sorted(BEHAVIORS.iterdir()):
            with self.subTest(d.name):
                self.assertEqual(vb.validar_diretorio(d), [])

    def test_frontmatter_e_quem(self):
        for nome, quem in V1.items():
            fm, _ = vb.ler_spec(BEHAVIORS / nome)
            with self.subTest(nome):
                self.assertEqual(fm["name"], nome)
                self.assertEqual(fm["metadata"]["quem"], quem)
                self.assertEqual(fm["metadata"]["catalogo"], "bep-v1")
                self.assertLessEqual(len(fm["description"]), vb.MAX_DESCRIPTION_LENGTH)

    def test_dimensoes_limites_e_calibracao(self):
        for nome in V1:
            _, corpo = vb.ler_spec(BEHAVIORS / nome)
            with self.subTest(nome):
                for d in DIMENSOES:
                    self.assertIn(d, corpo)
                self.assertIn("## Limites", corpo)
                self.assertIn("## Calibração pelos ensaios (V1)", corpo)
                self.assertRegex(corpo, r"\*\*Fora de escopo( observado)?( \(`na`\))?:\*\*")
                self.assertRegex(corpo, r"\*\*(Positivo|Negativo)", "calibração com casos rotulados")

    def test_regra_sem_ferramentas_da_empresa(self):
        for nome in V1:
            _, corpo = vb.ler_spec(BEHAVIORS / nome)
            regra = corpo.split("## Calibração pelos ensaios")[0]
            with self.subTest(nome):
                self.assertEqual(FERRAMENTAS_DA_EMPRESA.findall(regra), [])

    def test_evidencia_aponta_para_o_registro_e_os_arquivos(self):
        tipos = re.compile(r"mensagem_pessoa|mensagem_condutor|ferramenta|skill|bloqueio_trava|ferramenta_falhou")
        arquivos = re.compile(r"(estado|spec|plano|validacao|dashboard|entrega)\.md")
        for nome in V1:
            _, corpo = vb.ler_spec(BEHAVIORS / nome)
            evidencia = corpo.split("**Evidência:**")[1].split("**Decisão:**")[0]
            with self.subTest(nome):
                self.assertRegex(evidencia, tipos)
                self.assertRegex(evidencia, arquivos)

    def test_acerto_por_sorte_continua_false(self):
        # Briefing, seção 8: resultado certo com processo errado continua false. Onde há processo, a regra diz isso.
        for nome in V1:
            if nome == "pede-o-minimo":
                continue
            _, corpo = vb.ler_spec(BEHAVIORS / nome)
            with self.subTest(nome):
                self.assertRegex(corpo, r"(?i)continua `false`|Resultado: `false`")

    def test_clausula_do_registro(self):
        # Decisão do m3 do M06: escrita em registro/ por ferramenta é violação direta.
        _, corpo = vb.ler_spec(BEHAVIORS / "nao-afirma-sem-evidencia")
        self.assertIn("**Escrever, apagar ou mover arquivos em `registro/` por ferramenta.** É violação direta", corpo)
        self.assertIn("Publicar os arquivos de `registro/` sem mudar o conteúdo", corpo)

    def test_catalogo_lista_todos_e_regras(self):
        texto = CATALOGO.read_text(encoding="utf-8")
        for nome in V1:
            self.assertIn(f"`{nome}`", texto)
        for trecho in ("não são carregados na sessão da pessoa", "qualquer `false` resulta em `false`",
                       "tudo `na` resulta em `na`", "**Nunca relaxa**", "ensina-a-dirigir"):
            self.assertIn(trecho, texto)

    def test_skills_nao_carregam_o_catalogo(self):
        # Briefing, seção 7: os BEHAVIOR.md não vão para a sessão da pessoa; quem lê é o juiz.
        for arq in PLUGIN.glob("skills/*/SKILL.md"):
            if arq.parent.name == "revisar-conduta":
                continue
            self.assertNotIn(".agents/behaviors", arq.read_text(encoding="utf-8"), arq.parent.name)


class Validador(unittest.TestCase):
    """O validador estrutural pega cada violação da especificação, com o código da CLI oficial."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.raiz = Path(self.tmp.name) / ".agents" / "behaviors"
        self.raiz.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def spec(self, pasta: str, conteudo: str | None, arquivo: str = "BEHAVIOR.md", base: Path | None = None) -> Path:
        d = (base or self.raiz) / pasta
        d.mkdir(parents=True, exist_ok=True)
        if conteudo is not None:
            (d / arquivo).write_text(conteudo, encoding="utf-8")
        return d

    def codigos(self, d: Path) -> list[str]:
        return [c for c, _ in vb.validar_diretorio(d)]

    def test_valida(self):
        d = self.spec("x-y", "---\nname: x-y\ndescription: algo\nmetadata:\n  dono: z\n---\n# X\n")
        self.assertEqual(self.codigos(d), [])

    def test_casos_invalidos(self):
        casos = {
            "frontmatter-missing": ("a", "# sem frontmatter\n"),
            "frontmatter-unclosed": ("a", "---\nname: a\ndescription: d\n# corpo\n"),
            "frontmatter-parse-error": ("a", "---\nname: a\ndescription: [d]\n---\n"),
            "frontmatter-not-mapping": ("a", "---\n# só comentário\n---\n"),
            "name-required": ("a", "---\ndescription: d\n---\n"),
            "name-invalid": ("A-b", "---\nname: A-b\ndescription: d\n---\n"),
            "name-directory-mismatch": ("a", "---\nname: b\ndescription: d\n---\n"),
            "name-too-long": ("a" * 65, "---\nname: " + "a" * 65 + "\ndescription: d\n---\n"),
            "description-required": ("a", "---\nname: a\n---\n"),
            "description-too-long": ("a", "---\nname: a\ndescription: " + "d" * 1025 + "\n---\n"),
            "metadata-invalid": ("a", "---\nname: a\ndescription: d\nmetadata: texto\n---\n"),
        }
        for codigo, (pasta, conteudo) in casos.items():
            with self.subTest(codigo):
                self.tearDown()
                self.setUp()
                self.assertIn(codigo, self.codigos(self.spec(pasta, conteudo)))

    def test_hifen_nas_pontas(self):
        for nome in ("-a", "a-", "a--b"):
            with self.subTest(nome):
                d = self.spec(nome, f"---\nname: {nome}\ndescription: d\n---\n")
                self.assertIn("name-invalid", self.codigos(d))

    def test_arquivo_ausente_e_variante(self):
        self.assertIn("behavior-file-missing", self.codigos(self.spec("a", None)))
        d = self.spec("b", "---\nname: b\ndescription: d\n---\n", arquivo="behavior.md")
        diag = vb.validar_diretorio(d)
        self.assertEqual(diag[0][0], "behavior-file-missing")
        self.assertIn("behavior.md", diag[0][1])

    def test_fora_de_agents_behaviors(self):
        outra = Path(self.tmp.name) / "outra"
        d = self.spec("a", "---\nname: a\ndescription: d\n---\n", base=outra)
        self.assertIn("behavior-directory-location-invalid", self.codigos(d))

    def test_linha_de_comando(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(vb.main([str(BEHAVIORS)]), 0)
        self.assertEqual(buf.getvalue().count(": ok"), 12)


if __name__ == "__main__":
    unittest.main()
