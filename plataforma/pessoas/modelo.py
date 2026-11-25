"""A chamada de modelo do módulo de pessoas (M26, frente 3b; fase 4 do repositório). Agnóstico: o serviço de modelo só
aparece em `adaptadores/modelo_<provedor>.py`, um arquivo por provedor.

- **`Modelo.chamar(sistema, pedido, esquema=None)`** devolve {texto, modelo, tokens_entrada, tokens_saida,
  tokens_cache_lido, tokens_cache_gravado_5m, tokens_cache_gravado_1h}. O transporte é injetado: um objeto com
  `enviar(credencial, sistema, pedido[, esquema])` que devolve esse dicionário (o adaptador do provedor, ou o dublê dos
  testes). O `esquema` (o JSON Schema da saída) só vai ao transporte quando vem; o adaptador que sabe pedir a saída
  estruturada o usa, e o código confere a resposta de qualquer jeito. Quando a fonte não separa o cache gravado por
  prazo, tudo vai no de 5 minutos (D106);
- **a credencial** vem de uma variável de ambiente, lida a cada chamada, nunca de arquivo nem da configuração. Sem ela,
  a falha tem texto fixo. Nenhuma mensagem de erro leva a credencial, a mensagem do serviço ou o pedido: só o tipo da
  exceção;
- **a configuração** (`conferir_config` e `ligar`): `modo` (`sessao`, o padrão, ou `api`), `provedor` (o nome do
  adaptador), `variavel_credencial`, `juizes` e `orcamento_tokens_juiz`; o resto (`modelo`, `endpoint`, `max_tokens`,
  ...) vai ao adaptador, que confere o dele. No modo `sessao`, `ligar` devolve None: quem julga é a sessão, à mão;
- **`julgar_dossies(linhas_dossies, modelo, validar, orcamento, sistema)`**: uma chamada por linha do `dossies.txt`
  da 1d (`<dimensão>\\t<caminho do dossiê>`). Com erro na validação (a função injetada), no máximo mais uma chamada,
  com os erros no pedido (teto de duas voltas). O orçamento é em tokens (todos os tipos somados): quando acaba, para sem
  erro, e o resumo diz quantos dossiês ficaram de fora. O uso sai por dimensão × modelo, sem pessoa (D97), para o custo
  da rodada;
- **os textos** de saída (as mensagens da configuração, a linha do idioma do juiz) ficam em `textos/<idioma>.json`
  (`texto`); o idioma que não tem o texto cai no português.
"""

from __future__ import annotations

import functools
import importlib
import json
import os
import re
from pathlib import Path

TEXTOS = Path(__file__).resolve().parent / "textos"
IDIOMA_PADRAO = "pt"
IDIOMAS = ("pt", "en")


@functools.lru_cache(maxsize=None)
def _textos(idioma: str) -> dict:
    arq = TEXTOS / f"{idioma}.json"
    return json.loads(arq.read_bytes().decode("utf-8")) if arq.is_file() else {}


def texto(chave: str, idioma: str = IDIOMA_PADRAO) -> str:
    """O texto da chave no idioma; sem ele (o idioma sem arquivo, ou sem a chave), o do português."""
    for i in (idioma, IDIOMA_PADRAO):
        if chave in _textos(i):
            return _textos(i)[chave]
    raise KeyError(chave)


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
# as chaves que o núcleo lê; as outras vão ao adaptador do provedor
DO_NUCLEO = ("modo", "provedor", "variavel_credencial", "juizes", "orcamento_tokens_juiz")
PADRAO_CONFIG = {"modo": MODO_PADRAO, "provedor": None, "variavel_credencial": VARIAVEL_CREDENCIAL, "juizes": 1,
                 "orcamento_tokens_juiz": None}
_PROVEDOR = re.compile(r"[a-z][a-z0-9_]{0,31}")
_VARIAVEL = re.compile(r"[A-Z][A-Z0-9_]{0,63}")


class ModeloSemCredencial(Exception):
    """A variável da credencial falta: nada funciona sem ela, e a rodada para."""


class ModeloFalhou(Exception):
    """Uma chamada falhou. A mensagem só tem o tipo da exceção do transporte."""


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
            raise ModeloFalhou(f"a chamada ao modelo falhou ({type(e).__name__})") from None
        finally:
            credencial = None
        return normalizar(r)


# ------------------------------------------------------------------------------------------------ a configuração

def conferir_config(config) -> dict:
    """A configuração do modelo com os padrões. Erro com texto fixo (de `textos/`), nunca com o valor."""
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
    if c["juizes"] not in JUIZES or isinstance(c["juizes"], bool):
        raise ValueError(texto("modelo.config.juizes"))
    o = c["orcamento_tokens_juiz"]
    if o is not None and (isinstance(o, bool) or not isinstance(o, int) or o < 1):
        raise ValueError(texto("modelo.config.orcamento"))
    return c


def adaptador(provedor: str, config: dict, **k):
    """O adaptador `adaptadores/modelo_<provedor>.py`, com a parte da configuração que é dele."""
    if not isinstance(provedor, str) or not _PROVEDOR.fullmatch(provedor):
        raise ValueError(texto("modelo.config.provedor"))
    try:
        mod = importlib.import_module(f"adaptadores.modelo_{provedor}")
    except ImportError:
        raise ValueError(texto("modelo.config.provedor_sem_adaptador")) from None
    return mod.Adaptador({k2: v for k2, v in config.items() if k2 not in DO_NUCLEO}, **k)


def ligar(config, **k) -> Modelo | None:
    """O `Modelo` do modo `api`, com o adaptador do provedor; None no modo `sessao`. Nada é chamado aqui."""
    c = conferir_config(config)
    if c["modo"] != "api":
        return None
    return Modelo(adaptador(c["provedor"], c, **k), c["variavel_credencial"])


# ------------------------------------------------------------------------------------------------ a resposta

def normalizar(r) -> dict:
    """O retorno do transporte nas chaves fixas: texto, modelo e os cinco tokens (inteiros de 0 em diante)."""
    if not isinstance(r, dict) or not isinstance(r.get("texto"), str) or not isinstance(r.get("modelo"), str):
        raise ModeloFalhou("a chamada ao modelo falhou (resposta fora do formato)")
    saida = {"texto": r["texto"], "modelo": r["modelo"]}
    for t in TOKENS:
        if t in r:
            v = r[t]
        elif t == "tokens_cache_gravado_5m":  # sem separação por prazo: tudo no de 5 minutos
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
    """O uso de várias chamadas somado por modelo, na `etapa` do custo (sem dimensão nem pessoa)."""
    soma: dict[str, dict] = {}
    for u in usos:
        s = soma.setdefault(u["modelo"], {"etapa": etapa, "modelo": u["modelo"], "chamadas": 0,
                                          **{t: 0 for t in TOKENS}})
        s["chamadas"] += int(u.get("chamadas") or 0)
        for t in TOKENS:
            s[t] += int(u.get(t) or 0)
    return [soma[m] for m in sorted(soma)]


def ler_dossies(texto: str) -> tuple[list[tuple[str, str]], int]:
    """([(dimensão, caminho)], linhas fora do formato) do `dossies.txt`. Linha em branco não conta."""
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
    """{julgados: [{dimensao, caminho, texto, voltas}], resumo, uso: [{dimensao, modelo, os cinco tokens, chamadas}]}.
    `linhas_dossies` é o texto do `dossies.txt` ou a lista de (dimensão, caminho). `validar(texto)` devolve a lista
    de erros (vazia quando passa). `esquema`, o JSON Schema da saída, vai a cada chamada."""
    if isinstance(linhas_dossies, str):
        dossies, malformadas = ler_dossies(linhas_dossies)
    else:
        dossies, malformadas = list(linhas_dossies), 0
    if orcamento is not None and (isinstance(orcamento, bool) or not isinstance(orcamento, int) or orcamento < 0):
        raise ValueError("orcamento: um inteiro de tokens, de 0 em diante, ou nulo")
    julgados, uso = [], {}
    resumo = {"dossies": len(dossies), "malformadas": malformadas, "julgados": 0, "segunda_volta": 0,
              "recusados": 0, "falhas": 0, "fora_por_orcamento": 0, "tokens": 0}

    def acabou() -> bool:
        return orcamento is not None and resumo["tokens"] >= orcamento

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
                resumo["tokens"] += _gasto(r)
                u = uso.setdefault((dimensao, r["modelo"]), {"dimensao": dimensao, "modelo": r["modelo"],
                                                             "chamadas": 0, **{t: 0 for t in TOKENS}})
                u["chamadas"] += 1
                for t in TOKENS:
                    u[t] += r[t]
                erros = list(validar(r["texto"]))
                if not erros:
                    texto = r["texto"]
                    break
        except ModeloFalhou:
            resumo["falhas"] += 1
            continue
        if texto is not None:
            julgados.append({"dimensao": dimensao, "caminho": caminho, "texto": texto, "voltas": voltas})
            resumo["julgados"] += 1
            resumo["segunda_volta"] += voltas > 1
        elif voltas == VOLTAS:
            resumo["recusados"] += 1
        else:  # o orçamento acabou entre as voltas: o dossiê fica de fora, e a contagem segue no próximo laço
            resumo["fora_por_orcamento"] += len(dossies) - i
            break
    return {"julgados": julgados, "resumo": resumo,
            "uso": [uso[k] for k in sorted(uso)]}
