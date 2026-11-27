"""The semantic layer of the people tables (M26, front 1c; D64, D-P23): reads the three files in `semantics/`, in the
`semantics/1` format, and checks that each table in `people_tables.TABLES` is fully described.

- `individual.json`: the tables with one row per person or per act of theirs (`person`, `judged_conversation`,
  `person_behavior_observation`, `person_level`);
- `aggregate.json`: the tables without a person: `behavior_catalog` and the four company aggregates;
- `control.json`: the five control tables (the load, the rejected ones, the deletion log, the individual-access log
  and the cost);
- `discovery.json`: what the enablement team reads from discovery (`new_behavior` and `new_behavior_variation`, which
  since the merge of 2026-11-25 has the description and the count of each variation, the only one here with a measure
  and with `en` filled in). The `new_behavior_observation`, individual, stays in `individual.json` (E1 of 7a in 3e).

The format is that of `plataforma/tabelas/semantica.json` (description, grain, key, relations, dimensions and each
column with description, format, closed values and where it comes from; texts in `pt` and `en`; a column that is a
measure carries `"measure": true` and the `does_not_measure`, D-P17), written again here: the module does not import
from `plataforma/tabelas/` (D-P23). The adapters build the comments through `object_comment` and
`column_comment`; nothing of the semantics is written only in an adapter's SQL.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import texts as texts_mod

DIR = Path(__file__).resolve().parent / "semantics"
FILES = ("individual.json", "aggregate.json", "control.json", "discovery.json")
FORMAT = "semantics/1"
LANGUAGE = texts_mod.DEFAULT  # the default; the comments go in the configuration's language (`load(language=...)`)
CARDINALITIES = ("1:1", "N:1", "1:N")
# D-P17: every measure states that it is none of these three things (in the column's `does_not_measure`, which goes into the comment)
NOT_MEASURED = ("proficiência testada", "desempenho", "valor de negócio")


def load(folder: Path = DIR, language: str = LANGUAGE) -> dict:
    """{"objects": {name: object}, "object_file": {name: file}, "language", "version"}: the files together, and the
    language of the comments (the configuration's `language`, `texts.LANGUAGES`). The version (16 hex digits) changes
    when one of them changes, or the language."""
    texts_mod.check_language(language)
    objects, origin, h = {}, {}, hashlib.sha256()
    for name in FILES:
        text = (Path(folder) / name).read_text(encoding="utf-8").replace("\r\n", "\n")
        doc = json.loads(text)
        if doc.get("format") != FORMAT:
            raise ValueError(f"{name} fora do formato {FORMAT}")
        for p, v in doc.get("objects", {}).items():
            if p in objects:
                raise ValueError(f"a peça {p} está em dois arquivos")
            objects[p], origin[p] = v, name
        h.update(text.encode("utf-8") + b"\0")
    if language != LANGUAGE:
        h.update(language.encode("utf-8"))
    return {"objects": objects, "object_file": origin, "language": language, "version": h.hexdigest()[:16]}


def text(t: dict | None, language: str = LANGUAGE) -> str:
    """The text in the language; a text without it falls back to Portuguese (like `texts.py`)."""
    return (t or {}).get(language) or (t or {}).get(LANGUAGE) or ""


def _label(key: str, language: str, **values) -> str:
    """A comment label (`semantics.*` in `texts/<language>.json`)."""
    return texts_mod.text(f"semantics.{key}", language, **values)


def _clean(t: str) -> str:
    """Text that is safe inside a SQL literal: no single quote, backslash or line break."""
    return re.sub(r"\s+", " ", t.replace("'", "’").replace("\\", "/")).strip()


def object_comment(sem: dict, name: str) -> str:
    p, language = sem["objects"][name], sem.get("language", LANGUAGE)
    parts = [text(p["description"], language), _label("grain", language) + text(p["grain"], language),
             _label("key", language) + ", ".join(p["key"]) + "."]
    for r in p.get("relations", []):
        descriptive = _label("unconstrained", language) if r.get("descriptive_only") else ""
        parts.append(_label("relation", language, object=r["object"], columns=", ".join(r["columns"]),
                            cardinality=r["cardinality"], descriptive=descriptive))
    if p.get("dimensions"):
        parts.append(_label("dimensions", language) + ", ".join(p["dimensions"]) + ".")
    return _clean(" ".join(parts))


def column_comment(sem: dict, name: str, column: str) -> str:
    c, language = sem["objects"][name]["columns"][column], sem.get("language", LANGUAGE)
    parts = [text(c["description"], language), _label("format", language) + f"{c['format']}."]
    if c.get("values"):
        parts.append(_label("values", language) + ", ".join(c["values"]) + ".")
    parts.append(_label("source", language) + f"{c['derived_from']}.")
    if c.get("measure"):
        parts.append(_label("does_not_measure", language) + text(c.get("does_not_measure"), language))
    return _clean(" ".join(parts))


def check(tables: dict, sem: dict | None = None, groups: dict | None = None) -> list[str]:
    """The errors of the semantics against the tables (`{logical: (columns, key)}`); empty when it passes. Requires
    the description, the grain, the key equal to the table's, the relations (every relation points to a piece that
    exists in the phase and to its columns), the dimensions among the columns and each column, with nothing extra or
    missing. With `groups` ({file: [logical names]}), also requires each table to be in the right file."""
    sem = sem or load()
    objects, errors = sem["objects"], []
    for name in sorted(set(objects) - set(tables)):
        errors.append(f"{name}: peça sem tabela")
    for name, (columns, key) in tables.items():
        p = objects.get(name)
        if p is None:
            errors.append(f"{name}: tabela sem semântica")
            continue
        if p.get("type") != "table":
            errors.append(f"{name}: tipo deve ser tabela")
        for field in ("description", "grain"):
            if not text(p.get(field)):
                errors.append(f"{name}: falta {field}")
        if tuple(p.get("key") or ()) != tuple(key):
            errors.append(f"{name}: a chave não é a da tabela")
        names = [c for c, _ in columns]
        cols = p.get("columns") or {}
        if list(cols) != names:
            errors.append(f"{name}: as colunas não são as da tabela, na mesma ordem")
        for c, d in cols.items():
            if not text(d.get("description")) or not d.get("format") or not d.get("derived_from"):
                errors.append(f"{name}.{c}: falta descrição, formato ou de onde vem")
            if d.get("measure") not in (None, True):
                errors.append(f"{name}.{c}: medida só aceita true")
            elif d.get("measure") and not all(t in text(d.get("does_not_measure")).lower() for t in NOT_MEASURED):
                errors.append(f"{name}.{c}: a medida não diz o que não mede (D-P17)")
        for dim in p.get("dimensions", []):
            if dim not in names:
                errors.append(f"{name}: a dimensão {dim} não é coluna")
        for r in p.get("relations", []):
            target = r.get("object")
            if target not in objects or target not in tables:
                errors.append(f"{name}: relação com {target}, que não existe na fase")
                continue
            if r.get("cardinality") not in CARDINALITIES:
                errors.append(f"{name}: cardinalidade fora da lista na relação com {target}")
            if any(c not in names for c in r.get("columns", [])) or not r.get("columns"):
                errors.append(f"{name}: a relação com {target} usa coluna que não existe")
            if [c for c in r.get("object_columns", [])] and any(
                    c not in [x for x, _ in tables[target][0]] for c in r["object_columns"]):
                errors.append(f"{name}: a relação com {target} aponta coluna que não existe lá")
            # a relation that becomes an FK cites the target's whole key, in order, with the same types (the platform
            # rejects an FK that does not match the PK: feedback from the second round on the platform); one that does
            # not cite it is descriptive only
            if r.get("descriptive_only") not in (None, True):
                errors.append(f"{name}: descriptive_only da relação com {target} só aceita true")
            elif not r.get("descriptive_only"):
                types, target_types = dict(columns), dict(tables[target][0])
                if (tuple(r.get("object_columns", [])) != tuple(tables[target][1])
                        or len(r.get("columns", [])) != len(r.get("object_columns", []))
                        or any(types.get(c) != target_types.get(d) for c, d in zip(r["columns"], r["object_columns"]))):
                    errors.append(f"{name}: a relação com {target} não cita a chave de {target} (marque descriptive_only)")
    for file_name, logical_names in (groups or {}).items():
        for name in logical_names:
            if sem["object_file"].get(name) not in (None, file_name):
                errors.append(f"{name}: deveria estar em {file_name}")
    return errors
