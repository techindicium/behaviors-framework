"""A máscara de nomes e de dados sensíveis do módulo de enablement de pessoas (M26, frente 1b; D85).

Roda no núcleo, antes do juiz e da descoberta: nenhum texto de conversa real chega a um modelo sem passar por aqui.

O texto entra em NFC (a forma composta), e a busca de nomes sem acento e sem caixa guarda, letra a letra, onde cada
letra estava no original: o corte nunca sai do lugar, nem com acento decomposto nem com `ß` (retorno da 7a na 1b).

O que troca, nesta ordem (os tipos de `TIPOS`):
  - `credencial`: bloco de chave privada; usuário e senha numa URL; `Bearer <token>`; a variável de ambiente de
    segredo (`PGPASSWORD=`, `DB_PASS=`, de qualquer tamanho); o valor depois de um nome de segredo, também dentro de
    um identificador (`senha:`, `token=`, `aws_secret_access_key =`, "a senha do banco é"); o token longo que mistura
    letra e dígito (20 caracteres ou mais) e o base64 com `/` ou `+` (as chaves de nuvem);
  - `email`;
  - `usuario`: a menção (`@fulano`) e o `user.name` do git;
  - `caminho_usuario`: a pasta depois de `Users` ou `home` num caminho, e o resto do nome da pasta de projeto do Code
    depois de `-Users-` (`C--Users-<usuario>-...`), onde não dá para saber onde o usuário acaba;
  - `documento`: CPF e CNPJ com a pontuação, e o número depois de "passaporte";
  - `numero_longo`: 8 dígitos ou mais, juntos ou com separador (telefone, conta, cartão), fora de data e hora;
  - `nome`: os nomes da lista da Instalação (só em memória) e os da heurística, trocados por `[pessoa-N]`, estável
    na conversa. A heurística, agnóstica de idioma:
      - a palavra com inicial maiúscula fora do começo da frase (o que pega o nome depois de "com o", "para a", de
        dois-pontos, de "Oi", "Dear" e de "Dra.");
      - no começo da frase, da linha ou do item de lista, duas palavras ou mais seguidas com maiúscula ("Carla
        Mendes"); uma sozinha fica ("Revisar o relatório");
      - a sequência antes de um e-mail;
      - toda ocorrência de um nome já achado na mesma conversa, inclusive no começo da frase. O primeiro nome de um
        nome já visto ("Ana", depois de "Ana Souza") recebe o mesmo N.

    Não são nome: o mês, o dia da semana, a saudação, o título ("Dra.") e os produtos de `PRODUTOS` ("Excel",
    "Power BI"), que a heurística pula antes de decidir.

**O limite fica escrito:** a heurística erra para os dois lados. Troca palavra que não é nome (um setor ou um produto
fora da lista, com maiúscula no meio da frase) e deixa passar o que está em
`testes/fixtures/pessoas/falsos_negativos.json`. Por isso há a segunda barreira, `conferir`: depois de mascarar, ela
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

VERSAO = "2"
TIPOS = ("credencial", "email", "usuario", "caminho_usuario", "documento", "numero_longo", "nome")

_MAI = "A-ZÀ-ÖØ-Þ"
_MIN = "a-zß-öø-ÿ"
PALAVRA = rf"[{_MAI}][{_MIN}]+(?:-[{_MAI}][{_MIN}]+)?"
# o "e" não liga: "Carla e Bruno" são duas pessoas
LIGA = r"(?:de|da|do|dos|das|di|du|van|von|del|della)"
SEQUENCIA = rf"{PALAVRA}(?:\s+(?:{LIGA}\s+)?{PALAVRA}){{0,3}}"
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
    r"(?i)(?<![\w.-])([\w.-]*?(?:password|passwd|pwd|senha|token|secret|segredo|api[_-]?key|"
    r"chave[_ -]?(?:de[_ -]?)?api|access[_-]?key|private[_-]?key)[\w.-]*(?:\s+(?:do|da|de|of|for)\s+[\w-]+)?)"
    r"(\s*[:=]\s*|\s+(?:é|e|is)\s+)([\"']?)(?!\[)(?!\d+\b)([^\s\"',;]{4,})\3")
TOKEN_LONGO = re.compile(r"(?<![\w-])(?=[A-Za-z0-9_-]*[A-Za-z])(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{20,}(?![\w-])")
# o base64 com `/` ou `+` (as chaves de nuvem): maiúscula, minúscula e dígito, 20 caracteres ou mais
TOKEN_BASE64 = re.compile(r"(?<![\w/+=.-])(?=[A-Za-z0-9/+]*[A-Z])(?=[A-Za-z0-9/+]*[a-z])(?=[A-Za-z0-9/+]*\d)"
                          r"(?=[A-Za-z0-9]*[/+])[A-Za-z0-9/+]{20,}={0,2}(?![\w/+=.-])")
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
# linha ou marcador de lista. Os dois-pontos não abrem frase: a palavra com maiúscula depois deles é nome
# ("Responsável: Teodora Quintela"), e errar para o lado de trocar é o certo aqui.
COMECO_DE_FRASE = re.compile(r"(?:^|[.!?;\n]|^\s*[-*•]|\n\s*[-*•])\s*[\"'(“]?\s*$")
PULAR = SAUDACOES | NAO_NOME | ABREVIATURAS | PRODUTOS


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


def _comeco(antes: str) -> bool:
    """Se o que vem depois de `antes` abre uma frase (o título com ponto, "Dra.", não abre)."""
    return bool(COMECO_DE_FRASE.search(antes)) and not ABREVIATURA_NO_FIM.search(antes)


class Mascara:
    """A máscara de uma conversa: a tabela nome → N vale para todos os textos passados a ela."""

    def __init__(self, nomes=None):
        self._lista = sorted({_chave(n) for n in (nomes or []) if isinstance(n, str) and n.strip()},
                             key=lambda n: -len(n))
        self._n: dict[str, int] = {}
        self.contagem: dict[str, int] = {t: 0 for t in TIPOS}

    # -------------------------------------------------------------- nomes

    def _numero(self, nome: str) -> int:
        k = _chave(nome)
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
        for m in NOME_NO_TEXTO.finditer(texto):
            k, resto = self._sem_o_que_pula(m.group(1).split())
            # depois de uma palavra pulada ("Oi", "Excel da"), já é o meio da frase; no começo, só duas palavras ou mais
            if resto and (k > 0 or not _comeco(texto[:m.start()]) or len(resto.split()) >= 2):
                self._numero(resto)
        chave = _sem_acento(texto).casefold()
        for nome in self._lista:
            if re.search(rf"(?<!\w){re.escape(nome)}(?!\w)", chave):
                self._numero(nome)

    def _trocar_nomes(self, texto: str) -> str:
        conhecidos = sorted(self._n, key=lambda n: -len(n))
        if conhecidos:
            # um nome conhecido em qualquer lugar, sem acento e sem caixa; o mapa leva cada achado de volta às posições
            # do original
            base, mapa = _dobrar(texto)
            achados = []
            for nome in conhecidos:
                for m in re.finditer(rf"(?<![\w\\/.@-]){re.escape(nome).replace(chr(92) + ' ', r'\s+')}(?![\w@])", base):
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
        t = VARIAVEL_SECRETA.sub(troca("credencial", lambda m: m.group(1) + m.group(2) + "[credencial]"), t)
        t = NOME_DE_SEGREDO.sub(troca("credencial", lambda m: m.group(1) + m.group(2) + "[credencial]"), t)
        # o nome antes do e-mail é achado em `aprender`; aqui o e-mail sai
        t = EMAIL.sub(troca("email", "[email]"), t)
        t = MENCAO.sub(troca("usuario", "[usuario]"), t)
        t = GIT_USUARIO.sub(troca("usuario", lambda m: m.group(1) + "[usuario]"), t)
        t = PASTA_DO_PROJETO.sub(troca("caminho_usuario", lambda m: m.group(1) + "[usuario]"), t)
        t = CAMINHO_USUARIO.sub(troca("caminho_usuario", lambda m: m.group(1) + "[usuario]"), t)
        t = TOKEN_BASE64.sub(troca("credencial", "[credencial]"), t)
        t = TOKEN_LONGO.sub(troca("credencial", "[credencial]"), t)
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
    for ev in saida[1:]:
        for k in list(ev):
            if k not in PROTEGIDOS:
                ev[k] = _aplicar(ev[k], m)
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
_SEPARADORES = re.compile(r"[\s._@-]+")


def _sem_separador(t: str) -> str:
    return _SEPARADORES.sub("-", t).strip("-")


def conferir(conteudo, proibidos: dict) -> int:
    """Quantos valores da lista sobraram no `conteudo` já mascarado (um texto, uma lista ou a conversa inteira, com
    todos os campos, os protegidos também). Devolve só a contagem, nunca o valor nem onde: com qualquer sobra, o
    chamador para e não grava nada.

    A busca não liga para maiúscula nem acento e entra nos identificadores:
      - `nomes`: cada nome, como palavra (não dentro de outra palavra: "Ana" não casa com "banana"), e os espaços do
        nome valem também como ponto, hífen ou sublinhado (`carla.mendes`, `C--Users-carla-mendes`);
      - `usuarios`, `organizacoes` e `emails`: em qualquer lugar, com ponto, hífen, sublinhado, arroba e espaço
        tratados como o mesmo separador; do e-mail, também a parte antes da arroba."""
    if not isinstance(proibidos, dict) or not set(proibidos) <= set(CHAVES_PROIBIDOS) or any(
            not isinstance(v, list) or not all(isinstance(x, str) for x in v) for v in proibidos.values()):
        raise ValueError("lista de valores proibidos fora do formato: um objeto com nomes, usuarios, emails e "
                         "organizacoes, cada um uma lista de textos")
    textos: list[str] = []
    _textos(conteudo, textos)
    base = "\n".join(_dobrar(unicodedata.normalize("NFC", t))[0] for t in textos)
    corrido = _sem_separador(base)
    sobras = 0
    for nome in proibidos.get("nomes", []):
        partes = _chave(nome).split()
        if partes:
            padrao = r"[\s._@-]+".join(re.escape(p) for p in partes)
            sobras += len(re.findall(rf"(?<![a-z]){padrao}(?![a-z])", base))
    valores = list(proibidos.get("usuarios", [])) + list(proibidos.get("organizacoes", []))
    for email in proibidos.get("emails", []):
        valores += [email, email.split("@")[0]]
    for valor in valores:
        alvo = _sem_separador(_chave(valor))
        if alvo:
            sobras += corrido.count(alvo)
    return sobras
