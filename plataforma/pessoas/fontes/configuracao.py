"""A fonte de conversas montada pela configuração (fase 3 do framework): o adaptador de telemetria e o mapeamento.

A configuração da Instalação diz onde está a telemetria, numa chave `telemetria` (o formato está no `FORMATO.md`, "A
configuração da telemetria"):

    {"adaptador": "otlp_arquivo" | "generico" | <outro de plataforma/monitoramento/adaptadores/>,
     "parametros": {...},           # os argumentos do adaptador (a pasta, os NOMES das variáveis da credencial)
     "mapeamento": "<arquivo>.json" | {...}}   # só do generico: o `mapeamento-telemetria/1`

Daqui sai a fonte `telemetria` (`fontes/telemetria.py`) sobre o adaptador escolhido: o job lista as sessões de quem
está no cadastro, uma identidade por vez, e busca só essas. Um destino novo é um mapeamento novo, sem código.

O que não entra: segredo. A credencial vem do ambiente, pelo nome da variável (os parâmetros `var_*`); um parâmetro com
cara de segredo (token, senha, chave...) recusa a configuração, sem dizer o valor.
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
# crítica da fase 7: também credential, auth, bearer, pwd, pass, dsn, connection_string, salt, cookie, private e pat
_SEGREDO = re.compile(r"token|senha|segredo|secret|password|passwd|chave|key|credencia|credential|auth|bearer|pwd|"
                      r"(?<![a-z])pass(?![a-z])|(?<![a-z])dsn(?![a-z])|connection_?string|sal\b|salt|cookie|private|"
                      r"(?<![a-z])pat(?![a-z])", re.I)
# o valor de um `var_*` é o NOME de uma variável de ambiente, nunca o segredo
_NOME_DE_VARIAVEL = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")
_PARECE_TOKEN = re.compile(r"(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{20,}")


class ConfiguracaoRecusada(FonteRecusada):
    """A configuração da telemetria não pode ser usada. A mensagem vem dos textos e nunca traz um valor."""


def adaptadores_de_monitoramento() -> list[str]:
    """Os adaptadores que existem em `plataforma/monitoramento/adaptadores/`."""
    pasta = _PLATAFORMA / "monitoramento" / "adaptadores"
    return sorted(p.stem for p in pasta.glob("*.py") if _NOME.fullmatch(p.stem))


def conferir(conf, idioma: str = textos.PADRAO) -> dict:
    """A configuração da telemetria conferida: {adaptador, parametros, mapeamento}."""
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
    if variaveis:  # a mensagem diz a chave, nunca o valor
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
    """O adaptador de monitoramento da configuração. `base` é a pasta de onde o caminho relativo do mapeamento
    parte (a do arquivo de configuração)."""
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
    """As fontes de conversa da configuração: hoje, a `telemetria` sobre o adaptador escolhido. Sem a chave, nada."""
    if conf is None:
        return []
    from . import telemetria
    return [telemetria.Adaptador(monitor(conf, base, idioma))]


def ler_lista_local(caminho) -> dict:
    """A lista local de valores que não podem sobrar depois da máscara (`mascara.lista_local` da configuração; no job,
    a cópia dela no volume, `--lista-local`): um objeto com as chaves de `mascara.CHAVES_PROIBIDOS` (as que faltam saem
    vazias), cada uma uma lista de textos. Vai à coleta como os `nomes` da máscara e os `proibidos` da conferência.
    Fora do formato, ValueError, sem o caminho nem um valor na mensagem."""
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
    """A configuração da telemetria de um arquivo JSON (o objeto inteiro, ou a chave `telemetria` dele), com o
    caminho relativo do mapeamento já a partir da pasta do arquivo."""
    caminho = Path(arquivo)
    dados = json.loads(caminho.read_bytes().decode("utf-8"))
    if isinstance(dados, dict) and "telemetria" in dados:
        dados = dados["telemetria"]
    if isinstance(dados, dict) and isinstance(dados.get("mapeamento"), str) \
            and not Path(dados["mapeamento"]).is_absolute():
        dados = {**dados, "mapeamento": str(caminho.parent / dados["mapeamento"])}
    return dados
