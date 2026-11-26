"""The contracts of the people enablement module (M26, front 1b; D81, D84, D98). The detail is in `FORMATO.md`.

  - `conversa/2`: the superset of `conversa/1`, with the identity as a pseudonym, the BEP context, the stage in each
    event, the mask and the language. The `1 → 2` converter does not lose any event.
  - `consolidado-pessoa/1`: what the job loads. Only numbers, codes and pseudonyms: the validator refuses every key
    outside the list and every value outside the format, so that no conversation text gets in through an allowed field.
  - the pseudonym: the HMAC-SHA256 of the canonical identifier with the salt. The core computes it, never the adapter.

No error message carries a raw value (only the field name and the line). It is one of the six pieces the package
carries (D76): it only imports the standard library.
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

SUPERFICIES_DO_NUCLEO = ("outra", "sintetico")  # the assistant's come from the profile (`superficies()`)
FONTE_TIPOS = ("telemetria", "conversa_pronta", "vereditos_prontos", "sintetico")
CONTEXTO_BEP = ("sim", "nao", "desconhecido")
IDIOMAS = ("pt", "en", "outro")
NIVEIS_FONTE = ("N0", "N1", "N2", "N3")
DIMENSOES = ("delegar", "descrever", "verificar", "responder")
VEREDITOS = ("true", "false", "na")
MOTIVOS_NA = ("escopo", "sem_gatilho", "lacuna", "nao_julgavel", "desacordo")  # desacordo: the second reading disagrees
ESTADOS_CONVERSA = ("julgada", "nao_confiavel", "erro")
DECISOES_PERMISSAO = ("aceitou", "recusou", "automatica")
TIPOS_ANEXO = ("documento", "imagem", "planilha", "outro")

# ------------------------------------------------------------------------------------------------ the profiles
#
# Phase 3 of the framework: no tool, product surface or plugin name in the core. They come from two files
# (format in `FORMATO.md`, "Os perfis"), read the first time they are used:
#   - the assistant's (`perfil-assistente/1`): its surfaces and the effect of each tool, by name;
#   - the consumer's (`perfil-consumidor/1`): the plugin that guides in stages (D84): the skills' prefix, the stage of
#     each one, the one that resets the stage and the agent that judges in session mode. Without a consumer, no stage.
# The old names (`SUPERFICIES`, `ETAPA_DA_SKILL`, `RETOMAR`, `PREFIXO_BEP`, `COMANDO_BEP`) remain as module
# attributes, computed from the profile (`__getattr__`), for whoever already reads them.

PERFIS = Path(__file__).resolve().parent / "perfis"
# What goes along with `contrato.py` in every copy (the consumer plugin's package too): without a built-in default, on
# purpose (the names would come back to the core); the absence fails loudly, naming the file (phase 3 critique)
ARQUIVOS_DOS_PERFIS = ("perfis/assistente.json", "perfis/consumidor.json")
ESQUEMA_ASSISTENTE = "perfil-assistente/1"
ESQUEMA_CONSUMIDOR = "perfil-consumidor/1"
EFEITOS = ("leitura", "gravacao", "envio", "delegacao")
_ORIGEM_DOS_PERFIS: dict = {"assistente": PERFIS / "assistente.json", "consumidor": PERFIS / "consumidor.json"}
_PERFIS_LIDOS: dict = {}
_NOME_DE_SKILL = re.compile(r"[a-z][a-z0-9-]*")
_PREFIXO = re.compile(r"[a-z][a-z0-9-]*:")


class PerfilRecusado(ValueError):
    """The assistant's or the consumer's profile out of format. The message names the field, never the value."""


def _textos(v, campo: str, vazio: bool = False) -> list:
    if not isinstance(v, list) or not all(isinstance(x, str) and x for x in v) or (not v and not vazio):
        raise PerfilRecusado(f"{campo}: uma lista de textos")
    return list(v)


LADOS_DO_TEXTO = ("fala_da_pessoa", "resposta_da_ia")


def _opcoes_de_conteudo(o, superficies_: list) -> dict:
    """{lado: {superficie: [opção]}}, optional (without it, the text probe cannot tell which option to turn on)."""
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
    """The checked assistant profile: {superficies, ferramentas{leitura, gravacao, envio, delegacao},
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
    """The checked consumer profile: {prefixo, etapas, retomar, agente_juiz}."""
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
    """Changes the profiles' origin: a file path, an already loaded dictionary or, for the consumer, `False` (no
    consumer). `None` leaves it as is. The profiles are loaded again on the next use."""
    for qual, origem in (("assistente", assistente), ("consumidor", consumidor)):
        if origem is None:
            continue
        if origem is False and qual == "assistente":
            raise PerfilRecusado("o assistente não pode faltar")
        _ORIGEM_DOS_PERFIS[qual] = origem
    _PERFIS_LIDOS.clear()


def perfis_padrao() -> None:
    """Goes back to the two files in `perfis/`."""
    _ORIGEM_DOS_PERFIS.update(assistente=PERFIS / "assistente.json", consumidor=PERFIS / "consumidor.json")
    _PERFIS_LIDOS.clear()


def perfil(qual: str) -> dict | None:
    """The checked profile (`assistente` or `consumidor`), loaded once. The consumer may be None (no consumer)."""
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
    """The accepted surfaces: the assistant's and the core's (`outra`, `sintetico`)."""
    return perfil("assistente")["superficies"] + SUPERFICIES_DO_NUCLEO


def _consumidor() -> dict:
    return perfil("consumidor") or {"prefixo": None, "etapas": {}, "retomar": None, "agente_juiz": None}


def prefixo_do_consumidor() -> str | None:
    """The prefix of the consumer plugin's skills (`<plugin>:`), or None without a consumer."""
    return _consumidor()["prefixo"]


def comando_do_consumidor():
    """The typed command `/<plugin>:<skill>`, as a pattern (group 1 is the skill), or None without a consumer."""
    prefixo = _consumidor()["prefixo"]
    return re.compile(r"^\s*/" + re.escape(prefixo) + r"([a-z][a-z0-9-]*)\b") if prefixo else None


def __getattr__(nome):
    """The old names, computed from the profiles (PEP 562)."""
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


# ------------------------------------------------------------------------------------------------ pseudonym

def _hmac(dominio: str, valor: str, sal) -> str:
    """The HMAC of `<dominio>:<valor>` (1d, point 2 of 7a): the same text as a person and as a session gives different
    pseudonyms."""
    if not isinstance(valor, str) or not valor.strip():
        raise ValueError("identificador vazio")
    if isinstance(sal, str):
        sal = sal.encode("utf-8")
    if not isinstance(sal, (bytes, bytearray)) or not sal:
        raise ValueError("sal vazio")
    return hmac.new(bytes(sal), f"{dominio}:{valor}".encode("utf-8"), hashlib.sha256).hexdigest()


def pessoa_id(identificador: str, sal) -> str:
    """The person's pseudonym: 64 hexadecimals. The canonical identifier has no surrounding spaces and is lowercase."""
    return _hmac("pessoa", identificador.strip().lower() if isinstance(identificador, str) else identificador, sal)


def conversa_id(sessao: str, sal) -> str:
    """The conversation id in the consolidated output: the HMAC of the session id with the same salt (the raw id does not leave the machine)."""
    return _hmac("conversa", sessao.strip() if isinstance(sessao, str) else sessao, sal)


# ------------------------------------------------------------------------------------------------ the instant

INSTANTE = re.compile(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2})(?::(\d{2})(?:\.(\d{1,9}))?)?(Z|[+-]\d{2}:\d{2})?")


def instante_utc(texto) -> dt.datetime | None:
    """An ISO date and time (`AAAA-MM-DDTHH:MM[:SS[.f]]`, with `Z`, with a time zone or without, which counts as UTC), in
    UTC. The fraction goes from 1 to 9 digits (3.9's `fromisoformat` only reads 3 or 6: here it is adjusted to 6 first).
    A date alone and what is not an instant give None: comparing by day lets in what came earlier on the same day."""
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
    """The instant as text, UTC, down to the seconds: `AAAA-MM-DDTHH:MM:SSZ`."""
    return quando.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ------------------------------------------------------------------------------------------------ the stage (D84)

def etapa_da_skill(nome) -> int | str | None:
    """The stage of a consumer skill by name (`<plugin>:planejar` or `planejar`): 1 to 6, the name of the skill that
    resets (`"retomar"` in the BEP), or None (another skill, another prefix, no consumer)."""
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
    """The stage an event calls (1 to 6, the skill that resets) or None. Counts the main assistant's skill and the
    `/<plugin>:<skill>` command typed by the person (in Code, the typed command does not generate a `skill` event)."""
    if ev.get("tipo") == "skill" and not ev.get("agent_id"):
        return etapa_da_skill(ev.get("nome"))
    if ev.get("tipo") == "mensagem_pessoa" and ev.get("via") == "chat" and not ev.get("agent_id"):
        comando = comando or comando_do_consumidor()
        m = comando.match(str(ev.get("texto") or "")) if comando else None
        if m:
            return etapa_da_skill(m.group(1))
    return None


def marcar_etapas(eventos: list[dict], bep: str) -> None:
    """Stores `etapa` in each event (in place): that of the last stage skill called up to it, including that of the
    calling event itself; `retomar` resets; without the BEP (`bep` other than `sim`), none."""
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


# ------------------------------------------------------------------------------------------------ the language

_PALAVRAS = {
    "pt": {"de", "que", "não", "nao", "uma", "para", "com", "por", "você", "voce", "isso", "está", "esta", "mas", "como",
           "mais", "também", "tambem", "preciso", "quero", "fazer", "é", "o", "os", "as", "do", "da", "no", "na"},
    "en": {"the", "and", "that", "is", "you", "for", "with", "this", "it", "not", "are", "can", "please", "need", "want",
           "what", "how", "to", "of", "in", "on", "make"},
}


def detectar_idioma(textos) -> str:
    """`pt`, `en` or `outro`, by the common words in the messages (count only; no word is kept)."""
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
    """From `conversa/1` (header on line 1) to `conversa/2`, without losing any event.

    `contexto`: `bep` (`sim`, `nao`, `desconhecido`; default `sim`, the annotator's conversation) and `degrau` (int or
    None); optional: `pessoa_id`, `fonte` ({tipo, adaptador, versao_adaptador}) and `superficie`. The module has no
    consent: `aceite_ref` does not go in the header."""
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


# ------------------------------------------------------------------------------------------------ validating conversa/2

HEX64 = re.compile(r"^[0-9a-f]{64}$")
REF = re.compile(r"^E\d{4,6}$")
# The coded fields each have their own format (feedback from 7a on 1b): none accepts a session UUID or a user
# name. The adapter: the `NOME`s of `fontes/` (the test checks that the list matches). The catalog version: the 12
# hexadecimals of `catalogo.versao_catalogo`. The judge version: a prefix from the list plus a numeric version (1d
# fixes the engine's prefix; until then, the closed list).
# `aceite_ref` (`R<n>-AAAA-MM-DD`, `T<n>-AAAA-MM-DD` or `sintetico`) belongs to the consumer plugin (the BEP sends its
# own). The module has no consent (2026-11-25): the field is not required and is ignored; when it comes, only the
# format is checked, so that a text field does not carry an identity
ACEITE_REF = re.compile(r"^(?:[RT]\d{1,3}-\d{4}-\d{2}-\d{2}|sintetico)$")
ADAPTADORES = ("arquivo", "sintetico", "telemetria")
VERSAO_CATALOGO = re.compile(r"^[0-9a-f]{12}$")
PREFIXOS_VERSAO_JUIZ = ("sintetico", "pessoas")
VERSAO_JUIZ = re.compile(rf"^(?:{'|'.join(PREFIXOS_VERSAO_JUIZ)})-\d{{1,3}}(?:\.\d{{1,3}}){{0,2}}$")
DIA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATA_HORA = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$")
BEHAVIOR = re.compile(r"^pessoa-[a-z0-9]+(?:-[a-z0-9]+)*$")
CLAUSULA_ID = re.compile(r"^[a-z][a-z0-9-]{0,40}:\d{1,2}$")  # the section and the failure mode number


def _etapa_ok(v) -> bool:
    return v is None or (isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 6)


def validar_conversa(linhas: list[dict]) -> list[str]:
    """The errors of a `conversa/2` (header on line 1), without raw values; empty when it passes."""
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
    """`anexos`: [{tipo, quantos}], never the content or the file name."""
    if not isinstance(anexos, list):
        return ["anexos deve ser lista"]
    erros = []
    for a in anexos:
        if not isinstance(a, dict) or set(a) != {"tipo", "quantos"} or a.get("tipo") not in TIPOS_ANEXO \
                or not isinstance(a.get("quantos"), int) or isinstance(a.get("quantos"), bool) or a["quantos"] < 1:
            erros.append("anexos: cada item é só {tipo, quantos}, com o tipo da lista")
    return erros


# ------------------------------------------------------------------------------------------------ the consolidated output

def _inteiro(v, minimo: int = 0) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= minimo


# D117: the ceilings of the occurrence's two texts (the judge's citation goes up to 200; the justification is the `achado`)
EVIDENCIA_MAXIMA = 200
JUSTIFICATIVA_MAXIMA = 1000

# field → value check; the list is closed: a key outside it is an error
CAMPOS_CONVERSA = {
    "esquema": lambda v: v == ESQUEMA_CONSOLIDADO,
    "tipo": lambda v: v == "conversa",
    "conversa_id": lambda v: isinstance(v, str) and bool(HEX64.match(v)),
    "pessoa_id": lambda v: isinstance(v, str) and bool(HEX64.match(v)),
    "aceite_ref": lambda v: v is None or (isinstance(v, str) and bool(ACEITE_REF.match(v))),  # optional, ignored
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
    # D115: null in the practice that goes up through the registry (`pratica-registro/1` does not carry the event id)
    "ref": lambda v: v is None or (isinstance(v, str) and bool(REF.match(v))),
    "etapa": _etapa_ok,
    "conduzida": lambda v: isinstance(v, bool),
    "confirmada": lambda v: isinstance(v, bool),
    "julgado_por": lambda v: v in ("codigo", "modelo"),
    # D117 (product decision, 2026-11-25): the evidence (the judge's literal citation, checked in the event and masked)
    # and the justification (the judge's why, masked). Optional: the consolidated output from before them still holds.
    # The job masks and checks the terms again before storing
    "evidencia": lambda v: v is None or (isinstance(v, str) and 0 < len(v) <= EVIDENCIA_MAXIMA),
    "justificativa": lambda v: v is None or (isinstance(v, str) and 0 < len(v) <= JUSTIFICATIVA_MAXIMA),
}
OBRIGATORIOS_CONVERSA = ("esquema", "tipo", "conversa_id", "pessoa_id", "superficie", "fonte_tipo",
                         "contexto_bep", "degrau", "eventos", "dimensoes_com_gatilho", "julgado_em", "dia",
                         "versao_catalogo", "versao_juiz", "juizes", "estado")
OBRIGATORIOS_OCORRENCIA = ("esquema", "tipo", "conversa_id", "pessoa_id", "behavior", "dimensao", "n", "veredito",
                           "ref", "etapa", "conduzida", "confirmada")
# what never goes in, named (the closed list already refuses it; the name makes the message clear)
PROIBIDOS = ("texto", "achado", "trecho_literal", "trecho", "clausula", "citacoes", "nome", "identificador",
             "email", "sessao", "sessao_claude", "conteudo")


def validar_consolidado(linhas: list[dict]) -> list[str]:
    """The errors of a `consolidado-pessoa/1` (one line per item), without raw values; empty when it passes.

    Each occurrence points to a conversation in the same file, with the same `pessoa_id`; `false` requires
    `clausula_id`; `na` requires `motivo_na`; the key (`conversa_id`, `behavior`, `n`) does not repeat."""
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


# ------------------------------------------------------------------------------------------------ file

def ler_jsonl(arquivo) -> list[dict]:
    """One object per line (blank lines are dropped)."""
    texto = Path(arquivo).read_bytes().decode("utf-8")
    return [json.loads(l) for l in texto.splitlines() if l.strip()]


def gravar_jsonl(linhas: list[dict], arquivo) -> Path:
    """JSON Lines in UTF-8 with LF (writes bytes: Python 3.9)."""
    arquivo = Path(arquivo)
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_bytes(b"".join((json.dumps(l, ensure_ascii=False) + "\n").encode("utf-8") for l in linhas))
    return arquivo
