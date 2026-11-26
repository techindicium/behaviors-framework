"""The model call of the people module (M26, front 3b; phase 4 of the repository). Agnostic: the model service only
appears in `adaptadores/modelo_<provedor>.py`, one file per provider.

- **`Modelo.chamar(sistema, pedido, esquema=None)`** returns {texto, modelo, tokens_entrada, tokens_saida,
  tokens_cache_lido, tokens_cache_gravado_5m, tokens_cache_gravado_1h}. The transport is injected: an object with
  `enviar(credencial, sistema, pedido[, esquema])` that returns that dictionary (the provider's adapter, or the tests'
  double). The `esquema` (the output's JSON Schema) only goes to the transport when it comes; the adapter that knows
  how to ask for structured output uses it, and the program checks the response either way. When the source does not
  split the written cache by duration, everything goes in the 5-minute one (D106);
- **the credential** comes from an environment variable, read on every call, never from a file or from the
  configuration. Without it, the failure has a fixed text. No error message carries the credential, the service's
  message or the request: only the exception type;
- **the configuration** (`conferir_config` and `ligar`): `modo` (`sessao`, the default, or `api`), `provedor` (the
  adapter's name), `variavel_credencial`, `juizes` and `orcamento_tokens_juiz`; the rest (`modelo`, `endpoint`,
  `max_tokens`, ...) goes to the adapter, which checks its own. In `sessao` mode, `ligar` returns None: the session
  judges, by hand;
- **`julgar_dossies(linhas_dossies, modelo, validar, orcamento, sistema)`**: one call per line of 1d's `dossies.txt`
  (`<dimensão>\\t<caminho do dossiê>`). With a validation error (the injected function), at most one more call, with
  the errors in the request (ceiling of two rounds). The budget is in tokens (all types added up): when it runs out,
  it stops without error, and the summary says how many dossiers were left out. Usage goes out by dimension × model,
  without the person (D97), for the run's cost;
- **the output texts** (the configuration messages, the judge's language line) live in `textos/<idioma>.json`
  (`texto`); a language that lacks the text falls back to Portuguese.
"""

from __future__ import annotations

import importlib
import os
import re
from pathlib import Path

import textos as textos_mod  # noqa: E402

IDIOMA_PADRAO = textos_mod.DEFAULT
IDIOMAS = textos_mod.LANGUAGES


def texto(chave: str, idioma: str = IDIOMA_PADRAO) -> str:
    """The key's text in the language; without it (a language without a file, or without the key), the Portuguese one (`textos.py`)."""
    return textos_mod.text(chave, idioma)


VARIAVEL_CREDENCIAL = "BEP_MODELO_CREDENCIAL"
TOKENS = ("tokens_entrada", "tokens_saida", "tokens_cache_lido", "tokens_cache_gravado_5m",
          "tokens_cache_gravado_1h")
VOLTAS = 2
SEM_CREDENCIAL = texto("modelo.sem_credencial")
NOTA_DA_SEGUNDA_VOLTA = ("A resposta anterior não passou na conferência do formato. Responda de novo, inteira, "
                         "corrigindo estes pontos:")

MODOS = ("sessao", "api")
MODO_PADRAO = "sessao"
JUIZES = (1, 4)
# the keys the core reads; the others go to the provider's adapter
# (phase 7 critique: `orcamento_tokens_descoberta` lives here too, next to the judge's, to reach the job through the
# model file; it holds for the whole discovery load, and the one in the job's top-level configuration, when present, wins)
DO_NUCLEO = ("modo", "provedor", "variavel_credencial", "juizes", "orcamento_tokens_juiz",
             "orcamento_tokens_descoberta")
PADRAO_CONFIG = {"modo": MODO_PADRAO, "provedor": None, "variavel_credencial": VARIAVEL_CREDENCIAL, "juizes": 1,
                 "orcamento_tokens_juiz": None, "orcamento_tokens_descoberta": None}
_PROVEDOR = re.compile(r"[a-z][a-z0-9_]{0,31}")
_VARIAVEL = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
# phase 7 critique: the names the model credential cannot take (written over during the load, and erased
# afterwards): the system's and Python's, and the practice token's (which goes to another service). Each platform's
# job entry point also refuses its own and those that already exist in the environment (`nome_livre`)
RESERVADAS = frozenset({"PATH", "HOME", "USER", "SHELL", "PWD", "TMP", "TEMP", "TMPDIR", "LANG", "TZ", "PYTHONPATH",
                        "PYTHONHOME", "PYTHONSTARTUP", "PYTHONSAFEPATH", "BEP_PRATICA_TOKEN"})
_PREFIXOS_RESERVADOS = ("LC_", "PYTHON")


class ModeloSemCredencial(Exception):
    """The credential variable is missing: nothing works without it, and the run stops."""


class ModeloFalhou(Exception):
    """A call failed. The message only has the transport's exception type. When the service responded and charged (the
    response cut at the token limit, or refused), `uso` carries the already normalized usage (the model and the tokens,
    no text) and `motivo` says which of the two (`SEM_FIM`): the failure that repeats on every call (phase 7 critique)."""

    def __init__(self, mensagem: str, uso: dict | None = None, motivo: str | None = None):
        super().__init__(mensagem)
        self.uso, self.motivo = uso, motivo


# the response the service charged for and that is of no use, and that comes back the same on every call: cut at the
# token limit, or refused by the model (or by the service's filter). The adapter raises it with `uso` and `motivo` (one of these)
SEM_FIM = ("cortada", "recusada")


def _uso_da_falha(e: Exception) -> tuple[dict | None, str | None]:
    """(normalized usage, reason) that the adapter put in the exception; (None, None) when there is none, or it is not in the format."""
    uso, motivo = getattr(e, "uso", None), getattr(e, "motivo", None)
    if motivo not in SEM_FIM:
        motivo = None
    if not isinstance(uso, dict):
        return None, motivo
    try:
        n = normalizar({**uso, "texto": ""})
    except ModeloFalhou:
        return None, motivo
    n.pop("texto")  # only the model and the tokens: the response is of no use and does not go on
    return n, motivo


class Modelo:
    def __init__(self, transporte, variavel: str = VARIAVEL_CREDENCIAL):
        self.transporte, self.variavel = transporte, variavel

    def chamar(self, sistema: str, pedido: str, esquema: dict | None = None) -> dict:
        credencial = os.environ.get(self.variavel)
        if not credencial:
            raise ModeloSemCredencial(SEM_CREDENCIAL)
        try:
            if esquema is None:
                r = self.transporte.enviar(credencial, sistema, pedido)
            else:
                r = self.transporte.enviar(credencial, sistema, pedido, esquema)
        except Exception as e:
            uso, motivo = _uso_da_falha(e)
            raise ModeloFalhou(f"a chamada ao modelo falhou ({type(e).__name__})", uso, motivo) from None
        finally:
            credencial = None
        return normalizar(r)


# ------------------------------------------------------------------------------------------------ the configuration

def reservada(nome: str, outras=()) -> bool:
    """The name is one of `RESERVADAS` (or starts with a reserved prefix), or one of the `outras` the caller adds."""
    return nome in RESERVADAS or nome in set(outras) or nome.startswith(_PREFIXOS_RESERVADOS)


def nome_livre(nome: str, outras=(), prefixos=(), ambiente=None) -> bool:
    """The name works for the credential at the job's entry point: it is not reserved (the core's, `outras` and the
    platform's `prefixos`) and does not already exist in `ambiente` (`os.environ`, by default)."""
    ambiente = os.environ if ambiente is None else ambiente
    return not (reservada(nome, outras) or nome.startswith(tuple(prefixos)) or nome in ambiente)


def conferir_config(config) -> dict:
    """The model configuration with the defaults. Error with a fixed text (from `textos/`), never with the value."""
    if config is None:
        config = {}
    if not isinstance(config, dict):
        raise ValueError(texto("modelo.config.nao_e_objeto"))
    c = {**PADRAO_CONFIG, **config}
    if c["modo"] not in MODOS:
        raise ValueError(texto("modelo.config.modo"))
    if c["modo"] == "api" or c["provedor"] is not None:
        if not isinstance(c["provedor"], str) or not _PROVEDOR.fullmatch(c["provedor"]):
            raise ValueError(texto("modelo.config.provedor"))
    if not isinstance(c["variavel_credencial"], str) or not _VARIAVEL.fullmatch(c["variavel_credencial"]):
        raise ValueError(texto("modelo.config.variavel_credencial"))
    if reservada(c["variavel_credencial"]):
        raise ValueError(texto("modelo.config.variavel_reservada"))
    if c["juizes"] not in JUIZES or isinstance(c["juizes"], bool):
        raise ValueError(texto("modelo.config.juizes"))
    o = c["orcamento_tokens_juiz"]
    if o is not None and (isinstance(o, bool) or not isinstance(o, int) or o < 1):
        raise ValueError(texto("modelo.config.orcamento"))
    o = c["orcamento_tokens_descoberta"]
    if o is not None and (isinstance(o, bool) or not isinstance(o, int) or o < 1):
        raise ValueError(texto("modelo.config.orcamento_descoberta"))
    return c


def adaptador(provedor: str, config: dict, **k):
    """The `adaptadores/modelo_<provedor>.py` adapter, with the part of the configuration that is its own."""
    if not isinstance(provedor, str) or not _PROVEDOR.fullmatch(provedor):
        raise ValueError(texto("modelo.config.provedor"))
    try:
        mod = importlib.import_module(f"adaptadores.modelo_{provedor}")
    except ImportError:
        raise ValueError(texto("modelo.config.provedor_sem_adaptador")) from None
    return mod.Adaptador({k2: v for k2, v in config.items() if k2 not in DO_NUCLEO}, **k)


def ligar(config, **k) -> Modelo | None:
    """The `Modelo` of `api` mode, with the provider's adapter; None in `sessao` mode. Nothing is called here."""
    c = conferir_config(config)
    if c["modo"] != "api":
        return None
    return Modelo(adaptador(c["provedor"], c, **k), c["variavel_credencial"])


# ------------------------------------------------------------------------------------------------ the response

def normalizar(r) -> dict:
    """The transport's return in the fixed keys: text, model and the five tokens (integers from 0 up)."""
    if not isinstance(r, dict) or not isinstance(r.get("texto"), str) or not isinstance(r.get("modelo"), str):
        raise ModeloFalhou("a chamada ao modelo falhou (resposta fora do formato)")
    saida = {"texto": r["texto"], "modelo": r["modelo"]}
    for t in TOKENS:
        if t in r:
            v = r[t]
        elif t == "tokens_cache_gravado_5m":  # no split by duration: everything in the 5-minute one
            v = r.get("tokens_cache_gravado")
        else:
            v = 0
        v = 0 if v is None else v
        if isinstance(v, bool) or not isinstance(v, int) or v < 0:
            raise ModeloFalhou("a chamada ao modelo falhou (resposta fora do formato)")
        saida[t] = v
    return saida


def _gasto(r: dict) -> int:
    return sum(r[t] for t in TOKENS)


def somar_uso(usos, etapa: str) -> list[dict]:
    """The usage of several calls added up per model, in the cost `etapa` (without dimension or person)."""
    soma: dict[str, dict] = {}
    for u in usos:
        s = soma.setdefault(u["modelo"], {"etapa": etapa, "modelo": u["modelo"], "chamadas": 0,
                                          **{t: 0 for t in TOKENS}})
        s["chamadas"] += int(u.get("chamadas") or 0)
        for t in TOKENS:
            s[t] += int(u.get(t) or 0)
    return [soma[m] for m in sorted(soma)]


def ler_dossies(texto: str) -> tuple[list[tuple[str, str]], int]:
    """([(dimension, path)], lines out of format) from `dossies.txt`. A blank line does not count."""
    boas, ruins = [], 0
    for linha in texto.splitlines():
        if not linha.strip():
            continue
        partes = linha.split("\t")
        if len(partes) == 2 and all(p.strip() for p in partes):
            boas.append((partes[0].strip(), partes[1].strip()))
        else:
            ruins += 1
    return boas, ruins


def _ler(caminho: str) -> str:
    return Path(caminho).read_bytes().decode("utf-8")


def julgar_dossies(linhas_dossies, modelo: Modelo, validar, orcamento: int | None, sistema: str,
                   ler=_ler, esquema: dict | None = None) -> dict:
    """{julgados: [{dimensao, caminho, texto, voltas}], resumo, uso: [{dimensao, modelo, the five tokens, chamadas}]}.
    `linhas_dossies` is the text of `dossies.txt` or the list of (dimension, path). `validar(texto)` returns the list
    of errors (empty when it passes). `esquema`, the output's JSON Schema, goes with each call."""
    if isinstance(linhas_dossies, str):
        dossies, malformadas = ler_dossies(linhas_dossies)
    else:
        dossies, malformadas = list(linhas_dossies), 0
    if orcamento is not None and (isinstance(orcamento, bool) or not isinstance(orcamento, int) or orcamento < 0):
        raise ValueError("orcamento: um inteiro de tokens, de 0 em diante, ou nulo")
    julgados, uso = [], {}
    # `sem_fim`: the dossier whose call the service charged for and is of no use (cut or refused; `SEM_FIM`), which
    # comes back the same on every load: the caller marks it so as not to pay again (phase 7 critique). `falhas` are the others
    resumo = {"dossies": len(dossies), "malformadas": malformadas, "julgados": 0, "segunda_volta": 0,
              "recusados": 0, "falhas": 0, "sem_fim": 0, "fora_por_orcamento": 0, "tokens": 0}

    def acabou() -> bool:
        return orcamento is not None and resumo["tokens"] >= orcamento

    def somar(dimensao: str, r: dict) -> None:
        resumo["tokens"] += _gasto(r)
        u = uso.setdefault((dimensao, r["modelo"]), {"dimensao": dimensao, "modelo": r["modelo"],
                                                     "chamadas": 0, **{t: 0 for t in TOKENS}})
        u["chamadas"] += 1
        for t in TOKENS:
            u[t] += r[t]

    for i, (dimensao, caminho) in enumerate(dossies):
        if acabou():
            resumo["fora_por_orcamento"] = len(dossies) - i
            break
        pedido = ler(caminho)
        texto, voltas, erros = None, 0, []
        try:
            while voltas < VOLTAS and not acabou():
                volta_pedido = pedido if not erros else (
                    pedido + "\n\n" + NOTA_DA_SEGUNDA_VOLTA + "\n" + "\n".join(f"- {e}" for e in erros))
                r = modelo.chamar(sistema, volta_pedido, esquema)
                voltas += 1
                somar(dimensao, r)
                try:
                    erros = list(validar(r["texto"]))
                except (TypeError, ValueError, KeyError, AttributeError, IndexError):
                    # phase 7 critique: the validator that trips over an unexpected type refuses the response (one more
                    # round, like the others) instead of bringing down the run and losing the usage already added up
                    erros = ["a resposta está fora do formato: responda só o objeto pedido, com os tipos do esquema"]
                if not erros:
                    texto = r["texto"]
                    break
        except ModeloFalhou as e:
            if e.uso is not None:  # the service charged: the usage goes to the cost and is deducted from the budget
                somar(dimensao, e.uso)
            resumo["sem_fim" if e.motivo else "falhas"] += 1
            continue
        if texto is not None:
            julgados.append({"dimensao": dimensao, "caminho": caminho, "texto": texto, "voltas": voltas})
            resumo["julgados"] += 1
            resumo["segunda_volta"] += voltas > 1
        elif voltas == VOLTAS:
            resumo["recusados"] += 1
        else:  # the budget ran out between rounds: the dossier is left out, and the count goes on in the next loop
            resumo["fora_por_orcamento"] += len(dossies) - i
            break
    return {"julgados": julgados, "resumo": resumo,
            "uso": [uso[k] for k in sorted(uso)]}
