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

from primeiros_nomes import PRIMEIROS_NOMES

VERSAO = "7"  # 7: `ferramenta`, `nome` and `agente` masked and the path `fonte.uuid` replaced (phase 7); 6: the `id_longo` (pessoas-2 from the 0.12.2 audit); 5: rule (B) of 3e-r1
TIPOS = ("credencial", "id_longo", "email", "usuario", "caminho_usuario", "documento", "numero_longo", "nome")

_MAI = "A-ZÀ-ÖØ-Þ"
_MIN = "a-zß-öø-ÿ"
PALAVRA = rf"[{_MAI}][{_MIN}]+(?:-[{_MAI}][{_MIN}]+)?"
# the "e" does not link: "Carla e Bruno" are two people
LIGA = r"(?:de|da|do|dos|das|di|du|van|von|del|della)"
# the words of the name are linked by space or tab, never by a line break (round 2 of 7a, R2-2)
SEQUENCIA = rf"{PALAVRA}(?:[ \t]+(?:{LIGA}[ \t]+)?{PALAVRA}){{0,3}}"
# the name only starts after a space, the start of the text, a parenthesis or quotes: never inside a path, an
# e-mail or an identifier
_ANTES = r"(?<![\w\\/.@:-])"
NOME_NO_TEXTO = re.compile(_ANTES + rf"({SEQUENCIA})(?![\w@])")
# capitalized words that are not a person's name (the month, the day, the pronoun, the assistant)
NAO_NOME = {
    "janeiro", "fevereiro", "março", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
    "novembro", "dezembro", "january", "february", "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december", "segunda", "terça", "terca", "quarta", "quinta", "sexta", "sábado", "sabado",
    "domingo", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "eu", "i", "ok", "claude",
}
# what is never a name, capitalized at the start of a title, a section or an item: the cardinal points and the
# common title and section words (key without accents)
NUNCA_NOME = {
    "norte", "sul", "leste", "oeste", "nordeste", "noroeste", "sudeste", "sudoeste", "centro-oeste", "north", "south",
    "east", "west", "resumo", "assunto", "objetivo", "contexto", "conclusao", "introducao", "observacao",
    "observacoes", "nota", "notas", "anexo", "anexos", "pauta", "ata", "agenda", "tabela", "grafico", "figura", "item",
    "itens", "total", "subtotal", "proposta", "novidades", "pessoal", "galera", "equipe", "time", "todos", "prazo",
    "prazos", "regiao", "vendas", "status", "tarefa", "tarefas", "pendencias", "proximos", "passos", "referencias",
    "sumario", "topicos", "fechamento", "resultado", "resultados", "summary", "subject", "overview", "note", "notes",
    "team", "all", "everyone", "the",
}
# the first word of an organization name: the sequence that starts with it is not a person
ORGANIZACAO = {
    "observatorio", "instituto", "universidade", "faculdade", "banco", "secretaria", "ministerio", "associacao",
    "fundacao", "conselho", "departamento", "diretoria", "gerencia", "empresa", "grupo", "comite", "prefeitura",
    "governo", "tribunal", "hospital", "escola", "centro", "agencia", "camara", "sindicato", "cooperativa",
    "companhia", "university", "institute", "department", "bank", "ministry", "council", "foundation", "committee",
    "office", "group",
}
# the lowercase article or preposition right before the name, in the middle of the sentence ("com o Caio", "para a Fernanda")
ANTES_DE_NOME = {
    "o", "a", "os", "as", "do", "da", "dos", "das", "no", "na", "nos", "nas", "ao", "aos", "à", "às", "com", "para",
    "pra", "pro", "pela", "pelo", "por", "de", "sem", "entre", "el", "la", "con", "del", "al", "with", "to", "from",
    "for", "by", "cc",
}
PALAVRA_ANTES = re.compile(r"(?<!\S)(\w+)[ \t]+[\"'(“]?$")
# the greeting opens the sentence: what comes after it is already the middle of the sentence ("Oi Bruno", "Dear Ana")
SAUDACOES = {"oi", "olá", "ola", "alô", "alo", "hi", "hello", "hey", "dear", "caro", "cara", "prezado", "prezada",
             "obrigado", "obrigada", "valeu", "thanks", "bom", "boa", "dia", "tarde", "noite"}
# the title before the name: it is not a name, and its period does not end the sentence
ABREVIATURAS = {"sr", "sra", "srta", "dr", "dra", "prof", "profa", "eng", "mr", "mrs", "ms"}
ABREVIATURA_NO_FIM = re.compile(rf"(?i)\b(?:{'|'.join(sorted(ABREVIATURAS))})\.\s*$")
# common products and brands in a work conversation, capitalized in the middle of the sentence: they do not become
# [pessoa-N] (the list is short on purpose; what is missing goes out as a person, the safe side)
PRODUTOS = {"excel", "word", "powerpoint", "outlook", "teams", "power", "sharepoint", "onedrive", "office", "windows",
            "google", "gmail", "sheets", "docs", "drive", "slides", "chrome", "python", "java", "javascript",
            "typescript", "linux", "mac", "macos", "iphone", "android", "zoom", "slack", "notion", "jira",
            "confluence", "trello", "miro", "figma", "canva", "tableau", "looker", "markdown", "pdf", "copilot",
            "chatgpt", "gemini", "anthropic", "cowork"}

_EMAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
EMAIL = re.compile(_EMAIL)
NOME_ANTES_DO_EMAIL = re.compile(_ANTES + rf"({SEQUENCIA})\s*[<(\[]?\s*(?={_EMAIL})")
CHAVE_PRIVADA = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S)
URL_COM_SENHA = re.compile(r"(\b[a-zA-Z][a-zA-Z0-9+.-]*://)[^\s/:@]+:[^\s/@]+@")
BEARER = re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]{8,}")
# the secret environment variable, in uppercase: the value goes with any length (`DB_PASS=Xy7#pq`)
VARIAVEL_SECRETA = re.compile(r"\b([A-Z][A-Z0-9_]*(?:PASS|PASSWD|PASSWORD|PWD|SECRET|TOKEN|KEY)[A-Z0-9_]*)"
                              r"(\s*=\s*)([\"']?)(?!\[)([^\s\"']+)\3")
# the secret name, alone or inside an identifier (`aws_secret_access_key`), and "a senha do banco é"; the value
# has 4 characters or more and is not only digits (`max_tokens: 4096` stays)
NOME_DE_SEGREDO = re.compile(
    r"(?i)(?<![\w.-])([\w.-]*?(?:password|passwd|pwd|pass(?![a-z])|senha|token|secret|segredo|api[_-]?key|"
    r"chave[_ -]?(?:de[_ -]?)?api|access[_-]?key|private[_-]?key)[\w.-]*(?:\s+(?:do|da|de|of|for)\s+[\w-]+)?)"
    r"(\s*[:=]\s*|\s+(?:é|e|is)\s+)([\"']?)(?!\[)(?!\d+\b)([^\s\"',;]{4,})\3")
TOKEN_LONGO = re.compile(r"(?<![\w-])(?=[A-Za-z0-9_-]*[A-Za-z])(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{20,}(?![\w-])")
# the long token is only `credencial` with a known key format prefix or with a secret word shortly
# before, on the same line ("a chave é ..."); the rest (UUID, hash, file or table name with a year) goes out as
# `id_longo`, which also disappears from the text, but is not a credential signal in discovery (pessoas-2 from the 0.12.2 audit)
PREFIXO_DE_TOKEN = re.compile(r"(?:gh[pousr]_|glpat-|xox[abprs]-|sk-|sk_live_|rk_live_|AKIA|ASIA|AIza|"
                              r"dapi|ya29\.|eyJ)")
PALAVRA_DE_SEGREDO = re.compile(r"(?i)(?:chave|key|senha|password|passwd|token|secret|segredo|credencia)")
ANTES_DO_TOKEN = 40  # characters


def _parece_chave(m: re.Match) -> bool:
    antes = m.string[max(0, m.start() - ANTES_DO_TOKEN):m.start()].rsplit("\n", 1)[-1]
    return bool(PREFIXO_DE_TOKEN.match(m.group(0)) or PALAVRA_DE_SEGREDO.search(antes))
# the base64 with `/` or `+` (cloud keys): uppercase, lowercase and digit, 20 characters or more
TOKEN_BASE64 = re.compile(r"(?<![\w/+=.-])(?=[A-Za-z0-9/+]*[A-Z])(?=[A-Za-z0-9/+]*[a-z])(?=[A-Za-z0-9/+]*\d)"
                          r"(?=[A-Za-z0-9]*[/+])[A-Za-z0-9/+]{20,}={0,2}(?![\w/+=.-])")
# the password on the command line: `--password X`, `--password=X`, and the `-pX` glued after a database client
# (round 2 of 7a, R2-3)
SENHA_NA_LINHA = re.compile(r"(?i)(--?(?:password|passwd|pass|pwd)(?:[ \t]+|=))([\"']?)(?!\[)([^\s\"']+)\2")
SENHA_COLADA = re.compile(r"(?i)(\b(?:mysql|mysqldump|mariadb|psql)\b[^\n]*?[ \t]-p)(?!\[)([^\s-]\S*)")
# the domain login (`DOMINIO\usuario`), with the domain in uppercase
LOGIN_DE_DOMINIO = re.compile(r"(?<![\w\\:])([A-Z][A-Z0-9-]{1,15})\\(?!\[)([A-Za-z][\w.-]{0,40})")
MENCAO = re.compile(r"(?<![\w.@/\\`])@[A-Za-z0-9](?:[\w.-]*[A-Za-z0-9_])?")
GIT_USUARIO = re.compile(r"(?i)(\buser\.name\s+)(\"[^\"\n]*\"|'[^'\n]*'|\S+)")
# the Code project folder (`C--Users-<usuario>-Desktop-...`, `-Users-<usuario>-...`): the user name may have a hyphen,
# so the rest of the folder name goes
PASTA_DO_PROJETO = re.compile(r"(?i)((?:\b[A-Za-z]-|(?<![\w-]))-(?:users|home)-)([^\\/\s\"'<>|]+)")
CAMINHO_USUARIO = re.compile(r"(?i)([\\/](?:users|home)[\\/]+)([^\\/\s\"'<>|]+)")
CPF = re.compile(r"(?<!\d)\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)")
CNPJ = re.compile(r"(?<!\d)\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}(?!\d)")
PASSAPORTE = re.compile(r"(?i)(\b(?:passaporte|passport)(?:\s+(?:n[º°o.]*|number|no\.?))?\s*:?\s*)[A-Z]{1,2}\d{6,8}\b")
DATA_HORA = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?\b"
                       r"|\b\d{1,2}/\d{1,2}/\d{2,4}\b|\b\d{1,2}:\d{2}(?::\d{2})?\b")
NUMERO = re.compile(r"(?<![\w])\+?(?:\(\d{1,4}\)\s?)?\d+(?:[ .\-/]\d+)*(?![\w])")
MINIMO_DE_DIGITOS = 8
# the start of a sentence: the start of the text, or after a period, exclamation mark, question mark, semicolon, line
# break or list marker (also the numbered one, "1)" and "2."). The colon does not open a sentence: the capitalized
# word after it is a name ("Responsável: Teodora Quintela").
COMECO_DE_FRASE = re.compile(r"(?:^|[.!?;\n])\s*(?:(?:[-*•]|\d{1,3}[.)])\s*)?[\"'(“]?\s*$")
# the header or minutes label before the name, and the message closing on the line above (the signature)
ROTULO_ANTES = re.compile(r"(?i)\b(?:respons[aá]vel|para|de|cc|cco|autor|autora|dono|dona|aprovador|aprovadora|"
                          r"contato|owner|from|to|assignee|presentes|participantes|convidados|convidadas|ausentes|"
                          r"attendees|participants)\s*:\s*$")
FECHO_ANTES = re.compile(r"(?i)\b(?:abra[cç]os|att|atenciosamente|obrigad[oa]|regards|best|cheers)\s*[,.]?\s*\n\s*$")
# the one-letter or number label right after the word ("Cliente B", "Lote 3"; 3e-r1, R1 of 7a): without the "I" and
# the "E" (the English pronoun and the capitalized conjunction), and never with a period, slash or hyphen after it
# ("B. Souza", "12/03"). The number is only a label at the end: with punctuation, "|", end of line or of text after it;
# with a word after it ("o Campos 2 vezes") it is a quantity (R3 of 7a); the period never closes the number ("12.03",
# "2.5 mil", "o Costa 2."; R3a)
ROTULO_DEPOIS = re.compile(r"[ \t]+(?:[A-DF-HJ-ZÀ-ÖØ-Þ](?=[ \t\n,;:)|]|$)|\d+(?=[ \t]*(?:[\n,;:)|]|$)))")
# the header row of a table: the rest of the line and, right below, the separator ("|---|---|")
CABECALHO_DE_TABELA = re.compile(r"[^\n]*\n[ \t]*\|?[ \t:]*-{3,}[-| \t:]*(?:\n|$)")
MINUSCULA = re.compile(rf"(?<![\w{_MAI}])[{_MIN}]+(?![\w])")
PULAR =SAUDACOES | NAO_NOME | NUNCA_NOME | ABREVIATURAS | PRODUTOS


def _sem_acento(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def _chave(nome: str) -> str:
    return " ".join(_sem_acento(nome).casefold().split())


def _dobrar(texto: str) -> tuple[str, list[int]]:
    """(the text without accents and without case, the position in the original of each of its letters). The two
    copies may have different lengths (the decomposed accent disappears; `ß` becomes `ss`): the map takes the cut
    back to the right place."""
    partes, mapa = [], []
    for i, c in enumerate(texto):
        d = _sem_acento(c).casefold()
        partes.append(d)
        mapa.extend([i] * len(d))
    return "".join(partes), mapa


def _tem_sinal(antes: str, puladas: list[str], resto: str, depois: str = "") -> bool | None:
    """Whether the sequence `resto` (found after `antes`, and after the `puladas` words at its start; `depois` is the
    text that comes right after) has a signal of a person's name: a common first name, the title or the greeting
    before, or the lowercase article or preposition right before. One that starts with an organization word never has.
    None (3e-r1): the lone word with a label after it ("o Fornecedor A"), which only stops being a name if the same
    word appears in lowercase in the conversation; the `Mascara` decides, after seeing the whole conversation."""
    partes = [_chave(p) for p in resto.split()]
    if partes[0] in ORGANIZACAO:
        return False
    if any(p in PRIMEIROS_NOMES for p in partes):
        return True
    chaves = [_chave(p) for p in puladas]
    if any(p in SAUDACOES or p in ABREVIATURAS for p in chaves) or ABREVIATURA_NO_FIM.search(antes):
        return True
    if chaves and chaves[0] in PRODUTOS and re.fullmatch(LIGA, chaves[-1]):  # "Excel da Fernanda"
        return True
    if not all(c in PRODUTOS for c in chaves):  # started with a section word: "o Time Comercial" stays
        return False
    # 3e-r1, rule (B) in 7a's narrow form: the lone word followed by a one-letter or number label ("o
    # Fornecedor A"), which would be a name, stays pending the common-noun proof; the exception only removes a signal,
    # never creates one ("Tenho 3 caixas", at the start of the sentence, still has no signal). The first name from the
    # list and the title, above, and the header label and the closing, here, still count
    rotulo = (len(partes) == 1 and bool(ROTULO_DEPOIS.match(depois)) and not ROTULO_ANTES.search(antes)
              and not FECHO_ANTES.search(antes))
    m = PALAVRA_ANTES.search(antes)
    if m and m.group(1) in ANTES_DE_NOME:  # lowercase only: "A Tabela" at the start of the sentence stays
        return None if rotulo else True
    # the v2 signals (round 4 of 7a, R4-1), always after the lists of what is never a name
    if any(p in NUNCA_NOME for p in partes):
        return False
    # in the middle of the sentence: after a word, not after a colon ("texto: Informamos" stays; the header label,
    # "Para: Rosângela", is the signal below)
    # 3e-r1, rule (B): the cell in a table's header row ("| Pedidos |", with the "|---|" below) opens like the
    # start of a sentence; a data cell does not
    cabecalho = antes.rstrip().endswith("|") and bool(CABECALHO_DE_TABELA.match(depois))
    meio = not _comeco(antes) and not antes.rstrip().endswith(":") and not cabecalho
    sinal = meio or len(partes) >= 2 or bool(ROTULO_ANTES.search(antes)) or bool(FECHO_ANTES.search(antes))
    return None if sinal and rotulo else sinal


def _comeco(antes: str) -> bool:
    """Whether what comes after `antes` opens a sentence (the title with a period, "Dra.", does not)."""
    return bool(COMECO_DE_FRASE.search(antes)) and not ABREVIATURA_NO_FIM.search(antes)


class Mascara:
    """The mask of a conversation: the name → N table holds for all texts passed to it."""

    def __init__(self, nomes=None):
        completos = {_chave(n) for n in (nomes or []) if isinstance(n, str) and n.strip()}
        # each part of a name on the list (3 letters or more, except the linking words and the words the heuristic
        # skips) is also searched alone, and gets the number of the whole name: "Carla" alone goes out as "Carla
        # Mendes" (round 2 of 7a, R2-1)
        self._parte_de: dict[str, str] = {}
        for nome in sorted(completos):
            for parte in nome.split():
                if (len(parte) >= 3 and parte != nome and parte not in completos and parte not in PULAR
                        and not re.fullmatch(LIGA, parte)):
                    self._parte_de.setdefault(parte, nome)
        self._lista = sorted(completos | set(self._parte_de), key=lambda n: -len(n))
        self._n: dict[str, int] = {}
        self.contagem: dict[str, int] = {t: 0 for t in TIPOS}
        # 3e-r1: the word with a label after it waits for the whole conversation; it only leaves the mask if it appears in lowercase
        self._pendentes: dict[str, str] = {}
        self._minusculas: set[str] = set()

    # -------------------------------------------------------------- names

    def _numero(self, nome: str) -> int:
        k = _chave(nome)
        if k not in self._n and k in self._parte_de:
            self._n[k] = self._numero(self._parte_de[k])
        if k not in self._n:
            primeiro = k.split()[0]
            self._n[k] = self._n.get(primeiro) or (max(self._n.values(), default=0) + 1)
            if " " in k and primeiro not in self._n and primeiro not in NAO_NOME:
                self._n[primeiro] = self._n[k]
        return self._n[k]

    @staticmethod
    def _sem_o_que_pula(palavras: list[str]) -> tuple[int, str]:
        """(how many words at the start were skipped, the rest). Skips the greeting, the month, the title and the
        product, and the linking word left after them ("Excel da Fernanda" → "Fernanda")."""
        k = 0
        while k < len(palavras) and (_chave(palavras[k]) in PULAR
                                     or (k > 0 and re.fullmatch(LIGA, palavras[k].lower()))):
            k += 1
        return k, " ".join(palavras[k:])

    def aprender(self, texto) -> None:
        """Finds the names in a text (heuristic and list) without replacing anything; it lets the whole conversation be
        seen before masking, so that a name found in the middle also holds at the start of an earlier sentence."""
        if not isinstance(texto, str):
            return
        texto = unicodedata.normalize("NFC", texto)
        for m in NOME_ANTES_DO_EMAIL.finditer(texto):  # before the e-mail goes
            resto = self._sem_o_que_pula(m.group(1).split())[1]
            if resto:
                self._numero(resto)
        texto = self._sem_dados(texto, contar=False)
        self._minusculas.update(_chave(p) for p in MINUSCULA.findall(texto))
        for m in NOME_NO_TEXTO.finditer(texto):
            palavras = m.group(1).split()
            k, resto = self._sem_o_que_pula(palavras)
            if not resto:
                continue
            sinal = _tem_sinal(texto[:m.start()], palavras[:k], resto, texto[m.end():])
            if sinal:
                self._numero(resto)
            elif sinal is None:
                self._pendentes.setdefault(_chave(resto), resto)
        chave = _sem_acento(texto).casefold()
        for nome in self._lista:
            if re.search(rf"(?<!\w){re.escape(nome)}(?!\w)", chave):
                self._numero(nome)

    def _decidir_pendentes(self) -> None:
        """The word with a label and without the common-noun proof (the same word in lowercase in the conversation) is a name."""
        for chave, resto in sorted(self._pendentes.items()):
            if chave not in self._minusculas:
                self._numero(resto)

    def _trocar_nomes(self, texto: str) -> str:
        self._decidir_pendentes()
        conhecidos = sorted(self._n, key=lambda n: -len(n))
        if conhecidos:
            # a known name anywhere, without accents and without case; the map takes each finding back to the
            # positions in the original
            base, mapa = _dobrar(texto)
            achados = []
            espaco = r"\s+"
            for nome in conhecidos:
                # the name pattern outside the f-string: up to Python 3.11, its expression does not accept a backslash
                padrao_do_nome = re.escape(nome).replace(chr(92) + " ", espaco)
                for m in re.finditer(rf"(?<![\w\\/.@-]){padrao_do_nome}(?![\w@])", base):
                    ini, fim = mapa[m.start()], mapa[m.end() - 1] + 1
                    while fim < len(texto) and not _dobrar(texto[fim])[0]:  # the loose accent at the end of the name goes along
                        fim += 1
                    achados.append((ini, fim, nome))
            achados.sort(key=lambda a: (a[0], -(a[1] - a[0])))
            saida, fim = [], 0
            for ini, f, nome in achados:
                if ini < fim:
                    continue
                saida.append(texto[fim:ini])
                saida.append(f"[pessoa-{self._n[nome]}]")
                self.contagem["nome"] += 1
                fim = f
            saida.append(texto[fim:])
            texto = "".join(saida)
        return texto

    # -------------------------------------------------------------- data

    def _contar(self, tipo: str, contar: bool, n: int = 1) -> None:
        if contar:
            self.contagem[tipo] += n

    def _sem_dados(self, t: str, contar: bool = True) -> str:
        def troca(tipo: str, marca: str):
            def f(m: re.Match) -> str:
                self._contar(tipo, contar)
                return marca(m) if callable(marca) else marca
            return f

        t = CHAVE_PRIVADA.sub(troca("credencial", "[credencial]"), t)
        t = URL_COM_SENHA.sub(troca("credencial", lambda m: m.group(1) + "[credencial]@"), t)
        t = BEARER.sub(troca("credencial", lambda m: m.group(1) + " [credencial]"), t)
        t = SENHA_NA_LINHA.sub(troca("credencial", lambda m: m.group(1) + "[credencial]"), t)
        t = SENHA_COLADA.sub(troca("credencial", lambda m: m.group(1) + "[credencial]"), t)
        t = VARIAVEL_SECRETA.sub(troca("credencial", lambda m: m.group(1) + m.group(2) + "[credencial]"), t)
        t = NOME_DE_SEGREDO.sub(troca("credencial", lambda m: m.group(1) + m.group(2) + "[credencial]"), t)
        # the name before the e-mail is found in `aprender`; here the e-mail goes
        t = EMAIL.sub(troca("email", "[email]"), t)
        t = MENCAO.sub(troca("usuario", "[usuario]"), t)
        t = GIT_USUARIO.sub(troca("usuario", lambda m: m.group(1) + "[usuario]"), t)
        t = LOGIN_DE_DOMINIO.sub(troca("usuario", lambda m: m.group(1) + "\\[usuario]"), t)
        t = PASTA_DO_PROJETO.sub(troca("caminho_usuario", lambda m: m.group(1) + "[usuario]"), t)
        t = CAMINHO_USUARIO.sub(troca("caminho_usuario", lambda m: m.group(1) + "[usuario]"), t)
        t = TOKEN_BASE64.sub(troca("credencial", "[credencial]"), t)
        t = TOKEN_LONGO.sub(lambda m: troca("credencial", "[credencial]")(m) if _parece_chave(m)
                            else troca("id_longo", "[id-longo]")(m), t)
        t = CPF.sub(troca("documento", "[documento]"), t)
        t = CNPJ.sub(troca("documento", "[documento]"), t)
        t = PASSAPORTE.sub(troca("documento", lambda m: m.group(1) + "[documento]"), t)
        guardados: list[str] = []

        def guardar(m: re.Match) -> str:
            guardados.append(m.group(0))
            return chr(0xE000 + len(guardados) - 1)

        t = DATA_HORA.sub(guardar, t)

        def numero(m: re.Match) -> str:
            if sum(c.isdigit() for c in m.group(0)) >= MINIMO_DE_DIGITOS:
                self._contar("numero_longo", contar)
                return "[numero]"
            return m.group(0)

        t = NUMERO.sub(numero, t)
        return re.sub("[-]", lambda m: guardados[ord(m.group(0)) - 0xE000]
                      if ord(m.group(0)) - 0xE000 < len(guardados) else m.group(0), t)

    def texto(self, t):
        """The masked text (what is not text comes back as it came)."""
        if not isinstance(t, str) or not t:
            return t
        t = unicodedata.normalize("NFC", t)
        self.aprender(t)
        return self._trocar_nomes(self._sem_dados(t))


# structural fields of the event, which never have conversation text
PROTEGIDOS = {"id", "tipo", "em", "agente", "agent_id", "tool_use_id", "pedido_tool_use_id", "ferramenta", "fonte",
              "etapa", "via", "mostrado", "nome", "widget", "cortado", "fim_do_turno", "decisao", "anexos", "do_stop",
              "multipla", "outro", "tokens_entrada", "tokens_saida", "tokens_cache_lido", "turnos"}
# the protected fields that are names coming from outside (the tool, the skill, the agent): they pass through the
# mask after the text; the common tool name (`Read`, `mcp__servidor__acao`) has nothing to replace and comes back the same
IDENTIFICADORES = ("ferramenta", "nome", "agente")
UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def _textos(valor, saida: list) -> None:
    if isinstance(valor, str):
        saida.append(valor)
    elif isinstance(valor, list):
        for v in valor:
            _textos(v, saida)
    elif isinstance(valor, dict):
        for v in valor.values():
            _textos(v, saida)


def _aplicar(valor, m: Mascara):
    if isinstance(valor, str):
        return m.texto(valor)
    if isinstance(valor, list):
        return [_aplicar(v, m) for v in valor]
    if isinstance(valor, dict):
        return {k: _aplicar(v, m) for k, v in valor.items()}
    return valor


def mascarar_conversa(linhas: list[dict], nomes=None) -> list[dict]:
    """A masked copy of the conversation (header on line 1): all the texts of the events and the header's warnings.
    First it finds the names in the whole conversation, then it replaces. The header gets `mascara` with the version,
    the types and the count (without any value)."""
    m = Mascara(nomes)
    saida = copy.deepcopy(linhas)
    textos: list[str] = []
    for ev in saida[1:]:
        _textos({k: v for k, v in ev.items() if k not in PROTEGIDOS}, textos)
    _textos(saida[0].get("avisos") if saida else [], textos)
    for t in textos:
        m.aprender(t)
    refs: dict[str, str] = {}
    for ev in saida[1:]:
        for k in list(ev):
            if k not in PROTEGIDOS:
                ev[k] = _aplicar(ev[k], m)
        # phase 7 critique: the name of the tool, the skill and the agent comes from the telemetry and may carry an
        # e-mail, a number or a name from the list ('mcp__<servidor>__', the skill the person created). It passes
        # through the mask; the name it does not change (the profile's tools, the conductor's) stays as it came
        for k in IDENTIFICADORES:
            if isinstance(ev.get(k), str):
                ev[k] = m.texto(ev[k])
        # the telemetry's `fonte.uuid` is the reference to the source file (`<caminho>:<linha>`), which may have the
        # e-mail in the path: it becomes a number per conversation (same record, same number). A transcript's UUID stays
        fonte = ev.get("fonte")
        if isinstance(fonte, dict) and isinstance(fonte.get("uuid"), str) and not UUID.fullmatch(fonte["uuid"]):
            fonte["uuid"] = refs.setdefault(fonte["uuid"], f"ref-{len(refs) + 1}")
    if saida:
        cab = saida[0]
        cab["avisos"] = _aplicar(cab.get("avisos") or [], m)
        cab["mascara"] = {"versao": VERSAO, "aplicada": True, "tipos": list(TIPOS), "contagem": dict(m.contagem)}
    return saida


# ----------------------------------------------------------------------------------------- the check after the mask

# The local list of values that must not be left (outside git; in phase 1, in
# `construcao-pmo/marcos/M26/fase1-local/valores-proibidos.json`, written by the orchestrator): a JSON with these keys,
# each one a list of texts. The caller reads the file (the `rodar.py selecionar`, 1d); here it is only checked.
CHAVES_PROIBIDOS = ("nomes", "usuarios", "emails", "organizacoes")
# the length from which a value is also searched inside other words (below it, only as a word, so that a short
# acronym does not match pieces of hashes and ids and stop every session)
DENTRO_PARTE_DE_NOME = 4
DENTRO_VALOR = 5


def _compacto(t: str) -> str:
    """Letters and digits only: `fulano.silva`, `fulano-silva` and `fulanosilva` become equal."""
    return re.sub(r"[^a-z0-9]", "", t)


def _como_palavra(valor: str, base: str) -> int:
    return len(re.findall(rf"(?<![a-z0-9]){re.escape(valor)}(?![a-z0-9])", base))


def conferir(conteudo, proibidos: dict) -> int:
    """How many values from the list were left in the already masked `conteudo` (a text, a list or the whole
    conversation, with all fields, the protected ones too). Returns only the count, never the value or where: with any
    leftover, the caller stops and stores nothing.

    The search ignores case and accents and goes into identifiers (round 2 of 7a, R2-1):
      - `nomes`: each part of the name with 3 letters or more, alone ("Carla", "Mendes"), as a word ("Ana" does not
        match "banana"); the part with 4 letters or more, also inside other words, without separator
        (`relatorioDaCarla`). A name whose parts are all short is searched whole, as a word;
      - `usuarios`, `organizacoes` and `emails` (whole and the part before the at sign): compared without any
        separator, on both sides (`fulanosilva` matches `fulano.silva`), inside other words with 5 characters or
        more, and as a word below that.

    The false alarms this brings err on the safe side: the caller stops and shows the count."""
    if not isinstance(proibidos, dict) or not set(proibidos) <= set(CHAVES_PROIBIDOS) or any(
            not isinstance(v, list) or not all(isinstance(x, str) for x in v) for v in proibidos.values()):
        raise ValueError("lista de valores proibidos fora do formato: um objeto com nomes, usuarios, emails e "
                         "organizacoes, cada um uma lista de textos")
    textos: list[str] = []
    _textos(conteudo, textos)
    base = "\n".join(_dobrar(unicodedata.normalize("NFC", t))[0] for t in textos)
    compacto = _compacto(base)
    sobras = 0
    for nome in proibidos.get("nomes", []):
        # the linking word ("dos", "del") is not searched alone: it would match every text in Portuguese
        partes = [p for p in _compacto_partes(nome) if len(p) >= 3 and not re.fullmatch(LIGA, p)]
        if not partes and _compacto_partes(nome):  # "Li Bo": the whole name, with or without separator, as a word
            padrao = r"[\s._@-]*".join(re.escape(p) for p in _compacto_partes(nome))
            sobras += len(re.findall(rf"(?<![a-z0-9]){padrao}(?![a-z0-9])", base))
        for p in partes:
            sobras += compacto.count(p) if len(p) >= DENTRO_PARTE_DE_NOME else _como_palavra(p, base)
    valores = list(proibidos.get("usuarios", [])) + list(proibidos.get("organizacoes", []))
    for email in proibidos.get("emails", []):
        valores += [email, email.split("@")[0]]
    for valor in valores:
        alvo = _compacto(_chave(valor))
        if alvo:
            sobras += compacto.count(alvo) if len(alvo) >= DENTRO_VALOR else _como_palavra(alvo, base)
    return sobras


def _compacto_partes(nome: str) -> list[str]:
    return [_compacto(p) for p in _chave(nome).split() if _compacto(p)]
