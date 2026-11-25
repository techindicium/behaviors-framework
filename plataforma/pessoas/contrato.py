"""Os contratos do módulo de enablement de pessoas (M26, frente 1b; D81, D84, D98). O detalhe está no `FORMATO.md`.

  - `conversa/2`: o superconjunto do `conversa/1`, com a identidade em pseudônimo, o contexto do BEP, a etapa em cada
    evento, a máscara e o idioma. O conversor `1 → 2` não perde evento.
  - `consolidado-pessoa/1`: o que o job carrega. Só números, códigos e pseudônimos: o validador recusa toda chave fora
    da lista e todo valor fora do formato, para nenhum texto da conversa entrar por um campo permitido.
  - o pseudônimo: o HMAC-SHA256 do identificador canônico com o sal. Quem calcula é o núcleo, nunca o adaptador.

Nenhuma mensagem de erro traz valor cru (só o nome do campo e a linha). É uma das seis peças que o pacote leva (D76):
só importa a biblioteca padrão.
"""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import hmac
import json
import re
from pathlib import Path

ESQUEMA = "conversa/2"
ESQUEMA_1 = "conversa/1"
ESQUEMA_CONSOLIDADO = "consolidado-pessoa/1"
ASSISTENTE = "assistente"
CONDUTOR = "condutor"

SUPERFICIES_DO_NUCLEO = ("outra", "sintetico")  # as do assistente vêm do perfil (`superficies()`)
FONTE_TIPOS = ("telemetria", "conversa_pronta", "vereditos_prontos", "sintetico")
CONTEXTO_BEP = ("sim", "nao", "desconhecido")
IDIOMAS = ("pt", "en", "outro")
NIVEIS_FONTE = ("N0", "N1", "N2", "N3")
DIMENSOES = ("delegar", "descrever", "verificar", "responder")
VEREDITOS = ("true", "false", "na")
MOTIVOS_NA = ("escopo", "sem_gatilho", "lacuna", "nao_julgavel", "desacordo")  # desacordo: a segunda leitura discorda
ESTADOS_CONVERSA = ("julgada", "nao_confiavel", "erro")
DECISOES_PERMISSAO = ("aceitou", "recusou", "automatica")
TIPOS_ANEXO = ("documento", "imagem", "planilha", "outro")

# ------------------------------------------------------------------------------------------------ os perfis
#
# Fase 3 do framework: nenhum nome de ferramenta, de superfície de produto ou de plugin no núcleo. Vêm de dois arquivos
# (formato no `FORMATO.md`, "Os perfis"), lidos na primeira vez que se usam:
#   - o do assistente (`perfil-assistente/1`): as superfícies dele e o efeito de cada ferramenta, pelo nome;
#   - o do consumidor (`perfil-consumidor/1`): o plugin que conduz em etapas (D84): o prefixo das skills, a etapa de
#     cada uma, a que zera a etapa e o agente que julga no modo de sessão. Sem consumidor, nenhuma etapa.
# Os nomes antigos (`SUPERFICIES`, `ETAPA_DA_SKILL`, `RETOMAR`, `PREFIXO_BEP`, `COMANDO_BEP`) seguem como atributos
# do módulo, calculados do perfil (`__getattr__`), para quem já os lê.

PERFIS = Path(__file__).resolve().parent / "perfis"
# O que vai junto do `contrato.py` em toda cópia (o pacote do plugin consumidor também): sem um padrão embutido, de
# propósito (os nomes voltariam ao núcleo); a falta falha alto, dizendo o arquivo (crítica da fase 3)
ARQUIVOS_DOS_PERFIS = ("perfis/assistente.json", "perfis/consumidor.json")
ESQUEMA_ASSISTENTE = "perfil-assistente/1"
ESQUEMA_CONSUMIDOR = "perfil-consumidor/1"
EFEITOS = ("leitura", "gravacao", "envio", "delegacao")
_ORIGEM_DOS_PERFIS: dict = {"assistente": PERFIS / "assistente.json", "consumidor": PERFIS / "consumidor.json"}
_PERFIS_LIDOS: dict = {}
_NOME_DE_SKILL = re.compile(r"[a-z][a-z0-9-]*")
_PREFIXO = re.compile(r"[a-z][a-z0-9-]*:")


class PerfilRecusado(ValueError):
    """O perfil do assistente ou do consumidor fora do formato. A mensagem diz o campo, nunca o valor."""


def _textos(v, campo: str, vazio: bool = False) -> list:
    if not isinstance(v, list) or not all(isinstance(x, str) and x for x in v) or (not v and not vazio):
        raise PerfilRecusado(f"{campo}: uma lista de textos")
    return list(v)


LADOS_DO_TEXTO = ("fala_da_pessoa", "resposta_da_ia")


def _opcoes_de_conteudo(o, superficies_: list) -> dict:
    """{lado: {superficie: [opção]}}, opcional (sem ele, a sonda do texto não sabe dizer qual opção ligar)."""
    if not isinstance(o, dict) or set(o) - set(LADOS_DO_TEXTO) - {"descricao"}:
        raise PerfilRecusado(f"opcoes_de_conteudo: as chaves {', '.join(LADOS_DO_TEXTO)}")
    saida = {}
    for lado in LADOS_DO_TEXTO:
        por_sup = o.get(lado, {})
        if not isinstance(por_sup, dict) or any(s not in superficies_ for s in por_sup):
            raise PerfilRecusado(f"opcoes_de_conteudo.{lado}: {{superfície do perfil: [opção]}}")
        saida[lado] = {s: tuple(_textos(v, f"opcoes_de_conteudo.{lado}")) for s, v in por_sup.items()}
    return saida


def conferir_assistente(p) -> dict:
    """O perfil do assistente conferido: {superficies, ferramentas{leitura, gravacao, envio, delegacao},
    envio_por_nome{prefixo, contem}, campos{arquivo, conteudo}, opcoes_de_conteudo{fala_da_pessoa, resposta_da_ia}}."""
    if not isinstance(p, dict) or p.get("esquema") != ESQUEMA_ASSISTENTE:
        raise PerfilRecusado(f"esquema: {ESQUEMA_ASSISTENTE}")
    sup = _textos(p.get("superficies"), "superficies")
    if any(s in SUPERFICIES_DO_NUCLEO or not _NOME_DE_SKILL.fullmatch(s) for s in sup):
        raise PerfilRecusado("superficies: nomes curtos, fora das do núcleo")
    f = p.get("ferramentas")
    if not isinstance(f, dict) or set(f) != set(EFEITOS):
        raise PerfilRecusado(f"ferramentas: as chaves {', '.join(EFEITOS)}")
    por_nome = p.get("envio_por_nome", {"prefixo": "", "contem": []})
    if not isinstance(por_nome, dict) or not isinstance(por_nome.get("prefixo"), str):
        raise PerfilRecusado("envio_por_nome: {prefixo, contem}")
    campos = p.get("campos", {})
    if not isinstance(campos, dict):
        raise PerfilRecusado("campos: {arquivo, conteudo}")
    return {"opcoes_de_conteudo": _opcoes_de_conteudo(p.get("opcoes_de_conteudo", {}), sup),
            "superficies": tuple(sup),
            "ferramentas": {k: tuple(_textos(f[k], f"ferramentas.{k}", True)) for k in EFEITOS},
            "envio_por_nome": {"prefixo": por_nome["prefixo"],
                               "contem": tuple(x.lower() for x in _textos(por_nome.get("contem", []),
                                                                          "envio_por_nome.contem", True))},
            "campos": {k: tuple(_textos(campos.get(k, []), f"campos.{k}", True)) for k in ("arquivo", "conteudo")}}


def conferir_consumidor(p) -> dict:
    """O perfil do consumidor conferido: {prefixo, etapas, retomar, agente_juiz}."""
    if not isinstance(p, dict) or p.get("esquema") != ESQUEMA_CONSUMIDOR:
        raise PerfilRecusado(f"esquema: {ESQUEMA_CONSUMIDOR}")
    if not isinstance(p.get("prefixo"), str) or not _PREFIXO.fullmatch(p["prefixo"]):
        raise PerfilRecusado("prefixo: o nome do plugin e dois-pontos")
    etapas = p.get("etapas")
    if not isinstance(etapas, dict) or not etapas or not all(
            isinstance(k, str) and _NOME_DE_SKILL.fullmatch(k) and isinstance(v, int) and not isinstance(v, bool)
            and 1 <= v <= 6 for k, v in etapas.items()):
        raise PerfilRecusado("etapas: {skill: etapa de 1 a 6}")
    retomar = p.get("retomar")
    if retomar is not None and (not isinstance(retomar, str) or not _NOME_DE_SKILL.fullmatch(retomar)
                                or retomar in etapas):
        raise PerfilRecusado("retomar: o nome de uma skill fora das etapas, ou nulo")
    juiz = p.get("agente_juiz")
    if juiz is not None and not (isinstance(juiz, str) and juiz.strip()):
        raise PerfilRecusado("agente_juiz: um texto, ou nulo")
    return {"prefixo": p["prefixo"], "etapas": dict(etapas), "retomar": retomar, "agente_juiz": juiz}


_CONFERIR = {"assistente": conferir_assistente, "consumidor": conferir_consumidor}


def usar_perfis(assistente=None, consumidor=None) -> None:
    """Troca a origem dos perfis: um caminho de arquivo, um dicionário já lido ou, no consumidor, `False` (sem
    consumidor). `None` deixa como está. Os perfis são lidos de novo no próximo uso."""
    for qual, origem in (("assistente", assistente), ("consumidor", consumidor)):
        if origem is None:
            continue
        if origem is False and qual == "assistente":
            raise PerfilRecusado("o assistente não pode faltar")
        _ORIGEM_DOS_PERFIS[qual] = origem
    _PERFIS_LIDOS.clear()


def perfis_padrao() -> None:
    """Volta aos dois arquivos de `perfis/`."""
    _ORIGEM_DOS_PERFIS.update(assistente=PERFIS / "assistente.json", consumidor=PERFIS / "consumidor.json")
    _PERFIS_LIDOS.clear()


def perfil(qual: str) -> dict | None:
    """O perfil conferido (`assistente` ou `consumidor`), lido uma vez. O consumidor pode ser None (sem consumidor)."""
    if qual not in _CONFERIR:
        raise ValueError("perfil: assistente ou consumidor")
    if qual not in _PERFIS_LIDOS:
        origem = _ORIGEM_DOS_PERFIS[qual]
        if origem is False:
            _PERFIS_LIDOS[qual] = None
        else:
            if not isinstance(origem, dict):
                if origem == PERFIS / f"{qual}.json" and not Path(origem).is_file():
                    raise PerfilRecusado(f"falta perfis/{qual}.json ao lado do contrato.py: toda cópia do módulo "
                                         "leva a pasta perfis/ (ARQUIVOS_DOS_PERFIS)")
                try:
                    origem = json.loads(Path(origem).read_bytes().decode("utf-8"))
                except (OSError, ValueError, UnicodeDecodeError):
                    raise PerfilRecusado(f"o perfil do {qual} não se lê como JSON") from None
            _PERFIS_LIDOS[qual] = _CONFERIR[qual](origem)
    return _PERFIS_LIDOS[qual]


def superficies() -> tuple:
    """As superfícies aceitas: as do assistente e as do núcleo (`outra`, `sintetico`)."""
    return perfil("assistente")["superficies"] + SUPERFICIES_DO_NUCLEO


def _consumidor() -> dict:
    return perfil("consumidor") or {"prefixo": None, "etapas": {}, "retomar": None, "agente_juiz": None}


def prefixo_do_consumidor() -> str | None:
    """O prefixo das skills do plugin consumidor (`<plugin>:`), ou None sem consumidor."""
    return _consumidor()["prefixo"]


def comando_do_consumidor():
    """O comando digitado `/<plugin>:<skill>`, como expressão (o grupo 1 é a skill), ou None sem consumidor."""
    prefixo = _consumidor()["prefixo"]
    return re.compile(r"^\s*/" + re.escape(prefixo) + r"([a-z][a-z0-9-]*)\b") if prefixo else None


def __getattr__(nome):
    """Os nomes antigos, calculados dos perfis (PEP 562)."""
    if nome == "SUPERFICIES":
        return superficies()
    if nome == "ETAPA_DA_SKILL":
        return dict(_consumidor()["etapas"])
    if nome == "RETOMAR":
        return _consumidor()["retomar"]
    if nome == "PREFIXO_BEP":
        return prefixo_do_consumidor()
    if nome == "COMANDO_BEP":
        return comando_do_consumidor()
    raise AttributeError(nome)


# ------------------------------------------------------------------------------------------------ pseudônimo

def _hmac(dominio: str, valor: str, sal) -> str:
    """O HMAC de `<dominio>:<valor>` (1d, ponto 2 da 7a): o mesmo texto como pessoa e como sessão dá pseudônimos
    diferentes."""
    if not isinstance(valor, str) or not valor.strip():
        raise ValueError("identificador vazio")
    if isinstance(sal, str):
        sal = sal.encode("utf-8")
    if not isinstance(sal, (bytes, bytearray)) or not sal:
        raise ValueError("sal vazio")
    return hmac.new(bytes(sal), f"{dominio}:{valor}".encode("utf-8"), hashlib.sha256).hexdigest()


def pessoa_id(identificador: str, sal) -> str:
    """O pseudônimo da pessoa: 64 hexadecimais. O identificador canônico é sem espaço nas pontas e em minúsculas."""
    return _hmac("pessoa", identificador.strip().lower() if isinstance(identificador, str) else identificador, sal)


def conversa_id(sessao: str, sal) -> str:
    """O id da conversa no consolidado: o HMAC do id da sessão com o mesmo sal (o id cru não sai da máquina)."""
    return _hmac("conversa", sessao.strip() if isinstance(sessao, str) else sessao, sal)


# ------------------------------------------------------------------------------------------------ o instante

INSTANTE = re.compile(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2})(?::(\d{2})(?:\.(\d{1,9}))?)?(Z|[+-]\d{2}:\d{2})?")


def instante_utc(texto) -> dt.datetime | None:
    """Uma data e hora ISO (`AAAA-MM-DDTHH:MM[:SS[.f]]`, com `Z`, com fuso ou sem, que conta como UTC), em UTC.
    A fração vai de 1 a 9 dígitos (o `fromisoformat` do 3.9 só lê 3 ou 6: aqui ela é ajustada a 6 antes). A data
    sozinha e o que não é instante dão None: comparar por dia deixa entrar o que veio antes no mesmo dia."""
    m = INSTANTE.fullmatch(texto.strip()) if isinstance(texto, str) else None
    if not m:
        return None
    base, segundos, fracao, fuso = m.groups()
    normal = f"{base}:{segundos or '00'}.{(fracao or '0')[:6].ljust(6, '0')}"
    normal += "+00:00" if fuso in (None, "Z") else fuso
    try:
        quando = dt.datetime.fromisoformat(normal)
    except ValueError:
        return None
    if quando.tzinfo is None:
        return quando.replace(tzinfo=dt.timezone.utc)
    return quando.astimezone(dt.timezone.utc)


def texto_utc(quando: dt.datetime) -> str:
    """O instante em texto, UTC, até os segundos: `AAAA-MM-DDTHH:MM:SSZ`."""
    return quando.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ------------------------------------------------------------------------------------------------ a etapa (D84)

def etapa_da_skill(nome) -> int | str | None:
    """A etapa de uma skill do consumidor pelo nome (`<plugin>:planejar` ou `planejar`): 1 a 6, o nome da skill que
    zera (`"retomar"` no BEP), ou None (outra skill, outro prefixo, sem consumidor)."""
    c = _consumidor()
    if not isinstance(nome, str) or not c["prefixo"]:
        return None
    n = nome.strip()
    if ":" in n:
        if not n.startswith(c["prefixo"]):
            return None
        n = n[len(c["prefixo"]):]
    n = n.split()[0] if n.split() else ""
    if c["retomar"] and n == c["retomar"]:
        return c["retomar"]
    return c["etapas"].get(n)


def _chamada_de_etapa(ev: dict, comando=None):
    """A etapa que um evento chama (1 a 6, a skill que zera) ou None. Conta a skill do assistente principal e o
    comando `/<plugin>:<skill>` digitado pela pessoa (no Code, o comando digitado não gera evento `skill`)."""
    if ev.get("tipo") == "skill" and not ev.get("agent_id"):
        return etapa_da_skill(ev.get("nome"))
    if ev.get("tipo") == "mensagem_pessoa" and ev.get("via") == "chat" and not ev.get("agent_id"):
        comando = comando or comando_do_consumidor()
        m = comando.match(str(ev.get("texto") or "")) if comando else None
        if m:
            return etapa_da_skill(m.group(1))
    return None


def marcar_etapas(eventos: list[dict], bep: str) -> None:
    """Grava `etapa` em cada evento (no lugar): a da última skill de etapa chamada até ele, inclusive a do próprio
    evento da chamada; `retomar` zera; sem o BEP (`bep` diferente de `sim`), nenhuma."""
    atual = None
    retomar, comando = _consumidor()["retomar"], comando_do_consumidor()
    for ev in eventos:
        if bep == "sim":
            chamada = _chamada_de_etapa(ev, comando)
            if chamada is not None and chamada == retomar:
                atual = None
            elif chamada is not None:
                atual = chamada
        ev["etapa"] = atual if bep == "sim" else None


# ------------------------------------------------------------------------------------------------ o idioma

_PALAVRAS = {
    "pt": {"de", "que", "não", "nao", "uma", "para", "com", "por", "você", "voce", "isso", "está", "esta", "mas", "como",
           "mais", "também", "tambem", "preciso", "quero", "fazer", "é", "o", "os", "as", "do", "da", "no", "na"},
    "en": {"the", "and", "that", "is", "you", "for", "with", "this", "it", "not", "are", "can", "please", "need", "want",
           "what", "how", "to", "of", "in", "on", "make"},
}


def detectar_idioma(textos) -> str:
    """`pt`, `en` ou `outro`, pelas palavras comuns das falas (só contagem; nenhuma palavra é guardada)."""
    contagem = {"pt": 0, "en": 0}
    for t in textos or []:
        for p in re.findall(r"[a-zà-ú]+", str(t).lower()):
            for idioma, palavras in _PALAVRAS.items():
                if p in palavras:
                    contagem[idioma] += 1
    total = contagem["pt"] + contagem["en"]
    if total < 3:
        return "outro"
    if contagem["pt"] >= 2 * contagem["en"]:
        return "pt"
    if contagem["en"] >= 2 * contagem["pt"]:
        return "en"
    return "outro"


# ------------------------------------------------------------------------------------------------ 1 → 2

def converter_1_2(linhas: list[dict], contexto: dict) -> list[dict]:
    """Do `conversa/1` (cabeçalho na linha 1) ao `conversa/2`, sem perder evento.

    `contexto`: `bep` (`sim`, `nao`, `desconhecido`; padrão `sim`, a conversa do anotador) e `degrau` (int ou None);
    opcionais: `pessoa_id`, `fonte` ({tipo, adaptador, versao_adaptador}) e `superficie`. O módulo não tem aceite: o
    `aceite_ref` não entra no cabeçalho."""
    if not linhas or not isinstance(linhas[0], dict) or linhas[0].get("esquema") != ESQUEMA_1:
        raise ValueError("a entrada não é um conversa/1 (a linha 1 é o cabeçalho)")
    contexto = dict(contexto or {})
    bep = contexto.get("bep", "sim")
    if bep not in CONTEXTO_BEP:
        raise ValueError("contexto.bep fora da lista")
    degrau = contexto.get("degrau")
    if degrau is not None and (isinstance(degrau, bool) or not isinstance(degrau, int)):
        raise ValueError("contexto.degrau deve ser inteiro ou nulo")
    cab1 = linhas[0]
    eventos = copy.deepcopy(linhas[1:])
    for ev in eventos:
        if ev.get("agente") == CONDUTOR:
            ev["agente"] = ASSISTENTE
    marcar_etapas(eventos, bep)
    origem = cab1.get("origem") or {}
    fonte = contexto.get("fonte") or {"tipo": "conversa_pronta", "adaptador": origem.get("leitor"),
                                      "versao_adaptador": origem.get("versao_leitor")}
    chave = copy.deepcopy(cab1.get("chave") or {})
    if contexto.get("superficie"):
        chave["superficie"] = contexto["superficie"]
    falas = [e.get("texto") for e in eventos if e.get("tipo") == "mensagem_pessoa" and e.get("via") == "chat"]
    cab2 = {
        "esquema": ESQUEMA, "tipo": "cabecalho", "chave": chave,
        "pessoa_id": contexto.get("pessoa_id"),
        "fonte": fonte, "contexto": {"bep": bep, "degrau": degrau},
        "mascara": {"versao": None, "aplicada": False, "tipos": [], "contagem": {}},
        "idioma": detectar_idioma(falas),
        "subagentes": copy.deepcopy(cab1.get("subagentes") or []),
        "faltou": copy.deepcopy(cab1.get("faltou") or []),
        "lacunas": copy.deepcopy(cab1.get("lacunas") or []),
        "avisos": copy.deepcopy(cab1.get("avisos") or []),
    }
    return [cab2] + eventos


# ------------------------------------------------------------------------------------------------ validar o conversa/2

HEX64 = re.compile(r"^[0-9a-f]{64}$")
REF = re.compile(r"^E\d{4,6}$")
# Os campos de código têm cada um o seu formato (retorno da 7a na 1b): nenhum aceita um UUID de sessão nem um nome de
# usuário. O adaptador: os `NOME` de `fontes/` (o teste confere que a lista bate). A versão do catálogo: os 12
# hexadecimais do `catalogo.versao_catalogo`. A versão do juiz: um prefixo da lista mais uma versão numérica (a 1d fixa
# o prefixo do motor; até lá, a lista fechada).
# O `aceite_ref` (`R<n>-AAAA-MM-DD`, `T<n>-AAAA-MM-DD` ou `sintetico`) é do plugin consumidor (o BEP manda o dele). O
# módulo não tem aceite (2026-11-25): o campo não é exigido e é ignorado; quando vem, só se confere o formato, para
# que um campo de texto não carregue uma identidade
ACEITE_REF = re.compile(r"^(?:[RT]\d{1,3}-\d{4}-\d{2}-\d{2}|sintetico)$")
ADAPTADORES = ("arquivo", "sintetico", "telemetria")
VERSAO_CATALOGO = re.compile(r"^[0-9a-f]{12}$")
PREFIXOS_VERSAO_JUIZ = ("sintetico", "pessoas")
VERSAO_JUIZ = re.compile(rf"^(?:{'|'.join(PREFIXOS_VERSAO_JUIZ)})-\d{{1,3}}(?:\.\d{{1,3}}){{0,2}}$")
DIA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATA_HORA = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$")
BEHAVIOR = re.compile(r"^pessoa-[a-z0-9]+(?:-[a-z0-9]+)*$")
CLAUSULA_ID = re.compile(r"^[a-z][a-z0-9-]{0,40}:\d{1,2}$")  # a seção e o número do modo de falha


def _etapa_ok(v) -> bool:
    return v is None or (isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 6)


def validar_conversa(linhas: list[dict]) -> list[str]:
    """Os erros de um `conversa/2` (cabeçalho na linha 1), sem valor cru; vazia quando passa."""
    if not linhas or not isinstance(linhas[0], dict):
        return ["linha 1: falta o cabeçalho"]
    cab, erros = linhas[0], []
    if cab.get("esquema") != ESQUEMA or cab.get("tipo") != "cabecalho":
        erros.append("linha 1: esquema ou tipo do cabeçalho errado")
    chave = cab.get("chave") if isinstance(cab.get("chave"), dict) else {}
    if chave.get("superficie") not in superficies():
        erros.append("cabeçalho: chave.superficie fora da lista")
    if chave.get("nivel_fonte") not in NIVEIS_FONTE:
        erros.append("cabeçalho: chave.nivel_fonte fora da lista")
    if not isinstance(chave.get("sessao_claude"), str) or not chave.get("sessao_claude"):
        erros.append("cabeçalho: falta chave.sessao_claude")
    if cab.get("pessoa_id") is not None and not HEX64.match(str(cab.get("pessoa_id"))):
        erros.append("cabeçalho: pessoa_id não é um pseudônimo (64 hexadecimais)")
    if cab.get("aceite_ref") is not None and not ACEITE_REF.match(str(cab.get("aceite_ref"))):
        erros.append("cabeçalho: aceite_ref fora do formato")
    fonte = cab.get("fonte") if isinstance(cab.get("fonte"), dict) else None
    if fonte is None or fonte.get("tipo") not in FONTE_TIPOS:
        erros.append("cabeçalho: fonte.tipo fora da lista")
    ctx = cab.get("contexto") if isinstance(cab.get("contexto"), dict) else None
    if ctx is None or set(ctx) != {"bep", "degrau"}:
        erros.append("cabeçalho: contexto deve ter só bep e degrau (a etapa vai em cada evento)")
    else:
        if ctx.get("bep") not in CONTEXTO_BEP:
            erros.append("cabeçalho: contexto.bep fora da lista")
        if ctx.get("degrau") is not None and (isinstance(ctx["degrau"], bool) or not isinstance(ctx["degrau"], int)):
            erros.append("cabeçalho: contexto.degrau deve ser inteiro ou nulo")
    masc = cab.get("mascara")
    if not isinstance(masc, dict) or not isinstance(masc.get("aplicada"), bool) or not isinstance(masc.get("tipos"), list):
        erros.append("cabeçalho: mascara deve ter aplicada (lógico) e tipos (lista)")
    if cab.get("idioma") not in IDIOMAS:
        erros.append("cabeçalho: idioma fora da lista")
    for campo in ("subagentes", "faltou", "lacunas", "avisos"):
        if not isinstance(cab.get(campo), list):
            erros.append(f"cabeçalho: {campo} deve ser lista")
    if len(linhas) < 2:
        erros.append("conversa sem evento")
    ids = set()
    bep = ctx.get("bep") if isinstance(ctx, dict) else None
    for n, ev in enumerate(linhas[1:], 2):
        if not isinstance(ev, dict):
            erros.append(f"linha {n}: o evento não é um objeto")
            continue
        if not isinstance(ev.get("id"), str) or not REF.match(ev["id"]) or ev["id"] in ids:
            erros.append(f"linha {n}: id ausente, fora do formato ou repetido")
        ids.add(ev.get("id"))
        if ev.get("agente") == CONDUTOR:
            erros.append(f"linha {n}: agente `condutor` no conversa/2 (é `assistente`)")
        if "etapa" not in ev or not _etapa_ok(ev.get("etapa")):
            erros.append(f"linha {n}: etapa ausente ou fora de 1 a 6")
        elif bep != "sim" and ev.get("etapa") is not None:
            erros.append(f"linha {n}: etapa sem o BEP")
        if ev.get("tipo") == "decisao_permissao" and ev.get("decisao") not in DECISOES_PERMISSAO:
            erros.append(f"linha {n}: decisao_permissao.decisao fora da lista")
        if "anexos" in ev:
            erros += [f"linha {n}: {e}" for e in _erros_anexos(ev["anexos"])]
    return erros


def _erros_anexos(anexos) -> list[str]:
    """`anexos`: [{tipo, quantos}], nunca o conteúdo nem o nome do arquivo."""
    if not isinstance(anexos, list):
        return ["anexos deve ser lista"]
    erros = []
    for a in anexos:
        if not isinstance(a, dict) or set(a) != {"tipo", "quantos"} or a.get("tipo") not in TIPOS_ANEXO \
                or not isinstance(a.get("quantos"), int) or isinstance(a.get("quantos"), bool) or a["quantos"] < 1:
            erros.append("anexos: cada item é só {tipo, quantos}, com o tipo da lista")
    return erros


# ------------------------------------------------------------------------------------------------ o consolidado

def _inteiro(v, minimo: int = 0) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= minimo


# D117: os tetos dos dois textos da ocorrência (a citação do juiz vai até 200; a justificativa é o `achado`)
EVIDENCIA_MAXIMA = 200
JUSTIFICATIVA_MAXIMA = 1000

# campo → conferência do valor; a lista é fechada: chave fora dela é erro
CAMPOS_CONVERSA = {
    "esquema": lambda v: v == ESQUEMA_CONSOLIDADO,
    "tipo": lambda v: v == "conversa",
    "conversa_id": lambda v: isinstance(v, str) and bool(HEX64.match(v)),
    "pessoa_id": lambda v: isinstance(v, str) and bool(HEX64.match(v)),
    "aceite_ref": lambda v: v is None or (isinstance(v, str) and bool(ACEITE_REF.match(v))),  # opcional, ignorado
    "superficie": lambda v: v in superficies(),
    "fonte_tipo": lambda v: v in FONTE_TIPOS,
    "adaptador": lambda v: v is None or v in ADAPTADORES,
    "contexto_bep": lambda v: v in CONTEXTO_BEP,
    "degrau": lambda v: v is None or _inteiro(v, 1),
    "eventos": lambda v: _inteiro(v),
    "dimensoes_com_gatilho": lambda v: isinstance(v, list) and all(d in DIMENSOES for d in v)
                                       and len(set(v)) == len(v),
    "julgado_em": lambda v: isinstance(v, str) and bool(DATA_HORA.match(v)),
    "dia": lambda v: isinstance(v, str) and bool(DIA.match(v)),
    "versao_catalogo": lambda v: isinstance(v, str) and bool(VERSAO_CATALOGO.match(v)),
    "versao_juiz": lambda v: isinstance(v, str) and bool(VERSAO_JUIZ.match(v)),
    "juizes": lambda v: v in (1, 4),
    "nivel_fonte": lambda v: v in NIVEIS_FONTE,
    "idioma": lambda v: v in IDIOMAS,
    "estado": lambda v: v in ESTADOS_CONVERSA,
}
CAMPOS_OCORRENCIA = {
    "esquema": lambda v: v == ESQUEMA_CONSOLIDADO,
    "tipo": lambda v: v == "ocorrencia",
    "conversa_id": lambda v: isinstance(v, str) and bool(HEX64.match(v)),
    "pessoa_id": lambda v: isinstance(v, str) and bool(HEX64.match(v)),
    "behavior": lambda v: isinstance(v, str) and bool(BEHAVIOR.match(v)),
    "dimensao": lambda v: v in DIMENSOES,
    "n": lambda v: _inteiro(v, 1),
    "veredito": lambda v: v in VEREDITOS,
    "motivo_na": lambda v: v is None or v in MOTIVOS_NA,
    "clausula_id": lambda v: v is None or (isinstance(v, str) and bool(CLAUSULA_ID.match(v))),
    # D115: nulo na prática que sobe pelo registro (`pratica-registro/1` não leva o id do evento)
    "ref": lambda v: v is None or (isinstance(v, str) and bool(REF.match(v))),
    "etapa": _etapa_ok,
    "conduzida": lambda v: isinstance(v, bool),
    "confirmada": lambda v: isinstance(v, bool),
    "julgado_por": lambda v: v in ("codigo", "modelo"),
    # D117 (decisão do produto, 2026-11-25): a evidência (a citação literal do juiz, conferida no evento e mascarada) e
    # a justificativa (o porquê do juiz, mascarado). Opcionais: o consolidado de antes delas continua valendo. O job
    # mascara e confere os termos de novo antes de gravar
    "evidencia": lambda v: v is None or (isinstance(v, str) and 0 < len(v) <= EVIDENCIA_MAXIMA),
    "justificativa": lambda v: v is None or (isinstance(v, str) and 0 < len(v) <= JUSTIFICATIVA_MAXIMA),
}
OBRIGATORIOS_CONVERSA = ("esquema", "tipo", "conversa_id", "pessoa_id", "superficie", "fonte_tipo",
                         "contexto_bep", "degrau", "eventos", "dimensoes_com_gatilho", "julgado_em", "dia",
                         "versao_catalogo", "versao_juiz", "juizes", "estado")
OBRIGATORIOS_OCORRENCIA = ("esquema", "tipo", "conversa_id", "pessoa_id", "behavior", "dimensao", "n", "veredito",
                           "ref", "etapa", "conduzida", "confirmada")
# o que nunca entra, dito pelo nome (a lista fechada já recusa; o nome deixa a mensagem clara)
PROIBIDOS = ("texto", "achado", "trecho_literal", "trecho", "clausula", "citacoes", "nome", "identificador",
             "email", "sessao", "sessao_claude", "conteudo")


def validar_consolidado(linhas: list[dict]) -> list[str]:
    """Os erros de um `consolidado-pessoa/1` (uma linha por item), sem valor cru; vazia quando passa.

    Cada ocorrência aponta uma conversa do mesmo arquivo, com o mesmo `pessoa_id`; `false` pede `clausula_id`; `na`
    pede `motivo_na`; a chave (`conversa_id`, `behavior`, `n`) não se repete."""
    erros: list[str] = []
    conversas: dict[str, str] = {}
    chaves: set[tuple] = set()
    ocorrencias = []
    for n, l in enumerate(linhas, 1):
        if not isinstance(l, dict):
            erros.append(f"linha {n}: não é um objeto")
            continue
        campos, obrig = (CAMPOS_CONVERSA, OBRIGATORIOS_CONVERSA) if l.get("tipo") == "conversa" else \
            (CAMPOS_OCORRENCIA, OBRIGATORIOS_OCORRENCIA) if l.get("tipo") == "ocorrencia" else (None, None)
        if campos is None:
            erros.append(f"linha {n}: tipo deve ser conversa ou ocorrencia")
            continue
        for k in l:
            if k in PROIBIDOS:
                erros.append(f"linha {n}: campo proibido `{k}` (o consolidado só leva o texto da evidência e da "
                             "justificativa, D117, e nunca a identidade)")
            elif k not in campos:
                erros.append(f"linha {n}: campo fora da lista `{k[:40]}`")
        for k in obrig:
            if k not in l:
                erros.append(f"linha {n}: falta `{k}`")
        for k, ok in campos.items():
            if k in l and not ok(l[k]):
                erros.append(f"linha {n}: `{k}` fora do formato")
        if l.get("tipo") == "conversa" and isinstance(l.get("conversa_id"), str):
            if l["conversa_id"] in conversas:
                erros.append(f"linha {n}: conversa repetida")
            conversas[l["conversa_id"]] = l.get("pessoa_id")
        elif l.get("tipo") == "ocorrencia":
            ocorrencias.append((n, l))
    for n, l in ocorrencias:
        cid = l.get("conversa_id")
        if cid not in conversas:
            erros.append(f"linha {n}: ocorrência sem a linha da conversa")
        elif conversas[cid] != l.get("pessoa_id"):
            erros.append(f"linha {n}: pessoa_id diferente do da conversa")
        chave = (cid, l.get("behavior"), l.get("n"))
        if chave in chaves:
            erros.append(f"linha {n}: ocorrência repetida (conversa, behavior, n)")
        chaves.add(chave)
        if l.get("veredito") == "false" and not l.get("clausula_id"):
            erros.append(f"linha {n}: `false` sem clausula_id")
        if l.get("veredito") == "na" and not l.get("motivo_na"):
            erros.append(f"linha {n}: `na` sem motivo_na")
        if l.get("veredito") != "na" and l.get("motivo_na"):
            erros.append(f"linha {n}: motivo_na fora de `na`")
    return erros


# ------------------------------------------------------------------------------------------------ arquivo

def ler_jsonl(arquivo) -> list[dict]:
    """Um objeto por linha (as linhas em branco saem)."""
    texto = Path(arquivo).read_bytes().decode("utf-8")
    return [json.loads(l) for l in texto.splitlines() if l.strip()]


def gravar_jsonl(linhas: list[dict], arquivo) -> Path:
    """JSON Lines em UTF-8 com LF (grava bytes: Python 3.9)."""
    arquivo = Path(arquivo)
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_bytes(b"".join((json.dumps(l, ensure_ascii=False) + "\n").encode("utf-8") for l in linhas))
    return arquivo
