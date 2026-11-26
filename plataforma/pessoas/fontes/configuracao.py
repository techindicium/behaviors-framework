"""The conversation source assembled from the configuration (framework phase 3): the telemetry adapter and the mapping.

The Installation configuration says where the telemetry is, in a `telemetria` key (the format is in `FORMATO.md`, "A
configuração da telemetria"):

    {"adaptador": "otlp_arquivo" | "generico" | <another from plataforma/monitoramento/adaptadores/>,
     "parametros": {...},           # the adapter arguments (the folder, the NAMES of the credential variables)
     "mapeamento": "<arquivo>.json" | {...}}   # generico only: the `mapeamento-telemetria/1`

From here comes the `telemetria` source (`fontes/telemetria.py`) over the chosen adapter: the job lists the sessions of
those in the registry, one identity at a time, and fetches only those. A new destination is a new mapping, with no
new program.

What does not go in: secrets. The credential comes from the environment, by the variable name (the `var_*`
parameters); a parameter that looks like a secret (token, password, key...) makes the configuration be refused,
without stating the value.
"""

from __future__ import annotations

import importlib
import json
import re
import sys
from pathlib import Path

from . import FonteRecusada

_PESSOAS = Path(__file__).resolve().parents[1]
_PLATAFORMA = _PESSOAS.parent
for _p in (_PESSOAS, _PLATAFORMA):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import textos  # noqa: E402

CHAVES = ("adaptador", "parametros", "mapeamento")
GENERICO = "generico"
_NOME = re.compile(r"[a-z][a-z0-9_]{0,39}")
# phase 7 review: also credential, auth, bearer, pwd, pass, dsn, connection_string, salt, cookie, private and pat
_SEGREDO = re.compile(r"token|senha|segredo|secret|password|passwd|chave|key|credencia|credential|auth|bearer|pwd|"
                      r"(?<![a-z])pass(?![a-z])|(?<![a-z])dsn(?![a-z])|connection_?string|sal\b|salt|cookie|private|"
                      r"(?<![a-z])pat(?![a-z])", re.I)
# the value of a `var_*` is the NAME of an environment variable, never the secret
_NOME_DE_VARIAVEL = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")
_PARECE_TOKEN = re.compile(r"(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{20,}")


class ConfiguracaoRecusada(FonteRecusada):
    """The telemetry configuration cannot be used. The message comes from the texts and never carries a value."""


def adaptadores_de_monitoramento() -> list[str]:
    """The adapters that exist in `plataforma/monitoramento/adaptadores/`."""
    pasta = _PLATAFORMA / "monitoramento" / "adaptadores"
    return sorted(p.stem for p in pasta.glob("*.py") if _NOME.fullmatch(p.stem))


def conferir(conf, idioma: str = textos.PADRAO) -> dict:
    """The checked telemetry configuration: {adaptador, parametros, mapeamento}."""
    if not isinstance(conf, dict) or not conf.get("adaptador"):
        raise ConfiguracaoRecusada(textos.texto("telemetria.configuracao.sem_adaptador", idioma,
                                                adaptadores=", ".join(adaptadores_de_monitoramento())))
    fora = sorted(set(conf) - set(CHAVES))
    if fora:
        raise ConfiguracaoRecusada(textos.texto("telemetria.configuracao.chave_fora", idioma, chaves=", ".join(fora)))
    nome = conf["adaptador"]
    if not isinstance(nome, str) or nome not in adaptadores_de_monitoramento():
        raise ConfiguracaoRecusada(textos.texto("telemetria.configuracao.adaptador_desconhecido", idioma,
                                                adaptador=str(nome)[:40]))
    parametros = conf.get("parametros") or {}
    if not isinstance(parametros, dict) or not all(isinstance(k, str) for k in parametros):
        raise ConfiguracaoRecusada(textos.texto("telemetria.configuracao.parametros_recusados", idioma,
                                                adaptador=nome))
    segredos = sorted(k for k in parametros if _SEGREDO.search(k) and not k.startswith("var_"))
    if segredos:
        raise ConfiguracaoRecusada(textos.texto("telemetria.configuracao.segredo_nos_parametros", idioma,
                                                chaves=", ".join(segredos)))
    variaveis = sorted(k for k, v in parametros.items() if k.startswith("var_") and (
        not isinstance(v, str) or not _NOME_DE_VARIAVEL.fullmatch(v) or _PARECE_TOKEN.fullmatch(v)))
    if variaveis:  # the message states the key, never the value
        raise ConfiguracaoRecusada(textos.texto("telemetria.configuracao.variavel_recusada", idioma,
                                                chaves=", ".join(variaveis)))
    mapeamento = conf.get("mapeamento")
    if nome == GENERICO and mapeamento is None:
        raise ConfiguracaoRecusada(textos.texto("telemetria.configuracao.sem_mapeamento", idioma))
    if nome != GENERICO and mapeamento is not None:
        raise ConfiguracaoRecusada(textos.texto("telemetria.configuracao.mapeamento_so_do_generico", idioma))
    return {"adaptador": nome, "parametros": dict(parametros), "mapeamento": mapeamento}


def _ler_mapeamento(mapeamento, base) -> dict:
    if isinstance(mapeamento, dict):
        return mapeamento
    arquivo = Path(mapeamento)
    if not arquivo.is_absolute() and base is not None:
        arquivo = Path(base) / arquivo
    return json.loads(arquivo.read_bytes().decode("utf-8"))


def monitor(conf, base=None, idioma: str = textos.PADRAO):
    """The monitoring adapter from the configuration. `base` is the folder the relative mapping path starts
    from (that of the configuration file)."""
    c = conferir(conf, idioma)
    modulo = importlib.import_module(f"monitoramento.adaptadores.{c['adaptador']}")
    argumentos = dict(c["parametros"])
    if c["mapeamento"] is not None:
        argumentos["mapeamento"] = _ler_mapeamento(c["mapeamento"], base)
    try:
        return modulo.Adaptador(**argumentos)
    except TypeError:
        raise ConfiguracaoRecusada(textos.texto("telemetria.configuracao.parametros_recusados", idioma,
                                                adaptador=c["adaptador"])) from None


def montar(conf, base=None, idioma: str = textos.PADRAO) -> list:
    """The conversation sources from the configuration: today, `telemetria` over the chosen adapter. Without the key,
    nothing."""
    if conf is None:
        return []
    from . import telemetria
    return [telemetria.Adaptador(monitor(conf, base, idioma))]


def ler_lista_local(caminho) -> dict:
    """The local list of values that must not remain after the mask (`mascara.lista_local` from the configuration; in
    the job, its copy in the volume, `--lista-local`): an object with the keys of `mascara.CHAVES_PROIBIDOS` (missing
    ones come out empty), each a list of texts. It goes to the collection as the mask's `nomes` and the check's
    `proibidos`. Outside the format, ValueError, with neither the path nor a value in the message."""
    import mascara
    try:
        dado = json.loads(Path(caminho).read_bytes().decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        raise ValueError("a lista local não se lê como JSON") from None
    chaves = mascara.CHAVES_PROIBIDOS
    if not isinstance(dado, dict) or set(dado) - set(chaves) or any(
            not isinstance(dado.get(k, []), list) or not all(isinstance(x, str) for x in dado.get(k, []))
            for k in chaves):
        raise ValueError("lista local fora do formato: um objeto com nomes, usuarios, emails e organizacoes, cada um "
                         "uma lista de textos")
    return {k: [x for x in dado.get(k, []) if x.strip()] for k in chaves}


def ler(arquivo) -> dict:
    """The telemetry configuration from a JSON file (the whole object, or its `telemetria` key), with the relative
    mapping path already resolved from the file's folder."""
    caminho = Path(arquivo)
    dados = json.loads(caminho.read_bytes().decode("utf-8"))
    if isinstance(dados, dict) and "telemetria" in dados:
        dados = dados["telemetria"]
    if isinstance(dados, dict) and isinstance(dados.get("mapeamento"), str) \
            and not Path(dados["mapeamento"]).is_absolute():
        dados = {**dados, "mapeamento": str(caminho.parent / dados["mapeamento"])}
    return dados
