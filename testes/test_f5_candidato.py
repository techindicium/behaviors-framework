"""Fase 5, decisão 7: o rascunho `status: candidate` no formato Agent Behavior.

O que se prova: o modo candidato do validador (aceita `TO_CONFIRM`, cobra o esqueleto do catálogo); o modelo vazio que
o observador recebe é o esqueleto do catálogo; o `catalog.ESTADOS` aceita `candidate`, e o candidato nunca entra no
julgamento (nem no `carregar`, nem nas versões). Só dados inventados."""

from __future__ import annotations

import io
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "platform" / "people"
sys.path.insert(0, str(PESSOAS))
sys.path.insert(0, str(RAIZ / "references" / "agent-behavior" / "validator"))

import catalog as catalogo  # noqa: E402
import validate_behaviors as vb  # noqa: E402

MODELO = PESSOAS / "agents" / "behavior-template.md"
NOME = "person-asks-for-the-open-account"


def rascunho(**troca) -> str:
    """O modelo vazio preenchido com um padrão inventado; `troca` substitui trechos do texto pronto."""
    t = MODELO.read_bytes().decode("utf-8").replace("\r\n", "\n")
    valores = {
        "person-<name-in-kebab-case>": NOME,
        "<when the pattern applies and what the person does, in one or two sentences, in your own words>":
            "Quando recebe um total calculado, a pessoa pede os passos da conta antes de seguir.",
        "<good | risky>": "good",
        "<one from the request's list>": "none",
        "<Short title>": "Asks for the worked calculation",
        "<the reason it matters at work, in one sentence>": "Um total errado passa adiante sem que ninguém veja",
        "<When the pattern fires: the trigger, the situation in which the person chooses>":
            "Dispara quando chega um total",
        "<the conversation's event types that show the act (the person's message, the assistant's answer, the "
        "tool), never their text>": "a resposta com o total e a mensagem seguinte da pessoa",
        "<the work situation, generic, and the person's act the pattern looks at>": "Um fechamento; o pedido dos passos",
        "<what, in the conversation, shows the practice>": "pede os passos antes de usar o total",
        "<the visible contrary act; the lack of something is not enough>": "adota o total e pede o próximo passo",
        "<when the pattern does not apply to the conversation>": "não há total na conversa",
        "<the failure or success mode, in one sentence that stands on its own>": "Segue com o total sem ver a conta",
        "<what in the log shows it>": "a adoção logo depois do total",
        "<when the pattern does not apply>": "conversa sem cálculo",
    }
    for de, para in {**valores, **troca}.items():
        t = t.replace(de, para)
    return t


def pasta_com(texto: str, nome: str = NOME) -> Path:
    base = Path(tempfile.mkdtemp())
    (base / nome).mkdir()
    (base / nome / "BEHAVIOR.md").write_bytes(texto.encode("utf-8"))
    return base


class ModoCandidato(unittest.TestCase):
    def codigos(self, texto, **k):
        return [c for c, _ in vb.validate_text(texto, candidate=True, **k)]

    def test_o_rascunho_preenchido_passa(self):
        self.assertEqual(self.codigos(rascunho(), folder_name=NOME), [])
        self.assertEqual(catalogo.candidate_errors(rascunho(), NOME), [])

    def test_o_modelo_vazio_tem_o_esqueleto(self):
        """O modelo que o observador recebe já tem as seções; só faltam os textos."""
        t = MODELO.read_bytes().decode("utf-8")
        for secao in vb.SKELETON_SECTIONS + vb.LOG_DECISION_LINES + (vb.PROOF, "status: candidate"):
            self.assertIn(secao, t)

    def test_o_esqueleto_e_o_do_catalogo(self):
        """Todo behavior do catálogo passa no modo candidato, menos no estado: o rascunho tem o mesmo esqueleto."""
        for c in catalogo.load():
            with self.subTest(c["name"]):
                texto = Path(c["file"]).read_bytes().decode("utf-8")
                self.assertEqual(self.codigos(texto), ["candidate-state-required"])

    def test_em_aberto_so_no_candidato(self):
        self.assertNotIn("layer-invalid", self.codigos(rascunho()))
        self.assertIn("layer-invalid", [c for c, _ in vb.validate_text(rascunho())])

    def test_o_que_o_modo_cobra(self):
        casos = {
            "candidate-state-required": {"  status: candidate\n": "  status: calibrating\n"},
            "candidate-section-missing": {"**Evidence:**": "**Proofs:**"},
            "candidate-decision-incomplete": {"- **`na`:**": "- **talvez:**"},
            "candidate-failure-mode-without-proof": {". Proof: a adoção": ". See: a adoção"},
            "candidate-limits-empty": {"- **Out of scope (`na`):** conversa sem cálculo": "None."},
        }
        for codigo, troca in casos.items():
            with self.subTest(codigo):
                self.assertIn(codigo, self.codigos(rascunho(**troca)))

    def test_nada_fora_do_esqueleto(self):
        """Crítica da fase 5: a chave de topo fora de `name`, `description` e `metadata` e o cabeçalho fora do título e
        do esqueleto são recusados, e a mensagem não traz o texto deles."""
        casos = {
            "candidate-key-unknown": {"metadata:\n": "notas: \"um texto solto\"\nmetadata:\n"},
            "candidate-heading-unknown": {"## Calibration": "## Um cabeçalho solto\n\n## Calibration"},
        }
        for codigo, troca in casos.items():
            with self.subTest(codigo):
                diag = vb.validate_text(rascunho(**troca), candidate=True)
                self.assertIn(codigo, [c for c, _ in diag])
                self.assertFalse(any("solto" in m for _, m in diag))
                self.assertTrue(catalogo.candidate_errors(rascunho(**troca)))
        outros = {
            "sub-cabeçalho": {"**Evidence:**": "### Mais um\n\n**Evidence:**"},
            "segundo título": {"**Intent:**": "# Outro título\n\n**Intent:**"},
            "título depois das seções": {"## Limits": "# Tarde demais\n\n## Limits"},
            "seção do catálogo antes da calibração": {"## Calibration": "## Design notes\n\nx\n\n## Calibration"},
            "cabeçalho vazio": {"## Calibration": "##\n\n## Calibration"},
        }
        for caso, troca in outros.items():
            with self.subTest(caso):
                self.assertIn("candidate-heading-unknown", self.codigos(rascunho(**troca)))
        # o que vem depois da calibração, na ordem do catálogo, e o das formas encontradas passam
        depois = rascunho() + "\n## Link to the study\n\nx\n\n## Variations found\n\nNone.\n"
        self.assertEqual(self.codigos(depois), [])
        # fora do modo candidato, nada muda
        self.assertNotIn("candidate-key-unknown", [c for c, _ in vb.validate_text(
            rascunho(**casos["candidate-key-unknown"]))])

    def test_a_ordem_das_secoes(self):
        t = rascunho()
        inicio, fim = t.index("**Evidence:**"), t.index("**Decision:**")
        bloco = t[inicio:fim]
        trocado = t[:inicio] + t[fim:t.index("**Failure modes:**")] + bloco + t[t.index("**Failure modes:**"):]
        self.assertIn("candidate-section-order", self.codigos(trocado))

    def test_a_pasta_do_candidato_nao_cobra_o_lugar(self):
        base = pasta_com(rascunho())
        self.addCleanup(shutil.rmtree, base, True)
        self.assertEqual(vb.validate_directory(base / NOME, candidate=True), [])
        self.assertEqual([c for c, _ in vb.validate_directory(base / NOME)][:1], ["behavior-directory-location-invalid"])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(vb.main(["--candidate", str(base)]), 0)
            self.assertEqual(vb.main([str(base)]), 1)

    def test_os_valores_do_catalogo_quando_preenchidos(self):
        self.assertEqual(catalogo.candidate_errors(rascunho(**{"  dimension: TO_CONFIRM": "  dimension: verify"})),
                         [])
        erros = {
            "dimension": {"  dimension: TO_CONFIRM": "  dimension: conferir"},
            "expected_level": {"  expected_level: TO_CONFIRM": "  expected_level: 7"},
            "answer_key": {"  status: candidate\n": "  status: candidate\n  answer_key: validated\n"},
            "name": {f"name: {NOME}": "name: asks-for-the-open-account"},
        }
        for campo, troca in erros.items():
            with self.subTest(campo):
                self.assertTrue(any(campo in e for e in catalogo.candidate_errors(rascunho(**troca))))


class NoCatalogo(unittest.TestCase):
    """O candidato que cai na pasta do catálogo é conferido pelas regras dele e nunca entra no julgamento."""

    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp()) / "catalogo"
        shutil.copytree(catalogo.find_dir(), self.pasta)
        self.addCleanup(shutil.rmtree, self.pasta.parent, True)

    def test_candidato_esta_nos_estados_e_fora_do_julgamento(self):
        self.assertIn("candidate", catalogo.STATUSES)
        self.assertNotIn("candidate", catalogo.JUDGED_STATUSES)
        antes = (catalogo.catalog_version(self.pasta), catalogo.discovery_version(self.pasta),
                 [c["name"] for c in catalogo.load(self.pasta)])
        (self.pasta / NOME).mkdir()
        (self.pasta / NOME / "BEHAVIOR.md").write_bytes(rascunho().encode("utf-8"))
        self.assertEqual(catalogo.validate(self.pasta), [])
        depois = (catalogo.catalog_version(self.pasta), catalogo.discovery_version(self.pasta),
                  [c["name"] for c in catalogo.load(self.pasta)])
        self.assertEqual(depois, antes)
        self.assertNotIn(NOME, [l["behavior"] for l in catalogo.behavior_catalog_rows(self.pasta)])

    def test_o_candidato_fora_do_formato_e_acusado(self):
        (self.pasta / NOME).mkdir()
        (self.pasta / NOME / "BEHAVIOR.md").write_bytes(rascunho(**{"## Limits": "## Boundaries"}).encode("utf-8"))
        self.assertTrue(any(e.startswith(NOME) for e in catalogo.validate(self.pasta)))

    def test_o_estado_em_calibracao_continua_com_as_regras_dele(self):
        """O `calibrating` sem os campos do catálogo é erro, como antes: o modo candidato não afrouxa o catálogo."""
        texto = rascunho(**{"  status: candidate\n": "  status: calibrating\n"})
        (self.pasta / NOME).mkdir()
        (self.pasta / NOME / "BEHAVIOR.md").write_bytes(texto.encode("utf-8"))
        erros = catalogo.validate(self.pasta)
        self.assertTrue(any(e.startswith(NOME) for e in erros))


if __name__ == "__main__":
    unittest.main()
