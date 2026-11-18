"""M26, frente 1c: o relatório por conversa e o retrato (`relatorio.py`). Nenhum trecho de conversa (nenhuma sequência
de 12 caracteres ou mais de um evento), nem nome, nem `pessoa_id`, nem `conversa_id`; "praticou" e "oportunidade",
nunca a palavra do fracasso; o retrato sem agregado; a marca do gabarito também no nível (E5); gravado só fora de git,
com `.git` pasta ou arquivo (E3)."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "plataforma" / "pessoas"
sys.path.insert(0, str(PESSOAS))

import catalogo  # noqa: E402
import contrato  # noqa: E402
import relatorio  # noqa: E402

CONVERSA = RAIZ / "testes" / "fixtures" / "pessoas" / "conversa1-projeto.jsonl"
NOMES = RAIZ / "testes" / "fixtures" / "pessoas" / "nomes.json"
SAL = b"sal-de-teste-do-relatorio"
EM = "2026-10-30"
D, C, P = "pessoa-descreve-o-pedido", "pessoa-confere-antes-de-usar", "pessoa-protege-dado-sensivel"
FRACASSO = "falh"


def eventos() -> list[dict]:
    return [l for l in contrato.ler_jsonl(CONVERSA) if l.get("id")]


def consolidado() -> list[dict]:
    """As linhas `consolidado-pessoa/1` de uma conversa julgada da fixture, com as refs dela."""
    evs = eventos()
    pid = contrato.pessoa_id("ficticia-relatorio-1", SAL)
    cid = contrato.conversa_id("sessao-ficticia-0001", SAL)
    base = {"esquema": contrato.ESQUEMA_CONSOLIDADO, "conversa_id": cid, "pessoa_id": pid}
    conversa = {**base, "tipo": "conversa", "aceite_ref": "sintetico", "superficie": "code",
                "fonte_tipo": "conversa_pronta", "adaptador": "arquivo", "contexto_bep": "sim", "degrau": 2,
                "eventos": len(evs), "dimensoes_com_gatilho": ["descrever", "verificar"],
                "julgado_em": "2026-10-05T18:00:00Z", "dia": "2026-10-05", "versao_catalogo": "0" * 12,
                "versao_juiz": "sintetico-1", "juizes": 4, "estado": "julgada"}

    def oc(behavior, dimensao, n, veredito, ref, **k):
        return {**base, "tipo": "ocorrencia", "behavior": behavior, "dimensao": dimensao, "n": n,
                "veredito": veredito, "motivo_na": k.get("motivo_na"), "clausula_id": k.get("clausula_id"),
                "ref": ref, "etapa": k.get("etapa"), "conduzida": k.get("conduzida", False),
                "confirmada": k.get("confirmada", True)}
    return [conversa,
            oc(D, "descrever", 1, "false", evs[0]["id"], clausula_id="modos-de-falha:1"),
            oc(D, "descrever", 2, "true", evs[2]["id"], etapa=2, conduzida=True),
            oc(C, "verificar", 1, "true", evs[4]["id"]),
            oc(C, "verificar", 2, "na", evs[5]["id"], motivo_na="sem_gatilho"),
            oc(P, "delegar", 1, "false", evs[1]["id"], clausula_id="modos-de-falha:1", confirmada=False)]


def com_medido(nao_validado: bool) -> list[dict]:
    """O catálogo real, com o `confere` passado a `medido` (com ou sem o gabarito validado)."""
    cat = catalogo.carregar()
    for c in cat:
        if c["name"] == C:
            c.update(estado="medido", gabarito="nao_validado" if nao_validado else "validado")
    return cat


def pratica() -> list[dict]:
    return [{"esquema": "pratica/1", "em": "2026-10-05T18:00:00Z", "conversa": "c-local-1", "projeto": "p-1",
             "behavior": l["behavior"], "dimensao": l["dimensao"], "veredito": l["veredito"],
             "clausula_id": l["clausula_id"], "ref": l["ref"], "conduzida": l["conduzida"],
             "confirmada": l["confirmada"]} for l in consolidado() if l["tipo"] == "ocorrencia"]


class SemTrecho(unittest.TestCase):
    def assert_sem_conversa(self, texto: str):
        for ev in eventos():
            t = ev.get("texto") or ""
            for i in range(max(0, len(t) - 11)):
                self.assertNotIn(t[i:i + 12], texto, f"trecho de {ev['id']}")
        for l in consolidado():
            self.assertNotIn(l["pessoa_id"], texto)
            self.assertNotIn(l["conversa_id"], texto)
        self.assertNotIn("sessao-ficticia", texto)
        nomes = json.loads(NOMES.read_text(encoding="utf-8"))
        for n in (nomes.get("nomes") if isinstance(nomes, dict) else nomes) or []:
            self.assertNotIn(str(n), texto)
        self.assertNotIn(FRACASSO, texto.lower())

    def test_relatorio_da_conversa(self):
        texto = relatorio.relatorio_conversa(consolidado(), com_medido(True), 3)
        self.assert_sem_conversa(texto)
        self.assertIn("## Conversa 3", texto)
        self.assertIn("oportunidade", texto)
        self.assertIn("praticou", texto)
        self.assertIn("conduzida pelo BEP", texto)
        self.assertIn(relatorio.EM_CALIBRACAO, texto)
        self.assertIn(relatorio.NAO_VALIDADO, texto)

    def test_so_confirmadas(self):
        texto = relatorio.relatorio_conversa(consolidado(), com_medido(False), 1)
        titulo_p = next(c["titulo_pt"] for c in catalogo.carregar() if c["name"] == P)
        self.assertNotIn(titulo_p, texto)
        self.assertNotIn(relatorio.NAO_VALIDADO, texto)

    def test_a_clausula_vem_do_catalogo(self):
        comp = next(c for c in catalogo.carregar() if c["name"] == D)
        texto = relatorio.clausula(comp, "modos-de-falha:1")
        self.assertTrue(texto.startswith("Pedir um trabalho novo"))
        self.assertNotIn("Prova:", texto)
        self.assertIsNone(relatorio.clausula(comp, "modos-de-falha:9"))
        self.assertIsNone(relatorio.clausula(comp, "nao-existe:1"))
        self.assertIn(f"(o ponto do catálogo: {texto.rstrip('.')})",
                      relatorio.relatorio_conversa(consolidado(), catalogo.carregar(), 1))

    def test_retrato_em_markdown(self):
        cat = com_medido(True)
        texto = relatorio.retrato_md(relatorio.retrato(pratica(), cat, EM), cat)
        self.assert_sem_conversa(texto)

    def test_clausula_nao_achada_vira_o_ponto_do_catalogo(self):
        """C6 da 7a: sem a cláusula, a pessoa lê "o ponto N do catálogo", nunca o `clausula_id` cru."""
        linhas = consolidado()
        linhas[1]["clausula_id"] = "modos-de-falha:9"
        texto = relatorio.relatorio_conversa(linhas, catalogo.carregar(), 1)
        self.assertIn("(o ponto 9 do catálogo)", texto)
        cat = catalogo.carregar()
        pr = [{**l, "clausula_id": "modos-de-falha:9"} for l in pratica()]
        md = relatorio.retrato_md(relatorio.retrato(pr, cat, EM), cat)
        self.assertIn("o ponto 9 do catálogo", md)
        for t in (texto, md):
            self.assertNotIn("modos-de", t)
            self.assertNotIn(FRACASSO, t.lower())
        self.assertEqual(relatorio.ponto(None), "um ponto do catálogo")


class Retrato(unittest.TestCase):
    def test_campos_e_sem_agregado(self):
        r = relatorio.retrato(pratica(), com_medido(False), EM)
        self.assertEqual(set(r), {"esquema", "janela", "versao_catalogo", "nivel_observado", "comportamentos",
                                  "dimensoes", "cobertura", "acessos"})
        self.assertEqual(r["esquema"], "retrato-pessoa/1")
        texto = json.dumps(r)
        for proibido in ("media", "média", "time", "colega", "ranking", "percentil", "pessoa_id", "nivel_bep"):
            self.assertNotIn(proibido, texto)
        self.assertEqual(r["acessos"], [])

    def test_contagens_e_taxa_so_do_medido(self):
        r = relatorio.retrato(pratica(), com_medido(False), EM)
        por = {b["behavior"]: b for b in r["comportamentos"]}
        self.assertEqual((por[C]["praticou"], por[C]["oportunidade"], por[C]["taxa"]), (1, 0, 1.0))
        self.assertEqual((por[D]["praticou"], por[D]["oportunidade"], por[D]["conduzidas"]), (0, 1, 1))
        self.assertNotIn("taxa", por[D])
        self.assertEqual(por[D]["oportunidades"][0]["clausula_id"], "modos-de-falha:1")
        self.assertEqual(por[P]["oportunidade"], 0)  # a não confirmada não entra
        self.assertEqual(set(r["dimensoes"]), {"verificar"})

    def test_marca_do_gabarito_no_nivel(self):
        """E5 da 7a: o valor do nível observado leva a marca quando há `medido` provisório."""
        cat = com_medido(True)
        r = relatorio.retrato(pratica(), cat, EM)
        self.assertTrue(r["nivel_observado"]["gabarito_nao_validado"])
        linha = next(l for l in relatorio.retrato_md(r, cat).splitlines() if l.startswith("**Nível observado:**"))
        self.assertIn(relatorio.NAO_VALIDADO, linha)
        r = relatorio.retrato(pratica(), com_medido(False), EM)
        self.assertFalse(r["nivel_observado"]["gabarito_nao_validado"])
        self.assertNotIn(relatorio.NAO_VALIDADO, relatorio.retrato_md(r, com_medido(False)))

    def test_le_tambem_a_tabela(self):
        tabela = [{"conversa_id": "c-local-1", "dia": "2026-10-05", "comportamento": l["behavior"],
                   "veredito": {"true": "praticou", "false": "oportunidade", "na": "na"}[l["veredito"]],
                   "conduzida": l["conduzida"], "clausula_id": l["clausula_id"], "ref": l["ref"]}
                  for l in pratica() if l["confirmada"]]
        a = relatorio.retrato(pratica(), com_medido(False), EM)
        b = relatorio.retrato(tabela, com_medido(False), EM)
        self.assertEqual(a["comportamentos"], b["comportamentos"])
        self.assertEqual(a["nivel_observado"], b["nivel_observado"])


class Gravar(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.pasta, ignore_errors=True)

    def test_grava_fora_de_git_com_lf(self):
        arq = relatorio.gravar("a\r\nb\n", self.pasta / "fora" / "r.md")
        self.assertEqual(arq.read_bytes(), b"a\nb\n")

    def test_recusa_dentro_de_git_com_pasta(self):
        (self.pasta / "repo" / ".git").mkdir(parents=True)
        with self.assertRaises(ValueError):
            relatorio.gravar("x", self.pasta / "repo" / "sub" / "r.md")
        self.assertFalse((self.pasta / "repo" / "sub").exists())

    def test_recusa_dentro_de_worktree_com_arquivo(self):
        """E3 da 7a: numa worktree, o `.git` é um arquivo."""
        (self.pasta / "wt").mkdir()
        (self.pasta / "wt" / ".git").write_bytes(b"gitdir: ../repo/.git/worktrees/wt\n")
        with self.assertRaises(ValueError):
            relatorio.gravar("x", self.pasta / "wt" / "r.md")

    def test_recusa_no_repositorio_do_bep(self):
        with self.assertRaises(ValueError):
            relatorio.gravar("x", RAIZ / "nao-grava-aqui.md")
        self.assertFalse((RAIZ / "nao-grava-aqui.md").exists())


if __name__ == "__main__":
    unittest.main()
