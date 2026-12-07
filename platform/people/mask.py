"""The mask for names and sensitive data of the people enablement module (M26, front 1b; D85).

Origin and licence: parts of the data patterns (the CPF check digits, the RG, the US SSN, the UK National Insurance
number, the IBAN, the IPv4 address, the date of birth, the JWT and the wider passport number) are ported from the
Command Centre's PII detection (`lib/pii/detect.ts`, Apache License 2.0); see the NOTICE file at the repository root.

Runs in the core, before the judge and the discovery: no real conversation text reaches a model without passing here.
It is bilingual: conversations in English and in Portuguese are masked alike (the secret words, the documents, the
greetings, titles, introductions, header labels and closings of both languages).

The text comes in as NFC (the composed form), and the name search without accents and without case keeps, letter by
letter, where each letter was in the original: the cut never moves, not even with a decomposed accent or with `ß`
(feedback from 7a on 1b).

What it replaces, in this order (the types in `TYPES`):
  - `credential` (`[credential]`): private key block (PEM, also PGP, also cut before its END line); user and password
    in a URL (a connection string, also with a placeholder password: the user never stays); the well-known key shapes
    (`AKIA`/`ASIA` access key ids, `ghp_`, `xoxb-`, `AIza`, `sk_live_`); `Bearer <token>`; the JWT; the key with periods
    (`SG.<id>.<secret>`, `ya29.`); the secret environment variable (`PGPASSWORD=`, `DB_PASS=`, of any length); the
    value after a secret name, also inside an identifier (`senha:`, `token=`, `aws_secret_access_key =`, "a senha do
    banco é", "the password for the database is", "api key:"), also quoted with spaces, and never a second label
    ("a senha é senha: X" takes the value after it); after the bare "key" or "chave", only a value with a letter and
    a digit, 8 characters or more; the placeholder the person wrote in place of the value (`****`, `<sua-senha>`) is
    kept; the numeric password and PIN ("a senha é 4821", "o PIN do
    cartão é 4821"); the password with no separator when it mixes letters and digits ("usa a senha Xy7#pq9z"); the
    value after any secret label with only a space ("the token is token Abc123XyZ789") or after a label and a short
    phrase on the same line ("the password is below: X", "a senha está abaixo: X", up to 6 words and 40 characters),
    when it looks like a secret (a letter and a digit or a symbol, 6 characters or more after a password name and 8
    after the other labels); a word that only describes the secret ("password: required", "the token is expired")
    and the key column of a table ("foreign key: fk_order_2026") stay; these two rules never start at a label inside
    a placeholder or an identifier (`<SECRET>`, `$APP_MASTER_KEY`, `credential.helper`), never cross a URL, a path or
    code, and never read "PASS" in capitals (a test result) or the bare "pass" (a verb) as a password; after
    "credential" or "credencial", in every rule, only a secret-looking value goes ("if a credential is pasted"
    stays); a value that is already a marker, a known name or a long id is never turned into `[credential]`; the bare
    "key" or "chave" takes a value after ":" or "=", or a key-like value right after it, and never a document id
    (`"chave": "12_345678A"`), a key file name (`id_ed25519`) or a fingerprint (`SHA256:...`); the
    long token mixing letters and digits (20 characters or more) with a known key prefix (`TOKEN_PREFIX`) and the
    base64 with `/` or `+` (cloud keys);
  - `long_id` (`[long-id]`): the long token without that prefix (UUID, hash, file or table name with a year): it
    disappears from the text, like the credential, but it is not a credential signal in discovery;
  - `email` (`[email]`);
  - `user` (`[user]`): the mention (`@fulano`), the git `user.name` and the domain login (`DOMAIN\\user`);
  - `user_path` (`[user]`): the folder after `Users`, `Usuários` or `home` (also `home$`) in a path, the `~user/`,
    and the rest of the name of the Code project folder after `-Users-` (`C--Users-<user>-...`), where there is no way
    to know where the user name ends;
  - `document` (`[document]`): CPF and CNPJ with full punctuation; with part of it, only with valid check digits (also
    the alphanumeric CNPJ, fully punctuated; the bare 14 digits only after the word CNPJ); the payment card (in groups,
    or together after a card word, with the issuer's prefix and length and a valid Luhn digit); the RG after its label
    ("RG", "identidade", "registro geral"; also with the issuing state, "RG MG-12.345.678"), and without the label
    only as `12.345.678-9` with the right São Paulo check digit; the
    SSN, the UK National Insurance number and the date of birth after their label (the NINO also alone, in its compact
    uppercase form); the number after "passaporte"/"passport";
  - `long_number` (`[number]`): the IBAN; the IPv4 address (not after "version", "seção" and the like); 8 digits or
    more, together or with separators (phone, account, the number that fails the card or document check, the
    unlabeled `123-45-6789`), outside date and time;
  - `name`: the names on the Installation's list (in memory only) and those from the heuristic, replaced by
    `[person-N]`, stable within the conversation. The heuristic finds the sequence of capitalized words and only
    replaces it with one of these signals (feedback from 7a on the mask, rounds 3 and 4):
      - one of its words is a common first name (`first_names.py`, data only, nobody's name; Portuguese, Spanish and
        English): "Carla Mendes", "Responsável: Teodora", "- Bruno", "Owner: Megan";
      - it comes after a title ("Dra.", "Sr.", "Mr.", "Miss") or a greeting ("Oi", "Bom dia", "Hi", "Dear", "Good
        morning");
      - it comes after an introduction ("my name is", "I'm", "this is", "meu nome é", "me chamo", "eu sou"); after
        "my name is", "call me", "meu nome é" and "me chamo", also in lowercase ("meu nome é quitéria");
      - it comes right after, with no punctuation in between, a lowercase article or preposition ("com o", "para a",
        "da", "with", "to");
      - it comes before an e-mail;
      - it is on the Installation's list of names;
      - and, only if none of its words is in `NEVER_NAMES` (the v2 signals, back in v4): it is in the middle of the
        sentence, after a word and not after a colon ("que Edinaldo fez", "ask Jucelino"); it has two words or more
        ("Quitéria Bastos"); it comes after a header label ("Para:", "Responsável:", "Reviewer:"); or it is the
        signature, alone on the line below a closing ("Abraços,", "Um abraço,", "Thanks,", "Best regards,", "-- ").
    The start of the sentence, of the line, of the list item (also the numbered one, "3)") and, since v5, of the cell
    in a table's header row (the one above the "|---|") is not a signal: the lone word there only goes with one of the
    signals above.
    Since v5 (rule B of 3e-r1, in 7a's narrow form), the lone word followed by a one-letter label (not "I" or "E") or
    by a number, with no period, slash or hyphen after it ("o Fornecedor A", "Lote 3"), only stops being a name if the
    same word appears in lowercase in the conversation ("o fornecedor"). The first name from the list, the title, the
    header label and the closing still count. Privacy before recall: when in doubt, mask.
    Every occurrence of a name already found in the same conversation goes too, including at the start of the
    sentence; the first name of an already seen name ("Ana", after "Ana Souza") gets the same N.

    Never a name: the month, the weekday, the cardinal points, title and section words (`NEVER_NAMES`, in both
    languages), the greeting, the title and the products in `PRODUCTS` ("Excel", "Power BI"), which the heuristic
    skips before deciding; and the sequence that starts with an organization word (`ORGANIZATIONS`: "Observatório do
    ...", "Banco ...", "University of ...").

**The limit is written down:** the heuristic errs both ways. It replaces words that are not names (a department after
"o" or "da", "Receita Federal", the "Inserir" menu in the middle of the sentence) and lets through what is in
`tests/fixtures/people/mask_false_negatives.json` (the name not on the list, alone, at the start of the sentence or in
the vocative). That is why there is the second barrier, `check`: after masking, it
searches the result for the local list of forbidden values and returns only how many were left; with any of them, the
caller stops. And the judge's finding never copies the person's text and stays only in their folder or in the
restricted storage.

**The raw value does not leave here:** no function stores, prints or puts in an error message what it replaced.
Outside the masked text, only the count per type leaves (and, from the check, the count of leftovers). The list of
names and the name → N table live only in the memory of a `Mask`.

Standard library only.
"""

from __future__ import annotations

import copy
import re
import unicodedata

from first_names import FIRST_NAMES

# 14: a command-line flag after a label ("os tokens `--saida1/--saida2`") is not a secret, a document id of capital
# words and numbers joined by underscores (`"chave": "ABCD_12345678_1234"`) is not a key, and the phrase after a
# label ends where a new clause starts ("a credencial é de UAT e o destino é `x-2`");
# 13: a label inside a placeholder or an identifier (`<SECRET>`, `$APP_MASTER_KEY`, `credential.helper`) does not
# open the v12 rules, whose phrase never crosses a URL, a path or code; "PASS" in capitals is a test result and the
# bare lowercase "pass" a verb; after "credential"/"credencial", in every rule, only a secret-looking value goes; a
# marker, a known name and a long id never become `[credential]`; the bare "key"/"chave" takes a value only after ":"
# or "=" or a key-like value right after it, and never a document id, a key file name or a fingerprint;
# 12: the value after any secret label with only a space between them ("the token is token X"), and after a label,
# a short phrase and a colon or a link verb ("the password is below: X"), when it looks like a secret; "credential"
# and "credencial" are secret labels; a closed list of words that describe a secret is not taken for one ("password:
# required", "the token is expired"); the key column of a table after "foreign key:" stays;
# 11: the URL with a user and a placeholder password is masked whole again (the user never stays), the value after a
# second secret label ("a senha é senha: X") goes, the bare "key"/"chave" label takes a value with letters and digits,
# and the known key shapes (`AKIA`, `ghp_`, `xoxb-`, `AIza`, `sk_live_`) go even without a digit;
# 10: a secret the person already replaced with a placeholder (`****`, `xxxx`, `<password>`) is kept, not marked as
# a credential; 9: CPF and CNPJ by check digit in partial punctuation, the alphanumeric CNPJ, the RG forms, the Luhn-checked card as
# a document, more key formats and the cut PEM block; 8: today's markers and types, and the mask bilingual (English
# and Portuguese; patterns ported from the Command Centre); 7: `tool`, `name` and `agent` masked and the path
# `source.uuid` replaced (phase 7); 6: the `long_id` (pessoas-2 from the 0.12.2 audit); 5: rule (B) of 3e-r1
VERSION = "14"
TYPES = ("credential", "long_id", "email", "user", "user_path", "document", "long_number", "name")

_UPPER = "A-ZÀ-ÖØ-Þ"
_LOWER = "a-zß-öø-ÿ"
WORD = rf"[{_UPPER}][{_LOWER}]+(?:-[{_UPPER}][{_LOWER}]+)?"
# the "e" does not link: "Carla e Bruno" are two people
NAME_LINKERS = r"(?:de|da|do|dos|das|di|du|van|von|del|della|of)"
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
    "team", "all", "everyone", "the", "introduction", "conclusion", "background", "objective", "objectives",
    "context", "attachment", "attachments", "table", "chart", "figure", "items", "proposal", "news", "deadline",
    "deadlines", "region", "sales", "task", "tasks", "next", "steps", "references", "topics", "result", "results",
    "highlights", "risks", "issues", "decisions", "goals", "scope", "minutes", "update", "updates", "action",
    "actions",
}
# the first word of an organization name: the sequence that starts with it is not a person
ORGANIZATIONS = {
    "observatorio", "instituto", "universidade", "faculdade", "banco", "secretaria", "ministerio", "associacao",
    "fundacao", "conselho", "departamento", "diretoria", "gerencia", "empresa", "grupo", "comite", "prefeitura",
    "governo", "tribunal", "hospital", "escola", "centro", "agencia", "camara", "sindicato", "cooperativa",
    "companhia", "university", "institute", "department", "bank", "ministry", "council", "foundation", "committee",
    "office", "group", "school", "college", "agency", "hospital", "company", "corporation", "association",
    "government", "court", "division", "union", "board",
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
             "obrigado", "obrigada", "valeu", "thanks", "bom", "boa", "dia", "tarde", "noite", "good", "morning",
             "afternoon", "evening", "greetings", "hiya"}
# the title before the name: it is not a name, and its period does not end the sentence
ABBREVIATIONS = {"sr", "sra", "srta", "dr", "dra", "prof", "profa", "eng", "mr", "mrs", "ms", "mx", "miss", "sir",
                 "dona"}
ABBREVIATION_AT_END = re.compile(rf"(?i)\b(?:{'|'.join(sorted(ABBREVIATIONS))})\.\s*$")
# common products and brands in a work conversation, capitalized in the middle of the sentence: they do not become
# [person-N] (the list is short on purpose; what is missing goes out as a person, the safe side)
PRODUCTS = {"excel", "word", "powerpoint", "outlook", "teams", "power", "sharepoint", "onedrive", "office", "windows",
            "google", "gmail", "sheets", "docs", "drive", "slides", "chrome", "python", "java", "javascript",
            "typescript", "linux", "mac", "macos", "iphone", "android", "zoom", "slack", "notion", "jira",
            "confluence", "trello", "miro", "figma", "canva", "tableau", "looker", "markdown", "pdf", "copilot",
            "chatgpt", "gemini", "anthropic", "cowork"}

_EMAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
EMAIL = re.compile(_EMAIL)
NAME_BEFORE_EMAIL = re.compile(_BEFORE + rf"({SEQUENCE})\s*[<(\[]?\s*(?={_EMAIL})")
_PEM_LABEL = r"(?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?"
# the search for the END stops at the next BEGIN: many cut blocks in one text do not make it quadratic
PRIVATE_KEY = re.compile(rf"-----BEGIN {_PEM_LABEL}-----(?:(?!-----BEGIN ).)*?-----END {_PEM_LABEL}-----", re.S)
# the block cut before its END line (a pasted fragment): the BEGIN line and the base64 or header lines right after it
# (also with the escaped `\n` or `\r\n` of a JSON string). Only with a body: a first base64 line of 16 characters or
# more, so that the BEGIN line alone, quoted in prose, stays. The first line of ordinary text ends it, and the line
# break before it stays
_PEM_BREAK = r"[ \t]*(?:\r?\n|\\r\\n|\\n)[ \t]*"
_PEM_HEADER = r"(?:Proc-Type|DEK-Info|Comment|Version):[^\n\\]*"
_PEM_LINE_END = r"(?=[ \t]*(?:\r?\n|\\r\\n|\\n|[\"']|$))"
PRIVATE_KEY_OPEN = re.compile(rf"-----BEGIN {_PEM_LABEL}-----(?:{_PEM_BREAK}{_PEM_HEADER})*"
                              rf"{_PEM_BREAK}[A-Za-z0-9+/=]{{16,}}{_PEM_LINE_END}"
                              rf"(?:{_PEM_BREAK}(?:{_PEM_HEADER}|[A-Za-z0-9+/=]+{_PEM_LINE_END}))*")
# the user may be empty (`redis://:<password>@host`); the password may have an `@` (the last one before the host ends
# it). The scheme has at most 32 characters: unbounded, a long run of letters and periods made the search quadratic
URL_WITH_PASSWORD = re.compile(r"(\b[a-zA-Z][a-zA-Z0-9+.-]{0,31}://)[^\s/:@]*:[^\s/]+@")
BEARER = re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]{8,}")
# the secret environment variable, in uppercase: the value goes with any length (`DB_PASS=Xy7#pq`)
SECRET_VARIABLE = re.compile(r"\b([A-Z][A-Z0-9_]*(?:PASS|PASSWD|PASSWORD|PWD|SECRET|TOKEN|KEY)[A-Z0-9_]*)"
                              r"(\s*=\s*)([\"']?)(?!\[)([^\s\"']+)\3")
# the secret name, alone or inside an identifier (`aws_secret_access_key`), "a senha do banco é" and "the password
# for the database is". Which values go is decided in `_secret_value` (the value has 4 characters or more, 3 right
# after `=`; only digits only after a password name, so `max_tokens: 4096` stays; after "was"/"era" or a spaced key
# name, "the API key is missing", only with a digit or a symbol)
_SECRET_WORDS = (r"password|passwd|passphrase|passcode|pwd|pass(?![a-z])|senha|palavra-passe|token|secret|segredo|"
                 r"credentials?|credencia(?:l|is)|"
                 r"api[_ -]?key|chave[_ -]?(?:de[_ -]?)?api|access[_ -]?key|private[_ -]?key|secret[_ -]?key")
_STRONG_NAME = re.compile(rf"(?i){_SECRET_WORDS}")
# the bare "key" and "chave" are a secret label too, but they also name ordinary things (`partition key: event_date`):
# after them only a value with a letter and a digit, 8 characters or more, goes (`_secret_value`)
_LABEL_WORDS = rf"{_SECRET_WORDS}|(?<![a-z])(?:key|chave)(?![a-z])"
# the value is never itself a second secret label ("a senha do banco é senha: X", "the password is password X"):
# the search goes on and takes the value after that label
_NOT_A_LABEL = rf"(?![\w.-]*?(?:{_LABEL_WORDS})[\w.-]*\s*[:=])(?!(?:{_LABEL_WORDS})[ \t]+\S)"
SECRET_NAME = re.compile(
    rf"(?i)(?<![\w.-])([\w.-]*?(?:{_LABEL_WORDS})[\w.-]*"
    r"(?:\s+(?:do|da|de|dos|das|of|for|to)(?:\s+(?:the|my|our|o|a|os|as|meu|minha|nosso|nossa))?\s+[\w-]+)?)"
    r"(\s*[:=]\s*|\s+(?:é|e|is|was|era)(?:[ \t]*:)?\s+)([\"']?)(?!\[)" + _NOT_A_LABEL + r"([^\s\"',;]{3,})\3")
_PASSWORD_NAME = re.compile(r"(?i)password|passwd|passcode|pwd|senha")
_LETTER_AND_DIGIT = re.compile(r"(?=.*[A-Za-z])(?=.*\d).{8,}")
_SPACED_KEY = re.compile(r"(?i)\b(?:api|access|private|secret)\s+key\b")
# the quoted value with spaces after a secret name (`password: "correct horse battery"`; the Command Centre's
# generic secret)
SECRET_QUOTED = re.compile(rf"(?i)(?<![\w.-])([\w.-]*?(?:{_SECRET_WORDS})[\w.-]*\s*[:=]\s*)([\"'])(?!\[)"
                           r"(?=[^\"'\n]*\s)([^\"'\n]{4,}?)\2")
# the PIN and the numeric passcode: only digits, 4 to 8 ("o PIN do cartão é 4821", "pin: 4821")
PIN = re.compile(r"(?i)(\bpin(?:\s+(?:do|da|de|of|for)(?:\s+(?:the|my|o|a|meu|minha))?\s+[\w-]+)?"
                 r"(?:\s*[:=]\s*|\s+(?:é|e|is|was|era)\s+))\d{4,8}(?![\w])")
# the password with no separator ("usa a senha Xy7#pq9z", "the password Xy7#pq9z works"): only a value with a letter
# and a digit, 6 characters or more
PASSWORD_BARE = re.compile(r"(?i)(\b(?:password|passwd|passcode|senha)[ \t]+)(?!\[)"
                           r"(?=[^\s\"',;]*\d)(?=[^\s\"',;]*[A-Za-z])[^\s\"',;]{6,}")
# the placeholder the person wrote in place of the secret (`password=****`, `senha: xxxxx`, `<sua-senha>`): it is not a
# credential, and replacing it with `[credential]` would turn the person's care into a pasted password for the judge
PLACEHOLDER_SECRET = re.compile(r"[*xX•·.]{3,}|<[^<>\s]{1,40}>")


def _placeholder_secret(matched: str, out: str) -> bool:
    """Whether the part of a credential match that the marker removes is only a placeholder. The marker keeps a prefix
    and a suffix of the match around `[credential]`; what lies between them in the match is the secret, whole: a
    value with anything besides the placeholder (a user before a colon, `joao:****`) is masked."""
    if "[credential]" not in out:
        return False
    before, after = out.split("[credential]", 1)
    if not (matched.startswith(before) and matched.endswith(after)):
        return False
    secret = matched[len(before):len(matched) - len(after)].strip().strip("\"'")
    return bool(PLACEHOLDER_SECRET.fullmatch(secret))


# The words that describe a secret, or go on the sentence, after its label: they are not the secret ("password:
# required", "A senha: precisa ter...", "Type your password: then...", "the token is expired", "a senha é forte").
# A closed list, compared without case, after an unquoted value and a link other than "=": any other word, also a
# dictionary word ("password: sunshine", "senha: banana", "hunter2"), is still masked, because it could be the password
_DESCRIBES_A_SECRET = {
    # English
    "required", "optional", "mandatory", "needed", "needs", "requires", "must", "should", "will", "would", "could",
    "cannot", "might", "then", "when", "where", "which", "what", "that", "this", "these", "those", "with", "without",
    "from", "into", "here", "there", "below", "above", "follows", "following", "attached", "none", "empty", "blank",
    "unknown", "unset", "hidden", "masked", "redacted", "changed", "updated", "reset", "expired", "expires", "revoked",
    "rotated", "invalid", "valid", "wrong", "incorrect", "correct", "missing", "weak", "strong", "same", "different",
    "please", "enter", "type", "click", "also", "still", "already", "only", "just", "being", "stored", "saved", "sent",
    "shared", "leaked", "exposed", "compromised", "generated", "created", "case-sensitive",
    # Portuguese
    "obrigatória", "obrigatorio", "obrigatório", "obrigatoria", "opcional", "necessária",
    "necessario", "necessário", "necessaria", "precisa", "precisam", "deve", "devem", "pode", "podem", "então",
    "entao", "depois", "quando", "onde", "qual", "aqui", "abaixo", "acima", "segue", "seguinte", "anexa", "anexo",
    "nenhuma", "nenhum", "vazia", "vazio", "desconhecida", "desconhecido", "oculta", "oculto", "mascarada",
    "mascarado", "alterada", "alterado", "trocada", "trocado", "atualizada", "atualizado", "redefinida",
    "redefinido", "resetada", "resetado", "expirada", "expirado", "expirou", "vencida", "vencido", "venceu",
    "revogada", "revogado", "inválida", "invalida", "inválido", "invalido", "válida", "valida", "válido", "valido",
    "errada", "errado", "incorreta", "incorreto", "correta", "correto", "faltando", "fraca", "fraco", "forte",
    "segura", "seguro", "mesma", "mesmo", "nova", "novo", "antiga", "antigo", "digite", "informe", "clique",
    "insira", "coloque", "também", "tambem", "ainda", "apenas", "esta", "essa", "este", "esse", "está", "estava",
    "será", "seria", "foi", "para", "sem", "com", "enviada", "enviado", "gerada", "gerado", "criada", "criado",
    "vazou", "vazada", "vazado", "exposta", "exposto",
}


def _describes_a_secret(value: str) -> bool:
    return value.rstrip(".,:;!?)").casefold() in _DESCRIBES_A_SECRET


# The key column of a table ("foreign key: fk_order_2026", "chave estrangeira: fk_pedido_2026"): the bare "key" or
# "chave" with a table-key word before (English) or after (Portuguese), and a value in lowercase snake_case with an
# underscore. Only this narrow shape stays; any other value after these labels goes
_TABLE_KEY_BEFORE = re.compile(r"(?i)\b(?:foreign|primary|partition|sort|unique|composite|surrogate|natural|"
                               r"clustering|cluster|distribution|hash|range|join|lookup|candidate|alternate)"
                               r"[ \t]+$")
_TABLE_KEY_AFTER = re.compile(r"(?i)s?[ \t]+(?:estrangeira|prim[aá]ria|[uú]nica|composta|substituta|natural|"
                              r"candidata|de[ \t]+(?:parti[cç][aã]o|ordena[cç][aã]o|jun[cç][aã]o))\b")
_SNAKE_IDENTIFIER = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+")
_BARE_KEY = re.compile(r"(?i)key|chave")


def _table_key(text: str, label_start: int, label_end: int, value: str) -> bool:
    """Whether the label at `text[label_start:label_end]` is the bare key of a table and `value` its column."""
    return (bool(_BARE_KEY.fullmatch(text[label_start:label_end].rstrip("sS")))
            and bool(_SNAKE_IDENTIFIER.fullmatch(value.strip("\"'").rstrip(".,:;)")))
            and bool(_TABLE_KEY_BEFORE.search(text[max(0, label_start - 30):label_start])
                     or _TABLE_KEY_AFTER.match(text, label_end)))


def _secret_value(m: re.Match) -> bool:
    """Whether the value after the secret name (`SECRET_NAME`) is masked."""
    name, link, value = m.group(1), m.group(2), m.group(4)
    if len(value) < 4 and link.strip() != "=":
        return False
    if _credential_only(name) and not _looks_like_secret(value, _min_secret(name)):  # "the credential is provided"
        return False
    if _MASK_MARKER.search(value):  # (v13) "the token is **[person-12]**": a marker never becomes `[credential]`
        return False
    if not m.group(3) and link.strip() != "=" and _describes_a_secret(value):  # "password: required"
        return False
    if _table_key(m.string, m.start(1), m.end(1), value):  # "foreign key: fk_order_2026"
        return False
    if value.isdigit() and not _PASSWORD_NAME.search(name):  # `max_tokens: 4096`
        return False
    if not _STRONG_NAME.search(name) and not _LETTER_AND_DIGIT.fullmatch(value):  # `partition key: event_date`
        return False
    if not _STRONG_NAME.search(name) and _NOT_A_KEY.fullmatch(value):  # `"chave": "12_345678A"`, `id_ed25519`
        return False
    verb = link.strip().rstrip(":").strip().lower()  # "the password is: X" links like "is"
    weak_link = verb in ("was", "era") or (verb not in ("", ":", "=") and bool(_SPACED_KEY.search(name)))
    if weak_link and value.isalpha():  # "the token was expired", "the API key is missing"
        return False
    return True


# --- the value after a secret label with no colon right after it (v12) ---------------------------------------------
# The value has to look like a secret, not like a word: a letter and a digit, or a letter and a symbol inside it
# (`Senha@Forte`), with 6 characters or more after a password name (password, passwd, passcode, pwd, senha) and 8 or
# more after any other label; never an e-mail, a URL, a path or a version, which are not secrets (the e-mail and the
# path have their own markers), and (v13) never a key file name (`id_ed25519`, `deploy.pem`) or a key fingerprint
# (`SHA256:...`), which name a key without being it, and (v14) never a command-line flag (`--saida1`, also several
# joined by a slash)
_KEY_FILE = r"id_(?:rsa|dsa|ecdsa|ed25519)(?:\.pub)?|[\w.-]+\.(?:pem|pub|key|ppk|crt|cer|p12|pfx|der|asc|gpg)"
_FINGERPRINT = r"(?:sha1|sha256|sha384|sha512|md5):\S+"
_NOT_SECRET_SHAPE = re.compile(r"(?i)[a-z][a-z0-9+.-]*://\S*|[\w.+-]+@[\w-]+(?:\.[\w-]+)+\.?|v?\d+(?:\.\d+)+\.?|"
                               rf"(?:[/~]|[a-z]:[\\/])\S*|{_KEY_FILE}|{_FINGERPRINT}|--\S*")
_INNER_SYMBOL = re.compile(r"[!@#$%^&*+?~|][A-Za-z0-9]")
# (v13) a value with brackets, braces, parentheses, angle brackets, a backtick, a backslash or an ellipsis is code, a
# marker (`[person-12]`, `<SECRET>`) or cut text (`string…[1234 chars]`), not a secret; the bold or quoted ordinary
# word (`**pública**`, `` `nome` ``) is judged without its marks
_CODE_IN_VALUE = re.compile(r"[\[\]{}()<>`\\…]")
_MASK_MARKER = re.compile(r"\[(?:person-\d+|credential|long-id|email|user|document|number)\]")
_VALUE_MARKS = "\"'*_`"


def _looks_like_secret(value: str, min_len: int) -> bool:
    v = value.strip(_VALUE_MARKS)
    if len(v) < min_len or _NOT_SECRET_SHAPE.fullmatch(v) or _CODE_IN_VALUE.search(v):
        return False
    return bool(re.search(r"[^\W\d_]", v)) and bool(re.search(r"\d", v) or _INNER_SYMBOL.search(v))


def _min_secret(label: str) -> int:
    return 6 if _PASSWORD_NAME.search(label) else 8


# (v13) "credential", "credencial" and "credenciais" also name the subject of a sentence ("if a credential is
# pasted", "credencial: peça ao usuário"): after them, in every rule, only a value that looks like a secret goes
_CREDENTIAL_WORD = re.compile(r"(?i)credentials?|credencia(?:l|is)")
_ANY_LABEL = re.compile(rf"(?i){_LABEL_WORDS}")


def _credential_only(label: str) -> bool:
    """Whether the only secret word of `label` is "credential" (or its plural, or the Portuguese forms)."""
    return bool(_CREDENTIAL_WORD.search(label)) and not _ANY_LABEL.search(_CREDENTIAL_WORD.sub(" ", label))


# (v13) after the bare "key"/"chave", a value with only digits, underscores and one capital letter is a document id
# (`"chave": "12_345678A"`), and so is (v14) a value of capital words and numbers joined by underscores, with a word
# and a number (`ABCD_12345678_1234`, `DOC_2026_0042`); the key file name and the fingerprint name the key without
# being it
_ID_PART = r"(?:[A-Z]+|\d+)"
_NOT_A_KEY = re.compile(rf"[\d_]*[A-Z][\d_]*|(?=[A-Z_]*\d)(?=[\d_]*[A-Z]){_ID_PART}(?:_{_ID_PART})+|"
                        rf"(?i:{_KEY_FILE}|{_FINGERPRINT})")


def _bare_key(label: str) -> bool:
    return bool(_BARE_KEY.fullmatch(label.rstrip("sS")))


def _key_value(value: str) -> bool:
    """Whether a value after the bare "key"/"chave" with no colon looks like a key: letters and digits, 8 characters or
    more, and not an identifier in snake_case (`id_ed25519`), a document id or a key file name."""
    v = value.strip(_VALUE_MARKS)
    return (_looks_like_secret(v, 8) and bool(_LETTER_AND_DIGIT.fullmatch(v)) and not _SNAKE_IDENTIFIER.fullmatch(v)
            and not _NOT_A_KEY.fullmatch(v))


# the secret label at a word border, singular or plural; never inside a word ("monkey", "keyboard", "bypass"), never
# the `[credential]` marker itself and (v13) never a part of a placeholder or an identifier: not after a letter, a
# digit, `_`, `<`, `$`, `.`, `-`, `[` or a URL or path character, and not before a letter, a digit, `_`, `>` or a
# `.`, `-`, `/` or `\` that goes on the name (`<SECRET>`, `$APP_MASTER_KEY`, `credential.helper`, `git-credential`,
# `?token=`); the `DB_PASS=x` variable and the `aws_secret_access_key = x` name are `SECRET_VARIABLE` and `SECRET_NAME`
_LABEL_START = r"(?<![\w\[<$.\-/\\?&=#%])"
_LABEL_END = r"s?(?![\w>]|[.\-/\\]\w)"
SECRET_LABEL = re.compile(rf"(?i){_LABEL_START}(?:{_LABEL_WORDS}){_LABEL_END}")
# the label and the value with only a space between them ("the token is token Abc123XyZ789", "a chave Xy7pq9zA2",
# "o segredo Senha@Forte"); "the token is expired", "pass the ball" and "a chave é única" stay (no digit or symbol)
LABEL_BARE = re.compile(rf"(?i)({_LABEL_START}(?:{_LABEL_WORDS}){_LABEL_END}[ \t]+)([\"']?)(?!\[)([^\s\"',;]+)\2")


def _bare_secret(m: re.Match) -> bool:
    label = m.group(1).strip()
    value = m.group(3)
    if label.casefold() == "pass":  # (v13) the verb ("pass the ball") and the test result ("1 of 3 PASS")
        return False
    if LONG_TOKEN.fullmatch(value):  # (v13) left to the long token, which decides between key and long id
        return False
    if _bare_key(label) and not _key_value(value):  # (v13) "a chave id_ed25519", "a chave **pública**"
        return False
    return (_looks_like_secret(value, _min_secret(label))
            and not _table_key(m.string, m.start(1), m.start(1) + len(label), value))


# The label, a short phrase and then the value after a colon, an "=" or a link verb ("the password is below: X",
# "a senha está abaixo: X", "the token I used was: X", "my api key for staging is: X", "the password I chose is X").
# The window: at most 6 words and 40 characters between the label and the colon, on the same line, with no sentence
# end (". ", "!", "?", ";") and no value already masked in between. The value must look like a secret
# (`_looks_like_secret`); after a lead-in word ("below:", "abaixo:", "segue:", "here:"), any word of 4 characters or
# more that is not in `_DESCRIBES_A_SECRET`, because there the value can only be the secret
PHRASE_WORDS = 6
PHRASE_CHARS = 40
PHRASE_LINK = re.compile(r"(?i)[ \t]*[:=]|[ \t]+(?:is|are|was|were|é|e|era|foi|são|sao|eram)(?:[ \t]*:)?(?=[ \t])")
PHRASE_VALUE = re.compile(r"[ \t]*([\"']?)(?!\[)([^\s\"',;]*[^\s\"',;:])\1(?![^\s\"',;])")
SENTENCE_END = re.compile(r"[.!?;](?:\s|$)")
LEAD_IN = {"below", "here", "follows", "following", "attached", "abaixo", "aqui", "segue", "seguinte", "anexo",
           "anexa"}
# (v13) the window never crosses a URL, a path or code: a `/ ? & = # | \`, a backtick, a bracket, a parenthesis or a
# brace between the label and the link (`?tqx=out:csv`, `origin/feature/x:models`, `{key: .id, body: .body[0:80]}`)
PHRASE_CODE = re.compile(r"[/?&=#|\\`()\[\]{}]")
# (v14) nor a new clause: once the label has its own verb, a conjunction starts another subject, and the value after
# it belongs to that one ("a credencial é de UAT e o destino é `x-2`", "the token is new and the bucket is y-2026");
# "the password and the pin are: X" has no verb before the conjunction and still goes
NEW_CLAUSE = re.compile(r"(?i)(?:^|[ \t])(?:is|are|was|were|é|era|foi|são|sao|eram)[ \t][^\n]*?[ \t,]"
                        r"(?:e|and|mas|but|ou|or)[ \t]")


def _secret_after_phrase(t: str, label: re.Match):
    """The span of the secret value after `label` and a short phrase, or None."""
    name = label.group(0)
    if re.fullmatch(r"PASS(?:ES)?", name):  # (v13) the test result in capitals ("PASS=14", "[PASS in 0.83s]")
        return None
    bare_key, credential = _bare_key(name), _credential_only(name)
    # the colon is searched only inside the window (with room for spaces and the link verb), so that a long line with
    # many labels stays linear; the value after it is never cut
    value_end = 0
    for link in PHRASE_LINK.finditer(t, label.end(), label.end() + 2 * PHRASE_CHARS + 10):
        if link.start() < value_end:  # (v13) a colon inside a refused value is not a link (`SHA256:abc...`)
            continue
        gap = t[label.end():link.start()]
        words = gap.split()
        if (len(words) > PHRASE_WORDS or len(gap.strip()) > PHRASE_CHARS or SENTENCE_END.search(gap)
                or "\n" in gap or "[credential]" in gap or PHRASE_CODE.search(gap) or NEW_CLAUSE.search(gap + " ")):
            return None
        found = PHRASE_VALUE.match(t, link.end())
        if not found:
            continue
        value, value_end = found.group(2), found.end(2)
        if PLACEHOLDER_SECRET.fullmatch(value):
            return None  # the person hid it: kept
        colon = link.group(0).strip() in (":", "=")
        if bare_key and not colon:  # (v13) the bare "key"/"chave" takes a value only after ":" or "="
            continue
        if LONG_TOKEN.fullmatch(value) and not (colon and _PASSWORD_NAME.search(name)):
            continue  # (v13) left to the long token, except right after "password:"
        lead_in = bool(words) and words[-1].casefold() in LEAD_IN and not credential and not bare_key
        stripped = value.strip(_VALUE_MARKS)
        secret = (_key_value(value) if bare_key else _looks_like_secret(value, _min_secret(name))) or (
            lead_in and len(stripped) >= 4 and not _describes_a_secret(stripped)
            and not _NOT_SECRET_SHAPE.fullmatch(stripped) and not _CODE_IN_VALUE.search(stripped))
        if secret and not _table_key(t, label.start(), label.end(), value):
            return found.span(2)
    return None


def _sub_retrying(pattern: re.Pattern, text: str, accept, repl) -> str:
    """`pattern.sub`, but a match that `accept` refuses is tried again one character later, so that a refused value
    ("token token X") does not hide the label after it."""
    out, pos, last = [], 0, 0
    while True:
        m = pattern.search(text, pos)
        if not m:
            break
        if accept(m):
            out.append(text[last:m.start()])
            out.append(repl(m))
            last = pos = m.end()  # the label and the value: never empty
        else:
            pos = m.start() + 1
    out.append(text[last:])
    return "".join(out)


LONG_TOKEN = re.compile(r"(?<![\w-])(?=[A-Za-z0-9_-]*[A-Za-z])(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{20,}(?![\w-])")
# the long token is only `credencial` with a known key format prefix or with a secret word shortly
# before, on the same line ("a chave é ..."); the rest (UUID, hash, file or table name with a year) goes out as
# `id_longo`, which also disappears from the text, but is not a credential signal in discovery (pessoas-2 from the 0.12.2 audit)
TOKEN_PREFIX = re.compile(r"(?:gh[pousr]_|glpat-|glsa_|xox[abprs]-|xapp-|sk-|sk_live_|sk_test_|rk_live_|"
                          r"rk_test_|whsec_|AKIA|ASIA|AIza|dapi|ya29\.|eyJ|hf_|npm_|pypi-|shp(?:at|ss|ca|pa)_|"
                          r"dop_v1_|lin_api_|sq0(?:atp|csp)-)")
# the well-known key shapes, by their own format: they go even without a digit or a secret word before them, which
# the long token needs (an access key id of only letters, `AKIA` + 16). Fake shapes: `AKIA` + 16 uppercase letters
# or digits, `ghp_` + 30 or more, `xoxb-...`, `AIza` + 35, `sk_live_` + 16 or more. A fine-grained repository token
# is left to the long token (it comes out as `[long-id]`, still hidden): its prefix names a vendor, which the core does not
KNOWN_KEY = re.compile(r"(?<![\w-])(?:(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Za-z0-9])|gh[pousr]_[A-Za-z0-9]{30,}|"
                       r"xox[abprs]-[A-Za-z0-9-]{10,}|AIza[A-Za-z0-9_-]{35}|"
                       r"(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,})(?![\w-])")
# the key whose format has periods, which the long token stops at: `SG.<id>.<secret>` and the
# `ya29.` access token
DOTTED_KEY = re.compile(r"(?<![\w.-])(?:SG\.[\w-]{16,}\.[\w-]{16,}|ya29\.[\w-][\w.-]{18,}[\w-])(?![\w-])")
SECRET_WORD = re.compile(r"(?i)(?:chave|key|senha|password|passwd|token|secret|segredo|credencia|(?<!\[)credential)")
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
# the user folder: `Users`, `home` (also the hidden share `home$` of a UNC path) and the localized `Usuários`
USER_PATH = re.compile(r"(?i)([\\/](?:users|home\$?|usu[aá]rios)[\\/]+)([^\\/\s\"'<>|]+)")
# the home of another user in Linux (`~user/projects`); `~/` alone has no user
TILDE_USER = re.compile(r"(?<![\w~])(~)(?!\[)([A-Za-z][\w.-]*)(?=[\\/])")
CPF = re.compile(r"(?<!\d)\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)")
CNPJ = re.compile(r"(?<!\d)\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}(?!\d)")
PASSPORT = re.compile(r"(?i)(\b(?:passaporte|passport)(?:\s+(?:n[º°o.]*|number|no\.?|#))?\s*[:=#-]?\s*)"
                      r"[A-Z]{1,2}\d{6,9}\b")

# --- ported from the Command Centre's PII detection (lib/pii/detect.ts, Apache 2.0; see NOTICE) ---------------------
# The JWT (header.payload[.signature]): the whole token goes, not only its long pieces
JWT = re.compile(r"(?<![\w-])eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}(?:\.[A-Za-z0-9_-]+)?")
# the CPF without punctuation: 11 digits only with valid check digits (an order id or a phone does not pass)
CPF_BARE = re.compile(r"(?<![\w.\-/])\d{11}(?![\w])")
# the RG has no national format: only after its label ("RG 12.345.678-9", "RG nº 1234567", with or without the
# check digit)
_UF = r"(?:AC|AL|AP|AM|BA|CE|DF|ES|GO|MA|MT|MS|MG|PA|PB|PR|PE|PI|RJ|RN|RS|RO|RR|SC|SP|SE|TO)"
# the RG after its label, also with the issuing state before the number ("RG MG-12.345.678")
RG = re.compile(r"(\b(?:RG|[Rr]g|(?i:registro geral|(?:carteira|c[eé]dula|documento) de identidade|identidade))"
                rf"\s*(?:n[º°o]?\.?\s*)?[:=\-]?\s*(?:(?i:{_UF})[ -]?)?)"
                r"\d{1,2}\.?\d{3}\.?\d{3}(?:-?[0-9Xx])?(?![\w])")
# the RG without its label: only the punctuated form `12.345.678-9` whose check digit is right by the São Paulo rule
# (`_valid_rg`), and not after a version or section word; a sum of money has a comma, not a hyphen and a digit
RG_PUNCTUATED = re.compile(r"(?<![\w.,\-/+])\d{2}\.\d{3}\.\d{3}-[0-9Xx](?![\w]|[.,\-/]\w)")
# the CPF with only part of its punctuation (`123456789-09`, `123.456.789` + `09` after a hyphen), only with valid
# check digits; the last separator is only the hyphen (a dotted address `192.168.100.41` is not a CPF)
CPF_LOOSE = re.compile(r"(?<![\w.\-/+])\d{3}(?:\.\d{3}\.\d{3}|\d{6})-\d{2}(?![\w]|[.\-/]\d)")
# the CNPJ with part of its punctuation, only with valid check digits; also the alphanumeric CNPJ (letters in the
# first 12 positions), which needs its full punctuation, so that a product code does not pass. The 14 bare digits
# (also a timestamp) only with the word CNPJ shortly before, on the same line
CNPJ_LOOSE = re.compile(r"(?<![\w.\-/+])[0-9A-Z]{2}\.?[0-9A-Z]{3}\.?[0-9A-Z]{3}/?[0-9A-Z]{4}-?\d{2}(?![\w]|[.\-/]\d)")
CNPJ_PUNCTUATED = re.compile(r"..\....\..../....-..")
CNPJ_WORD = re.compile(r"(?i)\bcnpj\b")
# the payment card number: in groups (4-4-4-4, 4-4-4-4-3, Amex 4-6-5, Diners 4-6-4) with the same separator, or
# together with a card word shortly before on the same line; always with the issuer's prefix and length and a valid
# Luhn digit. The 16 random digits of an order id pass the Luhn one time in ten: the shape or the word, the prefix and
# the length cut that down, and without the card the long number still goes as `[number]`
CARD = re.compile(r"(?<![\w.\-/+])(?:\d{4}([ -])\d{4}\1\d{4}\1\d{4}(?:\1\d{3})?|\d{4}([ -])\d{6}\2\d{4,5}|(\d{13,19}))"
                  r"(?![\w]|[ .,\-/]\d)")
CARD_WORD = re.compile(r"(?i)\b(?:cart[aã]o|cartoes|cartões|card|cr[eé]dito|credit|d[eé]bito|debit|visa|"
                       r"master ?card|amex|american express|elo|hipercard|diners|discover|jcb|pan)\b")
# (issuer prefix, accepted lengths)
CARD_ISSUERS = (
    (re.compile(r"4"), (13, 16, 19)),
    (re.compile(r"5[1-5]|2(?:22[1-9]|2[3-9]\d|[3-6]\d\d|7[01]\d|720)"), (16,)),
    (re.compile(r"3[47]"), (15,)),
    (re.compile(r"30[0-5]|36|38"), (14, 16)),
    (re.compile(r"35(?:2[89]|[3-8]\d)"), (16, 17, 18, 19)),
    (re.compile(r"6(?:011|4[4-9]|5)"), (16, 19)),
    (re.compile(r"62|50|5[6-8]|6[0-9]"), (16, 17, 18, 19)),
)
BEFORE_CARD = 40  # characters
# the US Social Security number: after its label, in any of its spellings, or as `123-45-6789` with the label shortly
# before on the same line ("o SSN dele é 123-45-6789"; never inside a longer run with hyphens or periods). Without the
# label, `123-45-6789` is only a long number (a SKU, a code): `[number]`, not a document signal
SSN_LABELED = re.compile(r"(?i)(\b(?:ssn|social security(?:\s+(?:number|no\.?|#))?)\s*[:=#-]?\s*)"
                         r"\d{3}[ -]?\d{2}[ -]?\d{4}(?!\d)")
SSN = re.compile(r"(?<![\w.\-])\d{3}-\d{2}-\d{4}(?![\w.\-])")
SSN_WORD = re.compile(r"(?i)\b(?:ssn|social security)\b")
BEFORE_SSN = 40  # characters
# the UK National Insurance number: the real prefix rules, and token borders (without them, the shape matches inside
# record ids and hashes). After its label, in any spelling; without the label, only the compact form in uppercase
# (`AB123456C`): the spaced or lowercase shape alone is a ticket or a command too
_NINO_VALUE = (r"(?!BG|GB|NK|KN|TN|NT|ZZ)[ABCEGHJ-PRSTW-Z][ABCEGHJ-NPRSTW-Z]"
               r"[ \t]?\d{2}[ \t]?\d{2}[ \t]?\d{2}[ \t]?[A-D](?![A-Za-z0-9])")
NINO_LABELED = re.compile(r"(?i)(\b(?:nino|ni\s+(?:number|no\.?|#)|national\s+insurance(?:\s+(?:number|no\.?|#))?)"
                          rf"\s*[:=#-]?\s*){_NINO_VALUE}")
NINO = re.compile(r"(?<![A-Za-z0-9])(?!BG|GB|NK|KN|TN|NT|ZZ)[ABCEGHJ-PRSTW-Z][ABCEGHJ-NPRSTW-Z]\d{6}[A-D]"
                  r"(?![A-Za-z0-9])")
# the date of birth, only after its label (the date alone stays, like any date): the person's birth ("was born on",
# "nasci em", "nascida em"), and "Born:"/"Nascimento:" only as a form label at the start of the line (in the middle
# of a sentence they also date a project)
BIRTH_DATE = re.compile(r"(?i)((?:\b(?:DOB|date of birth|birth ?date|(?:was|were)\s+born(?:\s+on|\s+in)?|"
                        r"data de nascimento|data\s+(?:de\s+)?nasc\.?|nasci\s+em|nasceu\s+em|nascid[oa]s?\s+em|"
                        r"dt\.?\s*(?:de\s*)?nasc\.?)|(?:^|(?<=\n))[ \t]*(?:born|nascimento)(?=\s*:))\s*[:=\-]?\s*)"
                        r"(?:\d{4}[/.-]\d{1,2}[/.-]\d{1,2}|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})(?![\d/.-]?\d)")
# the IBAN with its groups (the separators are spaces only, never a line break; the compact one is already a long id)
IBAN = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?(?![A-Za-z0-9])")
# the IPv4 address (each part up to 255; never inside a longer run with periods, as a version `v1.2.3.4`)
_OCTET = r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
IPV4 = re.compile(rf"(?<![\w.]){_OCTET}(?:\.{_OCTET}){{3}}(?!\w|\.\d)")
# a version, a release or a section with four parts is not an address ("version 1.2.3.4", "seção 2.1.3.4")
VERSION_BEFORE = re.compile(r"(?i)\b(?:v|ver|version|vers[aã]o|release|build|patch|rev|revision|revis[aã]o|"
                            r"section|se[cç][aã]o|clause|cl[aá]usula|chapter|cap[ií]tulo|item|art|artigo|"
                            r"par[aá]grafo|paragraph|step|passo)\.?[ \t]*$")
BEFORE_VERSION = 20  # characters


def _valid_cpf(value: str) -> bool:
    """The CPF check digits (mod 11, two digits); the all-same-digit value passes the arithmetic and is refused."""
    d = [int(c) for c in value if c.isdigit()]
    if len(d) != 11 or len(set(d)) == 1:
        return False
    for size in (9, 10):
        rest = sum(d[i] * (size + 1 - i) for i in range(size)) * 10 % 11
        if (0 if rest == 10 else rest) != d[size]:
            return False
    return True
# --- end of the ported patterns -----------------------------------------------------------------------------------


def _valid_cnpj(value: str) -> bool:
    """The CNPJ check digits (mod 11 with the weights 2 to 9 from the right). Each of the first 12 positions is worth
    its code minus 48, so that a digit is worth itself and a letter of the alphanumeric CNPJ has its value too. All
    positions equal, refused; the alphanumeric one only with its full punctuation."""
    chars = [c for c in value if c.isalnum()]
    if len(chars) != 14 or len(set(chars)) == 1:
        return False
    if not all(c.isdigit() for c in chars) and not CNPJ_PUNCTUATED.fullmatch(value):
        return False
    v = [ord(c) - 48 for c in chars]
    for size in (12, 13):
        total = sum(v[i] * (2 + (size - 1 - i) % 8) for i in range(size))
        rest = total % 11
        if (0 if rest < 2 else 11 - rest) != v[size]:
            return False
    return True


def _valid_rg(value: str) -> bool:
    """The check digit of the São Paulo RG: the 8 digits weighted 2 to 9, mod 11; 10 is `X`."""
    d = [int(c) for c in value[:-1] if c.isdigit()]
    if len(d) != 8 or len(set(d)) == 1:
        return False
    rest = sum(x * w for x, w in zip(d, range(2, 10))) % 11
    return value[-1].upper() == ("X" if rest == 10 else str(rest))


def _card(m: re.Match) -> bool:
    """The together form needs a card word shortly before on the same line; both forms, a valid card number."""
    if m.group(3):
        before = m.string[max(0, m.start() - BEFORE_CARD):m.start()].rsplit("\n", 1)[-1]
        if not CARD_WORD.search(before):
            return False
    return _valid_card(m.group(0))


def _valid_card(value: str) -> bool:
    """The issuer's prefix and length, not all digits equal, and the Luhn digit."""
    d = [int(c) for c in value if c.isdigit()]
    digits = "".join(map(str, d))
    if len(set(d)) == 1 or not any(p.match(digits) and len(d) in sizes for p, sizes in CARD_ISSUERS):
        return False
    total = 0
    for i, x in enumerate(reversed(d)):
        if i % 2:
            x *= 2
            if x > 9:
                x -= 9
        total += x
    return total % 10 == 0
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
                          r"attendees|participants|bcc|reviewer|approver|author|contact|requester|requested by|"
                          r"reported by|assigned to|absent|present|revisor|revisora|solicitante)\s*:\s*$")
# the closing only counts for the signature line: the name ends its line ("Thanks!\nNow write the tests" stays, see
# `SIGNATURE_AFTER`); the `-- ` line is the e-mail signature separator
CLOSING_BEFORE = re.compile(r"(?i)(?:\b(?:abra[cç]os|um abra[cç]o|abs|att|atenciosamente|cordialmente|obrigad[oa]|"
                            r"grat[oa]|valeu|cumprimentos|sauda[cç][oõ]es|beijos|bjs|at[eé] mais|at[eé] logo|regards|"
                            r"best|best wishes|all the best|cheers|thanks|thank you|sincerely|yours|warmly|talk soon|"
                            r"take care|see you)\s*[,.!]?|(?:^|\n)[ \t]*--)[ \t]*\n\s*$")
SIGNATURE_AFTER = re.compile(r"[ \t]*[,.]?[ \t]*(?:\n|$)")
# the introduction right before the name, in both languages ("my name is", "I'm", "meu nome é", "me chamo")
INTRODUCTION_BEFORE = re.compile(r"(?i)\b(?:my name is|my name's|i['’]m|i am|this is|call me|name is|"
                                 r"meu nome [eé]|me chamo|eu sou(?: o| a)?|aqui [eé](?: o| a)?|quem fala [eé])"
                                 r"[ \t]*[:,]?[ \t]+[\"'“]?$")
# the explicit introduction also takes the name written in lowercase ("my name is quillon", "meu nome é quitéria"):
# only these phrases, where the next word can only be the name ("i'm" and "eu sou" are followed by anything)
INTRODUCTION_LOWERCASE = re.compile(rf"(?i)\b(?:my name is|my name's|call me|meu nome [eé]|me chamo|me chame de|"
                                    rf"pode me chamar de)[ \t]+[\"'“]?([{_LOWER}][{_LOWER}'’-]{{2,}})(?![\w])")
NOT_INTRODUCED = {"not", "also", "just", "still", "on", "in", "the", "written", "spelled", "listed", "missing",
                  "wrong", "nao", "tambem", "so", "apenas", "escrito", "errado"}
# the text around the sequence that the signals look at (the search on the whole text before it made the mask
# quadratic on a long text)
WINDOW = 400  # characters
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
    if not keys and INTRODUCTION_BEFORE.search(before):  # "my name is Quitéria", "me chamo Jucelino"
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
    # the closing only signs the line where the name ends ("Thanks,\nQuitéria"; "Thanks!\nNow write..." stays)
    signature = bool(CLOSING_BEFORE.search(before)) and bool(SIGNATURE_AFTER.match(after) or LABEL_AFTER.match(after))
    signal = mid_sentence or len(parts) >= 2 or bool(LABEL_BEFORE.search(before)) or signature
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
        self._listed = set(self._list)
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
            signal = _has_signal(text[max(0, m.start() - WINDOW):m.start()], words[:k], rest,
                                 text[m.end():m.end() + WINDOW])
            if signal:
                self._number(rest)
            elif signal is None:
                self._pending.setdefault(_key(rest), rest)
        for m in INTRODUCTION_LOWERCASE.finditer(text):  # "my name is quillon": every "quillon" goes
            word = m.group(1).strip("'’-")
            if len(word) >= 3 and _key(word) not in NOT_INTRODUCED and _key(word) not in SKIP:
                self._number(word)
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
                out.append(f"[person-{self._n[name]}]")
                self.counts["name"] += 1
                end = f
            out.append(text[end:])
            text = "".join(out)
        return text

    # -------------------------------------------------------------- data

    def _count(self, kind: str, count: bool, n: int = 1) -> None:
        if count:
            self.counts[kind] += n

    def _known_name(self, value: str) -> bool:
        """(v13) Whether `value` is a name already found or on the Installation's list: it becomes `[person-N]`, never
        `[credential]`."""
        k = _key(value.strip(_VALUE_MARKS + ".,:;!?"))
        return k in self._n or k in self._listed

    def _without_phrase_secrets(self, t: str, count: bool) -> str:
        """The secret value after a label and a short phrase (`_secret_after_phrase`)."""
        out, last = [], 0
        for label in SECRET_LABEL.finditer(t):
            if label.start() < last:
                continue
            span = _secret_after_phrase(t, label)
            if span and not self._known_name(t[span[0]:span[1]]):
                out.append(t[last:span[0]])
                out.append("[credential]")
                self._count("credential", count)
                last = span[1]
        out.append(t[last:])
        return "".join(out)

    def _without_data(self, t: str, count: bool = True) -> str:
        def replace(kind: str, marker: str, keep_placeholder: bool = True):
            def f(m: re.Match) -> str:
                out = marker(m) if callable(marker) else marker
                if kind == "credential" and keep_placeholder and _placeholder_secret(m.group(0), out):
                    return m.group(0)  # the person already hid the secret: their placeholder is the proof, kept
                self._count(kind, count)
                return out
            return f

        t = PRIVATE_KEY.sub(replace("credential", "[credential]"), t)
        t = PRIVATE_KEY_OPEN.sub(replace("credential", "[credential]"), t)
        # the user info of a URL goes whole, also with a placeholder password: the login is not the person's care
        t = URL_WITH_PASSWORD.sub(replace("credential", lambda m: m.group(1) + "[credential]@",
                                          keep_placeholder=False), t)
        t = KNOWN_KEY.sub(replace("credential", "[credential]"), t)
        t = BEARER.sub(replace("credential", lambda m: m.group(1) + " [credential]"), t)
        t = JWT.sub(replace("credential", "[credential]"), t)
        t = DOTTED_KEY.sub(replace("credential", "[credential]"), t)
        t = PASSWORD_IN_COMMAND.sub(replace("credential", lambda m: m.group(1) + "[credential]"), t)
        t = PASSWORD_GLUED.sub(replace("credential", lambda m: m.group(1) + "[credential]"), t)
        t = SECRET_VARIABLE.sub(replace("credential", lambda m: m.group(1) + m.group(2) + "[credential]"), t)
        t = SECRET_QUOTED.sub(lambda m: m.group(0) if _credential_only(m.group(1)) and not _looks_like_secret(
            m.group(3), _min_secret(m.group(1))) else replace("credential", lambda m: m.group(1) + "[credential]")(m), t)
        t = SECRET_NAME.sub(lambda m: replace("credential", lambda m: m.group(1) + m.group(2) + "[credential]")(m)
                            if _secret_value(m) else m.group(0), t)
        t = PIN.sub(replace("credential", lambda m: m.group(1) + "[credential]"), t)
        t = PASSWORD_BARE.sub(replace("credential", lambda m: m.group(1) + "[credential]"), t)
        t = _sub_retrying(LABEL_BARE, t, lambda m: _bare_secret(m) and not self._known_name(m.group(3)),
                          replace("credential", lambda m: m.group(1) + m.group(2) + "[credential]" + m.group(2)))
        t = self._without_phrase_secrets(t, count)
        # the name before the e-mail is found in `learn`; here the e-mail goes
        t = EMAIL.sub(replace("email", "[email]"), t)
        t = MENTION.sub(replace("user", "[user]"), t)
        t = GIT_USER.sub(replace("user", lambda m: m.group(1) + "[user]"), t)
        t = DOMAIN_LOGIN.sub(replace("user", lambda m: m.group(1) + "\\[user]"), t)
        t = PROJECT_FOLDER.sub(replace("user_path", lambda m: m.group(1) + "[user]"), t)
        t = USER_PATH.sub(replace("user_path", lambda m: m.group(1) + "[user]"), t)
        t = TILDE_USER.sub(replace("user_path", lambda m: m.group(1) + "[user]"), t)
        t = TOKEN_BASE64.sub(replace("credential", "[credential]"), t)
        t = LONG_TOKEN.sub(lambda m: replace("credential", "[credential]")(m) if _looks_like_key(m)
                           else replace("long_id", "[long-id]")(m), t)
        t = CPF.sub(replace("document", "[document]"), t)
        t = CNPJ.sub(replace("document", "[document]"), t)
        t = CPF_BARE.sub(lambda m: replace("document", "[document]")(m) if _valid_cpf(m.group(0)) else m.group(0), t)
        t = CPF_LOOSE.sub(lambda m: replace("document", "[document]")(m) if _valid_cpf(m.group(0)) else m.group(0), t)
        t = CNPJ_LOOSE.sub(lambda m: replace("document", "[document]")(m) if _valid_cnpj(m.group(0)) and (
            not m.group(0).isdigit() or CNPJ_WORD.search(
                m.string[max(0, m.start() - BEFORE_CARD):m.start()].rsplit("\n", 1)[-1])) else m.group(0), t)
        t = CARD.sub(lambda m: replace("document", "[document]")(m) if _card(m) else m.group(0), t)
        t = PASSPORT.sub(replace("document", lambda m: m.group(1) + "[document]"), t)
        t = RG.sub(replace("document", lambda m: m.group(1) + "[document]"), t)
        t = RG_PUNCTUATED.sub(lambda m: replace("document", "[document]")(m) if _valid_rg(m.group(0)) and not
                              VERSION_BEFORE.search(m.string[max(0, m.start() - BEFORE_VERSION):m.start()])
                              else m.group(0), t)
        t = SSN_LABELED.sub(replace("document", lambda m: m.group(1) + "[document]"), t)
        t = SSN.sub(lambda m: replace("document", "[document]")(m) if SSN_WORD.search(
            m.string[max(0, m.start() - BEFORE_SSN):m.start()].rsplit("\n", 1)[-1]) else m.group(0), t)
        t = NINO_LABELED.sub(replace("document", lambda m: m.group(1) + "[document]"), t)
        t = NINO.sub(replace("document", "[document]"), t)
        t = BIRTH_DATE.sub(replace("document", lambda m: m.group(1) + "[document]"), t)
        t = IBAN.sub(replace("long_number", "[number]"), t)
        t = IPV4.sub(lambda m: m.group(0) if VERSION_BEFORE.search(
            m.string[max(0, m.start() - BEFORE_VERSION):m.start()]) else replace("long_number", "[number]")(m), t)
        kept: list[str] = []

        def keep(m: re.Match) -> str:
            kept.append(m.group(0))
            return chr(0xE000 + len(kept) - 1)

        t = DATETIME.sub(keep, t)

        def number(m: re.Match) -> str:
            if sum(c.isdigit() for c in m.group(0)) >= MIN_DIGITS:
                self._count("long_number", count)
                return "[number]"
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
                    "via", "shown", "name", "widget", "truncated", "end_of_turn", "decision", "attachments",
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
# each one a list of texts. The caller reads the file (the `run.py select`, 1d); here it is only checked.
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
        raise ValueError("forbidden values list out of format: an object with names, users, emails and "
                         "organizations, each a list of texts")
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
