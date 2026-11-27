"""The people behaviors catalog (`people-v1`): loading and validation (M26, front 1a; D76, D82, D84).

The catalog belongs to the people enablement module, and this is the only piece that reads it: the people judge's
engine, the observed level rule, the tables and the job read through here, never through the conduct `juiz.py`
reader (which would silently swap `scope: person` for `all`).

Two validations, and a behavior only gets in if it passes both:
  - the structural one, that of the Agent Behavior format (`validate_behaviors.validate_directory`, which comes through
    `judge_common.py`), except for the folder location: here the catalog is not in `.agents/behaviors/`;
  - that of the closed values of `CATALOG.md` ("Closed values"): a missing field or a value outside the list is an
    error.

Where the folder is (D76): `--catalog` wins; without it, `catalog/` next to this file (the repository); without
that, `.agents/people/` at the plugin root, the first folder above with `.claude-plugin/` (the package, where this
file sits in `ferramentas/`). Without any, it fails loudly.

Imports: only the standard library and `judge_common.py` (neighbor), which brings the format validator. It is one of the
pieces the BEP package carries.

Usage:
  python -I catalog.py [--catalog <pasta>]     one line per behavior; exits with 1 if there is an error
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import judge_common  # noqa: E402  (the structural validator, that of the Agent Behavior format)

vb = judge_common.vb
CATALOG_NAME = "people-v1"
CATALOG_FILE = "CATALOG.md"
# the title of each behavior in each language (the panel is PT | EN), `{name: {en, pt}}`: in a separate file, because
# the `metadata` of BEHAVIOR.md does not accept a key outside the list. The `# ` heading of each BEHAVIOR.md is the `en`
TITLES_FILE = "titles.json"
TITLES_SCHEMA = "titles/2"
TITLE_LANGUAGES = ("en", "pt")
# the body labels the code reads (the catalog is in English; the conversations it judges can be in English or in
# Portuguese)
CALIBRATION = "## Calibration"  # the cut of the citable text
FAILURE_MODES = "**Failure modes:**"
PREFIX = "person-"
# the only structural diagnostic that does not hold here: the folder location (the catalog is not in .agents/behaviors/)
DIR_LOCATION_CODE = "behavior-directory-location-invalid"

DIMENSIONS = ("delegate", "describe", "verify", "own")
# phase 5 (decision 7 of the repository prompt): `candidate` is the draft the blind discovery returns, in the format,
# with open fields. It never enters the judgment: `load` (the judge, the level, the tables) and the two versions
# only see the `JUDGED_STATUSES`. The `build-behavior` skill takes it to `calibrating`
CANDIDATE = "candidate"
CALIBRATING, MEASURED = "calibrating", "measured"
STATUSES = (CANDIDATE, CALIBRATING, MEASURED)
JUDGED_STATUSES = (CALIBRATING, MEASURED)
STEPS = (1, 2, 3, 4, 5, 6)
RUNGS = (1, 2, 3, 4, 5, 6)
# `guided_steps` and `guided_rungs` with no stage, and `guided_rungs` (and `context`) with all of them
NONE, ALL = "none", "all"
# the closed values (CATALOG.md); `guided_*` and `expected_level` have their own rule, below
CLOSED_VALUES = {
    "actor": ("person",),
    "scope": ("person",),
    "layer": ("principle",),
    "catalog": (CATALOG_NAME,),
    "dimension": DIMENSIONS,
    "context": (ALL, "bep"),
    "study_pillar": None,  # short free text (the study's pillar), only required
    "evidence_grade": ("strong", "strong-threshold", "emerging", "disputed", "opinion"),
    "evidence_source": ("independent", "vendor", NONE),
    "evidence_type": ("measured", "prescription", "vocabulary"),
    "log_visibility": ("direct", "partial"),
    "min_source_level": ("N2",),
    "status": JUDGED_STATUSES,
}
REQUIRED_FIELDS = tuple(CLOSED_VALUES) + ("expected_level", "guided_steps", "guided_rungs")
# The gold set mark (decisions, "três pontos que o plano conjunto deixou abertos"): the provisional `medido`, over a
# gold set not yet validated, carries `answer_key: not_validated`. Required with `measured`; forbidden with `calibrating`.
ANSWER_KEY_VALUES = ("validated", "not_validated")
# every `metadata` key is here: an unknown key (a typo) is an error, and does not silently disappear
KNOWN_FIELDS = REQUIRED_FIELDS + ("answer_key",)
# only in the candidate: where it came from and what discovery saw (`side` and `risk_type`, whose lists belong to
# discovery). The `build-behavior` skill removes them when taking the draft to `calibrating`
CANDIDATE_FIELDS = ("origin", "side", "risk_type")
BEP_CONTEXTS = ("yes", "no", "unknown")


def _plugin_root(here: Path) -> Path | None:
    for p in here.parents:
        if (p / ".claude-plugin").is_dir():
            return p
    return None


def find_dir(folder: str | Path | None = None) -> Path:
    """The catalog folder: `folder` (the `--catalog`), else the neighboring `catalog/`, else `.agents/people/` at the
    plugin root. Without any, FileNotFoundError."""
    if folder is not None:
        p = Path(folder)
        if not p.is_dir():
            raise FileNotFoundError(f"catálogo de pessoas não encontrado em {p}")
        return p
    if (HERE / "catalog").is_dir():
        return HERE / "catalog"
    root = _plugin_root(HERE)
    if root is not None and (root / ".agents" / "people").is_dir():
        return root / ".agents" / "people"
    raise FileNotFoundError("catálogo de pessoas não encontrado: nem catalog/ ao lado de catalog.py, nem "
                            ".agents/people/ na raiz do plugin; use --catalog")


def _dirs(root: Path) -> list[Path]:
    return sorted(p for p in root.iterdir() if p.is_dir() and (p / vb.BEHAVIOR_FILE).is_file())


def _is_candidate(d: Path) -> bool:
    """The folder has an `status: candidate` draft (loaded without validating; an unreadable frontmatter is not a candidate)."""
    try:
        fm, _ = vb.read_spec(d)
    except (ValueError, OSError):
        return False
    meta = fm.get("metadata")
    return isinstance(meta, dict) and meta.get("status") == CANDIDATE


def _judged_dirs(root: Path) -> list[Path]:
    """The folders that enter the judgment: all except the candidates'."""
    return [d for d in _dirs(root) if not _is_candidate(d)]


def candidate_errors(text: str, folder_name: str | None = None) -> list[str]:
    """The errors of an `status: candidate` draft (decision 7): the format in the validator's candidate mode (the
    skeleton, with `TO_CONFIRM` accepted), the `name` prefix and, of the catalog fields, only the filled ones: the value
    must be in the list. A key outside the catalog and the `CANDIDATE_FIELDS` is an error; the gold set mark does not
    exist here. Empty when it passes. `side` and `risk_type` are checked by discovery, which owns their lists."""
    errors = [f"{c}: {m}" for c, m in vb.validate_text(text, folder_name, candidate=True)]
    if errors:
        return errors
    m = vb.FRONTMATTER.match(text)
    fm = vb.read_yaml(m.group(1))
    meta = fm.get("metadata") if isinstance(fm.get("metadata"), dict) else {}
    if not fm["name"].startswith(PREFIX):
        errors.append(f"`name` deve começar com `{PREFIX}`")
    for field in sorted(set(meta) - set(REQUIRED_FIELDS) - set(CANDIDATE_FIELDS)):
        errors.append(f"`metadata.{field[:40]}` não é um campo do candidato")
    for field, values in CLOSED_VALUES.items():
        v = meta.get(field)
        if field == "status" or vb.is_open(v):
            continue
        if values is None:
            if not isinstance(v, str):
                errors.append(f"`metadata.{field}` deve ser texto: {v!r}")
        elif v not in values:
            errors.append(f"`metadata.{field}` fora da lista ({', '.join(values)}): {v!r}")
    level = meta.get("expected_level")
    if not vb.is_open(level) and (isinstance(level, bool) or level not in (1, 2, 3, 4)):
        errors.append(f"`metadata.expected_level` deve ser 1, 2, 3 ou 4: {level!r}")
    if not vb.is_open(meta.get("guided_steps")) and not vb.is_open(meta.get("guided_rungs")):
        errors += _guided(meta)[2]
    return errors


def _int_list(value, allowed: tuple[int, ...]) -> tuple[int, ...]:
    """`"3,4,5,6"` or `2` into (3, 4, 5, 6); distinct numbers from the list; empty or any other form is ValueError."""
    if isinstance(value, bool):
        raise ValueError(repr(value))
    parts = [str(value).strip()] if isinstance(value, int) else \
        [p.strip() for p in value.split(",")] if isinstance(value, str) and value.strip() else None
    if not parts or not all(p.isdigit() and int(p) in allowed for p in parts) or len(set(parts)) != len(parts):
        raise ValueError(repr(value))
    return tuple(sorted(int(p) for p in parts))


def _guided(meta: dict) -> tuple[tuple[int, ...], str | tuple[int, ...], list[str]]:
    errors: list[str] = []
    raw_steps, raw_rungs = meta.get("guided_steps"), meta.get("guided_rungs")
    steps: tuple[int, ...] = ()
    rungs: str | tuple[int, ...] = ()
    if raw_steps != NONE:
        try:
            steps = _int_list(raw_steps, STEPS)
        except ValueError:
            errors.append(f"`guided_steps` deve ser `{NONE}` ou etapas distintas entre 1 e 6: {raw_steps!r}")
    if raw_rungs == ALL:
        rungs = ALL
    elif raw_rungs != NONE:
        try:
            rungs = _int_list(raw_rungs, RUNGS)
        except ValueError:
            errors.append(f"`guided_rungs` deve ser `{NONE}`, `{ALL}` ou degraus distintos entre 1 e 6: "
                         f"{raw_rungs!r}")
    if not errors and (raw_steps == NONE) != (raw_rungs == NONE):
        errors.append(f"`guided_steps` e `guided_rungs` valem `{NONE}` juntos, ou nenhum dos dois")
    return steps, rungs, errors


def _validate_one(d: Path) -> tuple[dict | None, list[str]]:
    """A behavior's errors, in both validators, and its dictionary when there is no error."""
    errors = [f"{c}: {m}" for c, m in vb.validate_directory(d) if c != DIR_LOCATION_CODE]
    if errors:
        return None, errors
    fm, body = vb.read_spec(d)
    meta = fm.get("metadata") if isinstance(fm.get("metadata"), dict) else {}
    if not fm["name"].startswith(PREFIX):
        errors.append(f"`name` deve começar com `{PREFIX}`")
    for field in REQUIRED_FIELDS:
        if field not in meta or meta[field] is None or meta[field] == "":
            errors.append(f"falta `metadata.{field}`")
    for field in sorted(set(meta) - set(KNOWN_FIELDS)):
        errors.append(f"`metadata.{field[:40]}` não é um campo do catálogo")
    answer_key = meta.get("answer_key")
    if "answer_key" in meta and answer_key not in ANSWER_KEY_VALUES:
        errors.append(f"`metadata.answer_key` fora da lista ({', '.join(ANSWER_KEY_VALUES)}): {answer_key!r}")
    elif meta.get("status") == MEASURED and answer_key is None:
        errors.append("`metadata.answer_key` (validated | not_validated) é obrigatório com `status: measured`")
    elif meta.get("status") == CALIBRATING and "answer_key" in meta:
        errors.append("`metadata.answer_key` só existe com `status: measured`")
    for field, values in CLOSED_VALUES.items():
        v = meta.get(field)
        if v is None or v == "":
            continue
        if values is None:
            if not isinstance(v, str):
                errors.append(f"`metadata.{field}` deve ser texto: {v!r}")
        elif v not in values:
            errors.append(f"`metadata.{field}` fora da lista ({', '.join(values)}): {v!r}")
    expected_level = meta.get("expected_level")
    if "expected_level" in meta and (isinstance(expected_level, bool) or expected_level not in (1, 2, 3, 4)):
        errors.append(f"`metadata.expected_level` deve ser 1, 2, 3 ou 4: {expected_level!r}")
    steps, rungs = (), ()
    if "guided_steps" in meta and "guided_rungs" in meta:
        steps, rungs, e = _guided(meta)
        errors += e
    body_lf = body.replace("\r\n", "\n")
    if body_lf.count("\n" + CALIBRATION) != 1:
        errors.append(f"o corpo deve ter um `{CALIBRATION}` (o corte do texto citável)")
    elif FAILURE_MODES not in body_lf.split("\n" + CALIBRATION)[0]:
        errors.append(f"os `{FAILURE_MODES}` devem vir antes de `{CALIBRATION}`")
    if errors:
        return None, errors
    title = re.search(r"^# (.+)$", body_lf, re.M)
    return {
        "name": fm["name"], "title": title.group(1).strip() if title else None,
        "description": fm["description"], "file": str(d / vb.BEHAVIOR_FILE),
        "expected_level": expected_level, "dimension": meta["dimension"], "status": meta["status"],
        "answer_key": meta.get("answer_key"), "context": meta["context"], "guided_steps": steps,
        "guided_rungs": rungs,
        "study_pillar": meta["study_pillar"], "evidence_grade": meta["evidence_grade"],
        "evidence_source": meta["evidence_source"], "evidence_type": meta["evidence_type"],
        "log_visibility": meta["log_visibility"], "min_source_level": meta["min_source_level"],
    }, []


def validate(folder: str | Path | None = None) -> list[str]:
    """The catalog's errors, in both validators, one per line (`<behavior>: <erro>`); empty when everything passes. A
    `candidate` draft in the folder is checked by its own rules (`candidate_errors`) and does not count as a
    behavior: a catalog with no judged behavior is an error."""
    root = find_dir(folder)
    errors: list[str] = []
    if not (root / CATALOG_FILE).is_file():
        errors.append(f"{CATALOG_FILE}: falta o arquivo do catálogo")
    judged = _judged_dirs(root)
    if not judged:
        errors.append(f"{root}: nenhum behavior")
    for d in _dirs(root):
        if d in judged:
            errors += [f"{d.name}: {e}" for e in _validate_one(d)[1]]
        else:
            text = (d / vb.BEHAVIOR_FILE).read_text(encoding="utf-8")
            errors += [f"{d.name}: {e}" for e in candidate_errors(text, d.name)]
    headings = {}
    for d in judged:
        comp = _validate_one(d)[0]
        if comp is not None:
            headings[d.name] = comp["title"]
    return errors + _titles_errors(root, [d.name for d in judged], [d.name for d in _dirs(root)], headings)


def _read_titles(root: Path):
    try:
        data = json.loads((root / TITLES_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("schema") != TITLES_SCHEMA \
            or not isinstance(data.get("titles"), dict):
        return None
    return data["titles"]


def _title_ok(entry) -> bool:
    """`{en, pt}`, each one non-empty text, and nothing else."""
    return isinstance(entry, dict) and set(entry) == set(TITLE_LANGUAGES) and all(
        isinstance(entry[k], str) and entry[k].strip() for k in TITLE_LANGUAGES)


def _titles_errors(root: Path, names: list[str], accepted: list[str] | None = None,
                   headings: dict[str, str | None] | None = None) -> list[str]:
    """One title in each language (`en` and `pt`, non-empty text) for each judged behavior, the `en` equal to the
    `# ` heading of its BEHAVIOR.md (`headings`), and none outside `accepted` (the folder's judged behaviors and
    candidates: a candidate may already have its own)."""
    titles = _read_titles(root)
    if titles is None:
        return [f"{TITLES_FILE}: falta o arquivo, ou ele não é `{TITLES_SCHEMA}`"]
    errors = [f"{TITLES_FILE}: falta o título de {n}" for n in names if not _title_ok(titles.get(n))]
    errors += [f"{TITLES_FILE}: o título `en` de {n} não é o `# ` do BEHAVIOR.md"
               for n, heading in sorted((headings or {}).items())
               if _title_ok(titles.get(n)) and titles[n]["en"].strip() != heading]
    outside = set(titles) - set(names if accepted is None else accepted)
    errors += [f"{TITLES_FILE}: {n[:60]} não é um behavior do catálogo" for n in sorted(outside)]
    errors += [f"{TITLES_FILE}: o título de {n[:60]} não é `{{en, pt}}`" for n in sorted(set(titles) - outside)
               if n not in names and not _title_ok(titles[n])]
    return errors


NOT_COVERED_MARKER = "- **Not covered:**"  # only the discovery classifier reads it (3e-r3)


def split_not_covered(body: str) -> tuple[str, str]:
    """The body in two parts: (what the judge sees, the "Not covered" items). The cut is by item, with the rule of
    `discovery.behavior_limits`: the line that starts with the marker and the following continuation lines (two
    spaces in front and some text). P1 of 7a: cutting only the line left the continuation in the judge's text and in
    its version. As there, a blank line does not end the item (P2): it stays, and the continuation after it goes.
    It is the only cutting function: `citable_text` and the two versions go through it."""
    kept, removed, inside = [], [], False
    for line in body.replace("\r\n", "\n").split("\n"):
        if not line.strip():
            kept.append(line)
            continue
        inside = line.startswith(NOT_COVERED_MARKER) or (inside and line.startswith("  "))
        (removed if inside else kept).append(line)
    return "\n".join(kept), "\n".join(removed)


def _hash(texts: list[str]) -> str:
    h = hashlib.sha256()
    for t in texts:
        h.update(t.replace("\r\n", "\n").encode("utf-8") + b"\0")
    return h.hexdigest()[:12]


RULES_SECTION = "## Common rules"  # the only part of CATALOG.md that goes into catalog_version


def catalog_rules(text: str) -> str:
    """The common rules section of `CATALOG.md`, from the heading to the next `## ` (empty if there is none). The rest
    of the file (the tables, with the title and the dimension names, the matrix and the candidates) is documentation."""
    lines, kept, inside = text.replace("\r\n", "\n").split("\n"), [], False
    for line in lines:
        if line.startswith("## "):
            inside = line.strip() == RULES_SECTION
        if inside:
            kept.append(line)
    return "\n".join(kept).strip()


def strip_title(body: str) -> str:
    """The body of `BEHAVIOR.md` without the first `# <title>` line (the title, which is a label and not a rule)."""
    return re.sub(r"^# .*(\n|$)", "", body.replace("\r\n", "\n"), count=1, flags=re.M)


def catalog_version(folder: str | Path | None = None) -> str:
    """12 hexadecimals of the sha256 of what changes the judgment, regardless of line endings (like the conduct catalog
    version, D53): the common rules section of `CATALOG.md` and each `BEHAVIOR.md`, by name, without the title. It is
    the version that triggers judging again (the pair with `judge_version`), and that is why what does not change the
    judgment is left out:
    - the titles (the `# ` of each `BEHAVIOR.md`, the name column in `CATALOG.md` and `titles.json`) and the rest
      of `CATALOG.md` (the product owner's decision, "só as regras", in the phase 7 critique: changing a label must
      not erase the panel's trend or trigger judging everything again);
    - the "Not covered" lines, which only the classifier reads (N2 of 7a on 3e-r3). Changing only them changes
      `discovery_version`, and not this one."""
    root = find_dir(folder)
    cat_file = root / CATALOG_FILE
    texts = [catalog_rules(cat_file.read_text(encoding="utf-8")) if cat_file.is_file() else ""]
    for d in _judged_dirs(root):
        body = split_not_covered((d / vb.BEHAVIOR_FILE).read_text(encoding="utf-8"))[0]
        texts += [d.name, strip_title(body)]
    return _hash(texts)


def discovery_version(folder: str | Path | None = None) -> str:
    """12 hexadecimals of the version of what the discovery classifier reads: `catalog_version` (the intent and the
    "Elsewhere" items are in it) plus each behavior's "Not covered" lines, by name. It changes without redoing the judge."""
    root = find_dir(folder)
    texts = [catalog_version(root)]
    for d in _judged_dirs(root):
        texts += [d.name, split_not_covered((d / vb.BEHAVIOR_FILE).read_text(encoding="utf-8"))[1]]
    return _hash(texts)


def load(folder: str | Path | None = None) -> list[dict]:
    """One dictionary per behavior, in name order. Fails loudly (ValueError) if any does not pass both validators."""
    errors = validate(folder)
    if errors:
        raise ValueError("catálogo de pessoas inválido:\n" + "\n".join(errors))
    root = find_dir(folder)
    version, discovery_ver = catalog_version(root), discovery_version(root)
    titles = _read_titles(root)
    comps = []
    for d in _judged_dirs(root):
        comp, _ = _validate_one(d)
        comp["catalog_version"], comp["discovery_version"] = version, discovery_ver
        del comp["title"]  # the `# ` heading, already checked against the `en` one (`_titles_errors`)
        title = titles[comp["name"]]
        comp["title_pt"], comp["title_en"] = title["pt"].strip(), title["en"].strip()
        comps.append(comp)
    return comps


def _list_text(value) -> str:
    return value if isinstance(value, str) else ",".join(str(n) for n in value)


def behavior_catalog_rows(folder: str | Path | None = None) -> list[dict]:
    """The rows of the `behavior_catalog` table (one per behavior in this catalog version). The lists go as
    comma-separated text (`"3,4,5,6"`, `"all"`, `""` for `none`; D98); `measured_on` is null in this phase."""
    return [{
        "behavior": c["name"], "catalog_version": c["catalog_version"], "title_pt": c["title_pt"],
        "title_en": c["title_en"], "dimension": c["dimension"], "expected_level": c["expected_level"],
        "study_pillar": c["study_pillar"], "origin": "core", "context": c["context"],
        "guided_steps": _list_text(c["guided_steps"]),
        "guided_rungs": _list_text(c["guided_rungs"]),
        "evidence_grade": c["evidence_grade"], "evidence_source": c["evidence_source"],
        "evidence_type": c["evidence_type"],
        "log_visibility": c["log_visibility"], "measurement_status": c["status"], "answer_key": c["answer_key"],
        "measured_on": None,
    } for c in load(folder)]


def dimension_map(folder: str | Path | None = None) -> dict[str, list[str]]:
    """The dimensions dictionary: each of the four with the names of its behaviors, in order."""
    dim_map: dict[str, list[str]] = {d: [] for d in DIMENSIONS}
    for c in load(folder):
        dim_map[c["dimension"]].append(c["name"])
    return dim_map


def is_guided(comp: dict, bep: str, step: int | None, rung: int | None) -> bool:
    """The guided practice mark (D84), by the behavior's closed fields:
    - without a guided stage in the behavior, or in a conversation without the BEP (`bep = "no"`): never;
    - `bep = "unknown"`, or `"yes"` without a stage: always (the safe side);
    - `bep = "yes"` with a stage: the stage in the list and, if the rungs are not `all`, the rung in the list; without
      the rung in that case, always (the safe side).
    `bep` outside `yes | no | unknown` is ValueError: a converter error does not pass as "unknown"."""
    if bep not in BEP_CONTEXTS:
        raise ValueError("context.bep deve ser yes, no ou unknown")
    steps, rungs = comp["guided_steps"], comp["guided_rungs"]
    if not steps or bep == "no":
        return False
    if bep != "yes" or step is None:
        return True
    if step not in steps:
        return False
    if rungs == ALL:
        return True
    return rung is None or rung in rungs


def citable_text(comp: dict) -> str:
    """The behavior's body before `## Calibration`, without the "Not covered" items: the only text the clause of a
    `false` comes from. The "Not covered" belongs to the classifier and sits at the end of the Limits, so the
    `limits:<n>` indices do not change."""
    _, body = vb.read_spec(Path(comp["file"]).parent)
    return split_not_covered(body.replace("\r\n", "\n").split("\n" + CALIBRATION)[0])[0]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Lê e valida o catálogo de behaviors de pessoas.")
    ap.add_argument("--catalog", help="a pasta do catálogo (sem ela, a vizinha ou a do plugin)")
    a = ap.parse_args(argv)
    try:
        root = find_dir(a.catalog)
    except FileNotFoundError as e:
        print(e)
        return 1
    errors = validate(root)
    if errors:
        print("\n".join(errors))
        return 1
    for c in load(root):
        mark = f", gabarito {c['answer_key']}" if c["answer_key"] else ""
        print(f"{c['name']}: ok ({c['dimension']}, nível {c['expected_level']}, {c['status']}{mark})")
    print(f"versão do catálogo: {catalog_version(root)}; da descoberta: {discovery_version(root)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
