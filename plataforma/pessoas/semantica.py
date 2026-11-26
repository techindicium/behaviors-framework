"""The semantic layer of the people tables (M26, front 1c; D64, D-P23): reads the three files in `semantica/`, in the
`semantica/1` format, and checks that each table in `tabelas_pessoas.TABELAS` is fully described.

- `individuais.json`: the tables with one row per person or per act of theirs (`person`, `judged_conversation`,
  `person_behavior_observation`, `person_level`);
- `agregados.json`: the tables without a person: `behavior_catalog` and the four company aggregates;
- `controle.json`: the five control tables (the load, the rejected ones, the deletion log, the individual-access log
  and the cost);
- `descoberta.json`: what the enablement team reads from discovery (`new_behavior` and `new_behavior_variation`, which
  since the merge of 2026-11-25 has the description and the count of each variation, the only one here with a measure
  and with `en` filled in). The `new_behavior_observation`, individual, stays in `individuais.json` (E1 of 7a in 3e).

The format is that of `plataforma/tabelas/semantica.json` (description, grain, key, relations, dimensions and each
column with description, format, closed values and where it comes from; texts in `pt` and `en`; a column that is a
measure carries `"medida": true` and the `nao_mede`, D-P17), written again here: the module does not import
from `plataforma/tabelas/` (D-P23). The adapters build the comments through `comentario_da_peca` and
`comentario_da_coluna`; nothing of the semantics is written only in an adapter's SQL.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

PASTA = Path(__file__).resolve().parent / "semantica"
ARQUIVOS = ("individuais.json", "agregados.json", "controle.json", "descoberta.json")
FORMATO = "semantica/1"
IDIOMA = "pt"
CARDINALIDADES = ("1:1", "N:1", "1:N")
# D-P17: every measure states that it is none of these three things (in the column's `nao_mede`, which goes into the comment)
NAO_MEDE = ("proficiência testada", "desempenho", "valor de negócio")


def carregar(pasta: Path = PASTA) -> dict:
    """{"pecas": {nome: peça}, "arquivo_da_peca": {nome: arquivo}, "versao"}: the three files together. The version (16
    hex digits) changes when one of them changes."""
    pecas, de_onde, h = {}, {}, hashlib.sha256()
    for nome in ARQUIVOS:
        texto = (Path(pasta) / nome).read_text(encoding="utf-8").replace("\r\n", "\n")
        dado = json.loads(texto)
        if dado.get("formato") != FORMATO:
            raise ValueError(f"{nome} fora do formato {FORMATO}")
        for p, v in dado.get("pecas", {}).items():
            if p in pecas:
                raise ValueError(f"a peça {p} está em dois arquivos")
            pecas[p], de_onde[p] = v, nome
        h.update(texto.encode("utf-8") + b"\0")
    return {"pecas": pecas, "arquivo_da_peca": de_onde, "versao": h.hexdigest()[:16]}


def texto(t: dict | None, idioma: str = IDIOMA) -> str:
    return (t or {}).get(idioma) or ""


def _limpo(t: str) -> str:
    """Text that is safe inside a SQL literal: no single quote, backslash or line break."""
    return re.sub(r"\s+", " ", t.replace("'", "’").replace("\\", "/")).strip()


def comentario_da_peca(sem: dict, nome: str) -> str:
    p = sem["pecas"][nome]
    partes = [texto(p["descricao"]), "Grão: " + texto(p["grao"]), "Chave: " + ", ".join(p["chave"]) + "."]
    for r in p.get("relacoes", []):
        descritiva = ", sem restrição" if r.get("so_descritiva") else ""
        partes.append(f"Liga a {r['peca']} por {', '.join(r['colunas'])} ({r['cardinalidade']}{descritiva}).")
    if p.get("dimensoes"):
        partes.append("Dimensões: " + ", ".join(p["dimensoes"]) + ".")
    return _limpo(" ".join(partes))


def comentario_da_coluna(sem: dict, nome: str, coluna: str) -> str:
    c = sem["pecas"][nome]["colunas"][coluna]
    partes = [texto(c["descricao"]), f"Formato: {c['formato']}."]
    if c.get("valores"):
        partes.append("Valores: " + ", ".join(c["valores"]) + ".")
    partes.append(f"De onde vem: {c['de_onde']}.")
    if c.get("medida"):
        partes.append("Não mede: " + texto(c.get("nao_mede")))
    return _limpo(" ".join(partes))


def conferir(tabelas: dict, sem: dict | None = None, grupos: dict | None = None) -> list[str]:
    """The errors of the semantics against the tables (`{lógico: (colunas, chave)}`); empty when it passes. Requires
    the description, the grain, the key equal to the table's, the relations (every relation points to a piece that
    exists in the phase and to its columns), the dimensions among the columns and each column, with nothing extra or
    missing. With `grupos` ({arquivo: [lógicos]}), also requires each table to be in the right file."""
    sem = sem or carregar()
    pecas, erros = sem["pecas"], []
    for nome in sorted(set(pecas) - set(tabelas)):
        erros.append(f"{nome}: peça sem tabela")
    for nome, (colunas, chave) in tabelas.items():
        p = pecas.get(nome)
        if p is None:
            erros.append(f"{nome}: tabela sem semântica")
            continue
        if p.get("tipo") != "tabela":
            erros.append(f"{nome}: tipo deve ser tabela")
        for campo in ("descricao", "grao"):
            if not texto(p.get(campo)):
                erros.append(f"{nome}: falta {campo}")
        if tuple(p.get("chave") or ()) != tuple(chave):
            erros.append(f"{nome}: a chave não é a da tabela")
        nomes = [c for c, _ in colunas]
        cols = p.get("colunas") or {}
        if list(cols) != nomes:
            erros.append(f"{nome}: as colunas não são as da tabela, na mesma ordem")
        for c, d in cols.items():
            if not texto(d.get("descricao")) or not d.get("formato") or not d.get("de_onde"):
                erros.append(f"{nome}.{c}: falta descrição, formato ou de onde vem")
            if d.get("medida") not in (None, True):
                erros.append(f"{nome}.{c}: medida só aceita true")
            elif d.get("medida") and not all(t in texto(d.get("nao_mede")).lower() for t in NAO_MEDE):
                erros.append(f"{nome}.{c}: a medida não diz o que não mede (D-P17)")
        for dim in p.get("dimensoes", []):
            if dim not in nomes:
                erros.append(f"{nome}: a dimensão {dim} não é coluna")
        for r in p.get("relacoes", []):
            alvo = r.get("peca")
            if alvo not in pecas or alvo not in tabelas:
                erros.append(f"{nome}: relação com {alvo}, que não existe na fase")
                continue
            if r.get("cardinalidade") not in CARDINALIDADES:
                erros.append(f"{nome}: cardinalidade fora da lista na relação com {alvo}")
            if any(c not in nomes for c in r.get("colunas", [])) or not r.get("colunas"):
                erros.append(f"{nome}: a relação com {alvo} usa coluna que não existe")
            if [c for c in r.get("colunas_da_peca", [])] and any(
                    c not in [x for x, _ in tabelas[alvo][0]] for c in r["colunas_da_peca"]):
                erros.append(f"{nome}: a relação com {alvo} aponta coluna que não existe lá")
            # a relation that becomes an FK cites the target's whole key, in order, with the same types (the platform
            # rejects an FK that does not match the PK: feedback from the second round on the platform); one that does
            # not cite it is descriptive only
            if r.get("so_descritiva") not in (None, True):
                erros.append(f"{nome}: so_descritiva da relação com {alvo} só aceita true")
            elif not r.get("so_descritiva"):
                tipos, tipos_alvo = dict(colunas), dict(tabelas[alvo][0])
                if (tuple(r.get("colunas_da_peca", [])) != tuple(tabelas[alvo][1])
                        or len(r.get("colunas", [])) != len(r.get("colunas_da_peca", []))
                        or any(tipos.get(c) != tipos_alvo.get(d) for c, d in zip(r["colunas"], r["colunas_da_peca"]))):
                    erros.append(f"{nome}: a relação com {alvo} não cita a chave de {alvo} (marque so_descritiva)")
    for arquivo, logicos in (grupos or {}).items():
        for nome in logicos:
            if sem["arquivo_da_peca"].get(nome) not in (None, arquivo):
                erros.append(f"{nome}: deveria estar em {arquivo}")
    return erros
