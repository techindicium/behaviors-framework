"""M26, frente 1b: o contrato `conversa/2`, o conversor `1 → 2`, o pseudônimo, o `consolidado-pessoa/1` e as fontes
(construcao-pmo/marcos/M26/1b-escopo.md; D81, D84, D86, D98). Só dados inventados.
"""

from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path

from apoio import RAIZ

PESSOAS = RAIZ / "plataforma" / "pessoas"
FIXTURES = RAIZ / "testes" / "fixtures" / "pessoas"
sys.path.insert(0, str(PESSOAS))

import catalogo  # noqa: E402
import contrato  # noqa: E402
from fontes import FonteRecusada  # noqa: E402
from fontes import arquivo as fonte_arquivo  # noqa: E402
from fontes import sintetico  # noqa: E402

SAL = b"sal-de-teste-do-contrato"


def conversa1() -> list[dict]:
    return contrato.ler_jsonl(FIXTURES / "conversa1-projeto.jsonl")


class Conversor(unittest.TestCase):
    def setUp(self):
        self.c1 = conversa1()
        self.c2 = contrato.converter_1_2(self.c1, {"bep": "sim", "degrau": 2})

    def test_valida(self):
        self.assertEqual(contrato.validar_conversa(self.c2), [])
        self.assertEqual(self.c2[0]["esquema"], "conversa/2")
        self.assertEqual(self.c2[0]["contexto"], {"bep": "sim", "degrau": 2})
        self.assertFalse(self.c2[0]["mascara"]["aplicada"])
        self.assertIn(self.c2[0]["idioma"], ("pt", "en", "outro"))
        self.assertEqual(self.c2[0]["idioma"], "pt")

    def test_nao_perde_evento(self):
        self.assertEqual(len(self.c2), len(self.c1))
        for e1, e2 in zip(self.c1[1:], self.c2[1:]):
            sem = {k: v for k, v in e2.items() if k != "etapa"}
            esperado = dict(e1, agente="assistente") if e1["agente"] == "condutor" else e1
            self.assertEqual(sem, esperado)
        self.assertEqual(self.c1, conversa1(), "a entrada não muda")

    def test_condutor_vira_assistente(self):
        agentes = {e["agente"] for e in self.c2[1:]}
        self.assertNotIn("condutor", agentes)
        self.assertEqual(agentes, {"assistente", "bep:leitor"})

    def test_etapa_de_cada_evento(self):
        etapas = {e["id"]: e["etapa"] for e in self.c2[1:]}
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
                c2 = contrato.converter_1_2(self.c1, {"bep": bep, "degrau": None})
                self.assertEqual({e["etapa"] for e in c2[1:]}, {None})
                self.assertEqual(contrato.validar_conversa(c2), [])

    def test_etapa_da_skill(self):
        self.assertEqual(contrato.etapa_da_skill("bep:iniciar"), 1)
        self.assertEqual(contrato.etapa_da_skill("planejar"), 3)
        self.assertEqual(contrato.etapa_da_skill("bep:sabatina"), 3)
        self.assertEqual(contrato.etapa_da_skill("bep:publicar"), 6)
        self.assertEqual(contrato.etapa_da_skill("bep:retomar"), "retomar")
        self.assertIsNone(contrato.etapa_da_skill("bep:configurar"))
        self.assertIsNone(contrato.etapa_da_skill("outro:entender"))
        self.assertIsNone(contrato.etapa_da_skill(None))

    def test_contexto_recusado(self):
        with self.assertRaises(ValueError):
            contrato.converter_1_2(self.c1, {"bep": "talvez"})
        with self.assertRaises(ValueError):
            contrato.converter_1_2(self.c1, {"bep": "sim", "degrau": "2"})
        with self.assertRaises(ValueError):
            contrato.converter_1_2(self.c2, {"bep": "sim"})  # já é conversa/2

    def test_validar_acusa(self):
        casos = {
            "agente condutor": lambda c: c[1].update(agente="condutor"),
            "etapa fora": lambda c: c[3].update(etapa=7),
            "sem etapa": lambda c: c[3].pop("etapa"),
            "etapa no cabeçalho": lambda c: c[0]["contexto"].update(etapa=2),
            "bep fora": lambda c: c[0]["contexto"].update(bep="talvez"),
            "pessoa_id cru": lambda c: c[0].update(pessoa_id="pessoa.ficticia@exemplo.invalid"),
            "superficie fora": lambda c: c[0]["chave"].update(superficie="desconhecida"),
            "id repetido": lambda c: c[2].update(id="E0001"),
            "anexo com nome": lambda c: c[1].update(anexos=[{"tipo": "documento", "quantos": 1, "nome": "x.pdf"}]),
            "anexo com conteudo": lambda c: c[1].update(anexos=[{"tipo": "documento", "conteudo": "texto"}]),
            "decisao fora": lambda c: c.append(dict(c[1], id="E0099", tipo="decisao_permissao", decisao="talvez")),
        }
        for nome, mudar in casos.items():
            with self.subTest(nome):
                c = copy.deepcopy(self.c2)
                mudar(c)
                self.assertTrue(contrato.validar_conversa(c))

    def test_anexos_e_decisao_validos(self):
        c = copy.deepcopy(self.c2)
        c[1]["anexos"] = [{"tipo": "planilha", "quantos": 2}]
        c.append({"id": "E0018", "tipo": "decisao_permissao", "em": None, "agente": "assistente", "agent_id": None,
                  "mostrado": False, "fonte": {"linha": None, "uuid": None}, "ferramenta": "Write",
                  "decisao": "aceitou", "tool_use_id": "tu-09", "etapa": 3})
        self.assertEqual(contrato.validar_conversa(c), [])

    def test_mensagem_de_erro_sem_valor_cru(self):
        c = copy.deepcopy(self.c2)
        c[0]["pessoa_id"] = "conta.ficticia.secreta"
        c[0]["aceite_ref"] = "aceite com espaço e texto livre"
        erros = " ".join(contrato.validar_conversa(c))
        self.assertNotIn("conta.ficticia.secreta", erros)
        self.assertNotIn("texto livre", erros)


class Pseudonimo(unittest.TestCase):
    def test_estavel_e_muda_com_o_sal(self):
        a = contrato.pessoa_id("Conta-Ficticia-A", SAL)
        self.assertRegex(a, r"^[0-9a-f]{64}$")
        self.assertEqual(a, contrato.pessoa_id("  conta-ficticia-a ", SAL), "identificador canônico")
        self.assertEqual(a, contrato.pessoa_id("conta-ficticia-a", SAL.decode("utf-8")))
        self.assertNotEqual(a, contrato.pessoa_id("conta-ficticia-a", b"outro-sal"))
        self.assertNotEqual(a, contrato.pessoa_id("conta-ficticia-b", SAL))
        self.assertNotIn("ficticia", a)

    def test_conversa_id(self):
        self.assertRegex(contrato.conversa_id("sessao-ficticia-0001", SAL), r"^[0-9a-f]{64}$")
        self.assertNotEqual(contrato.conversa_id("sessao-ficticia-0001", SAL),
                            contrato.pessoa_id("sessao-ficticia-0001", SAL) + "x")

    def test_vazio_recusa_sem_o_valor(self):
        for ident, sal in (("", SAL), ("   ", SAL), ("conta-ficticia-a", b""), ("conta-ficticia-a", None)):
            with self.subTest(repr(ident)), self.assertRaises(ValueError) as cm:
                contrato.pessoa_id(ident, sal)
            self.assertNotIn("conta-ficticia-a", str(cm.exception))


def consolidado_minimo() -> list[dict]:
    cid = contrato.conversa_id("sessao-ficticia-0001", SAL)
    pid = contrato.pessoa_id("conta-ficticia-a", SAL)
    conversa = {"esquema": "consolidado-pessoa/1", "tipo": "conversa", "conversa_id": cid, "pessoa_id": pid,
                "superficie": "code", "fonte_tipo": "conversa_pronta",
                "contexto_bep": "sim", "degrau": 2, "eventos": 17, "dimensoes_com_gatilho": ["descrever", "verificar"],
                "julgado_em": "2026-10-05T18:00:00Z", "dia": "2026-10-05", "versao_catalogo": "abc123def456",
                "versao_juiz": "sintetico-1", "juizes": 4, "estado": "julgada"}
    base = {"esquema": "consolidado-pessoa/1", "tipo": "ocorrencia", "conversa_id": cid, "pessoa_id": pid,
            "dimensao": "descrever", "etapa": 2, "conduzida": True, "confirmada": True}
    return [conversa,
            dict(base, behavior="pessoa-descreve-o-pedido", n=1, veredito="true", ref="E0006"),
            dict(base, behavior="pessoa-orienta-a-correcao", n=1, veredito="false", ref="E0012",
                 clausula_id="modos-de-falha:1", conduzida=False),
            dict(base, behavior="pessoa-confere-antes-de-usar", dimensao="verificar", n=1, veredito="na",
                 ref="E0015", motivo_na="sem_gatilho")]


class Consolidado(unittest.TestCase):
    def test_minimo_passa(self):
        self.assertEqual(contrato.validar_consolidado(consolidado_minimo()), [])

    def test_recusa_texto_achado_trecho(self):
        for campo, valor in (("texto", "o que a pessoa escreveu"), ("achado", "o juiz viu"),
                             ("trecho_literal", "a frase que ela disse"), ("clausula", "texto do catálogo"), ("nome", "Ana"),
                             ("identificador", "conta-ficticia-a"), ("sessao_claude", "sessao-ficticia-0001"),
                             ("observacao", "campo novo de texto")):
            with self.subTest(campo):
                linhas = consolidado_minimo()
                linhas[1][campo] = valor
                erros = contrato.validar_consolidado(linhas)
                self.assertTrue(erros)
                self.assertNotIn(str(valor), " ".join(erros))

    def test_recusa_texto_em_campo_permitido(self):
        for linha, campo, valor in ((0, "aceite_ref", "aceite com texto livre"), (0, "versao_juiz", "uma frase longa"),
                                    (2, "clausula_id", "Pedir sem objetivo e rejeitar"), (1, "ref", "a fala dela"),
                                    (1, "behavior", "descreve-o-pedido"), (0, "pessoa_id", "conta-ficticia-a"),
                                    (0, "dia", "5 de outubro")):
            with self.subTest(campo):
                linhas = consolidado_minimo()
                linhas[linha][campo] = valor
                self.assertTrue(contrato.validar_consolidado(linhas))

    def test_os_quatro_codigos_recusam_identificador(self):
        """Retorno da 7a na 1b: nenhum dos quatro campos de código aceita o UUID de uma sessão, um nome de usuário ou
        um apelido (o que o antigo `CURTO` deixava passar)."""
        intrusos = ("0b7c2f4e-9a1d-4c3b-8e6f-2d5a7b9c1e30", "fulano.silva_acme", "conta-ficticia-a", "sessao-ficticia-0001")
        for campo in ("aceite_ref", "adaptador", "versao_catalogo", "versao_juiz"):
            for valor in intrusos:
                with self.subTest(campo=campo, valor=valor):
                    linhas = consolidado_minimo()
                    linhas[0][campo] = valor
                    erros = contrato.validar_consolidado(linhas)
                    self.assertTrue(erros)
                    self.assertNotIn(valor, " ".join(erros))
        c = contrato.converter_1_2(contrato.ler_jsonl(FIXTURES / "conversa1-projeto.jsonl"), {"bep": "sim", "degrau": 2})
        c[0]["aceite_ref"] = intrusos[0]
        self.assertTrue(contrato.validar_conversa(c))

    def test_o_aceite_ref_e_opcional_e_so_confere_o_formato(self):
        """2026-11-25: o módulo não tem aceite. O `aceite_ref` que o consumidor mande é ignorado, mas, como os outros
        campos de código, não leva texto (acima)."""
        linhas = consolidado_minimo()
        self.assertNotIn("aceite_ref", linhas[0])
        self.assertEqual(contrato.validar_consolidado(linhas), [])
        linhas[0]["aceite_ref"] = None
        self.assertEqual(contrato.validar_consolidado(linhas), [])

    def test_os_formatos_aceitos(self):
        for campo, valor in (("aceite_ref", "R2-2026-11-18"), ("aceite_ref", "sintetico"), ("adaptador", "arquivo"),
                             ("adaptador", None), ("versao_catalogo", "0123456789ab"), ("versao_juiz", "pessoas-1.0"),
                             ("versao_juiz", "sintetico-1")):
            with self.subTest(campo=campo, valor=valor):
                linhas = consolidado_minimo()
                linhas[0][campo] = valor
                self.assertEqual(contrato.validar_consolidado(linhas), [])

    def test_a_lista_de_adaptadores_bate_com_fontes(self):
        import importlib
        nomes = set()
        for arq in sorted((PESSOAS / "fontes").glob("*.py")):
            # a interface (3a) não é adaptador; a configuração e a sonda (fase 3 do framework) também não
            if arq.stem not in ("__init__", "interface", "configuracao", "sonda"):
                nomes.add(importlib.import_module(f"fontes.{arq.stem}").Adaptador.NOME)
        self.assertEqual(nomes, set(contrato.ADAPTADORES))

    def test_regras_entre_linhas(self):
        casos = {
            "false sem clausula": lambda l: l[2].pop("clausula_id"),
            "na sem motivo": lambda l: l[3].pop("motivo_na"),
            "motivo fora de na": lambda l: l[1].update(motivo_na="escopo"),
            "ocorrencia sem conversa": lambda l: l.pop(0),
            "pessoa diferente": lambda l: l[1].update(pessoa_id="f" * 64),
            "repetida": lambda l: l.append(dict(l[1])),
            "juizes": lambda l: l[0].update(juizes=2),
            "falta campo": lambda l: l[0].pop("estado"),
        }
        for nome, mudar in casos.items():
            with self.subTest(nome):
                linhas = consolidado_minimo()
                mudar(linhas)
                self.assertTrue(contrato.validar_consolidado(linhas))

    def test_jsonl_ida_e_volta(self):
        with tempfile.TemporaryDirectory() as tmp:
            arq = contrato.gravar_jsonl(consolidado_minimo(), Path(tmp) / "c.jsonl")
            self.assertNotIn(b"\r", arq.read_bytes())
            self.assertEqual(contrato.ler_jsonl(arq), consolidado_minimo())


class Idioma(unittest.TestCase):
    def test_idiomas(self):
        self.assertEqual(contrato.detectar_idioma(["Preciso de um resumo para a reunião, com os números do mês"]), "pt")
        self.assertEqual(contrato.detectar_idioma(["Please make a summary of this for the team and the board"]), "en")
        self.assertEqual(contrato.detectar_idioma(["ok"]), "outro")
        self.assertEqual(contrato.detectar_idioma([]), "outro")


class FontePasta(unittest.TestCase):
    PASTA = FIXTURES / "arquivo"

    def test_declara_que_filtra(self):
        self.assertEqual(fonte_arquivo.Adaptador.FILTRA_POR_USUARIO, "sim")
        self.assertEqual(sintetico.Adaptador.FILTRA_POR_USUARIO, "sim")
        for a in (fonte_arquivo.Adaptador, sintetico.Adaptador):
            self.assertIn(a.FILTRA_POR_USUARIO, ("sim", "nao"))

    def test_lista_so_as_identidades_da_lista(self):
        fonte = fonte_arquivo.Adaptador(self.PASTA)
        sessoes = fonte.listar_sessoes(None, ["Conta-Ficticia-A"])
        self.assertEqual([s["sessao"] for s in sessoes], ["sessao-ficticia-a"])
        self.assertEqual(fonte.listar_sessoes(None, []), [])
        linhas = fonte.buscar_conversa("sessao-ficticia-a")
        self.assertEqual(linhas[0]["esquema"], "conversa/1")
        c2 = contrato.converter_1_2(linhas, {"bep": "desconhecido", "degrau": None,
                                             "pessoa_id": contrato.pessoa_id("conta-ficticia-a", SAL)})
        self.assertEqual(contrato.validar_conversa(c2), [])

    def test_nao_busca_quem_nao_foi_listado(self):
        fonte = fonte_arquivo.Adaptador(self.PASTA)
        fonte.listar_sessoes(None, ["conta-ficticia-a"])
        with self.assertRaises(FonteRecusada) as cm:
            fonte.buscar_conversa("sessao-ficticia-b")
        self.assertNotIn("ficticia-b", str(cm.exception))

    def test_janela(self):
        fonte = fonte_arquivo.Adaptador(self.PASTA)
        todas = ["conta-ficticia-a", "conta-ficticia-b"]
        self.assertEqual(len(fonte.listar_sessoes(None, todas)), 2)
        self.assertEqual([s["sessao"] for s in fonte.listar_sessoes({"inicio": "2026-10-11T00:00:00Z"}, todas)],
                         ["sessao-ficticia-b"])

    def test_sem_mapa_recusa(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(FonteRecusada):
            fonte_arquivo.Adaptador(tmp)


class Sintetico(unittest.TestCase):
    def test_deterministico_e_valido(self):
        a = sintetico.gerar(7, 5)
        self.assertEqual(a, sintetico.gerar(7, 5))
        self.assertNotEqual(a, sintetico.gerar(8, 5))
        self.assertEqual(contrato.validar_consolidado(a), [])
        pessoas = {l["pessoa_id"] for l in a}
        self.assertEqual(len(pessoas), 5)
        self.assertEqual(pessoas, {contrato.pessoa_id(sintetico.identificador(7, n), sintetico.SAL)
                                   for n in range(1, 6)})
        self.assertFalse(any("aceite_ref" in l for l in a))  # o módulo não tem aceite (2026-11-25)

    def test_um_juiz(self):
        linhas = sintetico.gerar(3, 2, juizes=1)
        self.assertEqual({l["juizes"] for l in linhas if l["tipo"] == "conversa"}, {1})
        with self.assertRaises(ValueError):
            sintetico.gerar(3, 2, juizes=2)

    def test_conduzida_pela_regra_do_catalogo(self):
        comps = {c["name"]: c for c in catalogo.carregar()}
        linhas = sintetico.gerar(11, 8)
        conversas = {l["conversa_id"]: l for l in linhas if l["tipo"] == "conversa"}
        ocorrencias = [l for l in linhas if l["tipo"] == "ocorrencia"]
        self.assertTrue(ocorrencias)
        for o in ocorrencias:
            c = conversas[o["conversa_id"]]
            self.assertIs(o["conduzida"], catalogo.conduzida(comps[o["behavior"]], c["contexto_bep"], o["etapa"],
                                                              c["degrau"]))
            self.assertIn(o["dimensao"], c["dimensoes_com_gatilho"])
        self.assertTrue(any(o["conduzida"] for o in ocorrencias))
        self.assertTrue(any(not o["conduzida"] for o in ocorrencias))


class Desacordo(unittest.TestCase):
    """F1 da crítica do escopo da 1d: o `na` da segunda leitura que discorda (`desacordo`) é um motivo do contrato."""

    def com_motivo(self, motivo):
        linhas = sintetico.gerar(2, 1)
        oc = next(l for l in linhas if l["tipo"] == "ocorrencia")
        oc.update(veredito="na", motivo_na=motivo, clausula_id=None)
        return contrato.validar_consolidado(linhas)

    def test_desacordo_passa(self):
        self.assertIn("desacordo", contrato.MOTIVOS_NA)
        self.assertEqual(self.com_motivo("desacordo"), [])

    def test_motivo_fora_da_lista_continua_recusado(self):
        self.assertTrue(any("motivo_na" in e for e in self.com_motivo("discordou")))

    def test_o_sintetico_nao_sorteia_desacordo(self):
        self.assertNotIn("desacordo", {l.get("motivo_na") for l in sintetico.gerar(7, 20)})


if __name__ == "__main__":
    unittest.main()
