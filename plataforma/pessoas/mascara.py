"""The mask for names and sensitive data of the people enablement module (M26, front 1b; D85).

Runs in the core, before the judge and the discovery: no real conversation text reaches a model without passing here.

The text comes in as NFC (the composed form), and the name search without accents and without case keeps, letter by
letter, where each letter was in the original: the cut never moves, not even with a decomposed accent or with `ß`
(feedback from 7a on 1b).

What it replaces, in this order (the types in `TIPOS`):
  - `credencial`: private key block; user and password in a URL; `Bearer <token>`; the secret environment variable
    (`PGPASSWORD=`, `DB_PASS=`, of any length); the value after a secret name, also inside an identifier (`senha:`,
    `token=`, `aws_secret_access_key =`, "a senha do banco é"); the long token mixing letters and digits (20
    characters or more) with a known key prefix (`PREFIXO_DE_TOKEN`) and the base64 with `/` or `+` (cloud keys);
  - `id_longo`: the long token without that prefix (UUID, hash, file or table name with a year), replaced by
    `[id-longo]`: it disappears from the text, like the credential, but it is not a credential signal in discovery;
  - `email`;
  - `usuario`: the mention (`@fulano`) and the git `user.name`;
  - `caminho_usuario`: the folder after `Users` or `home` in a path, and the rest of the name of the Code project
    folder after `-Users-` (`C--Users-<usuario>-...`), where there is no way to know where the user name ends;
  - `documento`: CPF and CNPJ with punctuation, and the number after "passaporte";
  - `numero_longo`: 8 digits or more, together or with separators (phone, account, card), outside date and time;
  - `nome`: the names on the Installation's list (in memory only) and those from the heuristic, replaced by
    `[pessoa-N]`, stable within the conversation. The heuristic finds the sequence of capitalized words and only
    replaces it with one of these signals (feedback from 7a on the mask, rounds 3 and 4):
      - one of its words is a common first name (`primeiros_nomes.py`, data only, nobody's name): "Carla
        Mendes", "Responsável: Teodora", "- Bruno";
      - it comes after a title ("Dra.", "Sr.") or a greeting ("Oi", "Dear");
      - it comes right after, with no punctuation in between, a lowercase article or preposition ("com o", "para a",
        "da", "with", "to");
      - it comes before an e-mail;
      - it is on the Installation's list of names;
      - and, only if none of its words is in `NUNCA_NOME` (the v2 signals, back in v4): it is in the middle of the
        sentence, after a word and not after a colon ("que Edinaldo fez"); it has two words or more ("Quitéria
        Bastos"); it comes after a header label ("Para:", "Responsável:"); or it comes on the line below a
        closing ("Abraços,").
    The start of the sentence, of the line, of the list item (also the numbered one, "3)") and, since v5, of the cell
    in a table's header row (the one above the "|---|") is not a signal: the lone word there only goes with one of the
    signals above.
    Since v5 (rule B of 3e-r1, in 7a's narrow form), the lone word followed by a one-letter label (not "I" or "E") or
    by a number, with no period, slash or hyphen after it ("o Fornecedor A", "Lote 3"), only stops being a name if the
    same word appears in lowercase in the conversation ("o fornecedor"). The first name from the list, the title, the
    header label and the closing still count. Privacy before recall: when in doubt, mask.
    Every occurrence of a name already found in the same conversation goes too, including at the start of the
    sentence; the first name of an already seen name ("Ana", after "Ana Souza") gets the same N.

    Never a name: the month, the weekday, the cardinal points, title and section words (`NUNCA_NOME`), the
    greeting, the title and the products in `PRODUTOS` ("Excel", "Power BI"), which the heuristic skips before
    deciding; and the sequence that starts with an organization word (`ORGANIZACAO`: "Observatório do ...",
    "Banco ...").

**The limit is written down:** the heuristic errs both ways. It replaces words that are not names (a department after
"o" or "da", "Receita Federal", the "Inserir" menu in the middle of the sentence) and lets through what is in
`testes/fixtures/pessoas/falsos_negativos.json` (the name not on the list, alone, at the start of the sentence or in
the vocative). That is why there is the second barrier, `conferir`: after masking, it
searches the result for the local list of forbidden values and returns only how many were left; with any of them, the
caller stops. And the judge's finding never copies the person's text and stays only in their folder or in the
restricted storage.

**The raw value does not leave here:** no function stores, prints or puts in an error message what it replaced.
Outside the masked text, only the count per type leaves (and, from the check, the count of leftovers). The list of
names and the name → N table live only in the memory of a `Mascara`.

Standard library only.
"""

from __future__ import annotations

import copy
import re
import unicodedata

from primeiros_nomes import FIRST_NAMES

VERSION = "7"  # 7: `tool`, `name` and `agent` masked and the path `source.uuid` replaced (phase 7); 6: the `id_longo` (pessoas-2 from the 0.12.2 audit); 5: rule (B) of 3e-r1
TYPES = ("credencial", "id_longo", "email", "usuario", "caminho_usuario", "documento", "numero_longo", "nome")

_UPPER = "A-ZÀ-ÖØ-Þ"
_LOWER = "a-zß-öø-ÿ"
WORD = rf"[{_UPPER}][{_LOWER}]+(?:-[{_UPPER}][{_LOWER}]+)?"
# the "e" does not link: "Carla e Bruno" are two people
NAME_LINKERS = r"(?:de|da|do|dos|das|di|du|van|von|del|della)"
# the words of the name are linked by space or tab, never by a line break (round 2 of 7a, R2-2)
SEQUENCE = rf"{WORD}(?:[ \t]+(?:{NAME_LINKERS}[ \t]+)?{WORD}){{0,3}}"
# the name only starts after a space, the start of the text, a parenthesis or quotes: never inside a path, an
# e-mail or an identifier
_BEFORE = r"(?<![\w\\/.@:-])"
NAME_IN_TEXT = re.compile(_BEFORE + rf"({SEQUENCE})(?![\w@])")
# capitalized words that are not a person's name (the month, the day, the pronoun, the assistant)
NOT_NAMES = {
    "janeiro", "fevereiro", "março", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
    "novembro", "dezembro", "january", "february", "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december", "segunda", "terça", "terca", "quarta", "quinta", "sexta", "sábado", "sabado",
    "domingo", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "eu", "i", "ok", "claude",
}
# what is never a name, capitalized at the start of a title, a section or an item: the cardinal points and the
# common title and section words (key without accents)
NEVER_NAMES = {
    "norte", "sul", "leste", "oeste", "nordeste", "noroeste", "sudeste", "sudoeste", "centro-oeste", "north", "south",
    "east", "west", "resumo", "assunto", "objetivo", "contexto", "conclusao", "introducao", "observacao",
    "observacoes", "nota", "notas", "anexo", "anexos", "pauta", "ata", "agenda", "tabela", "grafico", "figura", "item",
    "itens", "total", "subtotal", "proposta", "novidades", "pessoal", "galera", "equipe", "time", "todos", "prazo",
    "prazos", "regiao", "vendas", "status", "tarefa", "tarefas", "pendencias", "proximos", "passos", "referencias",
    "sumario", "topicos", "fechamento", "resultado", "resultados", "summary", "subject", "overview", "note", "notes",
    "team", "all", "everyone", "the",
}
# the first word of an organization name: the sequence that starts with it is not a person
ORGANIZATIONS = {
    "observatorio", "instituto", "universidade", "faculdade", "banco", "secretaria", "ministerio", "associacao",
    "fundacao", "conselho", "departamento", "diretoria", "gerencia", "empresa", "grupo", "comite", "prefeitura",
    "governo", "tribunal", "hospital", "escola", "centro", "agencia", "camara", "sindicato", "cooperativa",
    "companhia", "university", "institute", "department", "bank", "ministry", "council", "foundation", "committee",
    "office", "group",
}
# the lowercase article or preposition right before the name, in the middle of the sentence ("com o Caio", "para a Fernanda")
BEFORE_NAME = {
    "o", "a", "os", "as", "do", "da", "dos", "das", "no", "na", "nos", "nas", "ao", "aos", "à", "às", "com", "para",
    "pra", "pro", "pela", "pelo", "por", "de", "sem", "entre", "el", "la", "con", "del", "al", "with", "to", "from",
    "for", "by", "cc",
}
WORD_BEFORE = re.compile(r"(?<!\S)(\w+)[ \t]+[\"'(“]?$")
# the greeting opens the sentence: what comes after it is already the middle of the sentence ("Oi Bruno", "Dear Ana")
GREETINGS = {"oi", "olá", "ola", "alô", "alo", "hi", "hello", "hey", "dear", "caro", "cara", "prezado", "prezada",
             "obrigado", "obrigada", "valeu", "thanks", "bom", "boa", "dia", "tarde", "noite"}
# the title before the name: it is not a name, and its period does not end the sentence
ABBREVIATIONS = {"sr", "sra", "srta", "dr", "dra", "prof", "profa", "eng", "mr", "mrs", "ms"}
ABBREVIATION_AT_END = re.compile(rf"(?i)\b(?:{'|'.join(sorted(ABBREVIATIONS))})\.\s*$")
# common products and brands in a work conversation, capitalized in the middle of the sentence: they do not become
# [pessoa-N] (the list is short on purpose; what is missing goes out as a person, the safe side)
PRODUCTS = {"excel", "word", "powerpoint", "outlook", "teams", "power", "sharepoint", "onedrive", "office", "windows",
            "google", "gmail", "sheets", "docs", "drive", "slides", "chrome", "python", "java", "javascript",
            "typescript", "linux", "mac", "macos", "iphone", "android", "zoom", "slack", "notion", "jira",
            "confluence", "trello", "miro", "figma", "canva", "tableau", "looker", "markdown", "pdf", "copilot",
            "chatgpt", "gemini", "anthropic", "cowork"}

_EMAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
EMAIL = re.compile(_EMAIL)
NAME_BEFORE_EMAIL = re.compile(_BEFORE + rf"({SEQUENCE})\s*[<(\[]?\s*(?={_EMAIL})")
PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S)
URL_WITH_PASSWORD = re.compile(r"(\b[a-zA-Z][a-zA-Z0-9+.-]*://)[^\s/:@]+:[^\s/@]+@")
BEARER = re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]{8,}")
# the secret environment variable, in uppercase: the value goes with any length (`DB_PASS=Xy7#pq`)
SECRET_VARIABLE = re.compile(r"\b([A-Z][A-Z0-9_]*(?:PASS|PASSWD|PASSWORD|PWD|SECRET|TOKEN|KEY)[A-Z0-9_]*)"
                              r"(\s*=\s*)([\"']?)(?!\[)([^\s\"']+)\3")
# the secret name, alone or inside an identifier (`aws_secret_access_key`), and "a senha do banco é"; the value
# has 4 characters or more and is not only digits (`max_tokens: 4096` stays)
SECRET_NAME = re.compile(
    r"(?i)(?<![\w.-])([\w.-]*?(?:password|passwd|pwd|pass(?![a-z])|senha|token|secret|segredo|api[_-]?key|"
    r"chave[_ -]?(?:de[_ -]?)?api|access[_-]?key|private[_-]?key)[\w.-]*(?:\s+(?:do|da|de|of|for)\s+[\w-]+)?)"
    r"(\s*[:=]\s*|\s+(?:é|e|is)\s+)([\"']?)(?!\[)(?!\d+\b)([^\s\"',;]{4,})\3")
LONG_TOKEN = re.compile(r"(?<![\w-])(?=[A-Za-z0-9_-]*[A-Za-z])(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{20,}(?![\w-])")
# the long token is only `credencial` with a known key format prefix or with a secret word shortly
# before, on the same line ("a chave é ..."); the rest (UUID, hash, file or table name with a year) goes out as
# `id_longo`, which also disappears from the text, but is not a credential signal in discovery (pessoas-2 from the 0.12.2 audit)
TOKEN_PREFIX = re.compile(r"(?:gh[pousr]_|glpat-|xox[abprs]-|sk-|sk_live_|rk_live_|AKIA|ASIA|AIza|"
                              r"dapi|ya29\.|eyJ)")
SECRET_WORD = re.compile(r"(?i)(?:chave|key|senha|password|passwd|token|secret|segredo|credencia)")
BEFORE_TOKEN = 40  # characters


def _looks_like_key(m: re.Match) -> bool:
    before = m.string[max(0, m.start() - BEFORE_TOKEN):m.start()].rsplit("\n", 1)[-1]
    return bool(TOKEN_PREFIX.match(m.group(0)) or SECRET_WORD.search(before))
# the base64 with `/` or `+` (cloud keys): uppercase, lowercase and digit, 20 characters or more
TOKEN_BASE64 = re.compile(r"(?<![\w/+=.-])(?=[A-Za-z0-9/+]*[A-Z])(?=[A-Za-z0-9/+]*[a-z])(?=[A-Za-z0-9/+]*\d)"
                          r"(?=[A-Za-z0-9]*[/+])[A-Za-z0-9/+]{20,}={0,2}(?![\w/+=.-])")
# the password on the command line: `--password X`, `--password=X`, and the `-pX` glued after a database client
# (round 2 of 7a, R2-3)
PASSWORD_IN_COMMAND = re.compile(r"(?i)(--?(?:password|passwd|pass|pwd)(?:[ \t]+|=))([\"']?)(?!\[)([^\s\"']+)\2")
PASSWORD_GLUED = re.compile(r"(?i)(\b(?:mysql|mysqldump|mariadb|psql)\b[^\n]*?[ \t]-p)(?!\[)([^\s-]\S*)")
# the domain login (`DOMINIO\usuario`), with the domain in uppercase
DOMAIN_LOGIN = re.compile(r"(?<![\w\\:])([A-Z][A-Z0-9-]{1,15})\\(?!\[)([A-Za-z][\w.-]{0,40})")
MENTION = re.compile(r"(?<![\w.@/\\`])@[A-Za-z0-9](?:[\w.-]*[A-Za-z0-9_])?")
GIT_USER = re.compile(r"(?i)(\buser\.name\s+)(\"[^\"\n]*\"|'[^'\n]*'|\S+)")
# the Code project folder (`C--Users-<usuario>-Desktop-...`, `-Users-<usuario>-...`): the user name may have a hyphen,
# so the rest of the folder name goes
PROJECT_FOLDER = re.compile(r"(?i)((?:\b[A-Za-z]-|(?<![\w-]))-(?:users|home)-)([^\\/\s\"'<>|]+)")
USER_PATH = re.compile(r"(?i)([\\/](?:users|home)[\\/]+)([^\\/\s\"'<>|]+)")
CPF = re.compile(r"(?<!\d)\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)")
CNPJ = re.compile(r"(?<!\d)\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}(?!\d)")
PASSPORT = re.compile(r"(?i)(\b(?:passaporte|passport)(?:\s+(?:n[º°o.]*|number|no\.?))?\s*:?\s*)[A-Z]{1,2}\d{6,8}\b")
DATETIME = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?\b"
                       r"|\b\d{1,2}/\d{1,2}/\d{2,4}\b|\b\d{1,2}:\d{2}(?::\d{2})?\b")
NUMBER = re.compile(r"(?<![\w])\+?(?:\(\d{1,4}\)\s?)?\d+(?:[ .\-/]\d+)*(?![\w])")
MIN_DIGITS = 8
# the start of a sentence: the start of the text, or after a period, exclamation mark, question mark, semicolon, line
# break or list marker (also the numbered one, "1)" and "2."). The colon does not open a sentence: the capitalized
# word after it is a name ("Responsável: Teodora Quintela").
SENTENCE_START = re.compile(r"(?:^|[.!?;\n])\s*(?:(?:[-*•]|\d{1,3}[.)])\s*)?[\"'(“]?\s*$")
# the header or minutes label before the name, and the message closing on the line above (the signature)
LABEL_BEFORE = re.compile(r"(?i)\b(?:respons[aá]vel|para|de|cc|cco|autor|autora|dono|dona|aprovador|aprovadora|"
                          r"contato|owner|from|to|assignee|presentes|participantes|convidados|convidadas|ausentes|"
                          r"attendees|participants)\s*:\s*$")
CLOSING_BEFORE = re.compile(r"(?i)\b(?:abra[cç]os|att|atenciosamente|obrigad[oa]|regards|best|cheers)\s*[,.]?\s*\n\s*$")
# the one-letter or number label right after the word ("Cliente B", "Lote 3"; 3e-r1, R1 of 7a): without the "I" and
# the "E" (the English pronoun and the capitalized conjunction), and never with a period, slash or hyphen after it
# ("B. Souza", "12/03"). The number is only a label at the end: with punctuation, "|", end of line or of text after it;
# with a word after it ("o Campos 2 vezes") it is a quantity (R3 of 7a); the period never closes the number ("12.03",
# "2.5 mil", "o Costa 2."; R3a)
LABEL_AFTER = re.compile(r"[ \t]+(?:[A-DF-HJ-ZÀ-ÖØ-Þ](?=[ \t\n,;:)|]|$)|\d+(?=[ \t]*(?:[\n,;:)|]|$)))")
# the header row of a table: the rest of the line and, right below, the separator ("|---|---|")
TABLE_HEADER = re.compile(r"[^\n]*\n[ \t]*\|?[ \t:]*-{3,}[-| \t:]*(?:\n|$)")
LOWERCASE = re.compile(rf"(?<![\w{_UPPER}])[{_LOWER}]+(?![\w])")
SKIP =GREETINGS | NOT_NAMES | NEVER_NAMES | ABBREVIATIONS | PRODUCTS


def _without_accents(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def _key(name: str) -> str:
    return " ".join(_without_accents(name).casefold().split())


def _fold(text: str) -> tuple[str, list[int]]:
    """(the text without accents and without case, the position in the original of each of its letters). The two
    copies may have different lengths (the decomposed accent disappears; `ß` becomes `ss`): the map takes the cut
    back to the right place."""
    parts, positions = [], []
    for i, c in enumerate(text):
        d = _without_accents(c).casefold()
        parts.append(d)
        positions.extend([i] * len(d))
    return "".join(parts), positions


def _has_signal(before: str, skipped: list[str], rest: str, after: str = "") -> bool | None:
    """Whether the sequence `resto` (found after `antes`, and after the `puladas` words at its start; `depois` is the
    text that comes right after) has a signal of a person's name: a common first name, the title or the greeting
    before, or the lowercase article or preposition right before. One that starts with an organization word never has.
    None (3e-r1): the lone word with a label after it ("o Fornecedor A"), which only stops being a name if the same
    word appears in lowercase in the conversation; the `Mascara` decides, after seeing the whole conversation."""
    parts = [_key(p) for p in rest.split()]
    if parts[0] in ORGANIZATIONS:
        return False
    if any(p in FIRST_NAMES for p in parts):
        return True
    keys = [_key(p) for p in skipped]
    if any(p in GREETINGS or p in ABBREVIATIONS for p in keys) or ABBREVIATION_AT_END.search(before):
        return True
    if keys and keys[0] in PRODUCTS and re.fullmatch(NAME_LINKERS, keys[-1]):  # "Excel da Fernanda"
        return True
    if not all(c in PRODUCTS for c in keys):  # started with a section word: "o Time Comercial" stays
        return False
    # 3e-r1, rule (B) in 7a's narrow form: the lone word followed by a one-letter or number label ("o
    # Fornecedor A"), which would be a name, stays pending the common-noun proof; the exception only removes a signal,
    # never creates one ("Tenho 3 caixas", at the start of the sentence, still has no signal). The first name from the
    # list and the title, above, and the header label and the closing, here, still count
    labeled = (len(parts) == 1 and bool(LABEL_AFTER.match(after)) and not LABEL_BEFORE.search(before)
              and not CLOSING_BEFORE.search(before))
    m = WORD_BEFORE.search(before)
    if m and m.group(1) in BEFORE_NAME:  # lowercase only: "A Tabela" at the start of the sentence stays
        return None if labeled else True
    # the v2 signals (round 4 of 7a, R4-1), always after the lists of what is never a name
    if any(p in NEVER_NAMES for p in parts):
        return False
    # in the middle of the sentence: after a word, not after a colon ("texto: Informamos" stays; the header label,
    # "Para: Rosângela", is the signal below)
    # 3e-r1, rule (B): the cell in a table's header row ("| Pedidos |", with the "|---|" below) opens like the
    # start of a sentence; a data cell does not
    table_header = before.rstrip().endswith("|") and bool(TABLE_HEADER.match(after))
    mid_sentence = not _sentence_start(before) and not before.rstrip().endswith(":") and not table_header
    signal = mid_sentence or len(parts) >= 2 or bool(LABEL_BEFORE.search(before)) or bool(CLOSING_BEFORE.search(before))
    return None if signal and labeled else signal


def _sentence_start(before: str) -> bool:
    """Whether what comes after `antes` opens a sentence (the title with a period, "Dra.", does not)."""
    return bool(SENTENCE_START.search(before)) and not ABBREVIATION_AT_END.search(before)


class Mask:
    """The mask of a conversation: the name → N table holds for all texts passed to it."""

    def __init__(self, names=None):
        full_names = {_key(n) for n in (names or []) if isinstance(n, str) and n.strip()}
        # each part of a name on the list (3 letters or more, except the linking words and the words the heuristic
        # skips) is also searched alone, and gets the number of the whole name: "Carla" alone goes out as "Carla
        # Mendes" (round 2 of 7a, R2-1)
        self._part_of: dict[str, str] = {}
        for name in sorted(full_names):
            for part in name.split():
                if (len(part) >= 3 and part != name and part not in full_names and part not in SKIP
                        and not re.fullmatch(NAME_LINKERS, part)):
                    self._part_of.setdefault(part, name)
        self._list = sorted(full_names | set(self._part_of), key=lambda n: -len(n))
        self._n: dict[str, int] = {}
        self.counts: dict[str, int] = {t: 0 for t in TYPES}
        # 3e-r1: the word with a label after it waits for the whole conversation; it only leaves the mask if it appears in lowercase
        self._pending: dict[str, str] = {}
        self._lowercase: set[str] = set()

    # -------------------------------------------------------------- names

    def _number(self, name: str) -> int:
        k = _key(name)
        if k not in self._n and k in self._part_of:
            self._n[k] = self._number(self._part_of[k])
        if k not in self._n:
            first = k.split()[0]
            self._n[k] = self._n.get(first) or (max(self._n.values(), default=0) + 1)
            if " " in k and first not in self._n and first not in NOT_NAMES:
                self._n[first] = self._n[k]
        return self._n[k]

    @staticmethod
    def _without_skipped(words: list[str]) -> tuple[int, str]:
        """(how many words at the start were skipped, the rest). Skips the greeting, the month, the title and the
        product, and the linking word left after them ("Excel da Fernanda" → "Fernanda")."""
        k = 0
        while k < len(words) and (_key(words[k]) in SKIP
                                     or (k > 0 and re.fullmatch(NAME_LINKERS, words[k].lower()))):
            k += 1
        return k, " ".join(words[k:])

    def learn(self, text) -> None:
        """Finds the names in a text (heuristic and list) without replacing anything; it lets the whole conversation be
        seen before masking, so that a name found in the middle also holds at the start of an earlier sentence."""
        if not isinstance(text, str):
            return
        text = unicodedata.normalize("NFC", text)
        for m in NAME_BEFORE_EMAIL.finditer(text):  # before the e-mail goes
            rest = self._without_skipped(m.group(1).split())[1]
            if rest:
                self._number(rest)
        text = self._without_data(text, count=False)
        self._lowercase.update(_key(p) for p in LOWERCASE.findall(text))
        for m in NAME_IN_TEXT.finditer(text):
            words = m.group(1).split()
            k, rest = self._without_skipped(words)
            if not rest:
                continue
            signal = _has_signal(text[:m.start()], words[:k], rest, text[m.end():])
            if signal:
                self._number(rest)
            elif signal is None:
                self._pending.setdefault(_key(rest), rest)
        key = _without_accents(text).casefold()
        for name in self._list:
            if re.search(rf"(?<!\w){re.escape(name)}(?!\w)", key):
                self._number(name)

    def _decide_pending(self) -> None:
        """The word with a label and without the common-noun proof (the same word in lowercase in the conversation) is a name."""
        for key, rest in sorted(self._pending.items()):
            if key not in self._lowercase:
                self._number(rest)

    def _replace_names(self, text: str) -> str:
        self._decide_pending()
        known = sorted(self._n, key=lambda n: -len(n))
        if known:
            # a known name anywhere, without accents and without case; the map takes each finding back to the
            # positions in the original
            base, positions = _fold(text)
            found = []
            space = r"\s+"
            for name in known:
                # the name pattern outside the f-string: up to Python 3.11, its expression does not accept a backslash
                name_pattern = re.escape(name).replace(chr(92) + " ", space)
                for m in re.finditer(rf"(?<![\w\\/.@-]){name_pattern}(?![\w@])", base):
                    start, end = positions[m.start()], positions[m.end() - 1] + 1
                    while end < len(text) and not _fold(text[end])[0]:  # the loose accent at the end of the name goes along
                        end += 1
                    found.append((start, end, name))
            found.sort(key=lambda a: (a[0], -(a[1] - a[0])))
            out, end = [], 0
            for start, f, name in found:
                if start < end:
                    continue
                out.append(text[end:start])
                out.append(f"[pessoa-{self._n[name]}]")
                self.counts["nome"] += 1
                end = f
            out.append(text[end:])
            text = "".join(out)
        return text

    # -------------------------------------------------------------- data

    def _count(self, kind: str, count: bool, n: int = 1) -> None:
        if count:
            self.counts[kind] += n

    def _without_data(self, t: str, count: bool = True) -> str:
        def replace(kind: str, marker: str):
            def f(m: re.Match) -> str:
                self._count(kind, count)
                return marker(m) if callable(marker) else marker
            return f

        t = PRIVATE_KEY.sub(replace("credencial", "[credencial]"), t)
        t = URL_WITH_PASSWORD.sub(replace("credencial", lambda m: m.group(1) + "[credencial]@"), t)
        t = BEARER.sub(replace("credencial", lambda m: m.group(1) + " [credencial]"), t)
        t = PASSWORD_IN_COMMAND.sub(replace("credencial", lambda m: m.group(1) + "[credencial]"), t)
        t = PASSWORD_GLUED.sub(replace("credencial", lambda m: m.group(1) + "[credencial]"), t)
        t = SECRET_VARIABLE.sub(replace("credencial", lambda m: m.group(1) + m.group(2) + "[credencial]"), t)
        t = SECRET_NAME.sub(replace("credencial", lambda m: m.group(1) + m.group(2) + "[credencial]"), t)
        # the name before the e-mail is found in `aprender`; here the e-mail goes
        t = EMAIL.sub(replace("email", "[email]"), t)
        t = MENTION.sub(replace("usuario", "[usuario]"), t)
        t = GIT_USER.sub(replace("usuario", lambda m: m.group(1) + "[usuario]"), t)
        t = DOMAIN_LOGIN.sub(replace("usuario", lambda m: m.group(1) + "\\[usuario]"), t)
        t = PROJECT_FOLDER.sub(replace("caminho_usuario", lambda m: m.group(1) + "[usuario]"), t)
        t = USER_PATH.sub(replace("caminho_usuario", lambda m: m.group(1) + "[usuario]"), t)
        t = TOKEN_BASE64.sub(replace("credencial", "[credencial]"), t)
        t = LONG_TOKEN.sub(lambda m: replace("credencial", "[credencial]")(m) if _looks_like_key(m)
                            else replace("id_longo", "[id-longo]")(m), t)
        t = CPF.sub(replace("documento", "[documento]"), t)
        t = CNPJ.sub(replace("documento", "[documento]"), t)
        t = PASSPORT.sub(replace("documento", lambda m: m.group(1) + "[documento]"), t)
        kept: list[str] = []

        def keep(m: re.Match) -> str:
            kept.append(m.group(0))
            return chr(0xE000 + len(kept) - 1)

        t = DATETIME.sub(keep, t)

        def number(m: re.Match) -> str:
            if sum(c.isdigit() for c in m.group(0)) >= MIN_DIGITS:
                self._count("numero_longo", count)
                return "[numero]"
            return m.group(0)

        t = NUMBER.sub(number, t)
        return re.sub("[-]", lambda m: kept[ord(m.group(0)) - 0xE000]
                      if ord(m.group(0)) - 0xE000 < len(kept) else m.group(0), t)

    def text(self, t):
        """The masked text (what is not text comes back as it came)."""
        if not isinstance(t, str) or not t:
            return t
        t = unicodedata.normalize("NFC", t)
        self.learn(t)
        return self._replace_names(self._without_data(t))


# structural fields of the event, which never have conversation text
PROTECTED_FIELDS = {"id", "type", "at", "agent", "agent_id", "tool_use_id", "request_tool_use_id", "tool", "source",
                    "step", "via", "shown", "name", "widget", "truncated", "end_of_turn", "decision", "attachments",
                    "from_stop", "multiple", "other", "input_tokens", "output_tokens", "cache_read_tokens", "turns"}
# the protected fields that are names coming from outside (the tool, the skill, the agent): they pass through the
# mask after the text; the common tool name (`Read`, `mcp__servidor__acao`) has nothing to replace and comes back the same
IDENTIFIER_FIELDS = ("tool", "name", "agent")
UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def _texts(value, out: list) -> None:
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, list):
        for v in value:
            _texts(v, out)
    elif isinstance(value, dict):
        for v in value.values():
            _texts(v, out)


def _apply(value, m: Mask):
    if isinstance(value, str):
        return m.text(value)
    if isinstance(value, list):
        return [_apply(v, m) for v in value]
    if isinstance(value, dict):
        return {k: _apply(v, m) for k, v in value.items()}
    return value


def mask_conversation(lines: list[dict], names=None) -> list[dict]:
    """A masked copy of the conversation (header on line 1): all the texts of the events and the header's warnings.
    First it finds the names in the whole conversation, then it replaces. The header gets `mascara` with the version,
    the types and the count (without any value)."""
    m = Mask(names)
    out = copy.deepcopy(lines)
    texts: list[str] = []
    for ev in out[1:]:
        _texts({k: v for k, v in ev.items() if k not in PROTECTED_FIELDS}, texts)
    _texts(out[0].get("warnings") if out else [], texts)
    for t in texts:
        m.learn(t)
    refs: dict[str, str] = {}
    for ev in out[1:]:
        for k in list(ev):
            if k not in PROTECTED_FIELDS:
                ev[k] = _apply(ev[k], m)
        # phase 7 critique: the name of the tool, the skill and the agent comes from the telemetry and may carry an
        # e-mail, a number or a name from the list ('mcp__<servidor>__', the skill the person created). It passes
        # through the mask; the name it does not change (the profile's tools, the conductor's) stays as it came
        for k in IDENTIFIER_FIELDS:
            if isinstance(ev.get(k), str):
                ev[k] = m.text(ev[k])
        # the telemetry's `fonte.uuid` is the reference to the source file (`<caminho>:<linha>`), which may have the
        # e-mail in the path: it becomes a number per conversation (same record, same number). A transcript's UUID stays
        source = ev.get("source")
        if isinstance(source, dict) and isinstance(source.get("uuid"), str) and not UUID.fullmatch(source["uuid"]):
            source["uuid"] = refs.setdefault(source["uuid"], f"ref-{len(refs) + 1}")
    if out:
        header = out[0]
        header["warnings"] = _apply(header.get("warnings") or [], m)
        header["mask"] = {"version": VERSION, "applied": True, "types": list(TYPES), "counts": dict(m.counts)}
    return out


# ----------------------------------------------------------------------------------------- the check after the mask

# The local list of values that must not be left (outside git; in phase 1, in
# `construcao-pmo/marcos/M26/fase1-local/valores-proibidos.json`, written by the orchestrator): a JSON with these keys,
# each one a list of texts. The caller reads the file (the `rodar.py selecionar`, 1d); here it is only checked.
FORBIDDEN_KEYS = ("names", "users", "emails", "organizations")
# the length from which a value is also searched inside other words (below it, only as a word, so that a short
# acronym does not match pieces of hashes and ids and stop every session)
INSIDE_NAME_PART = 4
INSIDE_VALUE = 5


def _compact(t: str) -> str:
    """Letters and digits only: `fulano.silva`, `fulano-silva` and `fulanosilva` become equal."""
    return re.sub(r"[^a-z0-9]", "", t)


def _as_word(value: str, base: str) -> int:
    return len(re.findall(rf"(?<![a-z0-9]){re.escape(value)}(?![a-z0-9])", base))


def check(content, forbidden: dict) -> int:
    """How many values from the list were left in the already masked `conteudo` (a text, a list or the whole
    conversation, with all fields, the protected ones too). Returns only the count, never the value or where: with any
    leftover, the caller stops and stores nothing.

    The search ignores case and accents and goes into identifiers (round 2 of 7a, R2-1):
      - `names`: each part of the name with 3 letters or more, alone ("Carla", "Mendes"), as a word ("Ana" does not
        match "banana"); the part with 4 letters or more, also inside other words, without separator
        (`relatorioDaCarla`). A name whose parts are all short is searched whole, as a word;
      - `users`, `organizations` and `emails` (whole and the part before the at sign): compared without any
        separator, on both sides (`fulanosilva` matches `fulano.silva`), inside other words with 5 characters or
        more, and as a word below that.

    The false alarms this brings err on the safe side: the caller stops and shows the count."""
    if not isinstance(forbidden, dict) or not set(forbidden) <= set(FORBIDDEN_KEYS) or any(
            not isinstance(v, list) or not all(isinstance(x, str) for x in v) for v in forbidden.values()):
        raise ValueError("lista de valores proibidos fora do formato: um objeto com names, users, emails e "
                         "organizations, cada um uma lista de textos")
    texts: list[str] = []
    _texts(content, texts)
    base = "\n".join(_fold(unicodedata.normalize("NFC", t))[0] for t in texts)
    compact = _compact(base)
    leftovers = 0
    for name in forbidden.get("names", []):
        # the linking word ("dos", "del") is not searched alone: it would match every text in Portuguese
        parts = [p for p in _compact_parts(name) if len(p) >= 3 and not re.fullmatch(NAME_LINKERS, p)]
        if not parts and _compact_parts(name):  # "Li Bo": the whole name, with or without separator, as a word
            pattern = r"[\s._@-]*".join(re.escape(p) for p in _compact_parts(name))
            leftovers += len(re.findall(rf"(?<![a-z0-9]){pattern}(?![a-z0-9])", base))
        for p in parts:
            leftovers += compact.count(p) if len(p) >= INSIDE_NAME_PART else _as_word(p, base)
    values = list(forbidden.get("users", [])) + list(forbidden.get("organizations", []))
    for email in forbidden.get("emails", []):
        values += [email, email.split("@")[0]]
    for value in values:
        target = _compact(_key(value))
        if target:
            leftovers += compact.count(target) if len(target) >= INSIDE_VALUE else _as_word(target, base)
    return leftovers


def _compact_parts(name: str) -> list[str]:
    return [_compact(p) for p in _key(name).split() if _compact(p)]
