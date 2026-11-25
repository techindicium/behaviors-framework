"""M26, frente 1b: a máscara de nomes e de dados sensíveis (construcao-pmo/marcos/M26/1b-escopo.md; D85).

Só nomes e dados inventados. O juiz não lê conversa real antes de este arquivo passar.
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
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

    def test_lugares_comuns_de_conversa_de_negocio(self):
        """Retorno da 7a na 1b (M1, itens 2 a 4): dois-pontos, item de lista, começo de linha com duas palavras e o
        título com ponto."""
        casos = (
            ("Os aprovadores são: Carla e Bruno.", ("Carla", "Bruno"), "Os aprovadores são: [pessoa-1] e [pessoa-2]."),
            ("Responsável: Teodora Quintela", ("Teodora", "Quintela"), "Responsável: [pessoa-1]"),
            ("Para: Bruno Lacerda", ("Bruno", "Lacerda"), "Para: [pessoa-1]"),
            ("Lista:\n- Carla Mendes\n- Otávio Lins", ("Carla", "Otávio", "Lins"), "Lista:\n- [pessoa-1]\n- [pessoa-2]"),
            ("Carla Mendes, financeiro.", ("Carla", "Mendes"), "[pessoa-1], financeiro."),
            ("a Dra. Teodora assinou", ("Teodora",), "a Dra. [pessoa-1] assinou"),
            ("o fornecedor é o Sr. Teodoro", ("Teodoro",), "o fornecedor é o Sr. [pessoa-1]"),
        )
        for texto, nomes, esperado in casos:
            with self.subTest(texto):
                saida = mascara.Mascara().texto(texto)
                self.assertEqual(saida, esperado)
                for nome in nomes:
                    self.assertNotIn(nome, saida)

    def test_o_nome_nao_atravessa_a_quebra_de_linha(self):
        """Rodada 2 da 7a (R2-2): a quebra de linha e a palavra de baixo ficam."""
        self.assertEqual(mascara.Mascara().texto("Para: Bruno Lacerda\nAssunto: fechamento"),
                         "Para: [pessoa-1]\nAssunto: fechamento")
        self.assertEqual(mascara.Mascara().texto("mandei para a Carla Mendes\nRevisar o plano"),
                         "mandei para a [pessoa-1]\nRevisar o plano")

    def test_passo_nao_e_senha(self):
        for texto in ("passo: revisar o plano", "os passos: entender e planejar"):
            with self.subTest(texto):
                self.assertEqual(mascara.Mascara().texto(texto), texto)

    def test_uma_palavra_no_comeco_fica(self):
        for texto in ("Revisar o relatório amanhã.", "Lista:\n- Revisar\n- Enviar"):
            with self.subTest(texto):
                self.assertEqual(mascara.Mascara().texto(texto), texto)

    def test_sem_sinal_nao_e_nome(self):
        """Retorno da 7a na máscara: a sequência com maiúscula só vira pessoa com um sinal (primeiro nome comum,
        título, saudação, artigo ou preposição antes, e-mail depois, lista da Instalação)."""
        for texto in ("Segue o fechamento por região: Norte 1.200, Sul 800, Leste 950.",
                      "Resumo: orçamento aprovado e contratação adiada.",
                      "Selecione os dados, Tabela Dinâmica, arraste Região para linhas e Vendas.",
                      "texto: Informamos que a entrega atrasou.",
                      "2) O mês em resumo; 3) Fechando o ano.",
                      "Envia para o grupo: Pessoal, a reunião mudou.",
                      "1) Novidades de novembro; 2) O mês em resumo; 3) Fechando o ano.",
                      "o relatório anual do Observatório do Trabalho Remoto",
                      "The Friday meeting has been rescheduled.",
                      "A Tabela de preços saiu.",
                      "cole na aba Resumo e confira",
                      "o mesmo para o Time Comercial"):
            with self.subTest(texto):
                self.assertEqual(mascara.Mascara().texto(texto), texto)

    def test_lista_de_presentes(self):
        """R5-1 da 7a: a lista separada por vírgula e "e" depois de um rótulo de ata; o primeiro item escapava."""
        for rotulo in ("Presentes", "Participantes", "Ausentes", "Attendees"):
            with self.subTest(rotulo):
                saida = mascara.Mascara().texto(f"{rotulo}: Eustáquio, Olegária e Teotônio")
                self.assertEqual(saida, f"{rotulo}: [pessoa-1], [pessoa-2] e [pessoa-3]")

    def test_falso_positivo_conhecido(self):
        """O limite escrito da v4: a palavra com maiúscula depois de uma palavra em minúscula é nome (o sinal da v2,
        rodada 4 da 7a). O menu de um programa citado no meio da frase vira pessoa; erra para o lado seguro."""
        self.assertEqual(mascara.Mascara().texto("vá em Inserir e escolha o gráfico"),
                         "vá em [pessoa-1] e escolha o gráfico")

    def test_com_sinal_e_nome(self):
        casos = (("Bruno pediu o relatório.", "[pessoa-1] pediu o relatório."),
                 ("- Carla\n- Revisar", "- [pessoa-1]\n- Revisar"),
                 ("ligue para Quintela amanhã", "ligue para [pessoa-1] amanhã"),
                 ("cc Teodora Quintela", "cc [pessoa-1]"),
                 ("a Sra. Quitéria Bastos assinou", "a Sra. [pessoa-1] assinou"))
        for texto, esperado in casos:
            with self.subTest(texto):
                self.assertEqual(mascara.Mascara().texto(texto), esperado)

    def test_primeiros_nomes_so_dados(self):
        import primeiros_nomes
        self.assertGreater(len(primeiros_nomes.PRIMEIROS_NOMES), 100)
        self.assertTrue(all(n == mascara._chave(n) and " " not in n for n in primeiros_nomes.PRIMEIROS_NOMES))
        fonte = (PESSOAS / "primeiros_nomes.py").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^(?:import|from|def|class) ", fonte, re.M), [])
        # nada da lista é palavra que nunca é nome
        self.assertEqual(primeiros_nomes.PRIMEIROS_NOMES & (mascara.PULAR | mascara.ORGANIZACAO), set())


class Deslocamento(unittest.TestCase):
    """Retorno da 7a na 1b (M1, item 1): a troca recortava o original nas posições da cópia sem acento."""

    def test_acento_decomposto_antes_do_nome(self):
        texto = unicodedata.normalize("NFD", "Reunião com a Fernanda Rocha amanhã")
        self.assertNotEqual(texto, unicodedata.normalize("NFC", texto))
        self.assertEqual(mascara.Mascara().texto(texto), "Reunião com a [pessoa-1] amanhã")

    def test_esse_tse_antes_do_nome(self):
        self.assertEqual(mascara.Mascara().texto("Straße com a Fernanda Rocha amanhã"),
                         "Straße com a [pessoa-1] amanhã")

    def test_nome_da_lista_com_acento_decomposto(self):
        texto = unicodedata.normalize("NFD", "ação: o Otávio Lins e a JOANA PRATES aprovaram")
        saida = mascara.Mascara(NOMES).texto(texto)
        self.assertEqual(saida, "ação: o [pessoa-1] e a [pessoa-2] aprovaram")


class Produtos(unittest.TestCase):
    """Retorno da 7a na 1b (M3 e o pedido da orquestradora): produto não vira [pessoa-N]."""

    def test_produto_fica(self):
        for texto in ("exporta do Excel e sobe no Power BI pelo Python", "mandei pelo Teams e pelo Outlook",
                      "a planilha no Google Sheets e o texto no Word"):
            with self.subTest(texto):
                self.assertEqual(mascara.Mascara().texto(texto), texto)

    def test_nome_depois_do_produto_sai(self):
        saida = mascara.Mascara().texto("abri o Excel da Fernanda Rocha")
        self.assertEqual(saida, "abri o Excel da [pessoa-1]")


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
            # retorno da 7a na 1b (M1, item 5)
            ("export PGPASSWORD=hunter2x", "hunter2x", "credencial"),
            ("DB_PASS=Xy7#pq", "Xy7#pq", "credencial"),
            ("aws_secret_access_key = wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "wJalrXUtnFEMI", "credencial"),
            ("a chave nova: wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "bPxRfiCYEXAMPLEKEY", "credencial"),
            ("a senha do banco é Abc!2026", "Abc!2026", "credencial"),
            ("fala com @carla.mendes no canal", "carla.mendes", "usuario"),
            ("o PR do @bruno-lacerda", "bruno-lacerda", "usuario"),
            ("git config user.name fulano.silva_acme", "fulano.silva_acme", "usuario"),
            (r"C:\x\.claude\projects\C--Users-fulano-silva-acme-Desktop-x\a.jsonl", "fulano-silva", "caminho_usuario"),
            ("/y/.claude/projects/-Users-fulano-silva-acme-x/a.jsonl", "fulano-silva", "caminho_usuario"),
            ("passaporte FA123456", "FA123456", "documento"),
            # rodada 2 da 7a (R2-3)
            ("mysql -u root --password Abc12345", "Abc12345", "credencial"),
            ("mysql -u root --password=Abc12345", "Abc12345", "credencial"),
            ("mysql -u root -pAbc12345 base", "Abc12345", "credencial"),
            ("db_pass=xyz789", "xyz789", "credencial"),
            ("pass: abc12345", "abc12345", "credencial"),
            ("whoami devolveu ACME\\fulano.silva", "fulano.silva", "usuario"),
        )
        for texto, cru, tipo in casos:
            with self.subTest(tipo=tipo, texto=texto[:30]):
                antes = m.contagem[tipo]
                saida = m.texto(texto)
                self.assertNotIn(cru, saida)
                self.assertGreater(m.contagem[tipo], antes)

    def test_o_id_longo_some_sem_ser_credencial(self):
        """pessoas-2 da auditoria 0.12.2: UUID, hash e nome de arquivo ou de tabela com ano somem como `[id-longo]`,
        que não é sinal de credencial na descoberta; o token com prefixo de chave ou com palavra de segredo antes
        continua `[credencial]`. Valores inventados."""
        from descoberta import SINAL
        for texto, cru in (("sessao 3f2b8c1e-9a4d-4c7b-8e2f-1a2b3c4d5e6f aberta", "9a4d-4c7b"),
                           ("commit 9dcd57c0a1b2c3d4e5f60718293a4b5c6d7e8f90", "9dcd57c0a1b2"),
                           ("arquivo relatorio_vendas_2026_trimestre_3_final.xlsx", "relatorio_vendas"),
                           ("a tabela dim_cliente_ativo_2026_v2", "dim_cliente_ativo")):
            with self.subTest(texto=texto[:20]):
                m = mascara.Mascara()
                saida = m.texto(texto)
                self.assertNotIn(cru, saida)
                self.assertIn("[id-longo]", saida)
                self.assertEqual((m.contagem["id_longo"], m.contagem["credencial"]), (1, 0))
                self.assertFalse([marca for marca in SINAL.values() if marca in saida])
        for texto, cru in (("use ghp_Ab12Cd34Ef56Gh78Ij90Kl12", "Ab12Cd34"),
                           ("a chave é q8Zr2LmN7pT4vW1yK9sB3xD6", "q8Zr2LmN"),
                           ("token novo, guarda: Zx91Qw82Er73Ty64Ui55", "Zx91Qw82")):
            with self.subTest(texto=texto[:20]):
                m = mascara.Mascara()
                saida = m.texto(texto)
                self.assertNotIn(cru, saida)
                self.assertEqual((m.contagem["credencial"], m.contagem["id_longo"]), (1, 0))

    def test_o_que_fica(self):
        m = mascara.Mascara()
        texto = "Reunião em 2026-11-18T10:00:00Z, às 14:30, no dia 18/11/2026; são 12 itens e 350 linhas."
        self.assertEqual(m.texto(texto), texto)
        self.assertEqual(m.texto("ids E0012 e tu-03 ficam"), "ids E0012 e tu-03 ficam")
        for fica in ("max_tokens: 4096 e tokens_entrada: 12",
                     "veja plataforma/pessoas/catalogo/pessoa-descreve-o-pedido/BEHAVIOR.md"):
            self.assertEqual(m.texto(fica), fica)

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

    def test_os_nomes_vindos_da_telemetria_e_a_referencia_ao_arquivo(self):
        """Crítica da fase 7: a ferramenta, a skill e o agente passam pela máscara (o nome comum volta igual), e o
        `fonte.uuid` que é o caminho do arquivo da telemetria (com o e-mail na pasta) vira um número por conversa."""
        email = "contato.ficticio@exemplo.invalid"
        cab = {"tipo": "cabecalho", "avisos": []}
        evs = [{"id": "E1", "tipo": "ferramenta", "ferramenta": f"mcp__painel-{email}__ler", "texto": "x",
                "fonte": {"linha": None, "uuid": f"{email}/2026-11-03.json:1:1"}},
               {"id": "E2", "tipo": "ferramenta", "ferramenta": "Read", "nome": "relatorio-12345678901",
                "fonte": {"linha": None, "uuid": f"{email}/2026-11-03.json:1:1"}},
               {"id": "E3", "tipo": "mensagem_condutor", "agente": "condutor", "texto": "ok",
                "fonte": {"linha": 3, "uuid": "5b1d2c3e-0000-4000-8000-0000000000a1"}}]
        saida = mascara.mascarar_conversa([cab] + evs, NOMES)
        bruto = json.dumps(saida, ensure_ascii=False)
        self.assertNotIn(email, bruto)
        self.assertNotIn("12345678901", bruto)
        self.assertEqual((saida[2]["ferramenta"], saida[3]["agente"]), ("Read", "condutor"))
        self.assertEqual([e["fonte"]["uuid"] for e in saida[1:]],
                         ["ref-1", "ref-1", "5b1d2c3e-0000-4000-8000-0000000000a1"])


class OValorCruNaoSai(unittest.TestCase):
    def test_contagem_so_numeros(self):
        m = mascara.Mascara(NOMES)
        m.texto("o Ricardo Tavares, senha: Fict1cia#2026, mandou para contato.ficticio@exemplo.invalid")
        self.assertEqual(set(m.contagem), set(mascara.TIPOS))
        self.assertTrue(all(isinstance(v, int) for v in m.contagem.values()))

    def test_o_codigo_nao_grava_nem_imprime(self):
        fonte = (PESSOAS / "mascara.py").read_text(encoding="utf-8")
        for proibido in ("print(", "open(", "write_text", "write_bytes", "read_text", "read_bytes", "logging"):
            self.assertNotIn(proibido, fonte, proibido)
        # o único erro é o da lista fora do formato, com texto fixo: nenhum valor entra numa mensagem
        self.assertEqual(re.findall(r"raise \w+\((f?)\"", fonte), [""])


class Conferir(unittest.TestCase):
    """Retorno da 7a na 1b (M2): a conferência depois da máscara, com uma lista fictícia de valores proibidos."""

    PROIBIDOS = {"nomes": ["Ana Souza", "Teodora Quintela", "Ana"], "usuarios": ["fulano.silva_acme"],
                 "emails": ["contato.ficticio@exemplo.invalid"], "organizacoes": ["Empresa Ficticia"]}

    def test_limpo_da_zero(self):
        saida = mascara.mascarar_conversa(
            contrato.converter_1_2(contrato.ler_jsonl(FIXTURES / "conversa1-projeto.jsonl"), {"bep": "sim", "degrau": 2}))
        self.assertEqual(mascara.conferir(saida, self.PROIBIDOS), 0)

    def test_o_que_sobra_conta(self):
        for texto in ("falei com ana ontem",  # minúscula: a heurística não pega, a conferência pega
                      "o arquivo relatorio_ana_souza.xlsx",  # dentro do identificador
                      "a pasta C--Users-fulano-silva-acme-Desktop",  # o usuário com outro separador
                      "o login contato-ficticio no portal",  # a parte antes da arroba
                      "a EMPRESA FICTÍCIA mandou",  # sem caixa e sem acento
                      "Ana Souza"):
            with self.subTest(texto):
                self.assertGreaterEqual(mascara.conferir(texto, self.PROIBIDOS), 1)

    def test_palavra_dentro_de_outra_nao_conta(self):
        self.assertEqual(mascara.conferir("banana e analise do plano", {"nomes": ["Ana"]}), 0)
        # a ligação do nome não é procurada sozinha
        self.assertEqual(mascara.conferir("o plano dos times", {"nomes": ["Ana dos Santos"]}), 0)

    def test_os_oito_casos_da_rodada_2(self):
        """Rodada 2 da 7a (R2-1): cada texto passa pela `Mascara` com a lista e depois pelo `conferir`."""
        lista = {"nomes": ["Carla Mendes"], "usuarios": ["fulano.silva"], "emails": ["carla.mendes@acme.invalid"],
                 "organizacoes": ["acme"]}
        casos = (
            ("Carla pediu o relatório.", None),  # a máscara troca a parte sozinha: não sobra nada
            ("Mendes pediu o relatório.", None),
            ("abre relatorioDaCarla.xlsx", True),  # colado num identificador: a conferência pega
            ("o login é fulanosilva", True),  # sem separador
            ("abre relatorio_carla_mendes.xlsx", True),
            ("o login é fulano.silva", True),
            ("a CARLA MENDES aprovou", False),
            ("banana e acmeia", False),  # sigla curta: só como palavra
        )
        for texto, sobra in casos:
            with self.subTest(texto):
                mascarado = mascara.Mascara(lista["nomes"]).texto(texto)
                n = mascara.conferir(mascarado, lista)
                if sobra is None:
                    self.assertNotIn("Carla", mascarado)
                    self.assertNotIn("Mendes", mascarado)
                    self.assertEqual(n, 0)
                elif sobra:
                    self.assertGreaterEqual(n, 1)
                else:
                    self.assertEqual(n, 0)

    def test_sem_a_mascara_a_conferencia_pega_a_parte(self):
        lista = {"nomes": ["Carla Mendes"]}
        for texto in ("Carla pediu o relatório.", "Mendes pediu o relatório.", "- Carla"):
            with self.subTest(texto):
                self.assertGreaterEqual(mascara.conferir(texto, lista), 1)

    def test_a_parte_tem_o_numero_do_nome_inteiro(self):
        m = mascara.Mascara(["Carla Mendes", "Bruno Lacerda"])
        self.assertEqual(m.texto("Carla Mendes e Bruno conversaram. Carla mandou."),
                         "[pessoa-1] e [pessoa-2] conversaram. [pessoa-1] mandou.")

    def test_pega_o_que_a_heuristica_deixou(self):
        conversa = contrato.converter_1_2(contrato.ler_jsonl(FIXTURES / "conversa1-projeto.jsonl"),
                                          {"bep": "sim", "degrau": 2})
        conversa[2]["texto"] = "falei com teodora quintela sobre o fechamento"
        saida = mascara.mascarar_conversa(conversa)
        self.assertGreaterEqual(mascara.conferir(saida, self.PROIBIDOS), 1)

    def test_so_numero_e_lista_fora_do_formato_recusa_sem_valor(self):
        self.assertIsInstance(mascara.conferir("x", self.PROIBIDOS), int)
        for ruim in ({"nomes": "Ana Souza"}, {"pessoas": ["Ana Souza"]}, ["Ana Souza"], {"nomes": [3]}):
            with self.subTest(repr(ruim)), self.assertRaises(ValueError) as cm:
                mascara.conferir("x", ruim)
            self.assertNotIn("Souza", str(cm.exception))


class FalsosNegativosConhecidos(unittest.TestCase):
    def test_o_conjunto_escrito(self):
        casos = json.loads((FIXTURES / "falsos_negativos.json").read_bytes().decode("utf-8"))["casos"]
        self.assertGreaterEqual(sum(1 for c in casos if not c["passa"]), 5)
        for caso in casos:
            with self.subTest(caso["nome"]):
                passa = caso["nome"] not in mascara.Mascara().texto(caso["texto"])
                self.assertEqual(passa, caso["passa"],
                                 "a máscara mudou: atualize falsos_negativos.json (o campo `passa`)")

    def test_3e_r1_os_falsos_positivos_escritos(self):
        """Regra (B), na forma estreita da 7a: dos três falsos positivos da rodada r1, o "Pedidos" e o "Cliente" deixam
        de ser pessoa; o "Fornecedor" (sem a palavra em minúscula na conversa) e o "vá em Inserir" seguem mascarados, e
        são aceitos (privacidade antes de recall)."""
        conjunto = json.loads((FIXTURES / "falsos_negativos.json").read_bytes().decode("utf-8"))
        self.assertEqual({c["palavra"] for c in conjunto["falsos_positivos_corrigidos"]}, {"Pedidos", "Cliente"})
        self.assertEqual({c["palavra"] for c in conjunto["falsos_positivos_aceitos"]}, {"Inserir", "Fornecedor", "Lote"})
        for caso in conjunto["falsos_positivos_corrigidos"]:
            with self.subTest(caso["texto"]):
                self.assertEqual(mascara.Mascara().texto(caso["texto"]), caso["texto"])
        for caso in conjunto["falsos_positivos_aceitos"]:
            with self.subTest(caso["texto"]):
                self.assertNotIn(caso["palavra"], mascara.Mascara().texto(caso["texto"]))

    def test_3e_r1_a_prova_do_rotulo_vale_na_conversa_inteira(self):
        """A palavra em minúscula numa mensagem tira da máscara o rótulo de outra; sem ela, mascara."""
        cab = {"esquema": "conversa/2", "tipo": "cabecalho"}
        def conversa(*textos):
            return [cab] + [{"id": f"E{i:04d}", "tipo": "mensagem_pessoa", "texto": t} for i, t in enumerate(textos, 1)]
        com_prova = mascara.mascarar_conversa(conversa("Compare o Fornecedor A com o B.", "Qual fornecedor é melhor?"))
        sem_prova = mascara.mascarar_conversa(conversa("Compare o Fornecedor A com o B.", "Qual é melhor?"))
        self.assertIn("Fornecedor A", com_prova[1]["texto"])
        self.assertNotIn("Fornecedor", sem_prova[1]["texto"])


if __name__ == "__main__":
    unittest.main()
