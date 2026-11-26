"""Fase 5: a skill `construir-behavior`.

O que se prova: o arquivo da skill no formato (o YAML do cabeçalho lê; todo caminho que ela manda ler ou mudar existe);
e o caminho que ela descreve, numa cópia do catálogo: o rascunho candidato fica fora do julgamento; levado a
`em_calibracao`, com o `metadata` inteiro e o título em inglês, ele entra, e a versão do catálogo muda (o juiz julga de
novo). Sem o título em inglês, o catálogo não carrega. Só dados inventados."""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
SKILL = RAIZ / "skills" / "construir-behavior"
sys.path.insert(0, str(RAIZ / "plataforma" / "pessoas"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(RAIZ / "referencias" / "agent-behavior" / "validador"))

import catalogo  # noqa: E402
import test_f5_candidato as fc  # noqa: E402
import validar_behaviors as vb  # noqa: E402

FERRAMENTAS = re.compile(r"Databricks|Airflow|Jira|Atlassian|GitHub|GitLab|Snowflake|BigQuery|Redshift|Spark|"
                         r"Unity Catalog|Langfuse", re.I)

# o que o passo 4 da skill faz com o metadata do rascunho: tudo preenchido, sem os campos do candidato
PREENCHIDO = {
    "  camada: A_CONFIRMAR": "  camada: principio",
    "  nivel_esperado: A_CONFIRMAR": "  nivel_esperado: 2",
    "  dimensao: A_CONFIRMAR": "  dimensao: verificar",
    "  conduzido_etapas: A_CONFIRMAR": "  conduzido_etapas: nenhum",
    "  conduzido_degraus: A_CONFIRMAR": "  conduzido_degraus: nenhum",
    "  pilar_estudo: A_CONFIRMAR": "  pilar_estudo: verificacao",
    "  forca_grau: A_CONFIRMAR": "  forca_grau: emergente",
    "  forca_origem: A_CONFIRMAR": "  forca_origem: nenhuma",
    "  forca_tipo: A_CONFIRMAR": "  forca_tipo: prescricao",
    "  ponte_log: A_CONFIRMAR": "  ponte_log: parcial",
    "  estado: candidato\n": "  estado: em_calibracao\n",
    "  origem: descoberta\n": "",
    "  parece: boa_pratica\n": "",
    "  risco_tipo: nenhum\n": "",
    "\nA_CONFIRMAR\n": "\nPositivo construído: pede os passos antes de usar o total. Negativo construído: adota o total.\n",
}


class ArquivoDaSkill(unittest.TestCase):
    def setUp(self):
        self.texto = (SKILL / "SKILL.md").read_bytes().decode("utf-8")

    def test_o_cabecalho_le_como_yaml(self):
        m = vb.FRONTMATTER.match(self.texto)
        fm = vb.ler_yaml(m.group(1))
        self.assertEqual(fm["name"], "construir-behavior")
        self.assertTrue(isinstance(fm["description"], str) and 50 < len(fm["description"]) <= 1024)
        for linha in m.group(1).splitlines():
            _, _, valor = linha.partition(": ")
            self.assertTrue(valor.startswith('"') or ": " not in valor, linha)

    def test_todo_caminho_citado_existe(self):
        caminhos = set(re.findall(r"`((?:referencias|plataforma|testes|medidor)/[^`<>\s]+)`", self.texto))
        self.assertGreaterEqual(len(caminhos), 10)
        for c in sorted(caminhos):
            with self.subTest(c):
                self.assertTrue((RAIZ / c).exists(), c)
        for ref in ("agent-behavior-specification.md", "deciding-what-to-save.md", "calibrating-with-trajectories.md"):
            self.assertTrue((RAIZ / "referencias/agent-behavior/especificacao/writing-agent-behavior/references"
                             / ref).is_file(), ref)
            self.assertIn(ref, self.texto)

    def test_a_ordem_e_as_regras(self):
        for regra in ("filtros-de-entrada.md", "--candidato", "em_calibracao", "titulos_en.json", "CATALOGO.md",
                      "versao_catalogo", "never from a real conversation", "catalog owner"):
            self.assertIn(regra, self.texto)
        posicoes = [self.texto.index(f"## {n}. ") for n in range(1, 8)]
        self.assertEqual(posicoes, sorted(posicoes))
        self.assertIsNone(FERRAMENTAS.search(self.texto))


class OCaminho(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp()) / "catalogo"
        shutil.copytree(catalogo.achar_pasta(), self.pasta)
        self.addCleanup(shutil.rmtree, self.pasta.parent, True)
        self.versao = catalogo.versao_catalogo(self.pasta)
        self.n = len(catalogo.carregar(self.pasta))

    def _gravar(self, texto: str) -> None:
        (self.pasta / fc.NOME).mkdir(exist_ok=True)
        (self.pasta / fc.NOME / "BEHAVIOR.md").write_bytes(texto.encode("utf-8"))

    def _titulo_en(self) -> None:
        arq = self.pasta / catalogo.ARQUIVO_TITULOS_EN
        dados = json.loads(arq.read_bytes().decode("utf-8"))
        dados["titulos"][fc.NOME] = "Asks for the worked calculation"
        arq.write_bytes(json.dumps(dados, ensure_ascii=False, indent=1).encode("utf-8"))

    def test_do_candidato_ao_catalogo(self):
        self._gravar(fc.rascunho())
        self.assertEqual((catalogo.validar(self.pasta), len(catalogo.carregar(self.pasta))), ([], self.n))
        texto = fc.rascunho(**PREENCHIDO)
        self.assertEqual([c for c, _ in vb.validar_texto(texto, fc.NOME)], [])
        self._gravar(texto)
        self.assertTrue(any("titulos_en" in e for e in catalogo.validar(self.pasta)))  # sem o título, não carrega
        self._titulo_en()
        self.assertEqual(catalogo.validar(self.pasta), [])
        comps = catalogo.carregar(self.pasta)
        self.assertEqual(len(comps), self.n + 1)
        novo = next(c for c in comps if c["name"] == fc.NOME)
        self.assertEqual(novo["estado"], "em_calibracao")
        self.assertNotEqual(catalogo.versao_catalogo(self.pasta), self.versao)  # o juiz julga de novo

    def test_o_campo_do_candidato_nao_passa_no_catalogo(self):
        sobra = dict(PREENCHIDO)
        del sobra["  risco_tipo: nenhum\n"]
        self._gravar(fc.rascunho(**sobra))
        self._titulo_en()
        self.assertTrue(any("risco_tipo" in e for e in catalogo.validar(self.pasta)))

    def test_as_formas_encontradas_nao_passam_no_catalogo(self):
        """Crítica da fase 7: as formas são paráfrases de conversas reais. O rascunho as tem; o behavior promovido,
        fora do modo candidato, é recusado com elas (no validador e no catálogo), sem o texto delas na mensagem."""
        formas = "\n## Formas encontradas\n\n- a pessoa pediu o total da empresa-ficticia antes de mandar.\n"
        texto = fc.rascunho(**PREENCHIDO) + formas
        codigos = [c for c, _ in vb.validar_texto(texto, fc.NOME)]
        self.assertEqual(codigos, ["formas-outside-draft"])
        self._gravar(texto)
        self._titulo_en()
        erros = catalogo.validar(self.pasta)
        self.assertTrue(any("formas-outside-draft" in e for e in erros), erros)
        self.assertFalse(any("empresa-ficticia" in e for e in erros))
        # o rascunho com as formas continua aceito no modo candidato
        self.assertNotIn("formas-outside-draft",
                         [c for c, _ in vb.validar_texto(fc.rascunho() + formas, fc.NOME, candidato=True)])


if __name__ == "__main__":
    unittest.main()
