"""M26, frente 1b: o contrato `conversation/2`, o conversor `1 → 2`, o pseudônimo, o `person-consolidated/1` e as fontes
(construcao-pmo/marcos/M26/1b-escopo.md; D81, D84, D86, D98). Só dados inventados.
"""

from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path

from apoio import RAIZ

PESSOAS = RAIZ / "platform" / "people"
FIXTURES = RAIZ / "testes" / "fixtures" / "pessoas"
sys.path.insert(0, str(PESSOAS))

import catalog as catalogo  # noqa: E402
import contract as contrato  # noqa: E402
from sources import SourceRejected  # noqa: E402
from sources import file as fonte_arquivo  # noqa: E402
from sources import synthetic as sintetico  # noqa: E402

SAL = b"sal-de-teste-do-contrato"


def conversa1() -> list[dict]:
    return contrato.read_jsonl(FIXTURES / "conversa1-projeto.jsonl")


class Conversor(unittest.TestCase):
    def setUp(self):
        self.c1 = conversa1()
        self.c2 = contrato.convert_1_to_2(self.c1, {"bep": "sim", "rung": 2})

    def test_valida(self):
        self.assertEqual(contrato.validate_conversation(self.c2), [])
        self.assertEqual(self.c2[0]["schema"], "conversation/2")
        self.assertEqual(self.c2[0]["context"], {"bep": "sim", "rung": 2})
        self.assertFalse(self.c2[0]["mask"]["applied"])
        self.assertIn(self.c2[0]["language"], ("pt", "en", "outro"))
        self.assertEqual(self.c2[0]["language"], "pt")

    def test_nao_perde_evento(self):
        self.assertEqual(len(self.c2), len(self.c1))
        for e1, e2 in zip(self.c1[1:], self.c2[1:]):
            sem = {k: v for k, v in e2.items() if k != "step"}
            esperado = dict(e1, agent="assistente") if e1["agent"] == "condutor" else e1
            self.assertEqual(sem, esperado)
        self.assertEqual(self.c1, conversa1(), "a entrada não muda")

    def test_condutor_vira_assistente(self):
        agentes = {e["agent"] for e in self.c2[1:]}
        self.assertNotIn("condutor", agentes)
        self.assertEqual(agentes, {"assistente", "bep:leitor"})

    def test_etapa_de_cada_evento(self):
        etapas = {e["id"]: e["step"] for e in self.c2[1:]}
        esperado = {
            "E0001": None, "E0002": None,           # antes da primeira skill de etapa
            "E0003": 1, "E0004": 1,                 # /bep:iniciar digitado (sem evento skill)
            "E0005": 2, "E0006": 2, "E0007": 2, "E0008": 2,
            "E0009": 2,                             # a skill do subagente não muda a etapa
            "E0010": 2,
            "E0011": None, "E0012": None,           # retomar zera
            "E0013": 3, "E0014": 3, "E0015": 3,     # `sabatina` sem o prefixo
            "E0016": 3,                             # outro prefixo não conta
            "E0017": 3,
        }
        self.assertEqual(etapas, esperado)

    def test_sem_bep_nenhuma_etapa(self):
        for bep in ("nao", "desconhecido"):
            with self.subTest(bep):
                c2 = contrato.convert_1_to_2(self.c1, {"bep": bep, "rung": None})
                self.assertEqual({e["step"] for e in c2[1:]}, {None})
                self.assertEqual(contrato.validate_conversation(c2), [])

    def test_etapa_da_skill(self):
        self.assertEqual(contrato.skill_step("bep:iniciar"), 1)
        self.assertEqual(contrato.skill_step("planejar"), 3)
        self.assertEqual(contrato.skill_step("bep:sabatina"), 3)
        self.assertEqual(contrato.skill_step("bep:publicar"), 6)
        self.assertEqual(contrato.skill_step("bep:retomar"), "retomar")
        self.assertIsNone(contrato.skill_step("bep:configurar"))
        self.assertIsNone(contrato.skill_step("outro:entender"))
        self.assertIsNone(contrato.skill_step(None))

    def test_contexto_recusado(self):
        with self.assertRaises(ValueError):
            contrato.convert_1_to_2(self.c1, {"bep": "talvez"})
        with self.assertRaises(ValueError):
            contrato.convert_1_to_2(self.c1, {"bep": "sim", "rung": "2"})
        with self.assertRaises(ValueError):
            contrato.convert_1_to_2(self.c2, {"bep": "sim"})  # já é conversation/2

    def test_validar_acusa(self):
        casos = {
            "agente condutor": lambda c: c[1].update(agent="condutor"),
            "etapa fora": lambda c: c[3].update(step=7),
            "sem etapa": lambda c: c[3].pop("step"),
            "etapa no cabeçalho": lambda c: c[0]["context"].update(step=2),
            "bep fora": lambda c: c[0]["context"].update(bep="talvez"),
            "pessoa_id cru": lambda c: c[0].update(person_id="pessoa.ficticia@exemplo.invalid"),
            "superficie fora": lambda c: c[0]["key"].update(surface="desconhecida"),
            "id repetido": lambda c: c[2].update(id="E0001"),
            "anexo com nome": lambda c: c[1].update(attachments=[{"type": "documento", "count": 1, "name": "x.pdf"}]),
            "anexo com conteudo": lambda c: c[1].update(attachments=[{"type": "documento", "conteudo": "texto"}]),
            "decisao fora": lambda c: c.append(dict(c[1], id="E0099", type="decisao_permissao", decision="talvez")),
        }
        for nome, mudar in casos.items():
            with self.subTest(nome):
                c = copy.deepcopy(self.c2)
                mudar(c)
                self.assertTrue(contrato.validate_conversation(c))

    def test_anexos_e_decisao_validos(self):
        c = copy.deepcopy(self.c2)
        c[1]["attachments"] = [{"type": "planilha", "count": 2}]
        c.append({"id": "E0018", "type": "decisao_permissao", "at": None, "agent": "assistente", "agent_id": None,
                  "shown": False, "source": {"line": None, "uuid": None}, "tool": "Write",
                  "decision": "aceitou", "tool_use_id": "tu-09", "step": 3})
        self.assertEqual(contrato.validate_conversation(c), [])

    def test_mensagem_de_erro_sem_valor_cru(self):
        c = copy.deepcopy(self.c2)
        c[0]["person_id"] = "conta.ficticia.secreta"
        c[0]["consent_ref"] = "aceite com espaço e texto livre"
        erros = " ".join(contrato.validate_conversation(c))
        self.assertNotIn("conta.ficticia.secreta", erros)
        self.assertNotIn("texto livre", erros)


class Pseudonimo(unittest.TestCase):
    def test_estavel_e_muda_com_o_sal(self):
        a = contrato.person_id("Conta-Ficticia-A", SAL)
        self.assertRegex(a, r"^[0-9a-f]{64}$")
        self.assertEqual(a, contrato.person_id("  conta-ficticia-a ", SAL), "identificador canônico")
        self.assertEqual(a, contrato.person_id("conta-ficticia-a", SAL.decode("utf-8")))
        self.assertNotEqual(a, contrato.person_id("conta-ficticia-a", b"outro-sal"))
        self.assertNotEqual(a, contrato.person_id("conta-ficticia-b", SAL))
        self.assertNotIn("ficticia", a)

    def test_conversa_id(self):
        self.assertRegex(contrato.conversation_id("sessao-ficticia-0001", SAL), r"^[0-9a-f]{64}$")
        self.assertNotEqual(contrato.conversation_id("sessao-ficticia-0001", SAL),
                            contrato.person_id("sessao-ficticia-0001", SAL) + "x")

    def test_vazio_recusa_sem_o_valor(self):
        for ident, sal in (("", SAL), ("   ", SAL), ("conta-ficticia-a", b""), ("conta-ficticia-a", None)):
            with self.subTest(repr(ident)), self.assertRaises(ValueError) as cm:
                contrato.person_id(ident, sal)
            self.assertNotIn("conta-ficticia-a", str(cm.exception))


def consolidado_minimo() -> list[dict]:
    cid = contrato.conversation_id("sessao-ficticia-0001", SAL)
    pid = contrato.person_id("conta-ficticia-a", SAL)
    conversa = {"schema": "person-consolidated/1", "type": "conversa", "conversation_id": cid, "person_id": pid,
                "surface": "code", "source_type": "conversa_pronta",
                "bep_context": "sim", "rung": 2, "events": 17, "triggered_dimensions": ["descrever", "verificar"],
                "judged_at": "2026-10-05T18:00:00Z", "day": "2026-10-05", "catalog_version": "abc123def456",
                "judge_version": "sintetico-1", "judges": 4, "status": "julgada"}
    base = {"schema": "person-consolidated/1", "type": "ocorrencia", "conversation_id": cid, "person_id": pid,
            "dimension": "descrever", "step": 2, "guided": True, "confirmed": True}
    return [conversa,
            dict(base, behavior="pessoa-descreve-o-pedido", n=1, verdict="true", ref="E0006"),
            dict(base, behavior="pessoa-orienta-a-correcao", n=1, verdict="false", ref="E0012",
                 clause_id="modos-de-falha:1", guided=False),
            dict(base, behavior="pessoa-confere-antes-de-usar", dimension="verificar", n=1, verdict="na",
                 ref="E0015", na_reason="sem_gatilho")]


class Consolidado(unittest.TestCase):
    def test_minimo_passa(self):
        self.assertEqual(contrato.validate_consolidated(consolidado_minimo()), [])

    def test_recusa_texto_achado_trecho(self):
        for campo, valor in (("text", "o que a pessoa escreveu"), ("achado", "o juiz viu"),
                             ("trecho_literal", "a frase que ela disse"), ("clausula", "texto do catálogo"), ("name", "Ana"),
                             ("identificador", "conta-ficticia-a"), ("claude_session", "sessao-ficticia-0001"),
                             ("observacao", "campo novo de texto")):
            with self.subTest(campo):
                linhas = consolidado_minimo()
                linhas[1][campo] = valor
                erros = contrato.validate_consolidated(linhas)
                self.assertTrue(erros)
                self.assertNotIn(str(valor), " ".join(erros))

    def test_recusa_texto_em_campo_permitido(self):
        for linha, campo, valor in ((0, "consent_ref", "aceite com texto livre"), (0, "judge_version", "uma frase longa"),
                                    (2, "clause_id", "Pedir sem objetivo e rejeitar"), (1, "ref", "a fala dela"),
                                    (1, "behavior", "descreve-o-pedido"), (0, "person_id", "conta-ficticia-a"),
                                    (0, "day", "5 de outubro")):
            with self.subTest(campo):
                linhas = consolidado_minimo()
                linhas[linha][campo] = valor
                self.assertTrue(contrato.validate_consolidated(linhas))

    def test_os_quatro_codigos_recusam_identificador(self):
        """Retorno da 7a na 1b: nenhum dos quatro campos de código aceita o UUID de uma sessão, um nome de usuário ou
        um apelido (o que o antigo `CURTO` deixava passar)."""
        intrusos = ("0b7c2f4e-9a1d-4c3b-8e6f-2d5a7b9c1e30", "fulano.silva_acme", "conta-ficticia-a", "sessao-ficticia-0001")
        for campo in ("consent_ref", "adapter", "catalog_version", "judge_version"):
            for valor in intrusos:
                with self.subTest(campo=campo, valor=valor):
                    linhas = consolidado_minimo()
                    linhas[0][campo] = valor
                    erros = contrato.validate_consolidated(linhas)
                    self.assertTrue(erros)
                    self.assertNotIn(valor, " ".join(erros))
        c = contrato.convert_1_to_2(contrato.read_jsonl(FIXTURES / "conversa1-projeto.jsonl"), {"bep": "sim", "rung": 2})
        c[0]["consent_ref"] = intrusos[0]
        self.assertTrue(contrato.validate_conversation(c))

    def test_o_aceite_ref_e_opcional_e_so_confere_o_formato(self):
        """2026-11-25: o módulo não tem aceite. O `aceite_ref` que o consumidor mande é ignorado, mas, como os outros
        campos de código, não leva texto (acima)."""
        linhas = consolidado_minimo()
        self.assertNotIn("consent_ref", linhas[0])
        self.assertEqual(contrato.validate_consolidated(linhas), [])
        linhas[0]["consent_ref"] = None
        self.assertEqual(contrato.validate_consolidated(linhas), [])

    def test_os_formatos_aceitos(self):
        for campo, valor in (("consent_ref", "R2-2026-11-18"), ("consent_ref", "sintetico"), ("adapter", "arquivo"),
                             ("adapter", None), ("catalog_version", "0123456789ab"), ("judge_version", "pessoas-1.0"),
                             ("judge_version", "sintetico-1")):
            with self.subTest(campo=campo, valor=valor):
                linhas = consolidado_minimo()
                linhas[0][campo] = valor
                self.assertEqual(contrato.validate_consolidated(linhas), [])

    def test_a_lista_de_adaptadores_bate_com_fontes(self):
        import importlib
        nomes = set()
        for arq in sorted((PESSOAS / "sources").glob("*.py")):
            # a interface (3a) não é adaptador; a configuração e a sonda (fase 3 do framework) também não
            if arq.stem not in ("__init__", "interface", "config", "probe"):
                nomes.add(importlib.import_module(f"sources.{arq.stem}").Adapter.NAME)
        self.assertEqual(nomes, set(contrato.ADAPTERS))

    def test_regras_entre_linhas(self):
        casos = {
            "false sem clausula": lambda l: l[2].pop("clause_id"),
            "na sem motivo": lambda l: l[3].pop("na_reason"),
            "motivo fora de na": lambda l: l[1].update(na_reason="escopo"),
            "ocorrencia sem conversa": lambda l: l.pop(0),
            "pessoa diferente": lambda l: l[1].update(person_id="f" * 64),
            "repetida": lambda l: l.append(dict(l[1])),
            "judges": lambda l: l[0].update(judges=2),
            "falta campo": lambda l: l[0].pop("status"),
        }
        for nome, mudar in casos.items():
            with self.subTest(nome):
                linhas = consolidado_minimo()
                mudar(linhas)
                self.assertTrue(contrato.validate_consolidated(linhas))

    def test_jsonl_ida_e_volta(self):
        with tempfile.TemporaryDirectory() as tmp:
            arq = contrato.write_jsonl(consolidado_minimo(), Path(tmp) / "c.jsonl")
            self.assertNotIn(b"\r", arq.read_bytes())
            self.assertEqual(contrato.read_jsonl(arq), consolidado_minimo())


class Idioma(unittest.TestCase):
    def test_idiomas(self):
        self.assertEqual(contrato.detect_language(["Preciso de um resumo para a reunião, com os números do mês"]), "pt")
        self.assertEqual(contrato.detect_language(["Please make a summary of this for the team and the board"]), "en")
        self.assertEqual(contrato.detect_language(["ok"]), "outro")
        self.assertEqual(contrato.detect_language([]), "outro")


class FontePasta(unittest.TestCase):
    PASTA = FIXTURES / "arquivo"

    def test_declara_que_filtra(self):
        self.assertEqual(fonte_arquivo.Adapter.FILTERS_BY_USER, "sim")
        self.assertEqual(sintetico.Adapter.FILTERS_BY_USER, "sim")
        for a in (fonte_arquivo.Adapter, sintetico.Adapter):
            self.assertIn(a.FILTERS_BY_USER, ("sim", "nao"))

    def test_lista_so_as_identidades_da_lista(self):
        fonte = fonte_arquivo.Adapter(self.PASTA)
        sessoes = fonte.list_sessions(None, ["Conta-Ficticia-A"])
        self.assertEqual([s["session"] for s in sessoes], ["sessao-ficticia-a"])
        self.assertEqual(fonte.list_sessions(None, []), [])
        linhas = fonte.fetch_conversation("sessao-ficticia-a")
        self.assertEqual(linhas[0]["schema"], "conversation/1")
        c2 = contrato.convert_1_to_2(linhas, {"bep": "desconhecido", "rung": None,
                                             "person_id": contrato.person_id("conta-ficticia-a", SAL)})
        self.assertEqual(contrato.validate_conversation(c2), [])

    def test_nao_busca_quem_nao_foi_listado(self):
        fonte = fonte_arquivo.Adapter(self.PASTA)
        fonte.list_sessions(None, ["conta-ficticia-a"])
        with self.assertRaises(SourceRejected) as cm:
            fonte.fetch_conversation("sessao-ficticia-b")
        self.assertNotIn("ficticia-b", str(cm.exception))

    def test_janela(self):
        fonte = fonte_arquivo.Adapter(self.PASTA)
        todas = ["conta-ficticia-a", "conta-ficticia-b"]
        self.assertEqual(len(fonte.list_sessions(None, todas)), 2)
        self.assertEqual([s["session"] for s in fonte.list_sessions({"start": "2026-10-11T00:00:00Z"}, todas)],
                         ["sessao-ficticia-b"])

    def test_sem_mapa_recusa(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(SourceRejected):
            fonte_arquivo.Adapter(tmp)


class Sintetico(unittest.TestCase):
    def test_deterministico_e_valido(self):
        a = sintetico.generate(7, 5)
        self.assertEqual(a, sintetico.generate(7, 5))
        self.assertNotEqual(a, sintetico.generate(8, 5))
        self.assertEqual(contrato.validate_consolidated(a), [])
        pessoas = {l["person_id"] for l in a}
        self.assertEqual(len(pessoas), 5)
        self.assertEqual(pessoas, {contrato.person_id(sintetico.identifier(7, n), sintetico.SALT)
                                   for n in range(1, 6)})
        self.assertFalse(any("consent_ref" in l for l in a))  # o módulo não tem aceite (2026-11-25)

    def test_um_juiz(self):
        linhas = sintetico.generate(3, 2, judges=1)
        self.assertEqual({l["judges"] for l in linhas if l["type"] == "conversa"}, {1})
        with self.assertRaises(ValueError):
            sintetico.generate(3, 2, judges=2)

    def test_conduzida_pela_regra_do_catalogo(self):
        comps = {c["name"]: c for c in catalogo.load()}
        linhas = sintetico.generate(11, 8)
        conversas = {l["conversation_id"]: l for l in linhas if l["type"] == "conversa"}
        ocorrencias = [l for l in linhas if l["type"] == "ocorrencia"]
        self.assertTrue(ocorrencias)
        for o in ocorrencias:
            c = conversas[o["conversation_id"]]
            self.assertIs(o["guided"], catalogo.is_guided(comps[o["behavior"]], c["bep_context"], o["step"],
                                                              c["rung"]))
            self.assertIn(o["dimension"], c["triggered_dimensions"])
        self.assertTrue(any(o["guided"] for o in ocorrencias))
        self.assertTrue(any(not o["guided"] for o in ocorrencias))


class Desacordo(unittest.TestCase):
    """F1 da crítica do escopo da 1d: o `na` da segunda leitura que discorda (`desacordo`) é um motivo do contrato."""

    def com_motivo(self, motivo):
        linhas = sintetico.generate(2, 1)
        oc = next(l for l in linhas if l["type"] == "ocorrencia")
        oc.update(verdict="na", na_reason=motivo, clause_id=None)
        return contrato.validate_consolidated(linhas)

    def test_desacordo_passa(self):
        self.assertIn("desacordo", contrato.NA_REASONS)
        self.assertEqual(self.com_motivo("desacordo"), [])

    def test_motivo_fora_da_lista_continua_recusado(self):
        self.assertTrue(any("na_reason" in e for e in self.com_motivo("discordou")))

    def test_o_sintetico_nao_sorteia_desacordo(self):
        self.assertNotIn("desacordo", {l.get("na_reason") for l in sintetico.generate(7, 20)})


if __name__ == "__main__":
    unittest.main()
