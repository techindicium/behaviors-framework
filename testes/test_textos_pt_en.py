"""Os dois arquivos de textos (`platform/people/texts/pt.json` e `en.json`): as mesmas chaves, em `texts` e em cada
seção, e os mesmos lugares de valor (`{name}`) em cada chave. Uma chave nova entra nos dois, com a tradução."""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "platform" / "people"
sys.path.insert(0, str(PESSOAS))

import texts as textos  # noqa: E402
from sources import interface  # noqa: E402

LUGAR = re.compile(r"\{(\w*)\}")


def ler(idioma: str) -> dict:
    return json.loads((PESSOAS / "texts" / f"{idioma}.json").read_bytes().decode("utf-8"))


def folhas(bloco: dict, prefixo: str = "") -> dict:
    """{caminho: texto} de um bloco, com os blocos de dentro (a `dashboard_queries`) abertos."""
    out = {}
    for k, v in bloco.items():
        if isinstance(v, dict):
            out.update(folhas(v, f"{prefixo}{k}/"))
        else:
            out[prefixo + k] = v
    return out


class OsDoisArquivos(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pt, cls.en = ler("pt"), ler("en")

    def test_esquema_e_idioma(self):
        for idioma, d in (("pt", self.pt), ("en", self.en)):
            self.assertEqual((d["schema"], d["language"]), ("texts/1", idioma))

    def test_as_mesmas_secoes(self):
        self.assertEqual(sorted(k for k, v in self.pt.items() if isinstance(v, dict)),
                         sorted(k for k, v in self.en.items() if isinstance(v, dict)))

    def test_as_mesmas_chaves_em_cada_secao(self):
        for secao in (k for k, v in self.pt.items() if isinstance(v, dict)):
            with self.subTest(secao=secao):
                self.assertEqual(sorted(folhas(self.pt[secao])), sorted(folhas(self.en[secao])))

    def test_os_mesmos_lugares_de_valor(self):
        for secao in (k for k, v in self.pt.items() if isinstance(v, dict)):
            pt, en = folhas(self.pt[secao]), folhas(self.en[secao])
            for chave in pt:
                with self.subTest(secao=secao, chave=chave):
                    self.assertEqual(sorted(LUGAR.findall(pt[chave])), sorted(LUGAR.findall(en[chave])))

    def test_todo_texto_e_texto_e_nenhum_vazio(self):
        for secao in (k for k, v in self.en.items() if isinstance(v, dict)):
            for chave, v in folhas(self.en[secao]).items():
                with self.subTest(secao=secao, chave=chave):
                    self.assertIsInstance(v, str)
                    self.assertTrue(v.strip() or v == " ", chave)

    def test_o_en_e_traduzido(self):
        """Os textos de frase (com duas palavras ou mais) não ficaram iguais ao pt, salvo os nomes próprios."""
        iguais = [k for k, v in self.pt["texts"].items()
                  if v == self.en["texts"][k] and re.search(r"[a-zà-ú]{3,}\s+[a-zà-ú]{3,}", v)]
        self.assertEqual(iguais, [])

    def test_o_texto_sai_no_idioma_pedido(self):
        self.assertEqual(textos.text("verify.ok", "en"), "Verification: ok.")
        self.assertEqual(textos.text("verify.ok", "pt"), "Verificação: ok.")
        self.assertEqual(textos.text("verify.failed", "en", step=2), "Verification: stopped at step 2.")
        self.assertEqual(textos.section("dashboard", "en")["lang"], "en")

    def test_a_justificativa_do_codigo_segue_o_idioma(self):
        import model_judge as mj
        o = {"judged_by": "codigo", "na_reason": "sem_gatilho", "behavior": "b", "n": 1}
        self.assertEqual(mj._occurrence_texts(o, {}), {"rationale": textos.text("judge.code_rationale.no_trigger")})
        self.assertEqual(mj._occurrence_texts(o, {}, "en"),
                         {"rationale": textos.text("judge.code_rationale.no_trigger", "en")})
        self.assertEqual(mj.CODE_RATIONALE, mj.code_rationale("pt"))


class OPassoDoAdmin(unittest.TestCase):
    """O passo do admin da fonte que entrega o texto de todos aceita a frase em português e a em inglês."""

    class Fonte(interface.Source):
        NAME = "duble"
        TYPE = "telemetria"
        FILTERS_BY_USER = "nao"

    def test_aceita_pt_e_en(self):
        for idioma in ("pt", "en"):
            with self.subTest(idioma=idioma):
                frase = textos.text("sources.admin_step", idioma)
                interface.enable(self.Fonte(), {"sources": {"duble": {"admin_step": frase}}})
        self.assertEqual(interface.ADMIN_STEP, textos.text("sources.admin_step", "pt"))

    def test_recusa_outra_frase(self):
        for frase in (textos.text("sources.admin_step", "en")[:-1], "", None):
            with self.subTest(frase=frase), self.assertRaises(interface.SourceRejected):
                interface.enable(self.Fonte(), {"sources": {"duble": {"admin_step": frase}}})


if __name__ == "__main__":
    unittest.main()
