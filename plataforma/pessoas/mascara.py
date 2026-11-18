"""A máscara de nomes e de dados sensíveis do módulo de enablement de pessoas (M26, frente 1b; D85).

Roda no núcleo, antes do juiz e da descoberta: nenhum texto de conversa real chega a um modelo sem passar por aqui.

O que troca, nesta ordem (os tipos de `TIPOS`):
  - `credencial`: bloco de chave privada; usuário e senha numa URL; `Bearer <token>`; o valor depois de um nome de
    segredo (`senha:`, `token=`, `api_key:`...); e o token longo que mistura letra e dígito (20 caracteres ou mais);
  - `email`;
  - `caminho_usuario`: a pasta depois de `Users` ou `home` num caminho (o nome de usuário da máquina);
  - `documento`: CPF e CNPJ com a pontuação;
  - `numero_longo`: 8 dígitos ou mais, juntos ou com separador (telefone, conta, cartão), fora de data e hora;
  - `nome`: os nomes da lista da Instalação (só em memória) e os da heurística, trocados por `[pessoa-N]`, estável
    na conversa. A heurística, agnóstica de idioma: a palavra com inicial maiúscula fora do começo da frase (o que
    pega o nome depois de "com o", "falar com", "para a", "Oi" e "Dear"), a sequência antes de um e-mail, e toda
    ocorrência de um nome já achado na mesma conversa, inclusive no começo da frase. O primeiro nome de um nome já
    visto ("Ana", depois de "Ana Souza") recebe o mesmo N.

**O limite fica escrito:** a heurística erra para os dois lados. Troca palavra que não é nome (um produto com
maiúscula no meio da frase) e deixa passar o que está em `testes/fixtures/pessoas/falsos_negativos.json` (nome em
minúscula, nome só no começo da frase, nome em maiúsculas, nome colado num identificador). Por isso o achado do juiz
nunca copia texto da pessoa e fica só na pasta dela ou no armazenamento restrito.

**O valor cru não sai daqui:** nenhuma função grava, imprime ou põe em mensagem de erro o que trocou. Fora do texto
mascarado, só sai a contagem por tipo. A lista de nomes e a tabela nome → N vivem só na memória de uma `Mascara`.

Só biblioteca padrão.
"""

from __future__ import annotations

import copy
import re
import unicodedata

VERSAO = "1"
TIPOS = ("credencial", "email", "caminho_usuario", "documento", "numero_longo", "nome")

_MAI = "A-ZÀ-ÖØ-Þ"
_MIN = "a-zß-öø-ÿ"
PALAVRA = rf"[{_MAI}][{_MIN}]+(?:-[{_MAI}][{_MIN}]+)?"
LIGA = r"(?:de|da|do|dos|das|di|du|van|von|del|della|e)"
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

_EMAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
EMAIL = re.compile(_EMAIL)
NOME_ANTES_DO_EMAIL = re.compile(_ANTES + rf"({SEQUENCIA})\s*[<(\[]?\s*(?={_EMAIL})")
CHAVE_PRIVADA = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S)
URL_COM_SENHA = re.compile(r"(\b[a-zA-Z][a-zA-Z0-9+.-]*://)[^\s/:@]+:[^\s/@]+@")
BEARER = re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]{8,}")
NOME_DE_SEGREDO = re.compile(
    r"(?i)\b(password|passwd|pwd|senha|token|secret|segredo|api[_-]?key|chave[_ -]?(?:de[_ -]?)?api|access[_-]?key|"
    r"client[_-]?secret|private[_-]?key)\b(\s*[:=]\s*|\s+(?:é|e|is)\s+)([\"']?)([^\s\"',;]{4,})\3")
TOKEN_LONGO = re.compile(r"(?<![\w-])(?=[A-Za-z0-9_-]*[A-Za-z])(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{20,}(?![\w-])")
CAMINHO_USUARIO = re.compile(r"(?i)([\\/](?:users|home)[\\/]+)([^\\/\s\"'<>|]+)")
CPF = re.compile(r"(?<!\d)\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)")
CNPJ = re.compile(r"(?<!\d)\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}(?!\d)")
DATA_HORA = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?\b"
                       r"|\b\d{1,2}/\d{1,2}/\d{2,4}\b|\b\d{1,2}:\d{2}(?::\d{2})?\b")
NUMERO = re.compile(r"(?<![\w])\+?(?:\(\d{1,4}\)\s?)?\d+(?:[ .\-/]\d+)*(?![\w])")
MINIMO_DE_DIGITOS = 8
# o começo de uma frase: o começo do texto, ou depois de ponto, exclamação, interrogação, dois-pontos, quebra de linha
# ou marcador de lista
COMECO_DE_FRASE = re.compile(r"(?:^|[.!?:;\n]|^\s*[-*•]|\n\s*[-*•])\s*[\"'(“]?\s*$")


def _sem_acento(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def _chave(nome: str) -> str:
    return " ".join(_sem_acento(nome).casefold().split())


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

    def _e_nome(self, seq: str) -> bool:
        return _chave(seq).split()[0] not in NAO_NOME

    def aprender(self, texto) -> None:
        """Acha os nomes de um texto (heurística e lista) sem trocar nada; serve para a conversa inteira ser vista antes
        de mascarar, e o nome achado no meio valer também no começo de uma frase anterior."""
        if not isinstance(texto, str):
            return
        for m in NOME_ANTES_DO_EMAIL.finditer(texto):  # antes de o e-mail sair
            if self._e_nome(m.group(1)):
                self._numero(m.group(1))
        texto = self._sem_dados(texto, contar=False)
        for m in NOME_NO_TEXTO.finditer(texto):
            palavras = m.group(1).split()
            k = 0
            while k < len(palavras) and _chave(palavras[k]) in SAUDACOES | NAO_NOME:
                k += 1
            resto = " ".join(palavras[k:])
            if resto and self._e_nome(resto) and (k > 0 or not COMECO_DE_FRASE.search(texto[:m.start()])):
                self._numero(resto)
        chave = _sem_acento(texto).casefold()
        for nome in self._lista:
            if re.search(rf"(?<!\w){re.escape(nome)}(?!\w)", chave):
                self._numero(nome)

    def _trocar_nomes(self, texto: str) -> str:
        conhecidos = sorted(self._n, key=lambda n: -len(n))
        if conhecidos:
            # um nome conhecido em qualquer lugar, sem acento e sem caixa, com as mesmas letras do original
            base = _sem_acento(texto).casefold()
            achados = []
            for nome in conhecidos:
                for m in re.finditer(rf"(?<![\w\\/.@-]){re.escape(nome).replace(chr(92) + ' ', r'\s+')}(?![\w@])", base):
                    achados.append((m.start(), m.end(), nome))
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
        t = NOME_DE_SEGREDO.sub(troca("credencial", lambda m: m.group(1) + m.group(2) + "[credencial]"), t)
        # o nome antes do e-mail é achado em `aprender`; aqui o e-mail sai
        t = EMAIL.sub(troca("email", "[email]"), t)
        t = CAMINHO_USUARIO.sub(troca("caminho_usuario", lambda m: m.group(1) + "[usuario]"), t)
        t = TOKEN_LONGO.sub(troca("credencial", "[credencial]"), t)
        t = CPF.sub(troca("documento", "[documento]"), t)
        t = CNPJ.sub(troca("documento", "[documento]"), t)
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
