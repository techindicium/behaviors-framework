"""M26, frente 1c: o relatório por conversa e o retrato (`report.py`). Nenhum trecho de conversa (nenhuma sequência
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
PESSOAS = RAIZ / "platform" / "people"
sys.path.insert(0, str(PESSOAS))

import catalog as catalogo  # noqa: E402
import contract as contrato  # noqa: E402
import report as relatorio  # noqa: E402

CONVERSA = RAIZ / "testes" / "fixtures" / "pessoas" / "conversa1-projeto.jsonl"
NOMES = RAIZ / "testes" / "fixtures" / "pessoas" / "nomes.json"
SAL = b"sal-de-teste-do-relatorio"
EM = "2026-10-30"
D, C, P = "pessoa-descreve-o-pedido", "pessoa-confere-antes-de-usar", "pessoa-protege-dado-sensivel"
FRACASSO = "falh"


def eventos() -> list[dict]:
    return [l for l in contrato.read_jsonl(CONVERSA) if l.get("id")]


def consolidado() -> list[dict]:
    """As linhas `person-consolidated/1` de uma conversa julgada da fixture, com as refs dela."""
    evs = eventos()
    pid = contrato.person_id("ficticia-relatorio-1", SAL)
    cid = contrato.conversation_id("sessao-ficticia-0001", SAL)
    base = {"schema": contrato.CONSOLIDATED_SCHEMA, "conversation_id": cid, "person_id": pid}
    conversa = {**base, "type": "conversation", "surface": "code",
                "source_type": "ready_conversation", "adapter": "file", "bep_context": "yes", "rung": 2,
                "events": len(evs), "triggered_dimensions": ["descrever", "verificar"],
                "judged_at": "2026-10-05T18:00:00Z", "day": "2026-10-05", "catalog_version": "0" * 12,
                "judge_version": "sintetico-1", "judges": 4, "status": "judged"}

    def oc(behavior, dimensao, n, veredito, ref, **k):
        return {**base, "type": "occurrence", "behavior": behavior, "dimension": dimensao, "n": n,
                "verdict": veredito, "na_reason": k.get("motivo_na"), "clause_id": k.get("clausula_id"),
                "ref": ref, "step": k.get("etapa"), "guided": k.get("conduzida", False),
                "confirmed": k.get("confirmada", True)}
    return [conversa,
            oc(D, "descrever", 1, "false", evs[0]["id"], clausula_id="modos-de-falha:1"),
            oc(D, "descrever", 2, "true", evs[2]["id"], etapa=2, conduzida=True),
            oc(C, "verificar", 1, "true", evs[4]["id"]),
            oc(C, "verificar", 2, "na", evs[5]["id"], motivo_na="sem_gatilho"),
            oc(P, "delegar", 1, "false", evs[1]["id"], clausula_id="modos-de-falha:1", confirmada=False)]


def com_medido(nao_validado: bool) -> list[dict]:
    """O catálogo real, com o `confere` passado a `medido` (com ou sem o gabarito validado)."""
    cat = catalogo.load()
    for c in cat:
        if c["name"] == C:
            c.update(status="medido", answer_key="nao_validado" if nao_validado else "validado")
    return cat


def pratica() -> list[dict]:
    return [{"schema": "practice/1", "at": "2026-10-05T18:00:00Z", "conversation": "c-local-1", "project": "p-1",
             "behavior": l["behavior"], "dimension": l["dimension"], "verdict": l["verdict"],
             "clause_id": l["clause_id"], "ref": l["ref"], "guided": l["guided"],
             "confirmed": l["confirmed"]} for l in consolidado() if l["type"] == "occurrence"]


class SemTrecho(unittest.TestCase):
    def assert_sem_conversa(self, texto: str):
        for ev in eventos():
            t = ev.get("text") or ""
            for i in range(max(0, len(t) - 11)):
                self.assertNotIn(t[i:i + 12], texto, f"trecho de {ev['id']}")
        for l in consolidado():
            self.assertNotIn(l["person_id"], texto)
            self.assertNotIn(l["conversation_id"], texto)
        self.assertNotIn("sessao-ficticia", texto)
        nomes = json.loads(NOMES.read_text(encoding="utf-8"))
        for n in (nomes.get("nomes") if isinstance(nomes, dict) else nomes) or []:
            self.assertNotIn(str(n), texto)
        self.assertNotIn(FRACASSO, texto.lower())

    def test_relatorio_da_conversa(self):
        texto = relatorio.conversation_report(consolidado(), com_medido(True), 3)
        self.assert_sem_conversa(texto)
        self.assertIn("## Conversa 3", texto)
        self.assertIn("oportunidade", texto)
        self.assertIn("praticou", texto)
        self.assertIn("conduzida pelo BEP", texto)
        self.assertIn(relatorio.CALIBRATING, texto)
        self.assertIn(relatorio.NOT_VALIDATED, texto)

    def test_so_confirmadas(self):
        texto = relatorio.conversation_report(consolidado(), com_medido(False), 1)
        titulo_p = next(c["title_pt"] for c in catalogo.load() if c["name"] == P)
        self.assertNotIn(titulo_p, texto)
        self.assertNotIn(relatorio.NOT_VALIDATED, texto)

    def test_a_clausula_vem_do_catalogo(self):
        comp = next(c for c in catalogo.load() if c["name"] == D)
        texto = relatorio.clause(comp, "modos-de-falha:1")
        self.assertTrue(texto.startswith("Pedir um trabalho novo"))
        self.assertNotIn("Prova:", texto)
        self.assertIsNone(relatorio.clause(comp, "modos-de-falha:9"))
        self.assertIsNone(relatorio.clause(comp, "nao-existe:1"))
        self.assertIn(f"(o ponto do catálogo: {texto.rstrip('.')})",
                      relatorio.conversation_report(consolidado(), catalogo.load(), 1))

    def test_retrato_em_markdown(self):
        cat = com_medido(True)
        texto = relatorio.portrait_markdown(relatorio.portrait(pratica(), cat, EM), cat)
        self.assert_sem_conversa(texto)

    def test_clausula_nao_achada_vira_o_ponto_do_catalogo(self):
        """C6 da 7a: sem a cláusula, a pessoa lê "o ponto N do catálogo", nunca o `clausula_id` cru."""
        linhas = consolidado()
        linhas[1]["clause_id"] = "modos-de-falha:9"
        texto = relatorio.conversation_report(linhas, catalogo.load(), 1)
        self.assertIn("(o ponto 9 do catálogo)", texto)
        cat = catalogo.load()
        pr = [{**l, "clause_id": "modos-de-falha:9"} for l in pratica()]
        md = relatorio.portrait_markdown(relatorio.portrait(pr, cat, EM), cat)
        self.assertIn("o ponto 9 do catálogo", md)
        for t in (texto, md):
            self.assertNotIn("modos-de", t)
            self.assertNotIn(FRACASSO, t.lower())
        self.assertEqual(relatorio.point(None), "um ponto do catálogo")


class Retrato(unittest.TestCase):
    def test_campos_e_sem_agregado(self):
        r = relatorio.portrait(pratica(), com_medido(False), EM)
        self.assertEqual(set(r), {"schema", "window", "catalog_version", "observed_level", "behaviors",
                                  "dimensions", "coverage", "accesses"})
        self.assertEqual(r["schema"], "person-portrait/1")
        texto = json.dumps(r)
        for proibido in ("media", "média", "time", "colega", "ranking", "percentil", "pessoa_id", "nivel_bep"):
            self.assertNotIn(proibido, texto)
        self.assertEqual(r["accesses"], [])

    def test_contagens_e_taxa_so_do_medido(self):
        r = relatorio.portrait(pratica(), com_medido(False), EM)
        por = {b["behavior"]: b for b in r["behaviors"]}
        self.assertEqual((por[C]["practiced"], por[C]["missed"], por[C]["rate"]), (1, 0, 1.0))
        self.assertEqual((por[D]["practiced"], por[D]["missed"], por[D]["guided"]), (0, 1, 1))
        self.assertNotIn("rate", por[D])
        self.assertEqual(por[D]["misses"][0]["clause_id"], "modos-de-falha:1")
        self.assertEqual(por[P]["missed"], 0)  # a não confirmada não entra
        self.assertEqual(set(r["dimensions"]), {"verificar"})

    def test_marca_do_gabarito_no_nivel(self):
        """E5 da 7a: o valor do nível observado leva a marca quando há `medido` provisório."""
        cat = com_medido(True)
        r = relatorio.portrait(pratica(), cat, EM)
        self.assertTrue(r["observed_level"]["answer_key_not_validated"])
        linha = next(l for l in relatorio.portrait_markdown(r, cat).splitlines() if l.startswith("**Nível observado:**"))
        self.assertIn(relatorio.NOT_VALIDATED, linha)
        r = relatorio.portrait(pratica(), com_medido(False), EM)
        self.assertFalse(r["observed_level"]["answer_key_not_validated"])
        self.assertNotIn(relatorio.NOT_VALIDATED, relatorio.portrait_markdown(r, com_medido(False)))

    def test_le_tambem_a_tabela(self):
        tabela = [{"conversation_id": "c-local-1", "day": "2026-10-05", "behavior": l["behavior"],
                   "verdict": {"true": "practiced", "false": "missed", "na": "na"}[l["verdict"]],
                   "guided": l["guided"], "clause_id": l["clause_id"], "event_ref": l["ref"]}
                  for l in pratica() if l["confirmed"]]
        a = relatorio.portrait(pratica(), com_medido(False), EM)
        b = relatorio.portrait(tabela, com_medido(False), EM)
        self.assertEqual(a["behaviors"], b["behaviors"])
        self.assertEqual(a["observed_level"], b["observed_level"])


class Gravar(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.pasta, ignore_errors=True)

    def test_grava_fora_de_git_com_lf(self):
        arq = relatorio.write("a\r\nb\n", self.pasta / "fora" / "r.md")
        self.assertEqual(arq.read_bytes(), b"a\nb\n")

    def test_recusa_dentro_de_git_com_pasta(self):
        (self.pasta / "repo" / ".git").mkdir(parents=True)
        with self.assertRaises(ValueError):
            relatorio.write("x", self.pasta / "repo" / "sub" / "r.md")
        self.assertFalse((self.pasta / "repo" / "sub").exists())

    def test_recusa_dentro_de_worktree_com_arquivo(self):
        """E3 da 7a: numa worktree, o `.git` é um arquivo."""
        (self.pasta / "wt").mkdir()
        (self.pasta / "wt" / ".git").write_bytes(b"gitdir: ../repo/.git/worktrees/wt\n")
        with self.assertRaises(ValueError):
            relatorio.write("x", self.pasta / "wt" / "r.md")

    def test_recusa_no_repositorio_do_bep(self):
        with self.assertRaises(ValueError):
            relatorio.write("x", RAIZ / "nao-grava-aqui.md")
        self.assertFalse((RAIZ / "nao-grava-aqui.md").exists())


if __name__ == "__main__":
    unittest.main()
