"""A carga das tabelas de pessoas (M26, frente 1c; arquitetura §7, partes 2 e 8, na versão da fase 1).

Peça da **Plataforma**: roda sem sessão aberta, com a credencial da empresa, por um destino (`adaptadores/`). Na
ordem:
1. `preparar`: cria as tabelas que não existem (e falha na de outro dono, sem apagar);
2. o catálogo: as linhas de `comportamento_catalogo` desta versão, em toda rodada, como a fonte `catalogo`;
3. as fontes, cada uma com uma marca: o **sintético** (`--sintetico S:P`, pessoas fictícias geradas aqui, marca
   `sintetico:S:P`) e a **entrada** (`--entrada`, um `consolidado-pessoa/1` exportado, marca do conteúdo). A fonte com
   a mesma marca da última carga é pulada (com `reler`, não). A linha fora do contrato vai às recusadas, com código.
   **Cada fonte substitui o que trouxe antes** (C1): a conversa que não vem mais na entrada sai da `conversa_julgada`,
   da `pessoa_ocorrencia` e do nível; retirar uma conversa ou uma pessoa é mandar a entrada sem ela;
4. o nível observado de cada pessoa das fontes na data `--em`, calculado **sobre o que a tabela tem** (as ocorrências
   e as conversas julgadas lidas de volta do destino), com a regra de `nivel_observado.py`;
5. a semântica (`semantica/`), aplicada pelo destino.

O resumo só tem contagens: nenhum `pessoa_id`, nenhuma conversa, nenhum valor de linha.

Linha de comando local (o dublê SQLite; a carga na plataforma é `adaptadores/<plataforma>_job.py`):
`python -I job.py --sqlite <arquivo> [--sintetico 7:20] [--entrada <consolidado.jsonl>] --em AAAA-MM-DD [--reler]`
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

_AQUI = Path(__file__).resolve().parent
if str(_AQUI) not in sys.path:
    sys.path.insert(0, str(_AQUI))

import catalogo  # noqa: E402
import nivel_observado  # noqa: E402
import semantica  # noqa: E402
import tabelas_pessoas  # noqa: E402
from fontes import sintetico  # noqa: E402

FONTE_CATALOGO = "catalogo"
FONTE_SINTETICO = "sintetico"
FONTE_ENTRADA = "entrada"


def agora_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def semente_e_pessoas(texto: str) -> tuple[int, int]:
    """`S:P` → (semente, pessoas), com as duas partes inteiras e pessoas de 1 a 1000."""
    try:
        s, p = (int(x) for x in str(texto).split(":"))
    except ValueError:
        raise ValueError("--sintetico deve ser semente:pessoas, dois inteiros") from None
    if not 1 <= p <= 1000:
        raise ValueError("--sintetico: pessoas de 1 a 1000")
    return s, p


def ler_entrada(arquivo) -> tuple[str, list]:
    """(marca, linhas) de um consolidado. A linha que não é JSON vira None, e a conferência a recusa
    (`nao_e_objeto`); as linhas em branco saem antes da contagem."""
    conteudo = Path(arquivo).read_bytes()
    linhas = []
    for l in conteudo.decode("utf-8").splitlines():
        if not l.strip():
            continue
        try:
            linhas.append(json.loads(l))
        except ValueError:
            linhas.append(None)
    return tabelas_pessoas.marca_de(conteudo), linhas


def _nivel(destino, pessoas: dict[str, str | None], cat: list[dict], versao: str, em: str,
           carregado_em: str) -> dict[str, int]:
    """Grava o nível observado de cada pessoa (`{pessoa_id: time_id}`) e devolve a contagem por situação."""
    por_pessoa: dict[str, list] = {p: [] for p in pessoas}
    conversas: dict[str, list] = {p: [] for p in pessoas}
    for o in destino.ocorrencias(sorted(pessoas)):
        por_pessoa.setdefault(o["pessoa_id"], []).append(o)
    for c in destino.conversas(sorted(pessoas)):  # a janela conta pela conversa_julgada, como na sessão
        conversas.setdefault(c["pessoa_id"], []).append(c)
    linhas, contagem = [], {}
    for p, ocs in sorted(por_pessoa.items()):
        r = nivel_observado.calcular(ocs, cat, em, conversas=conversas.get(p))
        contagem[r["situacao"]] = contagem.get(r["situacao"], 0) + 1
        linhas.append({"pessoa_id": p, "em": r["calculado_em"], "nivel_observado": r["valor"],
                       "situacao": r["situacao"], "conversas_na_janela": r["conversas_na_janela"],
                       "regra_versao": r["regra_versao"], "versao_catalogo": versao,
                       "time_id_no_momento": pessoas.get(p), "carregado_em": carregado_em})
    destino.gravar_nivel(linhas)
    return contagem


def rodar(destino, *, sintetico_sp: str | None = None, entrada=None, em: str, catalogo_pasta=None,
          reler: bool = False, carregado_em: str | None = None) -> dict:
    """A carga inteira. Devolve {fontes: {fonte: {marca, pulada, linhas, recusadas, motivos}}, pessoas,
    niveis: {situação: quantas}, semantica: [tabelas]}."""
    dt.date.fromisoformat(em)  # a data inválida falha antes de qualquer gravação
    carregado_em = carregado_em or agora_utc()
    destino.preparar()
    cat = catalogo.carregar(catalogo_pasta)
    versao = cat[0]["versao_catalogo"]
    # o catálogo entra em toda rodada, como fonte própria: muda de versão sem que a entrada mude
    destino.gravar(FONTE_CATALOGO, f"catalogo:{versao}", carregado_em,
                   {"comportamento_catalogo": catalogo.linhas_comportamento_catalogo(catalogo_pasta)}, [])
    fontes = []
    if sintetico_sp:
        s, p = semente_e_pessoas(sintetico_sp)
        fontes.append((FONTE_SINTETICO, f"sintetico:{s}:{p}", sintetico.gerar(s, p)))
    if entrada:
        marca, linhas = ler_entrada(entrada)
        fontes.append((FONTE_ENTRADA, marca, linhas))
    resumo = {"fontes": {}, "pessoas": 0, "niveis": {}, "semantica": []}
    pessoas: dict[str, str | None] = {}
    for fonte, marca, consolidado in fontes:
        pulada = not reler and destino.ultima_marca(fonte) == marca
        dados, recusadas = tabelas_pessoas.linhas_da_carga(consolidado, carregado_em, cat, fonte)
        if not pulada:
            destino.gravar(fonte, marca, carregado_em, dados, recusadas)
        motivos: dict[str, int] = {}
        for r in recusadas:
            motivos[r["motivo"]] = motivos.get(r["motivo"], 0) + 1
        resumo["fontes"][fonte] = {"marca": marca, "pulada": pulada,
                                   "linhas": len(dados["conversa_julgada"]) + len(dados["pessoa_ocorrencia"]),
                                   "recusadas": len(recusadas), "motivos": motivos}
        pessoas.update({p["pessoa_id"]: p["time_id"] for p in dados["pessoa"]})
    resumo["pessoas"] = len(pessoas)
    resumo["niveis"] = _nivel(destino, pessoas, cat, versao, em, carregado_em)
    resumo["semantica"] = destino.aplicar_semantica(semantica.carregar())
    return resumo


def argumentos(argv=None):
    p = argparse.ArgumentParser(description="Carga local das tabelas de pessoas, no dublê SQLite.")
    p.add_argument("--sqlite", required=True)
    p.add_argument("--sintetico")
    p.add_argument("--entrada")
    p.add_argument("--em", required=True)
    p.add_argument("--catalogo")
    p.add_argument("--reler", action="store_true")
    return p.parse_args(argv)


def main(argv=None) -> int:
    a = argumentos(argv)
    from adaptadores import sqlite
    try:
        resumo = rodar(sqlite.Adaptador({"arquivo": a.sqlite, "texto_livre": "nao"}), sintetico_sp=a.sintetico,
                       entrada=a.entrada, em=a.em, catalogo_pasta=a.catalogo, reler=a.reler)
    except (ValueError, OSError, tabelas_pessoas.ErroDoDestino) as e:
        print(f"CARGA: falhou ({type(e).__name__})", file=sys.stderr)
        return 2
    print(json.dumps(resumo, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
