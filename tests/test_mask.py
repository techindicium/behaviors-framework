"""M26, front 1b: the mask of names and sensitive data (construcao-pmo/marcos/M26/1b-escopo.md; D85).

Made-up names and data only. The judge does not read a real conversation before this file passes.
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import FIXTURES, PEOPLE, ROOT

sys.path.insert(0, str(PEOPLE))

import contract  # noqa: E402
import mask  # noqa: E402

NAMES = json.loads((FIXTURES / "names.json").read_bytes().decode("utf-8"))["names"]


class Names(unittest.TestCase):
    def test_installation_list(self):
        m = mask.Mask(NAMES)
        out = m.text("o ricardo tavares aprovou, e a JOANA PRATES também; o Otávio Lins não.")
        for name in ("ricardo", "tavares", "JOANA", "PRATES", "Otávio", "Lins"):
            self.assertNotIn(name, out)
        self.assertEqual(out.count("[person-"), 3)

    def test_heuristic(self):
        cases = (
            "Preciso falar com a Fernanda Rocha sobre o relatório.",
            "Mande para o Caio amanhã.",
            "Oi Helena, tudo bem?",
            "Dear Martin, please send it.",
            "Fernanda Rocha <fernanda.rocha@exemplo.invalid> pediu a versão final.",
        )
        for text in cases:
            with self.subTest(text):
                out = mask.Mask().text(text)
                self.assertIn("[person-1]", out)
                for name in ("Fernanda", "Rocha", "Caio", "Helena", "Martin"):
                    self.assertNotIn(name, out)

    def test_stable_across_the_conversation(self):
        m = mask.Mask()
        a = m.text("Falei com a Fernanda Rocha e com o Caio.")
        b = m.text("Fernanda disse que o Caio manda amanhã.")
        self.assertEqual(a, "Falei com a [person-1] e com o [person-2].")
        self.assertEqual(b, "[person-1] disse que o [person-2] manda amanhã.")

    def test_name_found_later_applies_earlier(self):
        lines = contract.convert_1_to_2(contract.read_jsonl(FIXTURES / "conversation-with-project.jsonl"))
        lines[1]["text"] = "Ana mandou o pedido."  # start of a sentence: alone, the heuristic would not catch it
        out = mask.mask_conversation(lines)
        self.assertNotIn("Ana", out[1]["text"])
        self.assertEqual(out[1]["text"].split()[0], re.search(r"\[person-\d+\]", out[6]["text"]).group(0))

    def test_not_a_name(self):
        out = mask.Mask().text("A reunião ficou para Março, na segunda.")
        self.assertIn("Março", out)
        self.assertNotIn("[person-", out)

    def test_common_places_in_business_conversation(self):
        """7a feedback on 1b (M1, items 2 to 4): colon, list item, start of line with two words and the title with a
        period."""
        cases = (
            ("Os aprovadores são: Carla e Bruno.", ("Carla", "Bruno"), "Os aprovadores são: [person-1] e [person-2]."),
            ("Responsável: Teodora Quintela", ("Teodora", "Quintela"), "Responsável: [person-1]"),
            ("Para: Bruno Lacerda", ("Bruno", "Lacerda"), "Para: [person-1]"),
            ("Lista:\n- Carla Mendes\n- Otávio Lins", ("Carla", "Otávio", "Lins"), "Lista:\n- [person-1]\n- [person-2]"),
            ("Carla Mendes, financeiro.", ("Carla", "Mendes"), "[person-1], financeiro."),
            ("a Dra. Teodora assinou", ("Teodora",), "a Dra. [person-1] assinou"),
            ("o fornecedor é o Sr. Teodoro", ("Teodoro",), "o fornecedor é o Sr. [person-1]"),
        )
        for text, names, expected in cases:
            with self.subTest(text):
                out = mask.Mask().text(text)
                self.assertEqual(out, expected)
                for name in names:
                    self.assertNotIn(name, out)

    def test_the_name_does_not_cross_the_line_break(self):
        """7a round 2 (R2-2): the line break and the word below stay."""
        self.assertEqual(mask.Mask().text("Para: Bruno Lacerda\nAssunto: fechamento"),
                         "Para: [person-1]\nAssunto: fechamento")
        self.assertEqual(mask.Mask().text("mandei para a Carla Mendes\nRevisar o plano"),
                         "mandei para a [person-1]\nRevisar o plano")

    def test_step_is_not_a_password(self):
        for text in ("passo: revisar o plano", "os passos: entender e planejar"):
            with self.subTest(text):
                self.assertEqual(mask.Mask().text(text), text)

    def test_one_word_at_the_start_stays(self):
        for text in ("Revisar o relatório amanhã.", "Lista:\n- Revisar\n- Enviar"):
            with self.subTest(text):
                self.assertEqual(mask.Mask().text(text), text)

    def test_without_a_signal_it_is_not_a_name(self):
        """7a feedback on the mask: a capitalized sequence only becomes a person with a signal (common first name,
        title, greeting, article or preposition before, e-mail after, Installation list)."""
        for text in ("Segue o fechamento por região: Norte 1.200, Sul 800, Leste 950.",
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
            with self.subTest(text):
                self.assertEqual(mask.Mask().text(text), text)

    def test_attendee_list(self):
        """7a R5-1: the list separated by commas and "e" after a minutes label; the first item used to escape."""
        for label in ("Presentes", "Participantes", "Ausentes", "Attendees"):
            with self.subTest(label):
                out = mask.Mask().text(f"{label}: Eustáquio, Olegária e Teotônio")
                self.assertEqual(out, f"{label}: [person-1], [person-2] e [person-3]")

    def test_known_false_positive(self):
        """The written limit of v4: a capitalized word after a lowercase word is a name (the v2 signal, 7a round 4).
        A program menu cited mid-sentence becomes a person; it errs on the safe side."""
        self.assertEqual(mask.Mask().text("vá em Inserir e escolha o gráfico"),
                         "vá em [person-1] e escolha o gráfico")

    def test_with_a_signal_it_is_a_name(self):
        cases = (("Bruno pediu o relatório.", "[person-1] pediu o relatório."),
                 ("- Carla\n- Revisar", "- [person-1]\n- Revisar"),
                 ("ligue para Quintela amanhã", "ligue para [person-1] amanhã"),
                 ("cc Teodora Quintela", "cc [person-1]"),
                 ("a Sra. Quitéria Bastos assinou", "a Sra. [person-1] assinou"))
        for text, expected in cases:
            with self.subTest(text):
                self.assertEqual(mask.Mask().text(text), expected)

    def test_first_names_data_only(self):
        import first_names
        self.assertGreater(len(first_names.FIRST_NAMES), 100)
        self.assertTrue(all(n == mask._key(n) and " " not in n for n in first_names.FIRST_NAMES))
        source = (PEOPLE / "first_names.py").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^(?:import|from|def|class) ", source, re.M), [])
        # nothing in the list is a word that is never a name
        self.assertEqual(first_names.FIRST_NAMES & (mask.SKIP | mask.ORGANIZATIONS), set())


class Offset(unittest.TestCase):
    """7a feedback on 1b (M1, item 1): the replacement cut the original at the positions of the unaccented copy."""

    def test_decomposed_accent_before_the_name(self):
        text = unicodedata.normalize("NFD", "Reunião com a Fernanda Rocha amanhã")
        self.assertNotEqual(text, unicodedata.normalize("NFC", text))
        self.assertEqual(mask.Mask().text(text), "Reunião com a [person-1] amanhã")

    def test_sharp_s_before_the_name(self):
        self.assertEqual(mask.Mask().text("Straße com a Fernanda Rocha amanhã"),
                         "Straße com a [person-1] amanhã")

    def test_list_name_with_decomposed_accent(self):
        text = unicodedata.normalize("NFD", "ação: o Otávio Lins e a JOANA PRATES aprovaram")
        out = mask.Mask(NAMES).text(text)
        self.assertEqual(out, "ação: o [person-1] e a [person-2] aprovaram")


class Products(unittest.TestCase):
    """7a feedback on 1b (M3 and the orchestrator's request): a product does not become [person-N]."""

    def test_product_stays(self):
        for text in ("exporta do Excel e sobe no Power BI pelo Python", "mandei pelo Teams e pelo Outlook",
                     "a planilha no Google Sheets e o texto no Word"):
            with self.subTest(text):
                self.assertEqual(mask.Mask().text(text), text)

    def test_name_after_the_product_is_removed(self):
        out = mask.Mask().text("abri o Excel da Fernanda Rocha")
        self.assertEqual(out, "abri o Excel da [person-1]")


class Data(unittest.TestCase):
    def test_replacements(self):
        m = mask.Mask()
        cases = (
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
            ("cartão 4111 1111 1111 1111", "4111", "document"),  # issuer prefix and Luhn: a card
            (r"arquivo: C:\Users\usuario.ficticio\Desktop\x.md", "usuario.ficticio", "user_path"),
            ("/home/usuario-ficticio/projeto", "usuario-ficticio", "user_path"),
            # 7a feedback on 1b (M1, item 5)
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
            # 7a round 2 (R2-3)
            ("mysql -u root --password Abc12345", "Abc12345", "credential"),
            ("mysql -u root --password=Abc12345", "Abc12345", "credential"),
            ("mysql -u root -pAbc12345 base", "Abc12345", "credential"),
            ("db_pass=xyz789", "xyz789", "credential"),
            ("pass: abc12345", "abc12345", "credential"),
            ("whoami devolveu ACME\\fulano.silva", "fulano.silva", "user"),
        )
        for text, raw, kind in cases:
            with self.subTest(kind=kind, text=text[:30]):
                before = m.counts[kind]
                out = m.text(text)
                self.assertNotIn(raw, out)
                self.assertGreater(m.counts[kind], before)

    def test_the_long_id_goes_away_without_being_a_credential(self):
        """pessoas-2 of audit 0.12.2: UUID, hash and a file or table name with a year go away as `[long-id]`, which
        is not a credential signal in discovery; the token with a key prefix or with a secret word before it is still
        `[credential]`. Made-up values."""
        from discovery import SIGNAL_MARKS
        for text, raw in (("sessao 3f2b8c1e-9a4d-4c7b-8e2f-1a2b3c4d5e6f aberta", "9a4d-4c7b"),
                          ("commit 9dcd57c0a1b2c3d4e5f60718293a4b5c6d7e8f90", "9dcd57c0a1b2"),
                          ("arquivo relatorio_vendas_2026_trimestre_3_final.xlsx", "relatorio_vendas"),
                          ("a tabela dim_cliente_ativo_2026_v2", "dim_cliente_ativo")):
            with self.subTest(text=text[:20]):
                m = mask.Mask()
                out = m.text(text)
                self.assertNotIn(raw, out)
                self.assertIn("[long-id]", out)
                self.assertEqual((m.counts["long_id"], m.counts["credential"]), (1, 0))
                self.assertFalse([mark for mark in SIGNAL_MARKS.values() if mark in out])
        for text, raw in (("use ghp_Ab12Cd34Ef56Gh78Ij90Kl12", "Ab12Cd34"),
                          ("a chave é q8Zr2LmN7pT4vW1yK9sB3xD6", "q8Zr2LmN"),
                          ("token novo, guarda: Zx91Qw82Er73Ty64Ui55", "Zx91Qw82")):
            with self.subTest(text=text[:20]):
                m = mask.Mask()
                out = m.text(text)
                self.assertNotIn(raw, out)
                self.assertEqual((m.counts["credential"], m.counts["long_id"]), (1, 0))

    def test_what_stays(self):
        m = mask.Mask()
        text = "Reunião em 2026-11-18T10:00:00Z, às 14:30, no dia 18/11/2026; são 12 itens e 350 linhas."
        self.assertEqual(m.text(text), text)
        self.assertEqual(m.text("ids E0012 e tu-03 ficam"), "ids E0012 e tu-03 ficam")
        for stays in ("max_tokens: 4096 e tokens_entrada: 12",
                      "veja platform/people/catalog/person-describes-the-request/BEHAVIOR.md"):
            self.assertEqual(m.text(stays), stays)

    def test_non_text_comes_back_as_it_came(self):
        m = mask.Mask()
        for v in (None, 3, "", [1], {"a": 1}):
            self.assertEqual(m.text(v), v)


class Conversation(unittest.TestCase):
    def setUp(self):
        self.c2 = contract.convert_1_to_2(contract.read_jsonl(FIXTURES / "conversation-with-project.jsonl"))
        self.out = mask.mask_conversation(self.c2, NAMES)

    def test_still_valid_and_marked(self):
        self.assertEqual(contract.validate_conversation(self.out), [])
        header = self.out[0]["mask"]
        self.assertTrue(header["applied"])
        self.assertEqual(header["version"], mask.VERSION)
        self.assertEqual(header["types"], list(mask.TYPES))
        self.assertTrue(all(isinstance(v, int) for v in header["counts"].values()))
        self.assertGreaterEqual(header["counts"]["name"], 1)
        self.assertGreaterEqual(header["counts"]["email"], 1)

    def test_text_replaced_and_structure_unchanged(self):
        dumped = json.dumps(self.out, ensure_ascii=False)
        for raw in ("Ana Souza", "ana.souza", "exemplo.invalid"):
            self.assertNotIn(raw, dumped)
        for before, after in zip(self.c2[1:], self.out[1:]):
            for field in ("id", "type", "agent", "agent_id", "tool_use_id", "name", "source"):
                self.assertEqual(before.get(field), after.get(field))

    def test_input_does_not_change(self):
        self.assertIn("Ana Souza", self.c2[6]["text"])

    def test_names_from_telemetry_and_the_file_reference(self):
        """Phase 7 critique: the tool, the skill and the agent go through the mask (a common name comes back the
        same), and the `source.uuid` that is the telemetry file path (with the e-mail in the folder) becomes a number
        per conversation."""
        email = "contato.ficticio@exemplo.invalid"
        header = {"type": "header", "warnings": []}
        evs = [{"id": "E1", "type": "tool", "tool": f"mcp__painel-{email}__ler", "text": "x",
                "source": {"line": None, "uuid": f"{email}/2026-11-03.json:1:1"}},
               {"id": "E2", "type": "tool", "tool": "Read", "name": "relatorio-12345678901",
                "source": {"line": None, "uuid": f"{email}/2026-11-03.json:1:1"}},
               {"id": "E3", "type": "assistant_message", "agent": "assistant", "text": "ok",
                "source": {"line": 3, "uuid": "5b1d2c3e-0000-4000-8000-0000000000a1"}}]
        out = mask.mask_conversation([header] + evs, NAMES)
        dumped = json.dumps(out, ensure_ascii=False)
        self.assertNotIn(email, dumped)
        self.assertNotIn("12345678901", dumped)
        self.assertEqual((out[2]["tool"], out[3]["agent"]), ("Read", "assistant"))
        self.assertEqual([e["source"]["uuid"] for e in out[1:]],
                         ["ref-1", "ref-1", "5b1d2c3e-0000-4000-8000-0000000000a1"])


class TheRawValueDoesNotLeave(unittest.TestCase):
    def test_counts_only_numbers(self):
        m = mask.Mask(NAMES)
        m.text("o Ricardo Tavares, senha: Fict1cia#2026, mandou para contato.ficticio@exemplo.invalid")
        self.assertEqual(set(m.counts), set(mask.TYPES))
        self.assertTrue(all(isinstance(v, int) for v in m.counts.values()))

    def test_the_code_neither_writes_nor_prints(self):
        source = (PEOPLE / "mask.py").read_text(encoding="utf-8")
        for forbidden in ("print(", "open(", "write_text", "write_bytes", "read_text", "read_bytes", "logging"):
            self.assertNotIn(forbidden, source, forbidden)
        # the only error is the one for a list out of format, with fixed text: no value enters a message
        self.assertEqual(re.findall(r"raise \w+\((f?)\"", source), [""])


class Check(unittest.TestCase):
    """7a feedback on 1b (M2): the check after the mask, with a fictitious list of forbidden values."""

    FORBIDDEN = {"names": ["Ana Souza", "Teodora Quintela", "Ana"], "users": ["fulano.silva_acme"],
                 "emails": ["contato.ficticio@exemplo.invalid"], "organizations": ["Empresa Ficticia"]}

    def test_clean_gives_zero(self):
        out = mask.mask_conversation(
            contract.convert_1_to_2(contract.read_jsonl(FIXTURES / "conversation-with-project.jsonl")))
        self.assertEqual(mask.check(out, self.FORBIDDEN), 0)

    def test_what_is_left_counts(self):
        for text in ("falei com ana ontem",  # lowercase: the heuristic does not catch it, the check does
                     "o arquivo relatorio_ana_souza.xlsx",  # inside the identifier
                     "a pasta C--Users-fulano-silva-acme-Desktop",  # the user with another separator
                     "o login contato-ficticio no portal",  # the part before the at sign
                     "a EMPRESA FICTÍCIA mandou",  # no case and no accent
                     "Ana Souza"):
            with self.subTest(text):
                self.assertGreaterEqual(mask.check(text, self.FORBIDDEN), 1)

    def test_word_inside_another_does_not_count(self):
        self.assertEqual(mask.check("banana e analise do plano", {"names": ["Ana"]}), 0)
        # the linking word of the name is not searched for alone
        self.assertEqual(mask.check("o plano dos times", {"names": ["Ana dos Santos"]}), 0)

    def test_the_eight_cases_of_round_2(self):
        """7a round 2 (R2-1): each text goes through `Mask` with the list and then through `check`."""
        listing = {"names": ["Carla Mendes"], "users": ["fulano.silva"], "emails": ["carla.mendes@acme.invalid"],
                   "organizations": ["acme"]}
        cases = (
            ("Carla pediu o relatório.", None),  # the mask replaces the part alone: nothing is left
            ("Mendes pediu o relatório.", None),
            ("abre relatorioDaCarla.xlsx", True),  # glued to an identifier: the check catches it
            ("o login é fulanosilva", True),  # no separator
            ("abre relatorio_carla_mendes.xlsx", True),
            ("o login é fulano.silva", True),
            ("a CARLA MENDES aprovou", False),
            ("banana e acmeia", False),  # short acronym: only as a word
        )
        for text, leftover in cases:
            with self.subTest(text):
                masked = mask.Mask(listing["names"]).text(text)
                n = mask.check(masked, listing)
                if leftover is None:
                    self.assertNotIn("Carla", masked)
                    self.assertNotIn("Mendes", masked)
                    self.assertEqual(n, 0)
                elif leftover:
                    self.assertGreaterEqual(n, 1)
                else:
                    self.assertEqual(n, 0)

    def test_without_the_mask_the_check_catches_the_part(self):
        listing = {"names": ["Carla Mendes"]}
        for text in ("Carla pediu o relatório.", "Mendes pediu o relatório.", "- Carla"):
            with self.subTest(text):
                self.assertGreaterEqual(mask.check(text, listing), 1)

    def test_the_part_has_the_number_of_the_full_name(self):
        m = mask.Mask(["Carla Mendes", "Bruno Lacerda"])
        self.assertEqual(m.text("Carla Mendes e Bruno conversaram. Carla mandou."),
                         "[person-1] e [person-2] conversaram. [person-1] mandou.")

    def test_catches_what_the_heuristic_left(self):
        conv = contract.convert_1_to_2(contract.read_jsonl(FIXTURES / "conversation-with-project.jsonl"))
        conv[2]["text"] = "falei com teodora quintela sobre o fechamento"
        out = mask.mask_conversation(conv)
        self.assertGreaterEqual(mask.check(out, self.FORBIDDEN), 1)

    def test_only_a_number_and_a_list_out_of_format_is_refused_without_the_value(self):
        self.assertIsInstance(mask.check("x", self.FORBIDDEN), int)
        for bad in ({"names": "Ana Souza"}, {"pessoas": ["Ana Souza"]}, ["Ana Souza"], {"names": [3]}):
            with self.subTest(repr(bad)), self.assertRaises(ValueError) as cm:
                mask.check("x", bad)
            self.assertNotIn("Souza", str(cm.exception))


def _valid_cpf(nine: str) -> str:
    """A made-up CPF with the right check digits (the modulo 11 calculation, here only for the test)."""
    d = [int(c) for c in nine]
    for size in (9, 10):
        rest = sum(d[i] * (size + 1 - i) for i in range(size)) * 10 % 11
        d.append(0 if rest == 10 else rest)
    return "".join(map(str, d))


class PlaceholderSecret(unittest.TestCase):
    """Mask v10: the placeholder the person wrote in place of a secret is kept, so the judge sees the care, not a
    pasted credential; a real value next to it is still masked. Made-up values only."""

    def test_the_placeholder_is_kept_and_not_counted(self):
        for text, placeholder in (("conn = connect(\"host=db.exemplo.invalid user=report_ro password=****\")", "****"),
                                  ("DB_PASSWORD=xxxxxx", "xxxxxx"), ("mysql -u app --password=<sua-senha>", "<sua-senha>"),
                                  ("senha: ••••••", "••••••"), ("password=****", "****"), ("senha: xxxx", "xxxx"),
                                  ("token=<seu-token>", "<seu-token>"), ("the password is ****", "****")):
            with self.subTest(text=text):
                m = mask.Mask()
                out = m.text(text)
                self.assertIn(placeholder, out)
                self.assertNotIn("[credential]", out)
                self.assertEqual(m.counts["credential"], 0)

    def test_a_real_secret_is_still_masked(self):
        for text in ("conn = connect(\"host=db.exemplo.invalid user=report_ro password=Fict1cia#2026\")",
                     "postgresql://report_ro:Fict1cia2026@db.exemplo.invalid:5432/sales", "DB_PASSWORD=x7Kq9pZ2",
                     "mysql -u app --password=Fict1cia#2026"):
            with self.subTest(text=text):
                m = mask.Mask()
                self.assertIn("[credential]", m.text(text))
                self.assertEqual(m.counts["credential"], 1)

    def test_the_user_of_a_url_never_stays(self):
        """Mask v11: a connection URL with a placeholder password still goes whole, as in v9; the login is not the
        person's care, and it must not reach the judge."""
        for text, user in (("postgres://joao.silva:****@host", "joao.silva"),
                           ("postgresql://report_ro:****@db.exemplo.invalid:5432/sales", "report_ro"),
                           ("mongodb+srv://fulano.ficticio:<senha>@cluster-ficticio/db", "fulano.ficticio"),
                           ("redis://:xxxx@cache:6379", "xxxx")):
            with self.subTest(text=text):
                m = mask.Mask()
                out = m.text(text)
                self.assertNotIn(user, out)
                self.assertIn("[credential]", out)
                self.assertEqual(m.counts["credential"], 1)

    def test_a_value_with_a_user_before_the_placeholder_is_not_a_placeholder(self):
        m = mask.Mask()
        self.assertNotIn("joao.silva", m.text("password=joao.silva:****"))
        self.assertEqual(m.counts["credential"], 1)


class SecondLabelAndKnownKeys(unittest.TestCase):
    """Mask v11: the value after a second secret label ("a senha é senha: X") goes, the bare "key"/"chave" takes a
    value with a letter and a digit, and the well-known key shapes go by their own format. Made-up values only."""

    def test_the_value_after_a_second_label_goes(self):
        for text in ("A senha do banco é senha: Abc12345xyz", "The database password is password: Abc12345xyz",
                     "the password is: Abc12345xyz", "a senha é: Abc12345xyz", "a senha é senha=Abc12345xyz",
                     "the token is token: Abc12345xyz", "o segredo é segredo: Abc12345xyz",
                     "the secret is secret: Abc12345xyz", "a chave é chave: Abc12345xyz",
                     "the key is key: Abc12345xyz", "a api key é api key: Abc12345xyz",
                     "the password is password Abc12345xyz", "senha do wifi: senha: Abc12345xyz",
                     "pwd: Abc12345xyz", "pass: Abc12345xyz", "chave: Abc12345xyz", "key: Abc12345xyz",
                     "chave do cofre: Xy7pq9zA"):
            with self.subTest(text=text):
                m = mask.Mask()
                out = m.text(text)
                self.assertNotIn("Abc12345xyz", out)
                self.assertNotIn("Xy7pq9zA", out)
                self.assertIn("[credential]", out)
                self.assertGreaterEqual(m.counts["credential"], 1)

    def test_prose_without_a_value_stays(self):
        for text in ("Esqueci a senha do portal, pode me ajudar?", "The password policy requires 12 characters.",
                     "A senha deve ter 8 caracteres.", "Digite sua senha: e clique em entrar.",
                     "Type your password and press enter.","the key: value pairs in the config",
                     "the partition key: event_date", "sort key = created_at", "a chave primária é id_cliente",
                     "the primary key is order_id", "the key is missing", "monkey: Abc12345xyz",
                     "keyboard: Abc12345xyz", "keys: Abc12345xyz", "max_tokens: 4096 e tokens_entrada: 12",
                     "the API key is in the vault", "O token era inválido e pedi outro."):
            with self.subTest(text=text):
                m = mask.Mask()
                self.assertEqual(m.text(text), text)
                self.assertEqual(sum(m.counts.values()), 0)

    def test_known_key_shapes(self):
        """The shapes the long token missed: no digit (AWS, Google, Stripe)."""
        for text, raw in (("a chave AKIAQWERTYUIOPASDFGH vazou", "QWERTYUIOP"),
                          ("the id is ASIAQWERTYUIOPASDFGH now", "QWERTYUIOP"),
                          ("AKIAFAKE1234FAKE5678", "FAKE1234"),
                          ("use ghp_FakeFakeFakeFakeFakeFakeFakeFakeFake", "FakeFake"),
                          ("o bot usa xoxb-0000000000-FAKEfakeFAKE", "FAKEfakeFAKE"),
                          ("maps: AIzaFAKEFAKEFAKEFAKEFAKEFAKEFAKEFAKEFAK", "FAKEFAKE"),
                          ("stripe sk_live_FAKEFAKEFAKEFAKEFAKEFAKE ok", "FAKEFAKE"),
                          ("rk_test_FAKEFAKEFAKEFAKE", "FAKEFAKE")):
            with self.subTest(text=text):
                m = mask.Mask()
                out = m.text(text)
                self.assertNotIn(raw, out)
                self.assertEqual((m.counts["credential"], m.counts["long_id"]), (1, 0))

    def test_short_or_glued_shapes_stay(self):
        for text in ("AKIA is the prefix of an AWS key", "the AKIAQWERTY id is short", "sk_live_ is the prefix",
                     "o prefixo xoxb- é do Slack"):
            with self.subTest(text=text):
                m = mask.Mask()
                self.assertEqual(m.text(text), text)
                self.assertEqual(m.counts["credential"], 0)


class LabelWithoutColon(unittest.TestCase):
    """Mask v12: the secret-looking value after any secret label with only a space between them, or after a label and
    a short phrase on the same line (up to 6 words and 40 characters before a colon, an "=" or a link verb); a word
    that only describes the secret stays. Made-up values only."""

    def _masked(self, text, *raws):
        m = mask.Mask()
        out = m.text(text)
        for raw in raws:
            self.assertNotIn(raw, out)
        self.assertIn("[credential]", out)
        self.assertGreaterEqual(m.counts["credential"], 1)
        return out

    def _kept(self, text):
        m = mask.Mask()
        self.assertEqual(m.text(text), text)
        self.assertEqual(sum(m.counts.values()), 0)

    def test_label_and_value_with_only_a_space(self):
        for text in ("the token is token Abc123XyZ789", "o token é token Abc123XyZ789", "token token Abc123XyZ789",
                     "the token Abc123XyZ789 works", "use o token Abc123XyZ789", "the secret Abc123XyZ789",
                     "o segredo Abc123XyZ789", "the api key Abc123XyZ789", "a chave de api Abc123XyZ789",
                     "a chave Abc123XyZ789", "the key Abc123XyZ789", "passwd Abc123XyZ789", "pwd Abc123XyZ789",
                     "my credential Abc123XyZ789", "a credencial Abc123XyZ789", "the token a1b2c3d4e5 works"):
            with self.subTest(text=text):
                self._masked(text, "Abc123XyZ789", "a1b2c3d4e5")

    def test_a_symbol_counts_like_a_digit(self):
        for text in ("o segredo Senha@Forte", "the secret Pass#Word!x"):
            with self.subTest(text=text):
                self._masked(text, "Senha@Forte", "Pass#Word")

    def test_label_then_a_short_phrase_then_the_value(self):
        for text in ("the password is below: Abc12345xyz", "a senha está abaixo: Abc12345xyz",
                     "the token I used was: Abc123XyZ789", "segue a senha do banco: Abc12345xyz",
                     "my api key for staging is: Abc123XyZ789", "a chave que te mandei ontem = Abc123XyZ789",
                     "the password I chose is hunter22", "a senha que eu criei foi Abc12345xyz",
                     "the password: see below: Abc12345xyz", "o token do bot de teste: Abc123XyZ789",
                     "credential for the staging db: Abc12345xyz"):
            with self.subTest(text=text):
                self._masked(text, "Abc12345xyz", "Abc123XyZ789", "hunter22")

    def test_after_a_lead_in_word_any_value_goes(self):
        """After "below:", "abaixo:", "segue:", the value can only be the secret: also a word without a digit."""
        for text, raw in (("the password is below: correcthorse", "correcthorse"),
                          ("a senha segue: cavalocorreto", "cavalocorreto"),
                          ("the token is here: abcdefghij", "abcdefghij")):
            with self.subTest(text=text):
                self._masked(text, raw)

    def test_the_window_has_an_end(self):
        """More than 6 words or 40 characters, a sentence end or another line: not the label's value."""
        for text in ("the password policy changed. Now: Abc12345xyz",
                     "the password reset flow that we built for the old portal last year: Abc12345xyz",
                     "a senha\nAbc12345xyz: valor"):
            with self.subTest(text=text):
                self.assertIn("Abc12345xyz", mask.Mask().text(text))

    def test_a_masked_value_closes_its_label(self):
        m = mask.Mask()
        out = m.text("token: Abc123XyZ789, build: rel2026abc")
        self.assertNotIn("Abc123XyZ789", out)
        self.assertIn("rel2026abc", out)
        self.assertEqual(m.counts["credential"], 1)

    def test_ordinary_words_after_the_label_stay(self):
        for text in ("the token is expired", "o token expirou", "the secret is out", "a chave é única", "pass the ball",
                     "the token is invalid", "o token é inválido", "a senha é forte", "the password is wrong",
                     "a credencial é válida", "the credentials are in the vault", "the key is valid",
                     "the token limit is 4096", "pass v1.2.3.4 to it",
                     "the password policy says: use 12 characters",
                     "a senha deve seguir a regra: mínimo 8 caracteres",
                     "the password requirements are below: use 12 characters",
                     "the token endpoint is: https://auth.exemplo.invalid/oauth2/token"):
            with self.subTest(text=text):
                self._kept(text)

    def test_a_word_that_describes_the_secret_is_not_the_secret(self):
        """v11 masked the single word after "password:"; a closed list of describing words now stays."""
        for text in ("password: required", "A senha: precisa ter 8 caracteres", "Type your password: then press enter",
                     "senha: obrigatória", "password: none", "the password is: below", "Senha: abaixo",
                     "the token is expired, please send another"):
            with self.subTest(text=text):
                self._kept(text)

    def test_a_word_that_could_be_the_password_still_goes(self):
        for text, raw in (("password: Abc12345xyz", "Abc12345xyz"), ("senha: s3nh@Forte", "s3nh@Forte"),
                          ("password: hunter2", "hunter2"), ("senha: banana", "banana"),
                          ("password: sunshine", "sunshine"), ('password: "required"', "required"),
                          ("password=required", "required"), ("the password is below: Abc12345xyz", "Abc12345xyz")):
            with self.subTest(text=text):
                self._masked(text, raw)

    def test_the_key_column_of_a_table_stays(self):
        for text in ("foreign key: fk_order_2026", "foreign key fk_order_2026", "partition key: event_date_2026",
                     "chave estrangeira: fk_pedido_2026", "a chave primária é fk_pedido_2026"):
            with self.subTest(text=text):
                self._kept(text)

    def test_a_secret_after_a_table_key_word_still_goes(self):
        """Only the lowercase snake_case column stays: any other value after these labels goes."""
        for text in ("the primary key: Abc12345xyz", "foreign key: Fk0rder2026", "chave primária: Abc12345xyz"):
            with self.subTest(text=text):
                self._masked(text, "Abc12345xyz", "Fk0rder2026")

    def test_the_marker_is_not_a_label(self):
        """`[credential]` has the word "credential" in it: it never opens a new value."""
        m = mask.Mask()
        out = m.text("senha: Abc12345xyz e depois o resto: Xyz98765abc")
        self.assertIn("Xyz98765abc", out)
        self.assertEqual(m.counts["credential"], 1)

    def test_the_placeholder_after_a_phrase_is_kept(self):
        for text in ("the password I sent you earlier = <sua-senha>", "the password is ****"):
            with self.subTest(text=text):
                self._kept(text)


class LabelOutsideProse(unittest.TestCase):
    """Mask v13: the v12 rules (the value after a label with only a space, or after a short phrase) took URLs, code,
    test output and prose about credentials for secrets. A label inside a placeholder or an identifier is not a label,
    the phrase does not cross URL or code characters, "PASS" is a test result, "credential" asks for a secret-looking
    value, a marker never becomes `[credential]`, and the bare "key"/"chave" takes a value only after ":" or "=" (or a
    key-like value right after it). Made-up shapes only, already masked where the telemetry masks them."""

    def _kept(self, text, names=None):
        m = mask.Mask(names)
        self.assertEqual(m.text(text), text)
        self.assertEqual(m.counts["credential"], 0)

    def _masked(self, text, raw):
        m = mask.Mask()
        out = m.text(text)
        self.assertNotIn(raw, out)
        self.assertIn("[credential]", out)
        self.assertGreaterEqual(m.counts["credential"], 1)

    def test_a_label_inside_a_placeholder_or_an_identifier(self):
        for text in ("https://docs.exemplo.invalid/document/d/<SECRET>/edit?usp=sharing_ab12cd",
                     "https://docs.exemplo.invalid/sheets/d/<SECRET>/edit?gid=123#gid=123",
                     "https://docs.exemplo.invalid/document/d/<SECRET>/edit?tab=t.abc12xyz",
                     "https://docs.exemplo.invalid/sheets/d/<SECRET>/gviz/tq?tqx=out:csv&sheet=Aba1",
                     "https://docs.exemplo.invalid/sheets/d/<SECRET>/export?format=csv&id=ab12cd34",
                     "git show origin/feature/<SECRET>:models/stg_x2.sql",
                     "veja o arquivo em origin/feature/<SECRET>:models/stg_pedidos_v2",
                     'curl -H "x-key: <SECRET> $APP_MASTER_KEY" "http://localhost:4000/spend/logs?user_id=abc123"',
                     'git -c "credential.helper=!helper auth git-credential" push'):
            with self.subTest(text=text):
                self._kept(text)

    def test_test_results_in_capitals_are_not_a_password(self):
        for text, out in (("10:22:38  1 of 203 PASS not_null_stg_orders_id2 ........ [PASS in 0.83s]",
                           "10:22:38  1 of 203 PASS [long-id] ........ [PASS in 0.83s]"),
                          ("14 of 14 PASS=14 WARN=0 ERROR=0 SKIP=0 TOTAL=14",
                           "14 of 14 PASS=14 WARN=0 ERROR=0 SKIP=0 TOTAL=14"),
                          ("1 de 3 PASS unique_pedidos_id2026 [PASS in 0.8s]",
                           "1 de 3 PASS [long-id] [PASS in 0.8s]")):
            with self.subTest(text=text):
                m = mask.Mask()
                self.assertEqual(m.text(text), out)
                self.assertEqual(m.counts["credential"], 0)

    def test_prose_about_a_credential(self):
        for text in ("If a credential is pasted, warn and use a placeholder", "the credential was revoked.",
                     "If the user pastes a credential: warn with a placeholder",
                     "The credential is provided through the vault",
                     "inherits the parent's credential string…[1234 chars]",
                     "credencial: peça ao usuário e pare", "a credencial é fornecida pelo cofre",
                     "as credenciais são: [person-3] e [person-4]", 'credential: "use the vault"'):
            with self.subTest(text=text):
                self._kept(text)

    def test_commands_and_configs(self):
        for text in ('grep -E "pass|fail|l:[0-9]+" out.log', "grep '\"token\": \"N1-\\(12\\|13\\)\"' f.json",
                     "jq '{key: .id, body: .body[0:80]}'",
                     "the secrets in `scratchpad/`: `leg1_show.py`, `leg2_show.py`",
                     "os segredos em `rascunho/`: `etapa1_show.py`, `etapa2_show.py`"):
            with self.subTest(text=text):
                self._kept(text)

    def test_a_document_id_after_chave(self):
        for text in ('{"chave": "12_345678A", "nome": "x"}', '{"key": "98_765432B"}', "chave: 12_345678A"):
            with self.subTest(text=text):
                self._kept(text)

    def test_names_and_fingerprints_of_a_key(self):
        for text in ("a chave id_ed25519 no Mac", "the key deploy_2026.pem is on the server",
                     "ED25519 key fingerprint is: SHA256:abc123XYZ789def456",
                     "a impressão da chave é: SHA256:abc123XYZ789def456", "só a chave **pública**",
                     "keep the key **public**", "a chave X ao bloco: int_lojas_v2"):
            with self.subTest(text=text):
                self._kept(text)

    def test_a_marker_never_becomes_a_credential(self):
        """The long id is left to its own rule; an earlier marker and a known name stay what they are."""
        for text, out in (("o token gerado pelo job de deploy noturno é: 3f2b8c1e-9a4d-4c7b-8e2f-1a2b3c4d5e6f",
                           "o token gerado pelo job de deploy noturno é: [long-id]"),
                          ("PASS 3f2b8c1e-9a4d-4c7b-8e2f-1a2b3c4d5e6f", "PASS [long-id]"),
                          ("the token is **[person-12]**", "the token is **[person-12]**"),
                          ("a senha é **[person-12]**", "a senha é **[person-12]**"),
                          ("the password is below: Quitéria", "the password is below: [person-1]"),
                          ("a senha segue: Quitéria", "a senha segue: [person-1]")):
            with self.subTest(text=text):
                m = mask.Mask(["Quitéria Bastos"])
                self.assertEqual(m.text(text), out)
                self.assertEqual(m.counts["credential"], 0)

    def test_the_v12_true_cases_still_go(self):
        for text, raw in (("the token is token Abc123XyZ789", "Abc123XyZ789"), ("a chave Xy7pq9zA2", "Xy7pq9zA2"),
                          ("o segredo Senha@Forte", "Senha@Forte"),
                          ("the password is below: Abc12345xyz", "Abc12345xyz"),
                          ("a senha está abaixo: Qw3rty!x", "Qw3rty!x"),
                          ("the password I chose is hunter22", "hunter22"),
                          ("credential: Abc12345xyz", "Abc12345xyz"), ("a credencial é Abc12345xyz", "Abc12345xyz"),
                          ("the credential Abc123XyZ789", "Abc123XyZ789"), ("pass: Abc12345xyz", "Abc12345xyz"),
                          ("the password: 3f2b8c1e-9a4d-4c7b-8e2f-1a2b3c4d5e6f", "3f2b8c1e"),
                          ("DB_PASS=Xy7#pq", "Xy7#pq"), ("aws_secret_access_key = Abc12345xyz", "Abc12345xyz")):
            with self.subTest(text=text):
                self._masked(text, raw)

    def test_a_command_line_flag_is_not_a_secret(self):
        for text in ("Estrutura PASS. Os tokens `--saida1/--saida2/--saida3/--saida4` aparecem como usados",
                     "the tokens `--opt1/--opt2/--opt3/--opt4` show up as used",
                     "os tokens --saida1 e --saida2 mudam o formato"):
            with self.subTest(text=text):
                self._kept(text)

    def test_a_document_id_of_capital_words_and_numbers(self):
        for text in ('[{"chave": "ABCD_12345678_1234", "name": "x"}]', '{"key": "DOC_2026_0042"}',
                     "chave: ABCD_12345678_1234"):
            with self.subTest(text=text):
                self._kept(text)
        for text, raw in (("chave: AB12CD34EF56", "AB12CD34EF56"), ("the key: AB12_CD34_EF56", "AB12_CD34_EF56")):
            with self.subTest(text=text):
                self._masked(text, raw)

    def test_the_phrase_ends_at_a_new_clause(self):
        for text in ("a credencial é de **UAT** e o destino é `stg-app-carga-ambiente.2-prd`, mas ele não disse qual",
                     "the credential is for **UAT** and the target is `stg-app-load-cluster.2-prd`, but he did not say",
                     "a senha é de teste e o usuário é admin2026x", "the token is new and the bucket is data-lake-2026"):
            with self.subTest(text=text):
                self._kept(text)
        for text, raw in (("the password and the pin are: Abc12345xyz", "Abc12345xyz"),
                          ("a senha do banco e do app é: Abc12345xyz", "Abc12345xyz"),
                          ("the token I used was: Abc123XyZ789", "Abc123XyZ789")):
            with self.subTest(text=text):
                self._masked(text, raw)

    def test_a_url_nearby_does_not_save_the_secret(self):
        for text, raw in (("see https://docs.exemplo.invalid/a?b=c#d, then password: Abc12345xyz", "Abc12345xyz"),
                          ("leia https://docs.exemplo.invalid/guia e a senha está abaixo: Qw3rty!x", "Qw3rty!x"),
                          ("https://user:Abc12345@host/db", "Abc12345"),
                          ("postgresql://report_ro:Fict1cia2026@db.exemplo.invalid:5432/sales", "Fict1cia2026")):
            with self.subTest(text=text):
                self._masked(text, raw)


class Bilingual(unittest.TestCase):
    """Mask v8: the markers in English, the patterns ported from the Command Centre (lib/pii/detect.ts, Apache 2.0)
    and the introduction and sign-off forms in English and in Portuguese. Made-up values only."""

    def test_the_markers_and_types_in_english(self):
        self.assertEqual(mask.TYPES, ("credential", "long_id", "email", "user", "user_path", "document",
                                      "long_number", "name"))
        self.assertEqual(mask.VERSION, "14")
        m = mask.Mask()
        out = m.text("Falei com a Fernanda Rocha; senha: Fict1cia#2026; @carla.mendes; CPF 123.456.789-09; "
                     "conta 0012345678; commit 9dcd57c0a1b2c3d4e5f60718293a4b5c6d7e8f90; contato.ficticio@exemplo.invalid")
        for mark in ("[person-1]", "[credential]", "[user]", "[document]", "[number]", "[long-id]", "[email]"):
            self.assertIn(mark, out)
        for old in ("[pessoa-", "[credencial]", "[usuario]", "[documento]", "[numero]", "[id-longo]"):
            self.assertNotIn(old, out)

    def test_each_type_in_english_and_in_portuguese(self):
        """Positives: (text, the raw value that must not remain, the counted type), in both languages."""
        cpf = _valid_cpf("123456789")
        cases = (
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
            # document: CPF (with and without punctuation, with valid digits), CNPJ, RG, passport, SSN, NINO, birth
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
            # long_number: phone, account, card, IBAN, IP
            ("call me at (555) 123-4567", "123-4567", "long_number"),
            ("UK mobile 07700 900123", "900123", "long_number"),
            ("me liga no (11) 98765-4321", "98765-4321", "long_number"),
            ("card 4111 1111 1111 1111", "4111", "document"),  # an issuer prefix and a valid Luhn digit: a card
            ("IBAN GB29 NWBK 6016 1331 9268 19", "NWBK", "long_number"),
            ("o IBAN é PT50 0002 0123 1234 5678 9015 4", "0123", "long_number"),
            ("the server is at 10.0.0.5.", "10.0.0.5", "long_number"),
            ("o IP da máquina é 192.168.0.1", "192.168.0.1", "long_number"),
        )
        for text, raw, kind in cases:
            with self.subTest(kind=kind, text=text[:40]):
                m = mask.Mask()
                out = m.text(text)
                self.assertNotIn(raw, out)
                self.assertGreaterEqual(m.counts[kind], 1)

    def test_classic_false_positives_stay(self):
        """Versions, dates, times, short commit hashes, small numbers and sections: nothing is replaced."""
        for text in ("upgrade to version 1.2.3 and v2.10.4.1 today",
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
            with self.subTest(text):
                m = mask.Mask()
                self.assertEqual(m.text(text), text)
                self.assertEqual(sum(m.counts.values()), 0)

    def test_cpf_without_punctuation_only_with_valid_digits(self):
        """11 digits with a wrong check digit are not a document (they stay `[number]`, as before); with the right
        check digit, they are; a value of one repeated digit passes the calculation and is refused."""
        cpf = _valid_cpf("987654321")
        wrong = cpf[:-1] + str((int(cpf[-1]) + 1) % 10)
        for text, kind in ((f"pedido {cpf}", "document"), (f"pedido {wrong}", "long_number"),
                           ("pedido 11111111111", "long_number")):
            with self.subTest(text):
                m = mask.Mask()
                self.assertNotIn(text.split()[1], m.text(text))
                self.assertEqual(m.counts[kind], 1)

    def test_the_document_counts_as_a_signal_in_discovery(self):
        from discovery import SIGNAL_MARKS
        self.assertEqual(SIGNAL_MARKS, {"credential": "[credential]", "document": "[document]", "email": "[email]"})
        for text in ("my SSN: 123-45-6789", "DOB: 12/03/1990", "NI number AB 12 34 56 C"):
            with self.subTest(text):
                self.assertIn(SIGNAL_MARKS["document"], mask.Mask().text(text))

    def test_names_in_english(self):
        cases = (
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
        for text, expected in cases:
            with self.subTest(text):
                self.assertEqual(mask.Mask().text(text), expected)

    def test_names_in_portuguese_with_introduction_and_sign_off(self):
        cases = (
            ("meu nome é Quitéria", "meu nome é [person-1]"),
            ("Oi, me chamo Jucelino.", "Oi, me chamo [person-1]."),
            ("Bom dia Quitéria, tudo bem?", "Bom dia [person-1], tudo bem?"),
            ("Valeu,\nEdinaldo", "Valeu,\n[person-1]"),
            ("Abraços,\nEdinaldo Prates", "Abraços,\n[person-1]"),
            ("a Dona Quitéria aprovou", "a Dona [person-1] aprovou"),
        )
        for text, expected in cases:
            with self.subTest(text):
                self.assertEqual(mask.Mask().text(text), expected)

    def test_english_heading_words_are_not_names(self):
        for text in ("Summary: budget approved.", "Next Steps:\n- Review the plan", "The Friday meeting moved.",
                     "Action Items:\n- Send the draft", "Introduction\nThe report covers March.",
                     "the University of Somewhere sent it", "Good job everyone!", "Tom formal, por favor."):
            with self.subTest(text):
                self.assertEqual(mask.Mask().text(text), text)

    def test_english_first_names(self):
        import first_names
        for name in ("megan", "ethan", "liam", "sophie", "zoe", "jennifer", "michael"):
            self.assertIn(name, first_names.FIRST_NAMES)
        # names that are also common words stay out (the Portuguese "Tom", the English "Will")
        for word in ("tom", "will", "mark", "may", "grace", "max", "bill"):
            self.assertNotIn(word, first_names.FIRST_NAMES)

    def test_fix_c_what_leaked_now_goes_away(self):
        """Layer c review: a quoted secret with spaces, a connection string without a user, a 7-digit RG, numeric
        password and PIN, a password without a separator, user paths, "nasci em", a lowercase introduction and common
        sign-offs, in both languages."""
        cases = (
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
        for text, raw, kind in cases:
            with self.subTest(text):
                m = mask.Mask()
                self.assertNotIn(raw, m.text(text))
                self.assertGreaterEqual(m.counts[kind], 1)

    def test_fix_c_false_positives_stay(self):
        """Layer c review: common work sentences, in both languages, do not become a credential, document, number or
        person."""
        for text in ("The token was expired, so I refreshed it.", "O token era inválido e pedi outro.",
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
            with self.subTest(text):
                m = mask.Mask()
                self.assertEqual(m.text(text), text)
                self.assertEqual(sum(m.counts.values()), 0)
        # without the label, 123-45-6789 is just a long number, not a document signal
        m = mask.Mask()
        self.assertEqual(m.text("SKU 123-45-6789 is out of stock."), "SKU [number] is out of stock.")
        self.assertEqual(m.counts["document"], 0)


class License(unittest.TestCase):
    def test_the_origin_and_the_notice(self):
        """Parts of the mask come from the Command Centre (Apache 2.0): the note at the top of mask.py and the NOTICE
        at the root."""
        source = (PEOPLE / "mask.py").read_text(encoding="utf-8")
        self.assertIn("Command Centre", source[:800])
        self.assertIn("Apache License 2.0", source[:800])
        notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
        for excerpt in ("Command Centre", "Copyright 2026 Lee James", "Apache License, Version 2.0", "4(d)",
                        "mask.py"):
            self.assertIn(excerpt, notice)


class KnownFalseNegatives(unittest.TestCase):
    def test_the_written_set(self):
        cases = json.loads((FIXTURES / "mask_false_negatives.json").read_bytes().decode("utf-8"))["cases"]
        self.assertGreaterEqual(sum(1 for c in cases if not c["passes"]), 5)
        for case in cases:
            with self.subTest(case["name"]):
                passes = case["name"] not in mask.Mask().text(case["text"])
                self.assertEqual(passes, case["passes"],
                                 "the mask changed: update mask_false_negatives.json (the `passes` field)")

    def test_known_false_positives_unmask_only_with_the_lowercase_word(self):
        """Rule (B), in the narrow 7a form: of the three false positives of round r1, "Pedidos" and "Cliente" stop
        being a person; "Fornecedor" (without the lowercase word in the conversation) and "vá em Inserir" stay masked,
        and are accepted (privacy before recall)."""
        data = json.loads((FIXTURES / "mask_false_negatives.json").read_bytes().decode("utf-8"))
        self.assertEqual({c["word"] for c in data["fixed_false_positives"]}, {"Pedidos", "Cliente"})
        self.assertEqual({c["word"] for c in data["accepted_false_positives"]}, {"Inserir", "Fornecedor", "Lote"})
        for case in data["fixed_false_positives"]:
            with self.subTest(case["text"]):
                self.assertEqual(mask.Mask().text(case["text"]), case["text"])
        for case in data["accepted_false_positives"]:
            with self.subTest(case["text"]):
                self.assertNotIn(case["word"], mask.Mask().text(case["text"]))

    def test_the_label_proof_holds_across_the_whole_conversation(self):
        """The lowercase word in one message takes another message's label out of the mask; without it, it masks."""
        header = {"schema": "conversation/2", "type": "header"}
        def conversation(*texts):
            return [header] + [{"id": f"E{i:04d}", "type": "person_message", "text": t} for i, t in enumerate(texts, 1)]
        with_proof = mask.mask_conversation(conversation("Compare o Fornecedor A com o B.", "Qual fornecedor é melhor?"))
        without_proof = mask.mask_conversation(conversation("Compare o Fornecedor A com o B.", "Qual é melhor?"))
        self.assertIn("Fornecedor A", with_proof[1]["text"])
        self.assertNotIn("Fornecedor", without_proof[1]["text"])


def _cnpj(twelve: str) -> str:
    """A made-up CNPJ (also the alphanumeric one) with the right check digits, calculated here only for the test."""
    v = [ord(c) - 48 for c in twelve]
    for size in (12, 13):
        weights = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2][-size:]
        rest = sum(a * b for a, b in zip(v, weights)) % 11
        v.append(0 if rest < 2 else 11 - rest)
    return twelve + "".join(str(x) for x in v[12:])


def _luhn(body: str) -> str:
    """A made-up card number: `body` plus the Luhn digit, calculated here only for the test."""
    for last in "0123456789":
        total = 0
        for i, c in enumerate(reversed(body + last)):
            x = int(c) * (2 if i % 2 else 1)
            total += x - 9 if x > 9 else x
        if total % 10 == 0:
            return body + last
    raise AssertionError("unreachable")


def _rg(eight: str) -> str:
    """A made-up RG in the São Paulo form with its check digit (weights 2 to 9, mod 11, 10 is X), here only for the
    test."""
    rest = sum(int(c) * w for c, w in zip(eight, range(2, 10))) % 11
    return f"{eight[:2]}.{eight[2:5]}.{eight[5:]}-{'X' if rest == 10 else rest}"


def _first_rg(ending: str) -> str:
    """The first made-up RG, counting from 23.456.000, whose check digit is `ending` (a digit or X)."""
    for n in range(23456000, 23457000):
        rg = _rg(str(n))
        if rg.endswith("-" + ending):
            return rg
    raise AssertionError("unreachable")


def _wrong_last(value: str) -> str:
    return value[:-1] + str((int(value[-1]) + 1) % 10)


class DocumentsCardsAndKeys(unittest.TestCase):
    """The Brazilian documents with their check digits (CPF, CNPJ, also alphanumeric), the RG in its common forms, the
    card checked by Luhn, the key formats and the connection strings, in Portuguese and in English. Precision first:
    the common numbers of a work conversation never become a document or a credential. Made-up values only."""

    CPF = _valid_cpf("390533447")
    CNPJ = _cnpj("472915830001")
    CNPJ_ALPHA = _cnpj("7KQ2M9R40001")
    VISA = _luhn("411111111111111")
    MASTER = _luhn("545454545454545")
    AMEX = _luhn("37828224631000")
    RG = _first_rg("7")
    RG_X = _first_rg("X")

    @staticmethod
    def _cnpj_punctuated(c: str) -> str:
        return f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}"

    def test_positives_in_portuguese_and_in_english(self):
        cpf, cnpj, alpha = self.CPF, self.CNPJ, self.CNPJ_ALPHA
        visa, master, amex = self.VISA, self.MASTER, self.AMEX
        cases = (
            # CPF with part of its punctuation
            (f"o CPF é {cpf[:9]}-{cpf[9:]}", cpf[:9], "document"),
            (f"taxpayer id {cpf[:9]}-{cpf[9:]} on file", cpf[:9], "document"),
            # CNPJ: punctuated, bare, half punctuated, alphanumeric
            (f"CNPJ {self._cnpj_punctuated(cnpj)}", cnpj[2:5], "document"),
            (f"o CNPJ do fornecedor é {cnpj}", cnpj, "document"),
            (f"the supplier's CNPJ is {cnpj[:8]}/{cnpj[8:12]}-{cnpj[12:]}", cnpj[:8], "document"),
            (f"novo CNPJ {self._cnpj_punctuated(alpha)}", alpha[2:5], "document"),
            # RG: labeled, unlabeled punctuated with the check digit, after the issuing state
            ("RG 12.345.678-9 emitido em SP", "345.678", "document"),
            ("carteira de identidade 23.456.789-X", "456.789", "document"),
            ("identity card: identidade nº 7654321", "7654321", "document"),
            (f"segue o documento {self.RG} da cliente", self.RG[3:10], "document"),
            (f"her ID is {self.RG_X}", self.RG_X[3:10], "document"),
            ("RG MG-12.345.678 issued in 2010", "345.678", "document"),
            ("rg: sp 12.345.678", "345.678", "document"),
            # card: together, with spaces, with hyphens, Amex 4-6-5, inside a sentence in both languages
            (f"o cartão {visa} venceu", visa, "document"),
            (f"card {master[:4]} {master[4:8]} {master[8:12]} {master[12:]} expires", master[4:8], "document"),
            (f"número do cartão: {visa[:4]}-{visa[4:8]}-{visa[8:12]}-{visa[12:]}", visa[8:12], "document"),
            (f"amex {amex[:4]} {amex[4:10]} {amex[10:]}", amex[4:10], "document"),
            # keys and tokens
            ("use hf_Ab3dEf6hIj9kLm2nOp5qRs8tUv", "Ab3dEf6", "credential"),
            ("o token é glpat-11ABCDEFG0123456789xyz", "11ABCDEFG", "credential"),
            ("npm_a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8 vazou", "a1B2c3D4", "credential"),
            ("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 in the config",
             "wX4yZ7aB0", "credential"),
            ("header ya29.a0AfB_byC1d2E3f4G5h6I7j8K9l0M.", "a0AfB_byC1", "credential"),
            ("-----BEGIN PGP PRIVATE KEY BLOCK-----\nlQOYBGXfict1c1o\n-----END PGP PRIVATE KEY BLOCK-----",
             "lQOYBGXfict1c1o", "credential"),
            ("colei a chave:\n-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjEAAAAABG5vbmUfict\n"
             "AAAAEbm9uZQ\nE depois rodei o teste", "b3BlbnNzaC1rZXkt", "credential"),
            ('{"private_key": "-----BEGIN PRIVATE KEY-----\\nMIIEvQIBADANBgkqhkiG9w0BAQEFfict\\nAAEC"}',
             "MIIEvQIBADANBgkq", "credential"),
            # connection strings and the password in the text
            ("postgres://admin:p@ss2026@db.exemplo.invalid:5432/app", "p@ss2026", "credential"),
            ("jdbc:mysql://db.exemplo.invalid/app?user=app&password=Fict1cia9", "Fict1cia9", "credential"),
            ("Server=db;Database=app;Password=Xy7#pq9z;", "Xy7#pq9z", "credential"),
            ("a string de conexão tem senha=Fict1cia#2026 no fim", "Fict1cia#2026", "credential"),
            # e-mail and phone, Brazilian and international
            ("escreve para joana.ficticia@exemplo.invalid", "joana.ficticia", "email"),
            ("me liga no +55 (11) 98765-4321", "98765-4321", "long_number"),
            ("WhatsApp +55 11 9 8765-4321", "8765-4321", "long_number"),
            ("call +1 (415) 555-0132 tomorrow", "555-0132", "long_number"),
            ("London office +44 20 7946 0958", "7946 0958", "long_number"),
        )
        for text, raw, kind in cases:
            with self.subTest(kind=kind, text=text[:40]):
                m = mask.Mask()
                out = m.text(text)
                self.assertNotIn(raw, out)
                self.assertGreaterEqual(m.counts[kind], 1)

    def test_the_end_of_a_cut_key_block_stays(self):
        """The cut block goes up to the first line of ordinary text, which stays."""
        out = mask.Mask().text("colei a chave:\n-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEAfict\n"
                               "E depois rodei o teste")
        self.assertTrue(out.endswith("E depois rodei o teste"), out)

    def test_wrong_check_digit_is_not_a_document(self):
        """With a wrong check digit, the same shape is not a document: it goes as `[number]`, as before, when it has
        8 digits or more."""
        cpf, cnpj, visa = _wrong_last(self.CPF), _wrong_last(self.CNPJ), _wrong_last(self.VISA)
        for text in (f"pedido {cpf[:9]}-{cpf[9:]}", f"pedido {cnpj}", f"pedido {cnpj[:8]}/{cnpj[8:12]}-{cnpj[12:]}",
                     f"order {visa}", f"order {visa[:4]} {visa[4:8]} {visa[8:12]} {visa[12:]}",
                     "order 0000000000000000", "pedido 4444444444444444", "pedido 11111111111111"):
            with self.subTest(text):
                m = mask.Mask()
                out = m.text(text)
                self.assertEqual(m.counts["document"], 0)
                self.assertEqual(m.counts["long_number"], 1)
                self.assertIn("[number]", out)

    def test_luhn_without_an_issuer_prefix_is_not_a_card(self):
        """A valid Luhn digit alone does not make a card: an id that starts with 1, 7, 8, 9 or 0 stays a number."""
        for body in ("100000000000000", "712345678901234", "812345678901234", "912345678901234", "012345678901234"):
            with self.subTest(body):
                m = mask.Mask()
                m.text(f"id {_luhn(body)}")
                self.assertEqual(m.counts["document"], 0)

    def test_alphanumeric_without_punctuation_is_not_a_cnpj(self):
        """A product code of 14 letters and digits does not become a CNPJ, even with the right digits."""
        m = mask.Mask()
        m.text(f"o código {self.CNPJ_ALPHA} saiu do estoque")
        self.assertEqual(m.counts["document"], 0)

    def test_common_numbers_stay(self):
        """Values, dates, times, order ids, quantities and versions: nothing is replaced, in both languages."""
        for text in ("o total foi R$ 1.234.567,89 em 03/12/2026 às 14:30",
                     "total revenue was $1,234,567.89 on 2026-12-03 at 9:45",
                     "o pedido 1234567 chegou; NF 004512; lote 12.345",
                     "order #7654321 shipped, 3 boxes of 12 units",
                     "faltam 1.234.567 unidades",
                     "o processo levou 45 minutos e 12 segundos",
                     "release 2.10.4 and build 4521",
                     "o ticket 98765 e o chamado 123456",
                     "the ratio is 1.234-5 in the table",
                     "matrícula 1234567 do funcionário",
                     "RG da empresa: nenhum",
                     "identidade visual 2026",
                     "MG 1 a 0 no jogo",
                     "SP-2026 é o código do projeto",
                     "pin the version to 3.11",
                     "o password manager da empresa é o padrão",
                     "the token count was 4096",
                     "Bearer token: see the vault",
                     "jdbc:postgresql://db.exemplo.invalid:5432/app",
                     "-----BEGIN CERTIFICATE----- is public",
                     # a state code or an uppercase word before a quantity is not an RG
                     "UP TO 1.000.000 USERS",
                     "SET TO 2.500.000",
                     "DF 1.000.000 de habitantes",
                     "PI 3.141.592",
                     # the 7-digit form with a check digit and no label stays, as before
                     "ref 1.234.567-X",
                     # the BEGIN line alone, in prose, is a public header
                     "the line -----BEGIN PRIVATE KEY----- starts a key",
                     "o arquivo começa com -----BEGIN PRIVATE KEY-----\ne termina com a linha END"):
            with self.subTest(text):
                m = mask.Mask()
                out = m.text(text)
                self.assertEqual(out, text)
                self.assertEqual(sum(m.counts.values()), 0)

    def test_long_numbers_that_are_not_documents_keep_their_kind(self):
        """The number with 8 digits or more and no document shape, or that fails its check, stays `[number]`, as
        before: an amount written with periods, a CEP, a phone (also +55, whose digits may pass the Luhn), an order id
        with 16 digits, a state table, a dotted address, a timestamp, an invoice access key in groups of 4."""
        for text in ("a meta é R$ 12.345.678,90", "a meta é 12.345.678 de reais", "versão 12.345.678 do pacote",
                     "CEP 01310-100", "pedido 2026120300001234", "o ticket 12345678 foi fechado",
                     "Estado | População\nSP 46.024.937\nMG 21.411.923\nRJ 17.463.349",
                     "me liga no +5511980000005", "WhatsApp 5511980000005",
                     "id 4000000000000002", "order 5000000000000009", "the number 4012888888881881",
                     "o servidor é 192.168.100.41", "gerado em 20261203140900",
                     "o total foi 1.234.567-8", "seção 12.345.678-9 do manual", "build 12.345.678-9-rc1",
                     "chave de acesso 3520 1212 3456 7807 5500 1000 0012 3410 0001 2345"):
            with self.subTest(text):
                m = mask.Mask()
                m.text(text)
                self.assertEqual(m.counts["document"], 0)
                self.assertEqual(m.counts["credential"], 0)
                self.assertGreaterEqual(m.counts["long_number"], 1)

    def test_a_card_inside_a_longer_number_does_not_cut_it(self):
        """A run longer than a card in the same groups goes whole as `[number]`: no digit is left after the mark."""
        for text, out in (("conta 4111 1111 1111 1111 22", "conta [number]"),
                          ("cartão 4111 1111 1111 1111 1111", "cartão [number]")):
            with self.subTest(text):
                self.assertEqual(mask.Mask().text(text), out)

    def test_the_cut_key_block_keeps_the_line_break(self):
        out = mask.Mask().text("-----BEGIN ENCRYPTED PRIVATE KEY-----\nMIIFHzBJBgkqhkiG9w0BBQ0wPDAbfict\nVamos ver")
        self.assertEqual(out, "[credential]\nVamos ver")


if __name__ == "__main__":
    unittest.main()
