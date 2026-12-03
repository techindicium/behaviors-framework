"""The semantic layer of the people tables (M26, front 1c; D64, D-P23): reads the three files in `semantics/`, in the
`semantics/1` format, and checks that each table in `people_tables.TABLES` is fully described.

- `individual.json`: the tables with one row per person or per act of theirs (`person`, `judged_conversation`,
  `person_behavior_observation`);
- `aggregate.json`: the tables without a person: `behavior_catalog`, the two company aggregates and the human audit
  of the judge (`judge_audit`, whose numbers are about the judge, not people: no measure);
- `control.json`: the six control tables (the load, the rejected ones, the sessions waiting to be tried again, the
  deletion log, the individual-access log and the cost);
- `discovery.json`: what the enablement team reads from discovery (`new_behavior` and `new_behavior_variation`, which
  has the description and the count of each variation, the only one here with a measure). The
  `new_behavior_observation`, individual, stays in `individual.json`.

Each object has a description, grain, key, relations, dimensions and each column with description, format, closed
values and where it comes from; texts in `pt` and `en`; a column that is a measure carries `"measure": true` and the
`does_not_measure` (D-P17). The module depends on no other repository (D-P23). The adapters build the comments
through `object_comment` and `column_comment`; nothing of the semantics is written only in an adapter's SQL.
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
            raise ValueError(f"{name} outside the format {FORMAT}")
        for p, v in doc.get("objects", {}).items():
            if p in objects:
                raise ValueError(f"the object {p} is in two files")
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
        errors.append(f"{name}: object without a table")
    for name, (columns, key) in tables.items():
        p = objects.get(name)
        if p is None:
            errors.append(f"{name}: table without semantics")
            continue
        if p.get("type") != "table":
            errors.append(f"{name}: type must be table")
        for field in ("description", "grain"):
            if not text(p.get(field)):
                errors.append(f"{name}: missing {field}")
        if tuple(p.get("key") or ()) != tuple(key):
            errors.append(f"{name}: the key is not the table's")
        names = [c for c, _ in columns]
        cols = p.get("columns") or {}
        if list(cols) != names:
            errors.append(f"{name}: the columns are not the table's, in the same order")
        for c, d in cols.items():
            if not text(d.get("description")) or not d.get("format") or not d.get("derived_from"):
                errors.append(f"{name}.{c}: missing the description, the format or where it comes from")
            if d.get("measure") not in (None, True):
                errors.append(f"{name}.{c}: measure only accepts true")
            elif d.get("measure") and not all(t in text(d.get("does_not_measure")).lower() for t in NOT_MEASURED):
                errors.append(f"{name}.{c}: the measure does not say what it does not measure (D-P17)")
        for dim in p.get("dimensions", []):
            if dim not in names:
                errors.append(f"{name}: the dimension {dim} is not a column")
        for r in p.get("relations", []):
            target = r.get("object")
            if target not in objects or target not in tables:
                errors.append(f"{name}: relation with {target}, which does not exist in the phase")
                continue
            if r.get("cardinality") not in CARDINALITIES:
                errors.append(f"{name}: cardinality outside the list in the relation with {target}")
            if any(c not in names for c in r.get("columns", [])) or not r.get("columns"):
                errors.append(f"{name}: the relation with {target} uses a column that does not exist")
            if [c for c in r.get("object_columns", [])] and any(
                    c not in [x for x, _ in tables[target][0]] for c in r["object_columns"]):
                errors.append(f"{name}: the relation with {target} points to a column that does not exist there")
            # a relation that becomes an FK cites the target's whole key, in order, with the same types (the platform
            # rejects an FK that does not match the PK: feedback from the second round on the platform); one that does
            # not cite it is descriptive only
            if r.get("descriptive_only") not in (None, True):
                errors.append(f"{name}: descriptive_only of the relation with {target} only accepts true")
            elif not r.get("descriptive_only"):
                types, target_types = dict(columns), dict(tables[target][0])
                if (tuple(r.get("object_columns", [])) != tuple(tables[target][1])
                        or len(r.get("columns", [])) != len(r.get("object_columns", []))
                        or any(types.get(c) != target_types.get(d) for c, d in zip(r["columns"], r["object_columns"]))):
                    errors.append(f"{name}: the relation with {target} does not cite the key of {target} (mark descriptive_only)")
    for file_name, logical_names in (groups or {}).items():
        for name in logical_names:
            if sem["object_file"].get(name) not in (None, file_name):
                errors.append(f"{name}: should be in {file_name}")
    return errors
