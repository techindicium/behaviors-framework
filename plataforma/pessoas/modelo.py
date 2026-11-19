"""A chamada de modelo do job de pessoas (M26, frente 3b; arquitetura §7, parte 6). Agnóstico: o serviço de modelo só
aparece em `adaptadores/modelo_<serviço>.py`.

- **`Modelo.chamar(sistema, pedido)`** devolve {texto, modelo, tokens_entrada, tokens_saida, tokens_cache_lido,
  tokens_cache_gravado_5m, tokens_cache_gravado_1h}. O transporte é injetado: um objeto com
  `enviar(credencial, sistema, pedido)` que devolve esse dicionário (o adaptador do serviço, ou o dublê dos testes).
  Quando a fonte não separa o cache gravado por prazo, tudo vai no de 5 minutos (D106);
- **a credencial** vem de uma variável de ambiente, lida a cada chamada, nunca de arquivo. Sem ela, a falha tem texto
  fixo. Nenhuma mensagem de erro leva a credencial, a mensagem do serviço ou o pedido: só o tipo da exceção;
- **`julgar_dossies(linhas_dossies, modelo, validar, orcamento, sistema)`**: uma chamada por linha do `dossies.txt`
  da 1d (`<dimensão>\\t<caminho do dossiê>`). Com erro na validação (a função da 1d, injetada), no máximo mais uma
  chamada, com os erros no pedido (teto de duas voltas). O orçamento é em tokens (todos os tipos somados): quando
  acaba, para sem erro, e o resumo diz quantos dossiês ficaram de fora. O uso sai por dimensão × modelo, sem pessoa
  (D97), para o custo da rodada.
"""

from __future__ import annotations

import os
from pathlib import Path

VARIAVEL_CREDENCIAL = "BEP_MODELO_CREDENCIAL"
TOKENS = ("tokens_entrada", "tokens_saida", "tokens_cache_lido", "tokens_cache_gravado_5m",
          "tokens_cache_gravado_1h")
VOLTAS = 2
SEM_CREDENCIAL = "a credencial do modelo não está no ambiente: nenhuma chamada foi feita"
NOTA_DA_SEGUNDA_VOLTA = ("A resposta anterior não passou na conferência do formato. Responda de novo, inteira, "
                         "corrigindo estes pontos:")


class ModeloSemCredencial(Exception):
    """A variável da credencial falta: nada funciona sem ela, e a rodada para."""


class ModeloFalhou(Exception):
    """Uma chamada falhou. A mensagem só tem o tipo da exceção do transporte."""


class Modelo:
    def __init__(self, transporte, variavel: str = VARIAVEL_CREDENCIAL):
        self.transporte, self.variavel = transporte, variavel

    def chamar(self, sistema: str, pedido: str) -> dict:
        credencial = os.environ.get(self.variavel)
        if not credencial:
            raise ModeloSemCredencial(SEM_CREDENCIAL)
        try:
            r = self.transporte.enviar(credencial, sistema, pedido)
        except Exception as e:
            raise ModeloFalhou(f"a chamada ao modelo falhou ({type(e).__name__})") from None
        finally:
            credencial = None
        return normalizar(r)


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
                   ler=_ler) -> dict:
    """{julgados: [{dimensao, caminho, texto, voltas}], resumo, uso: [{dimensao, modelo, os cinco tokens, chamadas}]}.
    `linhas_dossies` é o texto do `dossies.txt` ou a lista de (dimensão, caminho). `validar(texto)` devolve a lista
    de erros (vazia quando passa)."""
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
                r = modelo.chamar(sistema, volta_pedido)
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
