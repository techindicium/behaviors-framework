"""The cost of the people load (D106; X5 and Y1 of 7a): the rows of `load_cost`, without a person (D97).

The price calculation is the one in `monitoramento/custo.py` (the only one in the Platform); here it is only
accumulated and suppressed.

- **Only the month's total, no row per run (Y1).** One row per run, next to the total, allowed subtraction: the total
  minus the published runs gave the usage of the withheld run, of one person on one day. The run is an operational
  detail; the job summary shows it to whoever operates, with counts only.
- **The accumulated total:** each run adds to the total of its month, in the restricted storage
  (`<restrito>/custo/<AAAA-MM>.json`, with the `pessoa_id` only to count distinct people; deletion removes them). A run
  that falls in an already published month goes to the next one, with `atrasado`. Without restricted storage, there is
  no total.
- **The published month:** comes out after the month closes, with the grace period (X2, default 7 days), and from then
  on does not change (the file keeps `publicado_em` and no `pessoa_id`). One `contagem` row (the conversations that
  went to the judge and those left out by the cap and by the budget) and one per stage × model, from the summary of
  `modelo.julgar_dossies`. Without usage (model not turned on), the `sem_uso` row, with `modelo = desconhecido`.
  **With fewer than 5 people in the month, everything comes out suppressed, including the count.**
- No row carries cost per conversation, per day, per dimension or per person.
- The table's columns are in English (product decision, 2026-11-25): the cost columns are those of
  `monitoramento/custo.py`, with the same names; only the run's counts are renamed here (`COLUNA_DA_TABELA`).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_PLATAFORMA = Path(__file__).resolve().parents[1]
if str(_PLATAFORMA) not in sys.path:
    sys.path.insert(0, str(_PLATAFORMA))

from monitoramento import custo as preco  # noqa: E402

MODELO, SEM_USO, CONTAGEM = "modelo", "sem_uso", "contagem"
DESCONHECIDO, NENHUM = "desconhecido", "nenhum"
ETAPA_COLETA, ETAPA_JUIZ = "coleta", "juiz"
CONTAGENS = ("conversas", "fora_por_teto", "fora_por_orcamento")
PASTA = "custo"


# the run's counts → the `load_cost` column (the cost columns of `monitoramento/custo.py` already have the table's names)
COLUNA_DA_TABELA = {"conversas": "conversations", "fora_por_teto": "excluded_by_cap",
                    "fora_por_orcamento": "excluded_by_budget"}
# the model usage keys (`modelo.TOKENS`), in the order of `monitoramento/custo.TOKENS`
_TOKENS_DO_MODELO = ("tokens_entrada", "tokens_saida", "tokens_cache_lido", "tokens_cache_gravado_5m",
                     "tokens_cache_gravado_1h")


def _vazia() -> dict:
    return {c: None for c in preco.COLUMNS}


def _linha(carregado_em, mes, etapa, origem_uso, pessoas, atrasado, contagens, uso) -> dict:
    return {"loaded_at": carregado_em, "month": mes, "stage": etapa, "usage_origin": origem_uso, "people": pessoas,
            "late": atrasado, **{COLUNA_DA_TABELA[c]: (contagens or {}).get(c) for c in CONTAGENS},
            **{c: v for c, v in uso.items() if c in preco.COLUMNS}}


def _usos(uso_do_modelo) -> list[dict]:
    """[{etapa, modelo, the five tokens}] from the judge's summary (the stage is `juiz` when absent; the dimension is
    not kept)."""
    return [{"etapa": u.get("etapa", ETAPA_JUIZ), "modelo": u["modelo"],
             **{t: u.get(m, 0) for t, m in zip(preco.TOKENS, _TOKENS_DO_MODELO)}} for u in (uso_do_modelo or [])]


# ------------------------------------------------------------------------------------------- the month's total

def _arquivo(restrito: Path, mes: str) -> Path:
    return restrito / PASTA / f"{mes[:7]}.json"


def _ler(p: Path) -> dict | None:
    return json.loads(p.read_bytes().decode("utf-8")) if p.is_file() else None


def _gravar(p: Path, dado: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(json.dumps(dado, ensure_ascii=False, sort_keys=True).encode("utf-8") + b"\n")


def acumular(restrito: Path, carregado_em: str, pessoa_ids, contagens: dict, uso_do_modelo) -> str:
    """Adds the run to the total of its month, or to the first following month not yet published. Returns the month."""
    mes = preco.month_of(carregado_em)
    while (_ler(_arquivo(restrito, mes)) or {}).get("publicado_em"):
        mes = preco.next_month(mes)
    p = _arquivo(restrito, mes)
    a = _ler(p) or {"mes": mes, "publicado_em": None, "pessoas": [], "atrasado": False, "rodadas": 0,
                    "contagens": {c: 0 for c in CONTAGENS}, "uso": {}}
    a["pessoas"] = sorted(set(a["pessoas"]) | set(pessoa_ids))
    a["atrasado"] = a["atrasado"] or mes != preco.month_of(carregado_em)
    a["rodadas"] += 1
    for c in CONTAGENS:
        a["contagens"][c] += int(contagens.get(c) or 0)
    for u in _usos(uso_do_modelo):
        chave = f"{u['etapa']}|{u['modelo']}"
        soma = a["uso"].setdefault(chave, {t: 0 for t in preco.TOKENS})
        for t in preco.TOKENS:
            soma[t] += u[t]
    _gravar(p, a)
    return mes


def publicar(restrito: Path, carregado_em: str, precos, folga_dias: int = preco.GRACE_DAYS,
             limiar: float = preco.DIVERGENCE) -> list[dict]:
    """The rows of the months that close now. Marks each one as published and removes its `pessoa_id`."""
    linhas = []
    for p in sorted((restrito / PASTA).glob("*.json")) if (restrito / PASTA).is_dir() else ():
        a = _ler(p)
        if a.get("publicado_em") or not preco.publishable(a["mes"], carregado_em, folga_dias):
            continue
        n = len(a["pessoas"])
        suprimida = n < preco.K_MIN
        faixa = preco.band(n)
        base = (carregado_em, a["mes"])
        contagens = {c: (None if suprimida else v) for c, v in a["contagens"].items()}
        linhas.append(_linha(*base, ETAPA_COLETA, CONTAGEM, faixa, a["atrasado"], contagens,
                             {**_vazia(), "model": NENHUM}))
        if not a["uso"]:
            linhas.append(_linha(*base, ETAPA_JUIZ, SEM_USO, faixa, a["atrasado"], None,
                                 {**_vazia(), "model": DESCONHECIDO}))
        for chave, tokens in sorted(a["uso"].items()):
            etapa, modelo = chave.split("|", 1)
            uso = preco.cost({"model": modelo, **tokens}, precos, limiar)
            linhas.append(_linha(*base, etapa, MODELO, faixa, a["atrasado"], None,
                                 preco.suppress(uso) if suprimida else uso))
        _gravar(p, {**a, "pessoas": [], "pessoas_faixa": faixa, "publicado_em": carregado_em})
    return linhas


def tirar_pessoas(restrito: Path, pessoa_ids) -> int:
    """Deletion: removes the `pessoa_id` from the totals still open. Returns in how many months someone was removed."""
    fora, n = set(pessoa_ids), 0
    for p in sorted((restrito / PASTA).glob("*.json")) if (restrito / PASTA).is_dir() else ():
        a = _ler(p)
        if fora & set(a.get("pessoas", [])):
            _gravar(p, {**a, "pessoas": sorted(set(a["pessoas"]) - fora)})
            n += 1
    return n
