"""Fase 5, decisão 7: o rascunho `status: candidato` no formato Agent Behavior.

O que se prova: o modo candidato do validador (aceita `A_CONFIRMAR`, cobra o esqueleto do catálogo); o modelo vazio que
o observador recebe é o esqueleto do catálogo; o `catalog.ESTADOS` aceita `candidato`, e o candidato nunca entra no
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

MODELO = PESSOAS / "agents" / "modelo-behavior.md"
NOME = "pessoa-pede-a-conta-aberta"


def rascunho(**troca) -> str:
    """O modelo vazio preenchido com um padrão inventado; `troca` substitui trechos do texto pronto."""
    t = MODELO.read_bytes().decode("utf-8").replace("\r\n", "\n")
    valores = {
        "pessoa-<nome-em-kebab-case>": NOME,
        "<quando o padrão se aplica e o que a pessoa faz, em uma ou duas frases, com as suas palavras>":
            "Quando recebe um total calculado, a pessoa pede os passos da conta antes de seguir.",
        "<boa_pratica | ma_pratica>": "boa_pratica",
        "<um da lista do pedido>": "nenhum",
        "<Título curto>": "Pede a conta aberta",
        "<por que isso importa no trabalho, em uma frase>": "Um total errado passa adiante sem que ninguém veja",
        "<Quando o padrão dispara: o gatilho, a situação em que a pessoa escolhe>": "Dispara quando chega um total",
        "<os tipos de evento da conversa que mostram o ato (a mensagem da pessoa, a resposta do assistente, a "
        "ferramenta), nunca o texto deles>": "a resposta com o total e a mensagem seguinte da pessoa",
        "<a situação de trabalho, genérica, e o ato da pessoa que o padrão olha>": "Um fechamento; o pedido dos passos",
        "<o que, na conversa, mostra a prática>": "pede os passos antes de usar o total",
        "<o ato contrário visível; a falta de algo não basta>": "adota o total e pede o próximo passo",
        "<quando o padrão não se aplica à conversa>": "não há total na conversa",
        "<o modo de falha ou de acerto, em uma frase que se sustenta sozinha>": "Segue com o total sem ver a conta",
        "<o que no log mostra isso>": "a adoção logo depois do total",
        "<quando o padrão não se aplica>": "conversa sem cálculo",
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
        for secao in vb.SKELETON_SECTIONS + vb.LOG_DECISION_LINES + (vb.PROOF, "status: candidato"):
            self.assertIn(secao, t)

    def test_o_esqueleto_e_o_do_catalogo(self):
        """Todo behavior do catálogo passa no modo candidato, menos no estado: o rascunho tem o mesmo esqueleto."""
        for c in catalogo.load():
            with self.subTest(c["name"]):
                texto = Path(c["file"]).read_bytes().decode("utf-8")
                self.assertEqual(self.codigos(texto), ["candidate-state-required"])

    def test_em_aberto_so_no_candidato(self):
        self.assertNotIn("camada-invalid", self.codigos(rascunho()))
        self.assertIn("camada-invalid", [c for c, _ in vb.validate_text(rascunho())])

    def test_o_que_o_modo_cobra(self):
        casos = {
            "candidate-state-required": {"  status: candidato\n": "  status: em_calibracao\n"},
            "candidate-section-missing": {"**Evidência:**": "**Provas:**"},
            "candidate-decision-incomplete": {"- **`na`:**": "- **talvez:**"},
            "candidate-failure-mode-without-proof": {". Prova: a adoção": ". Veja: a adoção"},
            "candidate-limits-empty": {"- **Fora de escopo (`na`):** conversa sem cálculo": "Nenhum."},
        }
        for codigo, troca in casos.items():
            with self.subTest(codigo):
                self.assertIn(codigo, self.codigos(rascunho(**troca)))

    def test_nada_fora_do_esqueleto(self):
        """Crítica da fase 5: a chave de topo fora de `name`, `description` e `metadata` e o cabeçalho fora do título e
        do esqueleto são recusados, e a mensagem não traz o texto deles."""
        casos = {
            "candidate-key-unknown": {"metadata:\n": "notas: \"um texto solto\"\nmetadata:\n"},
            "candidate-heading-unknown": {"## Calibração": "## Um cabeçalho solto\n\n## Calibração"},
        }
        for codigo, troca in casos.items():
            with self.subTest(codigo):
                diag = vb.validate_text(rascunho(**troca), candidate=True)
                self.assertIn(codigo, [c for c, _ in diag])
                self.assertFalse(any("solto" in m for _, m in diag))
                self.assertTrue(catalogo.candidate_errors(rascunho(**troca)))
        outros = {
            "sub-cabeçalho": {"**Evidência:**": "### Mais um\n\n**Evidência:**"},
            "segundo título": {"**Intenção:**": "# Outro título\n\n**Intenção:**"},
            "título depois das seções": {"## Limites": "# Tarde demais\n\n## Limites"},
            "seção do catálogo antes da calibração": {"## Calibração": "## Para o desenho\n\nx\n\n## Calibração"},
            "cabeçalho vazio": {"## Calibração": "##\n\n## Calibração"},
        }
        for caso, troca in outros.items():
            with self.subTest(caso):
                self.assertIn("candidate-heading-unknown", self.codigos(rascunho(**troca)))
        # o que vem depois da calibração, na ordem do catálogo, e o das formas encontradas passam
        depois = rascunho() + "\n## Ligação com o estudo\n\nx\n\n## Formas encontradas\n\nNenhuma.\n"
        self.assertEqual(self.codigos(depois), [])
        # fora do modo candidato, nada muda
        self.assertNotIn("candidate-key-unknown", [c for c, _ in vb.validate_text(
            rascunho(**casos["candidate-key-unknown"]))])

    def test_a_ordem_das_secoes(self):
        t = rascunho()
        inicio, fim = t.index("**Evidência:**"), t.index("**Decisão:**")
        bloco = t[inicio:fim]
        trocado = t[:inicio] + t[fim:t.index("**Modos de falha:**")] + bloco + t[t.index("**Modos de falha:**"):]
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
        self.assertEqual(catalogo.candidate_errors(rascunho(**{"  dimension: A_CONFIRMAR": "  dimension: verificar"})),
                         [])
        erros = {
            "dimension": {"  dimension: A_CONFIRMAR": "  dimension: conferir"},
            "expected_level": {"  expected_level: A_CONFIRMAR": "  expected_level: 7"},
            "answer_key": {"  status: candidato\n": "  status: candidato\n  answer_key: validado\n"},
            "name": {f"name: {NOME}": "name: pede-a-conta-aberta"},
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
        self.assertIn("candidato", catalogo.STATUSES)
        self.assertNotIn("candidato", catalogo.JUDGED_STATUSES)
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
        (self.pasta / NOME / "BEHAVIOR.md").write_bytes(rascunho(**{"## Limites": "## Fronteiras"}).encode("utf-8"))
        self.assertTrue(any(e.startswith(NOME) for e in catalogo.validate(self.pasta)))

    def test_o_estado_em_calibracao_continua_com_as_regras_dele(self):
        """O `em_calibracao` sem os campos do catálogo é erro, como antes: o modo candidato não afrouxa o catálogo."""
        texto = rascunho(**{"  status: candidato\n": "  status: em_calibracao\n"})
        (self.pasta / NOME).mkdir()
        (self.pasta / NOME / "BEHAVIOR.md").write_bytes(texto.encode("utf-8"))
        erros = catalogo.validate(self.pasta)
        self.assertTrue(any(e.startswith(NOME) for e in erros))


if __name__ == "__main__":
    unittest.main()
