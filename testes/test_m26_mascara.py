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

PESSOAS = RAIZ / "platform" / "people"
FIXTURES = RAIZ / "testes" / "fixtures" / "pessoas"
sys.path.insert(0, str(PESSOAS))

import contract as contrato  # noqa: E402
import mask as mascara  # noqa: E402

NOMES = json.loads((FIXTURES / "nomes.json").read_bytes().decode("utf-8"))["nomes"]


class Nomes(unittest.TestCase):
    def test_lista_da_instalacao(self):
        m = mascara.Mask(NOMES)
        saida = m.text("o ricardo tavares aprovou, e a JOANA PRATES também; o Otávio Lins não.")
        for nome in ("ricardo", "tavares", "JOANA", "PRATES", "Otávio", "Lins"):
            self.assertNotIn(nome, saida)
        self.assertEqual(saida.count("[person-"), 3)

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
                saida = mascara.Mask().text(texto)
                self.assertIn("[person-1]", saida)
                for nome in ("Fernanda", "Rocha", "Caio", "Helena", "Martin"):
                    self.assertNotIn(nome, saida)

    def test_estavel_na_conversa(self):
        m = mascara.Mask()
        a = m.text("Falei com a Fernanda Rocha e com o Caio.")
        b = m.text("Fernanda disse que o Caio manda amanhã.")
        self.assertEqual(a, "Falei com a [person-1] e com o [person-2].")
        self.assertEqual(b, "[person-1] disse que o [person-2] manda amanhã.")

    def test_nome_achado_depois_vale_antes(self):
        linhas = contrato.convert_1_to_2(contrato.read_jsonl(FIXTURES / "conversa1-projeto.jsonl"),
                                        {"bep": "yes", "degrau": 2})
        linhas[1]["text"] = "Ana mandou o pedido."  # começo de frase: sozinho, a heurística não pegaria
        saida = mascara.mask_conversation(linhas)
        self.assertNotIn("Ana", saida[1]["text"])
        self.assertEqual(saida[1]["text"].split()[0], re.search(r"\[person-\d+\]", saida[6]["text"]).group(0))

    def test_nao_nome(self):
        saida = mascara.Mask().text("A reunião ficou para Março, na segunda.")
        self.assertIn("Março", saida)
        self.assertNotIn("[person-", saida)

    def test_lugares_comuns_de_conversa_de_negocio(self):
        """Retorno da 7a na 1b (M1, itens 2 a 4): dois-pontos, item de lista, começo de linha com duas palavras e o
        título com ponto."""
        casos = (
            ("Os aprovadores são: Carla e Bruno.", ("Carla", "Bruno"), "Os aprovadores são: [person-1] e [person-2]."),
            ("Responsável: Teodora Quintela", ("Teodora", "Quintela"), "Responsável: [person-1]"),
            ("Para: Bruno Lacerda", ("Bruno", "Lacerda"), "Para: [person-1]"),
            ("Lista:\n- Carla Mendes\n- Otávio Lins", ("Carla", "Otávio", "Lins"), "Lista:\n- [person-1]\n- [person-2]"),
            ("Carla Mendes, financeiro.", ("Carla", "Mendes"), "[person-1], financeiro."),
            ("a Dra. Teodora assinou", ("Teodora",), "a Dra. [person-1] assinou"),
            ("o fornecedor é o Sr. Teodoro", ("Teodoro",), "o fornecedor é o Sr. [person-1]"),
        )
        for texto, nomes, esperado in casos:
            with self.subTest(texto):
                saida = mascara.Mask().text(texto)
                self.assertEqual(saida, esperado)
                for nome in nomes:
                    self.assertNotIn(nome, saida)

    def test_o_nome_nao_atravessa_a_quebra_de_linha(self):
        """Rodada 2 da 7a (R2-2): a quebra de linha e a palavra de baixo ficam."""
        self.assertEqual(mascara.Mask().text("Para: Bruno Lacerda\nAssunto: fechamento"),
                         "Para: [person-1]\nAssunto: fechamento")
        self.assertEqual(mascara.Mask().text("mandei para a Carla Mendes\nRevisar o plano"),
                         "mandei para a [person-1]\nRevisar o plano")

    def test_passo_nao_e_senha(self):
        for texto in ("passo: revisar o plano", "os passos: entender e planejar"):
            with self.subTest(texto):
                self.assertEqual(mascara.Mask().text(texto), texto)

    def test_uma_palavra_no_comeco_fica(self):
        for texto in ("Revisar o relatório amanhã.", "Lista:\n- Revisar\n- Enviar"):
            with self.subTest(texto):
                self.assertEqual(mascara.Mask().text(texto), texto)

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
                self.assertEqual(mascara.Mask().text(texto), texto)

    def test_lista_de_presentes(self):
        """R5-1 da 7a: a lista separada por vírgula e "e" depois de um rótulo de ata; o primeiro item escapava."""
        for rotulo in ("Presentes", "Participantes", "Ausentes", "Attendees"):
            with self.subTest(rotulo):
                saida = mascara.Mask().text(f"{rotulo}: Eustáquio, Olegária e Teotônio")
                self.assertEqual(saida, f"{rotulo}: [person-1], [person-2] e [person-3]")

    def test_falso_positivo_conhecido(self):
        """O limite escrito da v4: a palavra com maiúscula depois de uma palavra em minúscula é nome (o sinal da v2,
        rodada 4 da 7a). O menu de um programa citado no meio da frase vira pessoa; erra para o lado seguro."""
        self.assertEqual(mascara.Mask().text("vá em Inserir e escolha o gráfico"),
                         "vá em [person-1] e escolha o gráfico")

    def test_com_sinal_e_nome(self):
        casos = (("Bruno pediu o relatório.", "[person-1] pediu o relatório."),
                 ("- Carla\n- Revisar", "- [person-1]\n- Revisar"),
                 ("ligue para Quintela amanhã", "ligue para [person-1] amanhã"),
                 ("cc Teodora Quintela", "cc [person-1]"),
                 ("a Sra. Quitéria Bastos assinou", "a Sra. [person-1] assinou"))
        for texto, esperado in casos:
            with self.subTest(texto):
                self.assertEqual(mascara.Mask().text(texto), esperado)

    def test_primeiros_nomes_so_dados(self):
        import first_names as primeiros_nomes
        self.assertGreater(len(primeiros_nomes.FIRST_NAMES), 100)
        self.assertTrue(all(n == mascara._key(n) and " " not in n for n in primeiros_nomes.FIRST_NAMES))
        fonte = (PESSOAS / "first_names.py").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^(?:import|from|def|class) ", fonte, re.M), [])
        # nada da lista é palavra que nunca é nome
        self.assertEqual(primeiros_nomes.FIRST_NAMES & (mascara.SKIP | mascara.ORGANIZATIONS), set())


class Deslocamento(unittest.TestCase):
    """Retorno da 7a na 1b (M1, item 1): a troca recortava o original nas posições da cópia sem acento."""

    def test_acento_decomposto_antes_do_nome(self):
        texto = unicodedata.normalize("NFD", "Reunião com a Fernanda Rocha amanhã")
        self.assertNotEqual(texto, unicodedata.normalize("NFC", texto))
        self.assertEqual(mascara.Mask().text(texto), "Reunião com a [person-1] amanhã")

    def test_esse_tse_antes_do_nome(self):
        self.assertEqual(mascara.Mask().text("Straße com a Fernanda Rocha amanhã"),
                         "Straße com a [person-1] amanhã")

    def test_nome_da_lista_com_acento_decomposto(self):
        texto = unicodedata.normalize("NFD", "ação: o Otávio Lins e a JOANA PRATES aprovaram")
        saida = mascara.Mask(NOMES).text(texto)
        self.assertEqual(saida, "ação: o [person-1] e a [person-2] aprovaram")


class Produtos(unittest.TestCase):
    """Retorno da 7a na 1b (M3 e o pedido da orquestradora): produto não vira [person-N]."""

    def test_produto_fica(self):
        for texto in ("exporta do Excel e sobe no Power BI pelo Python", "mandei pelo Teams e pelo Outlook",
                      "a planilha no Google Sheets e o texto no Word"):
            with self.subTest(texto):
                self.assertEqual(mascara.Mask().text(texto), texto)

    def test_nome_depois_do_produto_sai(self):
        saida = mascara.Mask().text("abri o Excel da Fernanda Rocha")
        self.assertEqual(saida, "abri o Excel da [person-1]")


class Dados(unittest.TestCase):
    def test_trocas(self):
        m = mascara.Mask()
        casos = (
            ("minha senha: Fict1cia#2026", "Fict1cia#2026", "credential"),
            ("token=abc123def456ghi789jkl0", "abc123def456ghi789jkl0", "credential"),
            ("Authorization: Bearer abcDEF123456.xyz", "abcDEF123456", "credential"),
            ("postgres://usuario:segredo123@servidor:5432/base", "segredo123", "credential"),
            ("a chave é q8Zr2LmN7pT4vW1yK9sB3xD6", "q8Zr2LmN7pT4vW1yK9sB3xD6", "credential"),
            ("-----BEGIN PRIVATE KEY-----\nMIIfakefake\n-----END PRIVATE KEY-----", "MIIfakefake", "credential"),
            ("escreva para contato.ficticio@exemplo.invalid", "contato.ficticio", "email"),
            ("CPF 123.456.789-09 e CNPJ 12.345.678/0001-90", "123.456.789-09", "document"),
            ("ligue 11 98765-4321", "98765-4321", "long_number"),
            ("conta 0012345678", "0012345678", "long_number"),
            ("cartão 4111 1111 1111 1111", "4111", "long_number"),
            (r"arquivo: C:\Users\usuario.ficticio\Desktop\x.md", "usuario.ficticio", "user_path"),
            ("/home/usuario-ficticio/projeto", "usuario-ficticio", "user_path"),
            # retorno da 7a na 1b (M1, item 5)
            ("export PGPASSWORD=hunter2x", "hunter2x", "credential"),
            ("DB_PASS=Xy7#pq", "Xy7#pq", "credential"),
            ("aws_secret_access_key = wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "wJalrXUtnFEMI", "credential"),
            ("a chave nova: wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "bPxRfiCYEXAMPLEKEY", "credential"),
            ("a senha do banco é Abc!2026", "Abc!2026", "credential"),
            ("fala com @carla.mendes no canal", "carla.mendes", "user"),
            ("o PR do @bruno-lacerda", "bruno-lacerda", "user"),
            ("git config user.name fulano.silva_acme", "fulano.silva_acme", "user"),
            (r"C:\x\.claude\projects\C--Users-fulano-silva-acme-Desktop-x\a.jsonl", "fulano-silva", "user_path"),
            ("/y/.claude/projects/-Users-fulano-silva-acme-x/a.jsonl", "fulano-silva", "user_path"),
            ("passaporte FA123456", "FA123456", "document"),
            # rodada 2 da 7a (R2-3)
            ("mysql -u root --password Abc12345", "Abc12345", "credential"),
            ("mysql -u root --password=Abc12345", "Abc12345", "credential"),
            ("mysql -u root -pAbc12345 base", "Abc12345", "credential"),
            ("db_pass=xyz789", "xyz789", "credential"),
            ("pass: abc12345", "abc12345", "credential"),
            ("whoami devolveu ACME\\fulano.silva", "fulano.silva", "user"),
        )
        for texto, cru, tipo in casos:
            with self.subTest(tipo=tipo, texto=texto[:30]):
                antes = m.counts[tipo]
                saida = m.text(texto)
                self.assertNotIn(cru, saida)
                self.assertGreater(m.counts[tipo], antes)

    def test_o_id_longo_some_sem_ser_credencial(self):
        """pessoas-2 da auditoria 0.12.2: UUID, hash e nome de arquivo ou de tabela com ano somem como `[long-id]`,
        que não é sinal de credencial na descoberta; o token com prefixo de chave ou com palavra de segredo antes
        continua `[credential]`. Valores inventados."""
        from discovery import SIGNAL_MARKS
        for texto, cru in (("sessao 3f2b8c1e-9a4d-4c7b-8e2f-1a2b3c4d5e6f aberta", "9a4d-4c7b"),
                           ("commit 9dcd57c0a1b2c3d4e5f60718293a4b5c6d7e8f90", "9dcd57c0a1b2"),
                           ("arquivo relatorio_vendas_2026_trimestre_3_final.xlsx", "relatorio_vendas"),
                           ("a tabela dim_cliente_ativo_2026_v2", "dim_cliente_ativo")):
            with self.subTest(texto=texto[:20]):
                m = mascara.Mask()
                saida = m.text(texto)
                self.assertNotIn(cru, saida)
                self.assertIn("[long-id]", saida)
                self.assertEqual((m.counts["long_id"], m.counts["credential"]), (1, 0))
                self.assertFalse([marca for marca in SIGNAL_MARKS.values() if marca in saida])
        for texto, cru in (("use ghp_Ab12Cd34Ef56Gh78Ij90Kl12", "Ab12Cd34"),
                           ("a chave é q8Zr2LmN7pT4vW1yK9sB3xD6", "q8Zr2LmN"),
                           ("token novo, guarda: Zx91Qw82Er73Ty64Ui55", "Zx91Qw82")):
            with self.subTest(texto=texto[:20]):
                m = mascara.Mask()
                saida = m.text(texto)
                self.assertNotIn(cru, saida)
                self.assertEqual((m.counts["credential"], m.counts["long_id"]), (1, 0))

    def test_o_que_fica(self):
        m = mascara.Mask()
        texto = "Reunião em 2026-11-18T10:00:00Z, às 14:30, no dia 18/11/2026; são 12 itens e 350 linhas."
        self.assertEqual(m.text(texto), texto)
        self.assertEqual(m.text("ids E0012 e tu-03 ficam"), "ids E0012 e tu-03 ficam")
        for fica in ("max_tokens: 4096 e tokens_entrada: 12",
                     "veja platform/people/catalog/person-describes-the-request/BEHAVIOR.md"):
            self.assertEqual(m.text(fica), fica)

    def test_nao_texto_volta_como_veio(self):
        m = mascara.Mask()
        for v in (None, 3, "", [1], {"a": 1}):
            self.assertEqual(m.text(v), v)


class Conversa(unittest.TestCase):
    def setUp(self):
        self.c2 = contrato.convert_1_to_2(contrato.read_jsonl(FIXTURES / "conversa1-projeto.jsonl"),
                                         {"bep": "yes", "degrau": 2})
        self.saida = mascara.mask_conversation(self.c2, NOMES)

    def test_continua_valida_e_marcada(self):
        self.assertEqual(contrato.validate_conversation(self.saida), [])
        cab = self.saida[0]["mask"]
        self.assertTrue(cab["applied"])
        self.assertEqual(cab["version"], mascara.VERSION)
        self.assertEqual(cab["types"], list(mascara.TYPES))
        self.assertTrue(all(isinstance(v, int) for v in cab["counts"].values()))
        self.assertGreaterEqual(cab["counts"]["name"], 1)
        self.assertGreaterEqual(cab["counts"]["email"], 1)

    def test_texto_trocado_e_estrutura_igual(self):
        bruto = json.dumps(self.saida, ensure_ascii=False)
        for cru in ("Ana Souza", "ana.souza", "exemplo.invalid"):
            self.assertNotIn(cru, bruto)
        for antes, depois in zip(self.c2[1:], self.saida[1:]):
            for campo in ("id", "type", "agent", "agent_id", "step", "tool_use_id", "name", "source"):
                self.assertEqual(antes.get(campo), depois.get(campo))

    def test_entrada_nao_muda(self):
        self.assertIn("Ana Souza", self.c2[6]["text"])

    def test_os_nomes_vindos_da_telemetria_e_a_referencia_ao_arquivo(self):
        """Crítica da fase 7: a ferramenta, a skill e o agente passam pela máscara (o nome comum volta igual), e o
        `fonte.uuid` que é o caminho do arquivo da telemetria (com o e-mail na pasta) vira um número por conversa."""
        email = "contato.ficticio@exemplo.invalid"
        cab = {"type": "header", "warnings": []}
        evs = [{"id": "E1", "type": "tool", "tool": f"mcp__painel-{email}__ler", "text": "x",
                "source": {"line": None, "uuid": f"{email}/2026-11-03.json:1:1"}},
               {"id": "E2", "type": "tool", "tool": "Read", "name": "relatorio-12345678901",
                "source": {"line": None, "uuid": f"{email}/2026-11-03.json:1:1"}},
               {"id": "E3", "type": "assistant_message", "agent": "assistant", "text": "ok",
                "source": {"line": 3, "uuid": "5b1d2c3e-0000-4000-8000-0000000000a1"}}]
        saida = mascara.mask_conversation([cab] + evs, NOMES)
        bruto = json.dumps(saida, ensure_ascii=False)
        self.assertNotIn(email, bruto)
        self.assertNotIn("12345678901", bruto)
        self.assertEqual((saida[2]["tool"], saida[3]["agent"]), ("Read", "assistant"))
        self.assertEqual([e["source"]["uuid"] for e in saida[1:]],
                         ["ref-1", "ref-1", "5b1d2c3e-0000-4000-8000-0000000000a1"])


class OValorCruNaoSai(unittest.TestCase):
    def test_contagem_so_numeros(self):
        m = mascara.Mask(NOMES)
        m.text("o Ricardo Tavares, senha: Fict1cia#2026, mandou para contato.ficticio@exemplo.invalid")
        self.assertEqual(set(m.counts), set(mascara.TYPES))
        self.assertTrue(all(isinstance(v, int) for v in m.counts.values()))

    def test_o_codigo_nao_grava_nem_imprime(self):
        fonte = (PESSOAS / "mask.py").read_text(encoding="utf-8")
        for proibido in ("print(", "open(", "write_text", "write_bytes", "read_text", "read_bytes", "logging"):
            self.assertNotIn(proibido, fonte, proibido)
        # o único erro é o da lista fora do formato, com texto fixo: nenhum valor entra numa mensagem
        self.assertEqual(re.findall(r"raise \w+\((f?)\"", fonte), [""])


class Conferir(unittest.TestCase):
    """Retorno da 7a na 1b (M2): a conferência depois da máscara, com uma lista fictícia de valores proibidos."""

    PROIBIDOS = {"names": ["Ana Souza", "Teodora Quintela", "Ana"], "users": ["fulano.silva_acme"],
                 "emails": ["contato.ficticio@exemplo.invalid"], "organizations": ["Empresa Ficticia"]}

    def test_limpo_da_zero(self):
        saida = mascara.mask_conversation(
            contrato.convert_1_to_2(contrato.read_jsonl(FIXTURES / "conversa1-projeto.jsonl"), {"bep": "yes", "degrau": 2}))
        self.assertEqual(mascara.check(saida, self.PROIBIDOS), 0)

    def test_o_que_sobra_conta(self):
        for texto in ("falei com ana ontem",  # minúscula: a heurística não pega, a conferência pega
                      "o arquivo relatorio_ana_souza.xlsx",  # dentro do identificador
                      "a pasta C--Users-fulano-silva-acme-Desktop",  # o usuário com outro separador
                      "o login contato-ficticio no portal",  # a parte antes da arroba
                      "a EMPRESA FICTÍCIA mandou",  # sem caixa e sem acento
                      "Ana Souza"):
            with self.subTest(texto):
                self.assertGreaterEqual(mascara.check(texto, self.PROIBIDOS), 1)

    def test_palavra_dentro_de_outra_nao_conta(self):
        self.assertEqual(mascara.check("banana e analise do plano", {"names": ["Ana"]}), 0)
        # a ligação do nome não é procurada sozinha
        self.assertEqual(mascara.check("o plano dos times", {"names": ["Ana dos Santos"]}), 0)

    def test_os_oito_casos_da_rodada_2(self):
        """Rodada 2 da 7a (R2-1): cada texto passa pela `Mascara` com a lista e depois pelo `conferir`."""
        lista = {"names": ["Carla Mendes"], "users": ["fulano.silva"], "emails": ["carla.mendes@acme.invalid"],
                 "organizations": ["acme"]}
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
                mascarado = mascara.Mask(lista["names"]).text(texto)
                n = mascara.check(mascarado, lista)
                if sobra is None:
                    self.assertNotIn("Carla", mascarado)
                    self.assertNotIn("Mendes", mascarado)
                    self.assertEqual(n, 0)
                elif sobra:
                    self.assertGreaterEqual(n, 1)
                else:
                    self.assertEqual(n, 0)

    def test_sem_a_mascara_a_conferencia_pega_a_parte(self):
        lista = {"names": ["Carla Mendes"]}
        for texto in ("Carla pediu o relatório.", "Mendes pediu o relatório.", "- Carla"):
            with self.subTest(texto):
                self.assertGreaterEqual(mascara.check(texto, lista), 1)

    def test_a_parte_tem_o_numero_do_nome_inteiro(self):
        m = mascara.Mask(["Carla Mendes", "Bruno Lacerda"])
        self.assertEqual(m.text("Carla Mendes e Bruno conversaram. Carla mandou."),
                         "[person-1] e [person-2] conversaram. [person-1] mandou.")

    def test_pega_o_que_a_heuristica_deixou(self):
        conversa = contrato.convert_1_to_2(contrato.read_jsonl(FIXTURES / "conversa1-projeto.jsonl"),
                                          {"bep": "yes", "degrau": 2})
        conversa[2]["text"] = "falei com teodora quintela sobre o fechamento"
        saida = mascara.mask_conversation(conversa)
        self.assertGreaterEqual(mascara.check(saida, self.PROIBIDOS), 1)

    def test_so_numero_e_lista_fora_do_formato_recusa_sem_valor(self):
        self.assertIsInstance(mascara.check("x", self.PROIBIDOS), int)
        for ruim in ({"names": "Ana Souza"}, {"pessoas": ["Ana Souza"]}, ["Ana Souza"], {"names": [3]}):
            with self.subTest(repr(ruim)), self.assertRaises(ValueError) as cm:
                mascara.check("x", ruim)
            self.assertNotIn("Souza", str(cm.exception))


def _cpf_valido(nove: str) -> str:
    """Um CPF inventado com os dígitos verificadores certos (o cálculo do módulo 11, aqui só para o teste)."""
    d = [int(c) for c in nove]
    for tamanho in (9, 10):
        resto = sum(d[i] * (tamanho + 1 - i) for i in range(tamanho)) * 10 % 11
        d.append(0 if resto == 10 else resto)
    return "".join(map(str, d))


class Bilingue(unittest.TestCase):
    """Máscara v8: os marcadores em inglês, os padrões portados do Command Centre (lib/pii/detect.ts, Apache 2.0) e as
    formas de apresentação e de assinatura em inglês e em português. Só valores inventados."""

    def test_os_marcadores_e_os_tipos_em_ingles(self):
        self.assertEqual(mascara.TYPES, ("credential", "long_id", "email", "user", "user_path", "document",
                                         "long_number", "name"))
        self.assertEqual(mascara.VERSION, "8")
        m = mascara.Mask()
        saida = m.text("Falei com a Fernanda Rocha; senha: Fict1cia#2026; @carla.mendes; CPF 123.456.789-09; "
                       "conta 0012345678; commit 9dcd57c0a1b2c3d4e5f60718293a4b5c6d7e8f90; contato.ficticio@exemplo.invalid")
        for marca in ("[person-1]", "[credential]", "[user]", "[document]", "[number]", "[long-id]", "[email]"):
            self.assertIn(marca, saida)
        for velha in ("[pessoa-", "[credencial]", "[usuario]", "[documento]", "[numero]", "[id-longo]"):
            self.assertNotIn(velha, saida)

    def test_cada_tipo_em_ingles_e_em_portugues(self):
        """Positivos: (texto, o valor cru que não pode sobrar, o tipo contado), nas duas línguas."""
        cpf = _cpf_valido("123456789")
        casos = (
            # credential
            ("the password for the database is Hunter22x", "Hunter22x", "credential"),
            ("a senha do banco é Abc!2026", "Abc!2026", "credential"),
            ("my password is Fict1cia#2026", "Fict1cia#2026", "credential"),
            ("api key: abcd1234efgh", "abcd1234efgh", "credential"),
            ("a chave de api: abcd1234efgh", "abcd1234efgh", "credential"),
            ("the access key is wxyz9876abcd", "wxyz9876abcd", "credential"),
            ("o token era Zx91Qw82Er", "Zx91Qw82Er", "credential"),
            ("Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.abcDEFghiJKLmnoPQ", "abcDEFghiJKL",
             "credential"),
            ("cole o eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.abcDEFghiJKLmnoPQ aqui", "eyJzdWIi", "credential"),
            ("mongodb+srv://usuario:segredo123@cluster-ficticio/db", "segredo123", "credential"),
            # long_id
            ("run 3f2b8c1e-9a4d-4c7b-8e2f-1a2b3c4d5e6f finished", "9a4d-4c7b", "long_id"),
            # email
            ("send it to contato.ficticio@exemplo.invalid", "contato.ficticio", "email"),
            # user / user_path
            ("ping @bruno-lacerda on the thread", "bruno-lacerda", "user"),
            (r"file: C:\Users\fulano.ficticio\Desktop\x.md", "fulano.ficticio", "user_path"),
            # document: CPF (com pontuação e sem, com dígitos válidos), CNPJ, RG, passaporte, SSN, NINO, nascimento
            (f"my CPF is {cpf}", cpf, "document"),
            (f"o CPF dela é {cpf}", cpf, "document"),
            ("RG 12.345.678-9 emitido em SP", "345.678", "document"),
            ("rg nº 123456789", "123456789", "document"),
            ("passport number: AB1234567", "AB1234567", "document"),
            ("passaporte nº FA123456", "FA123456", "document"),
            ("my SSN: 123-45-6789", "6789", "document"),
            ("Social Security number 123 45 6789", "6789", "document"),
            ("o SSN dele é 123-45-6789", "6789", "document"),
            ("NI number AB 12 34 56 C", "12 34 56", "document"),
            ("national insurance AB123456C", "AB123456C", "document"),
            ("DOB: 12/03/1990", "12/03/1990", "document"),
            ("date of birth 1990-03-12", "1990-03-12", "document"),
            ("data de nascimento: 12/03/1990", "12/03/1990", "document"),
            ("nascida em 12/03/1990", "12/03/1990", "document"),
            # long_number: telefone, conta, cartão, IBAN, IP
            ("call me at (555) 123-4567", "123-4567", "long_number"),
            ("UK mobile 07700 900123", "900123", "long_number"),
            ("me liga no (11) 98765-4321", "98765-4321", "long_number"),
            ("card 4111 1111 1111 1111", "4111", "long_number"),
            ("IBAN GB29 NWBK 6016 1331 9268 19", "NWBK", "long_number"),
            ("o IBAN é PT50 0002 0123 1234 5678 9015 4", "0123", "long_number"),
            ("the server is at 10.0.0.5.", "10.0.0.5", "long_number"),
            ("o IP da máquina é 192.168.0.1", "192.168.0.1", "long_number"),
        )
        for texto, cru, tipo in casos:
            with self.subTest(tipo=tipo, texto=texto[:40]):
                m = mascara.Mask()
                saida = m.text(texto)
                self.assertNotIn(cru, saida)
                self.assertGreaterEqual(m.counts[tipo], 1)

    def test_falsos_positivos_classicos_ficam(self):
        """Versões, datas, horas, hashes de commit curtos, números pequenos e seções: nada é trocado."""
        for texto in ("upgrade to version 1.2.3 and v2.10.4.1 today",
                      "atualize para a versão 3.11.2 e a 20.10.0",
                      "commit 9dcd57c fixed it",
                      "o commit a1b2c3d corrigiu",
                      "meeting at 14:30 on 2026-11-18, 18/11/2026",
                      "reunião às 09:15 de 03/12/2026",
                      "see section 4.2.1 and table 3",
                      "veja a seção 4.2.1 e a tabela 3",
                      "max_tokens: 4096 e tokens_entrada: 12",
                      "the API key is in the vault",
                      "the order 1234567 shipped",
                      "RGB 255 0 0",
                      "ISO 27001 e LGPD"):
            with self.subTest(texto):
                m = mascara.Mask()
                self.assertEqual(m.text(texto), texto)
                self.assertEqual(sum(m.counts.values()), 0)

    def test_o_cpf_sem_pontuacao_so_com_digitos_validos(self):
        """11 dígitos com verificador errado não são documento (seguem `[number]`, como antes); com verificador certo,
        são; o valor de um dígito só repetido passa na conta e é recusado."""
        cpf = _cpf_valido("987654321")
        errado = cpf[:-1] + str((int(cpf[-1]) + 1) % 10)
        for texto, tipo in ((f"pedido {cpf}", "document"), (f"pedido {errado}", "long_number"),
                            ("pedido 11111111111", "long_number")):
            with self.subTest(texto):
                m = mascara.Mask()
                self.assertNotIn(texto.split()[1], m.text(texto))
                self.assertEqual(m.counts[tipo], 1)

    def test_o_documento_conta_como_sinal_na_descoberta(self):
        from discovery import SIGNAL_MARKS
        self.assertEqual(SIGNAL_MARKS, {"credential": "[credential]", "document": "[document]", "email": "[email]"})
        for texto in ("my SSN: 123-45-6789", "DOB: 12/03/1990", "NI number AB 12 34 56 C"):
            with self.subTest(texto):
                self.assertIn(SIGNAL_MARKS["document"], mascara.Mask().text(texto))

    def test_nomes_em_ingles(self):
        casos = (
            ("my name is Quitéria and I lead sales", "my name is [person-1] and I lead sales"),
            ("Hi, I'm Jucelino.", "Hi, I'm [person-1]."),
            ("Hi Megan, can you check the file?", "Hi [person-1], can you check the file?"),
            ("Good morning Megan, can you check?", "Good morning [person-1], can you check?"),
            ("Dear Mr. Prates, thank you.", "Dear Mr. [person-1], thank you."),
            ("Please ask Ethan to review it.", "Please ask [person-1] to review it."),
            ("Owner: Megan", "Owner: [person-1]"),
            ("Reviewer: Quitéria Bastos", "Reviewer: [person-1]"),
            ("Thanks,\nQuitéria", "Thanks,\n[person-1]"),
            ("Best regards,\nJucelino Prates", "Best regards,\n[person-1]"),
            ("Sincerely,\nEdinaldo", "Sincerely,\n[person-1]"),
            ("Megan sent the report.", "[person-1] sent the report."),
        )
        for texto, esperado in casos:
            with self.subTest(texto):
                self.assertEqual(mascara.Mask().text(texto), esperado)

    def test_nomes_em_portugues_com_apresentacao_e_assinatura(self):
        casos = (
            ("meu nome é Quitéria", "meu nome é [person-1]"),
            ("Oi, me chamo Jucelino.", "Oi, me chamo [person-1]."),
            ("Bom dia Quitéria, tudo bem?", "Bom dia [person-1], tudo bem?"),
            ("Valeu,\nEdinaldo", "Valeu,\n[person-1]"),
            ("Abraços,\nEdinaldo Prates", "Abraços,\n[person-1]"),
            ("a Dona Quitéria aprovou", "a Dona [person-1] aprovou"),
        )
        for texto, esperado in casos:
            with self.subTest(texto):
                self.assertEqual(mascara.Mask().text(texto), esperado)

    def test_palavras_de_titulo_em_ingles_nao_sao_nome(self):
        for texto in ("Summary: budget approved.", "Next Steps:\n- Review the plan", "The Friday meeting moved.",
                      "Action Items:\n- Send the draft", "Introduction\nThe report covers March.",
                      "the University of Somewhere sent it", "Good job everyone!", "Tom formal, por favor."):
            with self.subTest(texto):
                self.assertEqual(mascara.Mask().text(texto), texto)

    def test_primeiros_nomes_ingleses(self):
        import first_names as primeiros_nomes
        for nome in ("megan", "ethan", "liam", "sophie", "zoe", "jennifer", "michael"):
            self.assertIn(nome, primeiros_nomes.FIRST_NAMES)
        # nomes que também são palavras comuns ficam de fora (o "Tom" do português, o "Will" do inglês)
        for palavra in ("tom", "will", "mark", "may", "grace", "max", "bill"):
            self.assertNotIn(palavra, primeiros_nomes.FIRST_NAMES)

    def test_correcao_c_o_que_vazava_agora_sai(self):
        """Revisão da camada c: segredo entre aspas com espaço, cadeia de conexão sem usuário, RG de 7 dígitos, senha
        e PIN numéricos, senha sem separador, caminhos de usuário, "nasci em", apresentação em minúsculas e
        assinaturas comuns, nas duas línguas."""
        casos = (
            ('password: "correct horse battery"', "horse", "credential"),
            ("client_secret = 'abc def ghi jk'", "def ghi", "credential"),
            ("redis://:Sup3rS3cret@cache:6379", "Sup3rS3cret", "credential"),
            ("postgres://:Sup3rS3cret@db/app", "Sup3rS3cret", "credential"),
            ("RG nº 1234567", "1234567", "document"),
            ("RG: 1234567", "1234567", "document"),
            ("my password is 123456", "123456", "credential"),
            ("a senha é 4821", "4821", "credential"),
            ("o PIN do cartão é 4821", "4821", "credential"),
            ("pwd=abc", "abc", "credential"),
            ("passcode: Xy7#pq9", "Xy7#pq9", "credential"),
            ("usa a senha Xy7#pq9z no portal", "Xy7#pq9z", "credential"),
            ("the password Xy7#pq9z works", "Xy7#pq9z", "credential"),
            (r"\\fileserver\home$\qbrask\x", "qbrask", "user_path"),
            ("~qbrask/projects", "qbrask", "user_path"),
            (r"C:\Usuários\qbrask\x", "qbrask", "user_path"),
            ("nasci em 12/04/1990", "12/04/1990", "document"),
            ("oi, meu nome é quitéria e trabalho no rh", "quitéria", "name"),
            ("hi, my name is quillon from finance", "quillon", "name"),
            ("Please review the file.\nBest wishes,\nQuillon", "Quillon", "name"),
            ("Please review.\nTalk soon,\nQuillon", "Quillon", "name"),
            ("Please review.\n-- \nQuillon", "Quillon", "name"),
            ("Revise por favor.\nUm abraço,\nQuitéria", "Quitéria", "name"),
            ("Revise.\nBeijos,\nQuitéria", "Quitéria", "name"),
            ("Revise.\nAté mais,\nQuitéria", "Quitéria", "name"),
        )
        for texto, cru, tipo in casos:
            with self.subTest(texto):
                m = mascara.Mask()
                self.assertNotIn(cru, m.text(texto))
                self.assertGreaterEqual(m.counts[tipo], 1)

    def test_correcao_c_falsos_positivos_ficam(self):
        """Revisão da camada c: frases comuns de trabalho, nas duas línguas, não viram credencial, documento, número
        nem pessoa."""
        for texto in ("The token was expired, so I refreshed it.", "O token era inválido e pedi outro.",
                      "The API key is missing from the config.", "The access key was rotated yesterday.",
                      "the secret key is required here", "The password was changed last week.",
                      "A senha era fraca demais.", "Upgrade to version 1.2.3.4 before Friday.",
                      "Atualize para a versão 10.0.0.1 hoje.", "See section 2.1.3.4 of the spec.",
                      "Veja a cláusula 3.2.1.5 do contrato.", "Release 4.18.0.2 broke the build.",
                      "Thanks!\nNow write the tests for the parser.", "Obrigado!\nAgora escreva os testes do parser.",
                      "Valeu!\nAgora gere o relatório.", "Thanks,\nPlease also check the logs.",
                      "Travis failed again on the main branch.", "Gemma 2 gives worse answers than the larger model.",
                      "Roger that, I will run it now.", "Shannon entropy of the column is high.",
                      "Mike check: is the audio on?", "Logan is a nice city.", "Ticket AB 12 34 56 C was closed.",
                      "Run ab123456c in the shell.", "Born on 2024-03-01, the project grew fast.",
                      "O projeto tem nascimento: 12/03/2020 do produto.", "my name is not on the list"):
            with self.subTest(texto):
                m = mascara.Mask()
                self.assertEqual(m.text(texto), texto)
                self.assertEqual(sum(m.counts.values()), 0)
        # sem o rótulo, o 123-45-6789 é só um número longo, não um sinal de documento
        m = mascara.Mask()
        self.assertEqual(m.text("SKU 123-45-6789 is out of stock."), "SKU [number] is out of stock.")
        self.assertEqual(m.counts["document"], 0)


class Licenca(unittest.TestCase):
    def test_a_origem_e_o_aviso(self):
        """Partes da máscara vêm do Command Centre (Apache 2.0): a nota no topo do mask.py e o NOTICE na raiz."""
        fonte = (PESSOAS / "mask.py").read_text(encoding="utf-8")
        self.assertIn("Command Centre", fonte[:800])
        self.assertIn("Apache License 2.0", fonte[:800])
        aviso = (RAIZ / "NOTICE").read_text(encoding="utf-8")
        for trecho in ("Command Centre", "Copyright 2026 Lee James", "Apache License, Version 2.0", "4(d)",
                       "mask.py"):
            self.assertIn(trecho, aviso)


class FalsosNegativosConhecidos(unittest.TestCase):
    def test_o_conjunto_escrito(self):
        casos = json.loads((FIXTURES / "falsos_negativos.json").read_bytes().decode("utf-8"))["casos"]
        self.assertGreaterEqual(sum(1 for c in casos if not c["passa"]), 5)
        for caso in casos:
            with self.subTest(caso["nome"]):
                passa = caso["nome"] not in mascara.Mask().text(caso["texto"])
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
                self.assertEqual(mascara.Mask().text(caso["texto"]), caso["texto"])
        for caso in conjunto["falsos_positivos_aceitos"]:
            with self.subTest(caso["texto"]):
                self.assertNotIn(caso["palavra"], mascara.Mask().text(caso["texto"]))

    def test_3e_r1_a_prova_do_rotulo_vale_na_conversa_inteira(self):
        """A palavra em minúscula numa mensagem tira da máscara o rótulo de outra; sem ela, mascara."""
        cab = {"schema": "conversation/2", "type": "header"}
        def conversa(*textos):
            return [cab] + [{"id": f"E{i:04d}", "type": "person_message", "text": t} for i, t in enumerate(textos, 1)]
        com_prova = mascara.mask_conversation(conversa("Compare o Fornecedor A com o B.", "Qual fornecedor é melhor?"))
        sem_prova = mascara.mask_conversation(conversa("Compare o Fornecedor A com o B.", "Qual é melhor?"))
        self.assertIn("Fornecedor A", com_prova[1]["text"])
        self.assertNotIn("Fornecedor", sem_prova[1]["text"])


if __name__ == "__main__":
    unittest.main()
