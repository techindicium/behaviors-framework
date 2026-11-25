"""A máscara de nomes e de dados sensíveis do módulo de enablement de pessoas (M26, frente 1b; D85).

Roda no núcleo, antes do juiz e da descoberta: nenhum texto de conversa real chega a um modelo sem passar por aqui.

O texto entra em NFC (a forma composta), e a busca de nomes sem acento e sem caixa guarda, letra a letra, onde cada
letra estava no original: o corte nunca sai do lugar, nem com acento decomposto nem com `ß` (retorno da 7a na 1b).

O que troca, nesta ordem (os tipos de `TIPOS`):
  - `credencial`: bloco de chave privada; usuário e senha numa URL; `Bearer <token>`; a variável de ambiente de
    segredo (`PGPASSWORD=`, `DB_PASS=`, de qualquer tamanho); o valor depois de um nome de segredo, também dentro de
    um identificador (`senha:`, `token=`, `aws_secret_access_key =`, "a senha do banco é"); o token longo que mistura
    letra e dígito (20 caracteres ou mais) com um prefixo de chave conhecido (`PREFIXO_DE_TOKEN`) e o base64 com `/`
    ou `+` (as chaves de nuvem);
  - `id_longo`: o token longo sem esse prefixo (UUID, hash, nome de arquivo ou de tabela com ano), trocado por
    `[id-longo]`: some do texto, como a credencial, mas não é sinal de credencial na descoberta;
  - `email`;
  - `usuario`: a menção (`@fulano`) e o `user.name` do git;
  - `caminho_usuario`: a pasta depois de `Users` ou `home` num caminho, e o resto do nome da pasta de projeto do Code
    depois de `-Users-` (`C--Users-<usuario>-...`), onde não dá para saber onde o usuário acaba;
  - `documento`: CPF e CNPJ com a pontuação, e o número depois de "passaporte";
  - `numero_longo`: 8 dígitos ou mais, juntos ou com separador (telefone, conta, cartão), fora de data e hora;
  - `nome`: os nomes da lista da Instalação (só em memória) e os da heurística, trocados por `[pessoa-N]`, estável
    na conversa. A heurística acha a sequência de palavras com inicial maiúscula e só a troca com um destes sinais
    (retorno da 7a na máscara, rodadas 3 e 4):
      - uma das palavras é um primeiro nome comum (`primeiros_nomes.py`, só dados, sem nome de ninguém): "Carla
        Mendes", "Responsável: Teodora", "- Bruno";
      - vem depois de um título ("Dra.", "Sr.") ou de uma saudação ("Oi", "Dear");
      - vem logo depois, sem pontuação no meio, de um artigo ou de uma preposição em minúscula ("com o", "para a",
        "da", "with", "to");
      - vem antes de um e-mail;
      - está na lista de nomes da Instalação;
      - e, só se nenhuma palavra dela está em `NUNCA_NOME` (os sinais da v2, de volta na v4): está no meio da frase,
        depois de uma palavra e não de dois-pontos ("que Edinaldo fez"); tem duas palavras ou mais ("Quitéria
        Bastos"); vem depois de um rótulo de cabeçalho ("Para:", "Responsável:"); ou vem na linha de baixo de um
        fecho ("Abraços,").
    O começo da frase, da linha, do item de lista (também o numerado, "3)") e, desde a v5, da célula da linha de
    cabeçalho de uma tabela (a de cima do "|---|") não é sinal: a palavra sozinha ali só sai com um dos sinais de cima.
    Desde a v5 (regra B do 3e-r1, na forma estreita da 7a), a palavra sozinha seguida de rótulo de uma letra (sem "I"
    nem "E") ou de número, sem ponto, barra ou hífen depois ("o Fornecedor A", "Lote 3"), só deixa de ser nome se a
    mesma palavra aparecer em minúscula na conversa ("o fornecedor"). O primeiro nome da lista, o título, o rótulo de
    cabeçalho e o fecho ainda valem. Privacidade antes de recall: na dúvida, mascara.
    Toda ocorrência de um nome já achado na mesma conversa sai também, inclusive no começo da frase; o primeiro nome
    de um nome já visto ("Ana", depois de "Ana Souza") recebe o mesmo N.

    Nunca são nome: o mês, o dia da semana, os pontos cardeais, as palavras de título e de seção (`NUNCA_NOME`), a
    saudação, o título e os produtos de `PRODUTOS` ("Excel", "Power BI"), que a heurística pula antes de decidir; e a
    sequência que começa por uma palavra de organização (`ORGANIZACAO`: "Observatório do ...", "Banco ...").

**O limite fica escrito:** a heurística erra para os dois lados. Troca palavra que não é nome (um setor depois de
"o" ou "da", "Receita Federal", o menu "Inserir" no meio da frase) e deixa passar o que está em
`testes/fixtures/pessoas/falsos_negativos.json` (o nome fora da lista, sozinho, no começo da frase ou no vocativo).
Por isso há a segunda barreira, `conferir`: depois de mascarar, ela
procura no resultado a lista local de valores proibidos e devolve só quantos sobraram; com qualquer um, o chamador
para. E o achado do juiz nunca copia texto da pessoa e fica só na pasta dela ou no armazenamento restrito.

**O valor cru não sai daqui:** nenhuma função grava, imprime ou põe em mensagem de erro o que trocou. Fora do texto
mascarado, só sai a contagem por tipo (e, da conferência, a contagem de sobras). A lista de nomes e a tabela
nome → N vivem só na memória de uma `Mascara`.

Só biblioteca padrão.
"""

from __future__ import annotations

import copy
import re
import unicodedata

from primeiros_nomes import PRIMEIROS_NOMES

VERSAO = "7"  # 7: `ferramenta`, `nome` e `agente` mascarados e o `fonte.uuid` de caminho trocado (fase 7); 6: o `id_longo` (pessoas-2 da auditoria 0.12.2); 5: a regra (B) do 3e-r1
TIPOS = ("credencial", "id_longo", "email", "usuario", "caminho_usuario", "documento", "numero_longo", "nome")

_MAI = "A-ZÀ-ÖØ-Þ"
_MIN = "a-zß-öø-ÿ"
PALAVRA = rf"[{_MAI}][{_MIN}]+(?:-[{_MAI}][{_MIN}]+)?"
# o "e" não liga: "Carla e Bruno" são duas pessoas
LIGA = r"(?:de|da|do|dos|das|di|du|van|von|del|della)"
# as palavras do nome se ligam por espaço ou tab, nunca pela quebra de linha (rodada 2 da 7a, R2-2)
SEQUENCIA = rf"{PALAVRA}(?:[ \t]+(?:{LIGA}[ \t]+)?{PALAVRA}){{0,3}}"
# o nome só começa depois de espaço, do começo do texto, de parêntese ou de aspas: nunca dentro de um caminho, de um
# e-mail ou de um identificador
_ANTES = r"(?<![\w\\/.@:-])"
NOME_NO_TEXTO = re.compile(_ANTES + rf"({SEQUENCIA})(?![\w@])")
# palavras com maiúscula que não são nome de pessoa (o mês, o dia, o pronome, o assistente)
NAO_NOME = {
    "janeiro", "fevereiro", "março", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
    "novembro", "dezembro", "january", "february", "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december", "segunda", "terça", "terca", "quarta", "quinta", "sexta", "sábado", "sabado",
    "domingo", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "eu", "i", "ok", "claude",
}
# o que nunca é nome, com maiúscula no começo de um título, de uma seção ou de um item: os pontos cardeais e as
# palavras de título e de seção comuns (chave sem acento)
NUNCA_NOME = {
    "norte", "sul", "leste", "oeste", "nordeste", "noroeste", "sudeste", "sudoeste", "centro-oeste", "north", "south",
    "east", "west", "resumo", "assunto", "objetivo", "contexto", "conclusao", "introducao", "observacao",
    "observacoes", "nota", "notas", "anexo", "anexos", "pauta", "ata", "agenda", "tabela", "grafico", "figura", "item",
    "itens", "total", "subtotal", "proposta", "novidades", "pessoal", "galera", "equipe", "time", "todos", "prazo",
    "prazos", "regiao", "vendas", "status", "tarefa", "tarefas", "pendencias", "proximos", "passos", "referencias",
    "sumario", "topicos", "fechamento", "resultado", "resultados", "summary", "subject", "overview", "note", "notes",
    "team", "all", "everyone", "the",
}
# a primeira palavra de um nome de organização: a sequência que começa por ela não é pessoa
ORGANIZACAO = {
    "observatorio", "instituto", "universidade", "faculdade", "banco", "secretaria", "ministerio", "associacao",
    "fundacao", "conselho", "departamento", "diretoria", "gerencia", "empresa", "grupo", "comite", "prefeitura",
    "governo", "tribunal", "hospital", "escola", "centro", "agencia", "camara", "sindicato", "cooperativa",
    "companhia", "university", "institute", "department", "bank", "ministry", "council", "foundation", "committee",
    "office", "group",
}
# o artigo ou a preposição em minúscula logo antes do nome, no meio da frase ("com o Caio", "para a Fernanda")
ANTES_DE_NOME = {
    "o", "a", "os", "as", "do", "da", "dos", "das", "no", "na", "nos", "nas", "ao", "aos", "à", "às", "com", "para",
    "pra", "pro", "pela", "pelo", "por", "de", "sem", "entre", "el", "la", "con", "del", "al", "with", "to", "from",
    "for", "by", "cc",
}
PALAVRA_ANTES = re.compile(r"(?<!\S)(\w+)[ \t]+[\"'(“]?$")
# a saudação abre a frase: o que vem depois dela já é o meio da frase ("Oi Bruno", "Dear Ana")
SAUDACOES = {"oi", "olá", "ola", "alô", "alo", "hi", "hello", "hey", "dear", "caro", "cara", "prezado", "prezada",
             "obrigado", "obrigada", "valeu", "thanks", "bom", "boa", "dia", "tarde", "noite"}
# o título antes do nome: não é nome, e o ponto dele não fecha a frase
ABREVIATURAS = {"sr", "sra", "srta", "dr", "dra", "prof", "profa", "eng", "mr", "mrs", "ms"}
ABREVIATURA_NO_FIM = re.compile(rf"(?i)\b(?:{'|'.join(sorted(ABREVIATURAS))})\.\s*$")
# produtos e marcas comuns numa conversa de trabalho, escritos com maiúscula no meio da frase: não viram [pessoa-N]
# (a lista é curta de propósito; o que faltar sai como pessoa, o lado seguro)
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
# a variável de ambiente de segredo, em maiúsculas: o valor sai com qualquer tamanho (`DB_PASS=Xy7#pq`)
VARIAVEL_SECRETA = re.compile(r"\b([A-Z][A-Z0-9_]*(?:PASS|PASSWD|PASSWORD|PWD|SECRET|TOKEN|KEY)[A-Z0-9_]*)"
                              r"(\s*=\s*)([\"']?)(?!\[)([^\s\"']+)\3")
# o nome de segredo, sozinho ou dentro de um identificador (`aws_secret_access_key`), e "a senha do banco é"; o valor
# tem 4 caracteres ou mais e não é só número (`max_tokens: 4096` fica)
NOME_DE_SEGREDO = re.compile(
    r"(?i)(?<![\w.-])([\w.-]*?(?:password|passwd|pwd|pass(?![a-z])|senha|token|secret|segredo|api[_-]?key|"
    r"chave[_ -]?(?:de[_ -]?)?api|access[_-]?key|private[_-]?key)[\w.-]*(?:\s+(?:do|da|de|of|for)\s+[\w-]+)?)"
    r"(\s*[:=]\s*|\s+(?:é|e|is)\s+)([\"']?)(?!\[)(?!\d+\b)([^\s\"',;]{4,})\3")
TOKEN_LONGO = re.compile(r"(?<![\w-])(?=[A-Za-z0-9_-]*[A-Za-z])(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{20,}(?![\w-])")
# o token longo só é `credencial` com um prefixo de formato de chave conhecido ou com uma palavra de segredo pouco
# antes, na mesma linha ("a chave é ..."); o resto (UUID, hash, nome de arquivo ou de tabela com ano) sai como
# `id_longo`, que também some do texto, mas não é sinal de credencial na descoberta (pessoas-2 da auditoria 0.12.2)
PREFIXO_DE_TOKEN = re.compile(r"(?:gh[pousr]_|glpat-|xox[abprs]-|sk-|sk_live_|rk_live_|AKIA|ASIA|AIza|"
                              r"dapi|ya29\.|eyJ)")
PALAVRA_DE_SEGREDO = re.compile(r"(?i)(?:chave|key|senha|password|passwd|token|secret|segredo|credencia)")
ANTES_DO_TOKEN = 40  # caracteres


def _parece_chave(m: re.Match) -> bool:
    antes = m.string[max(0, m.start() - ANTES_DO_TOKEN):m.start()].rsplit("\n", 1)[-1]
    return bool(PREFIXO_DE_TOKEN.match(m.group(0)) or PALAVRA_DE_SEGREDO.search(antes))
# o base64 com `/` ou `+` (as chaves de nuvem): maiúscula, minúscula e dígito, 20 caracteres ou mais
TOKEN_BASE64 = re.compile(r"(?<![\w/+=.-])(?=[A-Za-z0-9/+]*[A-Z])(?=[A-Za-z0-9/+]*[a-z])(?=[A-Za-z0-9/+]*\d)"
                          r"(?=[A-Za-z0-9]*[/+])[A-Za-z0-9/+]{20,}={0,2}(?![\w/+=.-])")
# a senha na linha de comando: `--password X`, `--password=X`, e o `-pX` colado depois de um cliente de banco
# (rodada 2 da 7a, R2-3)
SENHA_NA_LINHA = re.compile(r"(?i)(--?(?:password|passwd|pass|pwd)(?:[ \t]+|=))([\"']?)(?!\[)([^\s\"']+)\2")
SENHA_COLADA = re.compile(r"(?i)(\b(?:mysql|mysqldump|mariadb|psql)\b[^\n]*?[ \t]-p)(?!\[)([^\s-]\S*)")
# o login de domínio (`DOMINIO\usuario`), com o domínio em maiúsculas
LOGIN_DE_DOMINIO = re.compile(r"(?<![\w\\:])([A-Z][A-Z0-9-]{1,15})\\(?!\[)([A-Za-z][\w.-]{0,40})")
MENCAO = re.compile(r"(?<![\w.@/\\`])@[A-Za-z0-9](?:[\w.-]*[A-Za-z0-9_])?")
GIT_USUARIO = re.compile(r"(?i)(\buser\.name\s+)(\"[^\"\n]*\"|'[^'\n]*'|\S+)")
# a pasta de projeto do Code (`C--Users-<usuario>-Desktop-...`, `-Users-<usuario>-...`): o usuário pode ter hífen, então
# sai o resto do nome da pasta
PASTA_DO_PROJETO = re.compile(r"(?i)((?:\b[A-Za-z]-|(?<![\w-]))-(?:users|home)-)([^\\/\s\"'<>|]+)")
CAMINHO_USUARIO = re.compile(r"(?i)([\\/](?:users|home)[\\/]+)([^\\/\s\"'<>|]+)")
CPF = re.compile(r"(?<!\d)\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)")
CNPJ = re.compile(r"(?<!\d)\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}(?!\d)")
PASSAPORTE = re.compile(r"(?i)(\b(?:passaporte|passport)(?:\s+(?:n[º°o.]*|number|no\.?))?\s*:?\s*)[A-Z]{1,2}\d{6,8}\b")
DATA_HORA = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?\b"
                       r"|\b\d{1,2}/\d{1,2}/\d{2,4}\b|\b\d{1,2}:\d{2}(?::\d{2})?\b")
NUMERO = re.compile(r"(?<![\w])\+?(?:\(\d{1,4}\)\s?)?\d+(?:[ .\-/]\d+)*(?![\w])")
MINIMO_DE_DIGITOS = 8
# o começo de uma frase: o começo do texto, ou depois de ponto, exclamação, interrogação, ponto e vírgula, quebra de
# linha ou marcador de lista (também o numerado, "1)" e "2."). Os dois-pontos não abrem frase: a palavra com maiúscula
# depois deles é nome ("Responsável: Teodora Quintela").
COMECO_DE_FRASE = re.compile(r"(?:^|[.!?;\n])\s*(?:(?:[-*•]|\d{1,3}[.)])\s*)?[\"'(“]?\s*$")
# o rótulo de cabeçalho ou de ata antes do nome, e o fecho de mensagem na linha de cima (a assinatura)
ROTULO_ANTES = re.compile(r"(?i)\b(?:respons[aá]vel|para|de|cc|cco|autor|autora|dono|dona|aprovador|aprovadora|"
                          r"contato|owner|from|to|assignee|presentes|participantes|convidados|convidadas|ausentes|"
                          r"attendees|participants)\s*:\s*$")
FECHO_ANTES = re.compile(r"(?i)\b(?:abra[cç]os|att|atenciosamente|obrigad[oa]|regards|best|cheers)\s*[,.]?\s*\n\s*$")
# o rótulo de uma letra ou de número logo depois da palavra ("Cliente B", "Lote 3"; 3e-r1, R1 da 7a): sem o "I" e o
# "E" (o pronome do inglês e a conjunção em maiúscula), e nunca com ponto, barra ou hífen depois ("B. Souza", "12/03").
# O número só é rótulo no fim: com pontuação, "|", fim de linha ou do texto depois; com palavra depois ("o Campos 2
# vezes") é quantidade (R3 da 7a); o ponto nunca fecha o número ("12.03", "2.5 mil", "o Costa 2."; R3a)
ROTULO_DEPOIS = re.compile(r"[ \t]+(?:[A-DF-HJ-ZÀ-ÖØ-Þ](?=[ \t\n,;:)|]|$)|\d+(?=[ \t]*(?:[\n,;:)|]|$)))")
# a linha de cabeçalho de uma tabela: o resto da linha e, logo abaixo, o separador ("|---|---|")
CABECALHO_DE_TABELA = re.compile(r"[^\n]*\n[ \t]*\|?[ \t:]*-{3,}[-| \t:]*(?:\n|$)")
MINUSCULA = re.compile(rf"(?<![\w{_MAI}])[{_MIN}]+(?![\w])")
PULAR =SAUDACOES | NAO_NOME | NUNCA_NOME | ABREVIATURAS | PRODUTOS


def _sem_acento(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def _chave(nome: str) -> str:
    return " ".join(_sem_acento(nome).casefold().split())


def _dobrar(texto: str) -> tuple[str, list[int]]:
    """(o texto sem acento e sem caixa, a posição no original de cada letra dele). As duas cópias podem ter tamanhos
    diferentes (o acento decomposto some; o `ß` vira `ss`): o mapa leva o corte de volta ao lugar certo."""
    partes, mapa = [], []
    for i, c in enumerate(texto):
        d = _sem_acento(c).casefold()
        partes.append(d)
        mapa.extend([i] * len(d))
    return "".join(partes), mapa


def _tem_sinal(antes: str, puladas: list[str], resto: str, depois: str = "") -> bool | None:
    """Se a sequência `resto` (achada depois de `antes`, e das palavras `puladas` do começo dela; `depois` é o texto que
    vem logo após) tem um sinal de nome de pessoa: um primeiro nome comum, o título ou a saudação antes, ou o artigo ou
    a preposição em minúscula logo antes. A que começa por palavra de organização nunca tem.
    None (3e-r1): a palavra sozinha com rótulo depois ("o Fornecedor A"), que só deixa de ser nome se a mesma palavra
    aparecer em minúscula na conversa; quem decide é a `Mascara`, depois de ver a conversa inteira."""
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
    if not all(c in PRODUTOS for c in chaves):  # começou por palavra de seção: "o Time Comercial" fica
        return False
    # 3e-r1, regra (B) na forma estreita da 7a: a palavra sozinha seguida de rótulo de uma letra ou de número ("o
    # Fornecedor A"), que seria nome, fica pendente da prova de substantivo comum; a exceção só tira um sinal, nunca o
    # cria ("Tenho 3 caixas", no começo da frase, segue sem sinal). O primeiro nome da lista e o título, acima, e o
    # rótulo de cabeçalho e o fecho, aqui, ainda valem
    rotulo = (len(partes) == 1 and bool(ROTULO_DEPOIS.match(depois)) and not ROTULO_ANTES.search(antes)
              and not FECHO_ANTES.search(antes))
    m = PALAVRA_ANTES.search(antes)
    if m and m.group(1) in ANTES_DE_NOME:  # só em minúscula: "A Tabela" no começo da frase fica
        return None if rotulo else True
    # os sinais da v2 (rodada 4 da 7a, R4-1), sempre depois das listas do que nunca é nome
    if any(p in NUNCA_NOME for p in partes):
        return False
    # no meio da frase: depois de uma palavra, não de dois-pontos ("texto: Informamos" fica; o rótulo de cabeçalho,
    # "Para: Rosângela", é o sinal de baixo)
    # 3e-r1, regra (B): a célula da linha de cabeçalho de uma tabela ("| Pedidos |", com o "|---|" embaixo) abre como o
    # começo de frase; a célula de dados, não
    cabecalho = antes.rstrip().endswith("|") and bool(CABECALHO_DE_TABELA.match(depois))
    meio = not _comeco(antes) and not antes.rstrip().endswith(":") and not cabecalho
    sinal = meio or len(partes) >= 2 or bool(ROTULO_ANTES.search(antes)) or bool(FECHO_ANTES.search(antes))
    return None if sinal and rotulo else sinal


def _comeco(antes: str) -> bool:
    """Se o que vem depois de `antes` abre uma frase (o título com ponto, "Dra.", não abre)."""
    return bool(COMECO_DE_FRASE.search(antes)) and not ABREVIATURA_NO_FIM.search(antes)


class Mascara:
    """A máscara de uma conversa: a tabela nome → N vale para todos os textos passados a ela."""

    def __init__(self, nomes=None):
        completos = {_chave(n) for n in (nomes or []) if isinstance(n, str) and n.strip()}
        # cada parte de um nome da lista (3 letras ou mais, fora as ligações e as palavras que a heurística pula)
        # também é procurada sozinha, e recebe o número do nome inteiro: "Carla" sozinha sai como "Carla Mendes"
        # (rodada 2 da 7a, R2-1)
        self._parte_de: dict[str, str] = {}
        for nome in sorted(completos):
            for parte in nome.split():
                if (len(parte) >= 3 and parte != nome and parte not in completos and parte not in PULAR
                        and not re.fullmatch(LIGA, parte)):
                    self._parte_de.setdefault(parte, nome)
        self._lista = sorted(completos | set(self._parte_de), key=lambda n: -len(n))
        self._n: dict[str, int] = {}
        self.contagem: dict[str, int] = {t: 0 for t in TIPOS}
        # 3e-r1: a palavra com rótulo depois espera a conversa inteira; só sai da máscara se aparecer em minúscula
        self._pendentes: dict[str, str] = {}
        self._minusculas: set[str] = set()

    # -------------------------------------------------------------- nomes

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
        """(quantas palavras do começo foram puladas, o resto). Pula a saudação, o mês, o título e o produto, e a
        ligação que sobrar depois deles ("Excel da Fernanda" → "Fernanda")."""
        k = 0
        while k < len(palavras) and (_chave(palavras[k]) in PULAR
                                     or (k > 0 and re.fullmatch(LIGA, palavras[k].lower()))):
            k += 1
        return k, " ".join(palavras[k:])

    def aprender(self, texto) -> None:
        """Acha os nomes de um texto (heurística e lista) sem trocar nada; serve para a conversa inteira ser vista antes
        de mascarar, e o nome achado no meio valer também no começo de uma frase anterior."""
        if not isinstance(texto, str):
            return
        texto = unicodedata.normalize("NFC", texto)
        for m in NOME_ANTES_DO_EMAIL.finditer(texto):  # antes de o e-mail sair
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
        """A palavra com rótulo sem a prova de substantivo comum (ela mesma em minúscula na conversa) é nome."""
        for chave, resto in sorted(self._pendentes.items()):
            if chave not in self._minusculas:
                self._numero(resto)

    def _trocar_nomes(self, texto: str) -> str:
        self._decidir_pendentes()
        conhecidos = sorted(self._n, key=lambda n: -len(n))
        if conhecidos:
            # um nome conhecido em qualquer lugar, sem acento e sem caixa; o mapa leva cada achado de volta às posições
            # do original
            base, mapa = _dobrar(texto)
            achados = []
            espaco = r"\s+"
            for nome in conhecidos:
                # o padrão do nome fora do f-string: até o Python 3.11, a expressão dele não aceita barra invertida
                padrao_do_nome = re.escape(nome).replace(chr(92) + " ", espaco)
                for m in re.finditer(rf"(?<![\w\\/.@-]){padrao_do_nome}(?![\w@])", base):
                    ini, fim = mapa[m.start()], mapa[m.end() - 1] + 1
                    while fim < len(texto) and not _dobrar(texto[fim])[0]:  # o acento solto do fim do nome vai junto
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

    # -------------------------------------------------------------- dados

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
        # o nome antes do e-mail é achado em `aprender`; aqui o e-mail sai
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
        """O texto mascarado (o que não é texto volta como veio)."""
        if not isinstance(t, str) or not t:
            return t
        t = unicodedata.normalize("NFC", t)
        self.aprender(t)
        return self._trocar_nomes(self._sem_dados(t))


# campos estruturais do evento, que nunca têm texto da conversa
PROTEGIDOS = {"id", "tipo", "em", "agente", "agent_id", "tool_use_id", "pedido_tool_use_id", "ferramenta", "fonte",
              "etapa", "via", "mostrado", "nome", "widget", "cortado", "fim_do_turno", "decisao", "anexos", "do_stop",
              "multipla", "outro", "tokens_entrada", "tokens_saida", "tokens_cache_lido", "turnos"}
# os protegidos que são nomes vindos de fora (a ferramenta, a skill, o agente): passam pela máscara depois do texto;
# o nome de ferramenta comum (`Read`, `mcp__servidor__acao`) não tem o que trocar e volta igual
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
    """Uma cópia mascarada da conversa (cabeçalho na linha 1): todos os textos dos eventos e os avisos do cabeçalho.
    Primeiro acha os nomes na conversa inteira, depois troca. O cabeçalho ganha `mascara` com a versão, os tipos e a
    contagem (sem nenhum valor)."""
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
        # crítica da fase 7: o nome da ferramenta, da skill e do agente vem da telemetria e pode trazer um e-mail, um
        # número ou um nome da lista ('mcp__<servidor>__', a skill que a pessoa criou). Passa pela máscara; o nome que
        # ela não muda (o das ferramentas do perfil, o do condutor) fica como veio
        for k in IDENTIFICADORES:
            if isinstance(ev.get(k), str):
                ev[k] = m.texto(ev[k])
        # o `fonte.uuid` da telemetria é a referência ao arquivo de origem (`<caminho>:<linha>`), que pode ter o e-mail
        # no caminho: vira um número por conversa (o mesmo registro, o mesmo número). O UUID de uma transcrição fica
        fonte = ev.get("fonte")
        if isinstance(fonte, dict) and isinstance(fonte.get("uuid"), str) and not UUID.fullmatch(fonte["uuid"]):
            fonte["uuid"] = refs.setdefault(fonte["uuid"], f"ref-{len(refs) + 1}")
    if saida:
        cab = saida[0]
        cab["avisos"] = _aplicar(cab.get("avisos") or [], m)
        cab["mascara"] = {"versao": VERSAO, "aplicada": True, "tipos": list(TIPOS), "contagem": dict(m.contagem)}
    return saida


# ------------------------------------------------------------------------------------- a conferência depois da máscara

# A lista local de valores que não podem sobrar (fora do git; na fase 1, em
# `construcao-pmo/marcos/M26/fase1-local/valores-proibidos.json`, escrita pela orquestradora): um JSON com estas chaves,
# cada uma uma lista de textos. Quem lê o arquivo é o chamador (o `rodar.py selecionar`, 1d); aqui só se confere.
CHAVES_PROIBIDOS = ("nomes", "usuarios", "emails", "organizacoes")
# o tamanho a partir do qual um valor é procurado também dentro de outras palavras (abaixo dele, só como palavra, para
# uma sigla curta não casar com pedaços de hashes e ids e parar toda sessão)
DENTRO_PARTE_DE_NOME = 4
DENTRO_VALOR = 5


def _compacto(t: str) -> str:
    """Só letras e dígitos: `fulano.silva`, `fulano-silva` e `fulanosilva` ficam iguais."""
    return re.sub(r"[^a-z0-9]", "", t)


def _como_palavra(valor: str, base: str) -> int:
    return len(re.findall(rf"(?<![a-z0-9]){re.escape(valor)}(?![a-z0-9])", base))


def conferir(conteudo, proibidos: dict) -> int:
    """Quantos valores da lista sobraram no `conteudo` já mascarado (um texto, uma lista ou a conversa inteira, com
    todos os campos, os protegidos também). Devolve só a contagem, nunca o valor nem onde: com qualquer sobra, o
    chamador para e não grava nada.

    A busca não liga para maiúscula nem acento e entra nos identificadores (rodada 2 da 7a, R2-1):
      - `nomes`: cada parte do nome com 3 letras ou mais, sozinha ("Carla", "Mendes"), como palavra ("Ana" não casa
        com "banana"); a parte com 4 letras ou mais, também dentro de outras palavras, sem separador
        (`relatorioDaCarla`). O nome cujas partes são todas curtas é procurado inteiro, como palavra;
      - `usuarios`, `organizacoes` e `emails` (inteiro e a parte antes da arroba): comparados sem separador nenhum, nos
        dois lados (`fulanosilva` casa com `fulano.silva`), dentro de outras palavras com 5 caracteres ou mais, e
        como palavra abaixo disso.

    Os falsos alarmes que isso traz erram para o lado seguro: o chamador para e mostra a contagem."""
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
        # a ligação ("dos", "del") não é procurada sozinha: casaria com todo texto em português
        partes = [p for p in _compacto_partes(nome) if len(p) >= 3 and not re.fullmatch(LIGA, p)]
        if not partes and _compacto_partes(nome):  # "Li Bo": o nome inteiro, com ou sem separador, como palavra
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
