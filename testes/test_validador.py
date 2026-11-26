"""O validador do formato Agent Behavior (`referencias/agent-behavior/validador/validar_behaviors.py`).

Veio do BEP com o histórico (M07, M08; D119): a classe `Validador` é a de lá, que confere cada violação da especificação
com o código da CLI oficial. `CatalogoPassa` é daqui: todo behavior do catálogo de pessoas passa pelo validador.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from apoio import RAIZ

sys.path.insert(0, str(RAIZ / "referencias" / "agent-behavior" / "validador"))
import validar_behaviors as vb  # noqa: E402

CATALOGO = RAIZ / "plataforma" / "pessoas" / "catalogo"
# o catálogo de pessoas não fica em .agents/behaviors/; esse é o único diagnóstico que não vale para ele
LUGAR_DA_PASTA = "behavior-directory-location-invalid"


class CatalogoPassa(unittest.TestCase):
    def test_todo_behavior_do_catalogo_passa(self):
        pastas = sorted(p for p in CATALOGO.iterdir() if (p / vb.BEHAVIOR_FILE).is_file())
        self.assertEqual(len(pastas), 10)
        for d in pastas:
            with self.subTest(d.name):
                self.assertEqual([c for c, _ in vb.validate_directory(d) if c != LUGAR_DA_PASTA], [])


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
        return [c for c, _ in vb.validate_directory(d)]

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
        # m1 do M07: bordas que a Instalação pode produzir, com o resultado do YAML da referência.
        bordas = [
            ("name-required", "a", "---\nname: 123\ndescription: d\n---\n"),
            ("description-required", "a", "---\nname: a\ndescription: true\n---\n"),
            ("description-required", "a", "---\nname: a\ndescription: null\n---\n"),
            ("metadata-invalid", "a", "---\nname: a\ndescription: d\nmetadata:\n---\n"),
        ]
        for codigo, pasta, conteudo in bordas:
            with self.subTest(f"borda {codigo}: {conteudo!r}"):
                self.tearDown()
                self.setUp()
                self.assertIn(codigo, self.codigos(self.spec(pasta, conteudo)))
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
        diag = vb.validate_directory(d)
        self.assertEqual(diag[0][0], "behavior-file-missing")
        self.assertIn("behavior.md", diag[0][1])

    def test_comentario_no_valor(self):
        # m1 do M07: " #" em valor sem aspas é comentário (como no YAML); entre aspas, é texto.
        d = self.spec("x-y", "---\nname: x-y # id\ndescription: viram # no registro\n---\n")
        self.assertEqual(self.codigos(d), [])
        fm, _ = vb.read_spec(d)
        self.assertEqual(fm["name"], "x-y")
        self.assertEqual(fm["description"], "viram")
        d = self.spec("z", '---\nname: z\ndescription: "viram # no registro"\n---\n')
        self.assertEqual(vb.read_spec(d)[0]["description"], "viram # no registro")
        # N4 do ciclo 2: aspas seguidas de comentário.
        d = self.spec("q-r", "---\nname: \"q-r\" # id\ndescription: 'texto' # nota\n---\n")
        self.assertEqual(self.codigos(d), [])
        self.assertEqual(vb.read_spec(d)[0], {"name": "q-r", "description": "texto"})

    def test_ler_spec_sem_quebra_final(self):
        # I6 do M07: arquivo que termina em "---" sem quebra final é válido e ler_spec não quebra.
        d = self.spec("a", "---\nname: a\ndescription: d\n---")
        self.assertEqual(self.codigos(d), [])
        fm, corpo = vb.read_spec(d)
        self.assertEqual((fm["name"], corpo), ("a", ""))
        with self.assertRaises(ValueError):
            vb.read_spec(self.spec("b", "---\nname: b\ndescription: d\n# sem fechamento\n"))

    def test_pasta_inexistente(self):
        # m1 do M07: diagnóstico, não traceback.
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(vb.main([str(self.raiz / "nao-existe")]), 1)
        self.assertIn("behaviors-directory-missing", buf.getvalue())

    def test_fora_de_agents_behaviors(self):
        outra = Path(self.tmp.name) / "outra"
        d = self.spec("a", "---\nname: a\ndescription: d\n---\n", base=outra)
        self.assertIn("behavior-directory-location-invalid", self.codigos(d))

    def test_linha_de_comando(self):
        import io
        from contextlib import redirect_stdout
        self.spec("x-y", "---\nname: x-y\ndescription: d\n---\n")
        self.spec("z", "---\nname: z\ndescription: d\n---\n")
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(vb.main([str(self.raiz)]), 0)
        self.assertEqual(buf.getvalue().count(": ok"), 2)


if __name__ == "__main__":
    unittest.main()
