"""M26, frente 1b: a máscara de nomes e de dados sensíveis (construcao-pmo/marcos/M26/1b-escopo.md; D85).

Só nomes e dados inventados. O juiz não lê conversa real antes de este arquivo passar.
"""

from __future__ import annotations

import json
import re
import sys
import unittest

from apoio import RAIZ

PESSOAS = RAIZ / "plataforma" / "pessoas"
FIXTURES = RAIZ / "testes" / "fixtures" / "pessoas"
sys.path.insert(0, str(PESSOAS))

import contrato  # noqa: E402
import mascara  # noqa: E402

NOMES = json.loads((FIXTURES / "nomes.json").read_bytes().decode("utf-8"))["nomes"]


class Nomes(unittest.TestCase):
    def test_lista_da_instalacao(self):
        m = mascara.Mascara(NOMES)
        saida = m.texto("o ricardo tavares aprovou, e a JOANA PRATES também; o Otávio Lins não.")
        for nome in ("ricardo", "tavares", "JOANA", "PRATES", "Otávio", "Lins"):
            self.assertNotIn(nome, saida)
        self.assertEqual(saida.count("[pessoa-"), 3)

    def test_heuristica(self):
        casos = (
            "Preciso falar com a Fernanda Rocha sobre o relatório.",
            "Mande para o Caio amanhã.",
            "Oi Helena, tudo bem?",
            "Dear Martin, please send it.",
            "Fernanda Rocha <fernanda.rocha@exemplo.invalid> pediu a versão final.",
        )
        for texto in casos:
            with self.subTest(texto):
                saida = mascara.Mascara().texto(texto)
                self.assertIn("[pessoa-1]", saida)
                for nome in ("Fernanda", "Rocha", "Caio", "Helena", "Martin"):
                    self.assertNotIn(nome, saida)

    def test_estavel_na_conversa(self):
        m = mascara.Mascara()
        a = m.texto("Falei com a Fernanda Rocha e com o Caio.")
        b = m.texto("Fernanda disse que o Caio manda amanhã.")
        self.assertEqual(a, "Falei com a [pessoa-1] e com o [pessoa-2].")
        self.assertEqual(b, "[pessoa-1] disse que o [pessoa-2] manda amanhã.")

    def test_nome_achado_depois_vale_antes(self):
        linhas = contrato.converter_1_2(contrato.ler_jsonl(FIXTURES / "conversa1-projeto.jsonl"),
                                        {"bep": "sim", "degrau": 2})
        linhas[1]["texto"] = "Ana mandou o pedido."  # começo de frase: sozinho, a heurística não pegaria
        saida = mascara.mascarar_conversa(linhas)
        self.assertNotIn("Ana", saida[1]["texto"])
        self.assertEqual(saida[1]["texto"].split()[0], re.search(r"\[pessoa-\d+\]", saida[6]["texto"]).group(0))

    def test_nao_nome(self):
        saida = mascara.Mascara().texto("A reunião ficou para Março, na segunda.")
        self.assertIn("Março", saida)
        self.assertNotIn("[pessoa-", saida)


class Dados(unittest.TestCase):
    def test_trocas(self):
        m = mascara.Mascara()
        casos = (
            ("minha senha: Fict1cia#2026", "Fict1cia#2026", "credencial"),
            ("token=abc123def456ghi789jkl0", "abc123def456ghi789jkl0", "credencial"),
            ("Authorization: Bearer abcDEF123456.xyz", "abcDEF123456", "credencial"),
            ("postgres://usuario:segredo123@servidor:5432/base", "segredo123", "credencial"),
            ("a chave é q8Zr2LmN7pT4vW1yK9sB3xD6", "q8Zr2LmN7pT4vW1yK9sB3xD6", "credencial"),
            ("-----BEGIN PRIVATE KEY-----\nMIIfakefake\n-----END PRIVATE KEY-----", "MIIfakefake", "credencial"),
            ("escreva para contato.ficticio@exemplo.invalid", "contato.ficticio", "email"),
            ("CPF 123.456.789-09 e CNPJ 12.345.678/0001-90", "123.456.789-09", "documento"),
            ("ligue 11 98765-4321", "98765-4321", "numero_longo"),
            ("conta 0012345678", "0012345678", "numero_longo"),
            ("cartão 4111 1111 1111 1111", "4111", "numero_longo"),
            (r"arquivo: C:\Users\usuario.ficticio\Desktop\x.md", "usuario.ficticio", "caminho_usuario"),
            ("/home/usuario-ficticio/projeto", "usuario-ficticio", "caminho_usuario"),
        )
        for texto, cru, tipo in casos:
            with self.subTest(tipo=tipo, texto=texto[:30]):
                antes = m.contagem[tipo]
                saida = m.texto(texto)
                self.assertNotIn(cru, saida)
                self.assertGreater(m.contagem[tipo], antes)

    def test_o_que_fica(self):
        m = mascara.Mascara()
        texto = "Reunião em 2026-11-18T10:00:00Z, às 14:30, no dia 18/11/2026; são 12 itens e 350 linhas."
        self.assertEqual(m.texto(texto), texto)
        self.assertEqual(m.texto("ids E0012 e tu-03 ficam"), "ids E0012 e tu-03 ficam")

    def test_nao_texto_volta_como_veio(self):
        m = mascara.Mascara()
        for v in (None, 3, "", [1], {"a": 1}):
            self.assertEqual(m.texto(v), v)


class Conversa(unittest.TestCase):
    def setUp(self):
        self.c2 = contrato.converter_1_2(contrato.ler_jsonl(FIXTURES / "conversa1-projeto.jsonl"),
                                         {"bep": "sim", "degrau": 2})
        self.saida = mascara.mascarar_conversa(self.c2, NOMES)

    def test_continua_valida_e_marcada(self):
        self.assertEqual(contrato.validar_conversa(self.saida), [])
        cab = self.saida[0]["mascara"]
        self.assertTrue(cab["aplicada"])
        self.assertEqual(cab["versao"], mascara.VERSAO)
        self.assertEqual(cab["tipos"], list(mascara.TIPOS))
        self.assertTrue(all(isinstance(v, int) for v in cab["contagem"].values()))
        self.assertGreaterEqual(cab["contagem"]["nome"], 1)
        self.assertGreaterEqual(cab["contagem"]["email"], 1)

    def test_texto_trocado_e_estrutura_igual(self):
        bruto = json.dumps(self.saida, ensure_ascii=False)
        for cru in ("Ana Souza", "ana.souza", "exemplo.invalid"):
            self.assertNotIn(cru, bruto)
        for antes, depois in zip(self.c2[1:], self.saida[1:]):
            for campo in ("id", "tipo", "agente", "agent_id", "etapa", "tool_use_id", "nome", "fonte"):
                self.assertEqual(antes.get(campo), depois.get(campo))

    def test_entrada_nao_muda(self):
        self.assertIn("Ana Souza", self.c2[6]["texto"])


class OValorCruNaoSai(unittest.TestCase):
    def test_contagem_so_numeros(self):
        m = mascara.Mascara(NOMES)
        m.texto("o Ricardo Tavares, senha: Fict1cia#2026, mandou para contato.ficticio@exemplo.invalid")
        self.assertEqual(set(m.contagem), set(mascara.TIPOS))
        self.assertTrue(all(isinstance(v, int) for v in m.contagem.values()))

    def test_o_codigo_nao_grava_nem_imprime(self):
        fonte = (PESSOAS / "mascara.py").read_text(encoding="utf-8")
        for proibido in ("print(", "open(", "write_text", "write_bytes", "logging", "raise "):
            self.assertNotIn(proibido, fonte, proibido)


class FalsosNegativosConhecidos(unittest.TestCase):
    def test_o_conjunto_escrito(self):
        casos = json.loads((FIXTURES / "falsos_negativos.json").read_bytes().decode("utf-8"))["casos"]
        self.assertGreaterEqual(sum(1 for c in casos if not c["passa"]), 5)
        for caso in casos:
            with self.subTest(caso["nome"]):
                passa = caso["nome"] not in mascara.Mascara().texto(caso["texto"])
                self.assertEqual(passa, caso["passa"],
                                 "a máscara mudou: atualize falsos_negativos.json (o campo `passa`)")


if __name__ == "__main__":
    unittest.main()
