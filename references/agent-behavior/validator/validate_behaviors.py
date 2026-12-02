"""Structural validation of Agent Behavior specs (equivalent to `agentbehavior validate`).

The official CLI (`packages/agentbehavior` in the agentbehavior repository) depends on the npm package `yaml` and on
a TypeScript build; without a network it cannot be installed. This validator reproduces the structural layer of the
specification (docs/specification.mdx, "Structural validity") with the same diagnostic codes as
`packages/agentbehavior/src/index.ts`:

  behavior-directory-location-invalid, behavior-file-missing, frontmatter-missing, frontmatter-unclosed,
  frontmatter-parse-error, frontmatter-not-mapping, name-required, name-too-long, name-invalid,
  name-directory-mismatch, description-required, description-too-long, metadata-invalid,
  behaviors-directory-missing

Two more from behaviors-framework, outside the specification: layer-invalid (`metadata.layer` outside the format
`principle`, `flow` or `section=layer, ...`) and variations-outside-draft (the `## Variations found` section outside
candidate mode).

**Candidate mode** (`--candidate`; `validate_text(..., candidate=True)`), from behaviors-framework: the draft that the
blind discovery returns, with `metadata.status: candidate`, outside `.agents/behaviors/`. It accepts `TO_CONFIRM` in the
fields the observer cannot fill in and enforces the catalog skeleton, with eight more codes: candidate-state-required,
candidate-section-missing, candidate-section-order, candidate-decision-incomplete,
candidate-failure-mode-without-proof, candidate-limits-empty, candidate-key-unknown (a top-level key other than
`name`, `description` and `metadata`) and candidate-heading-unknown (a heading outside the title and the skeleton).

The YAML reader covers the subset used here: top-level `key: value` keys (with or without quotes) and a nested
mapping one level deep (`metadata:` followed by indented `key: value` lines). Any other form becomes
`frontmatter-parse-error`, so that nothing it cannot read is accepted.

As in the reference YAML:
  - an unquoted `true`, `false`, `null`, `~` or number is not text (`name: 123` gives `name-required`);
  - ` #` in an unquoted value starts a comment (`name: x-y # id` counts as `x-y`), and so it does after a
    quoted value (`name: "x-y" # id` counts as `x-y`);
  - `key:` with no children is null (an empty `metadata:` gives `metadata-invalid`);
  - a missing folder gives `behaviors-directory-missing`.

Known differences from the reference, all in forms the catalog's BEHAVIOR.md files do not use:
  - multiline scalars (`|`, `>`), lists, anchors and tags are refused (`frontmatter-parse-error`);
  - indentation with a tab is accepted (YAML refuses it);
  - an empty frontmatter (`---` followed by `---`) gives `frontmatter-not-mapping` (the reference gives
    `frontmatter-unclosed`);
  - loose files in `.agents/behaviors/` do not raise the `behavior-entry-not-directory` warning;
  - called with a folder that is neither `.agents/behaviors` nor a behavior, it validates each subfolder.

Usage (from the repository root):
  python -I references/agent-behavior/validator/validate_behaviors.py <.agents/behaviors folder or a behavior's> [...]
Exits with 1 if there is any diagnostic. The people judge uses this validator through `judge_common.py`.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

MAX_NAME_LENGTH = 64
MAX_DESCRIPTION_LENGTH = 1024
NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
BEHAVIOR_FILE = "BEHAVIOR.md"
FRONTMATTER = re.compile(r"^---[ \t]*\r?\n(.*?)^---[ \t]*(?:\r?\n|$)(.*)$", re.S | re.M)


NON_TEXT = {"true": True, "false": False, "null": None, "~": None}
NUMBER = re.compile(r"^[-+]?(\d+(\.\d*)?|\.\d+)([eE][-+]?\d+)?$")


def _strip_comment(v: str) -> str:
    return re.split(r"(?:^|\s)#", v, maxsplit=1)[0].strip()


def _scalar(v: str):
    v = v.strip()
    if v[:1] in ("\"", "'"):
        m = re.match(r"""^(["'])(.*?)\1\s*(?:#.*)?$""", v)
        if m:  # quoted value, with or without a comment after it
            return m.group(2)
    v = _strip_comment(v)
    if v == "":
        return None
    if v in ("{}",):
        return {}
    if v.startswith(("[", "{", "|", ">", "&", "*", "!")):
        raise ValueError(f"YAML form not supported by this validator: {v[:20]}")
    if v.lower() in NON_TEXT:
        return NON_TEXT[v.lower()]
    if NUMBER.match(v):
        return float(v) if any(c in v for c in ".eE") else int(v)
    return v


def read_yaml(text: str) -> dict:
    data: dict = {}
    opened: set[str] = set()
    current = None
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith((" ", "\t")):
            if current is None or not isinstance(data.get(current), dict):
                raise ValueError(f"line {n}: indentation outside a mapping")
            m = re.match(r"^\s+([A-Za-z0-9_-]+):\s*(.*)$", line)
            if not m:
                raise ValueError(f"line {n}: expected 'key: value'")
            data[current][m.group(1)] = _scalar(m.group(2))
            continue
        m = re.match(r"^([A-Za-z0-9_-]+):(?:\s+(.*))?$", line)
        if not m:
            raise ValueError(f"line {n}: expected 'key: value'")
        key, value = m.group(1), (m.group(2) or "")
        if key in data:
            raise ValueError(f"line {n}: repeated key '{key}'")
        if _strip_comment(value) == "":
            data[key] = {}
            opened.add(key)
            current = key
        else:
            data[key] = _scalar(value)
            current = None
    for key in opened:  # `key:` with no children is null, as in YAML
        if data[key] == {}:
            data[key] = None
    return data


def validate_directory(directory: Path, candidate: bool = False) -> list[tuple[str, str]]:
    """The diagnostics of a behavior folder. With `candidate` (the discovery draft, outside the catalog), the folder's
    location is not checked and the candidate mode rules apply (`validate_text`)."""
    d = directory.resolve()
    diag: list[tuple[str, str]] = []
    if not candidate and (d.parent.name != "behaviors" or d.parent.parent.name != ".agents"):
        diag.append(("behavior-directory-location-invalid", "Behavior specs must live under .agents/behaviors/<name>/."))
    path = d / BEHAVIOR_FILE
    names = [p.name for p in d.iterdir()] if d.is_dir() else []
    if BEHAVIOR_FILE not in names:
        variant = next((n for n in names if n.lower() == BEHAVIOR_FILE.lower()), None)
        diag.append(("behavior-file-missing", f"found case variant {variant}" if variant else f"must contain {BEHAVIOR_FILE}"))
        return diag
    return diag + validate_text(path.read_text(encoding="utf-8"), d.name, candidate)


# Candidate mode (behaviors-framework phase 5, decision 7): the draft that the blind discovery returns, in the catalog
# skeleton, with `metadata.status: candidate`. The fields the observer cannot fill in stay open, with `TO_CONFIRM` (in
# the metadata or in the body); the `build-behavior` skill completes them. The skeleton is enforced: the sections in
# order, the three lines of what decides it in the log, each failure mode with its proof and at least one limit.
OPEN_MARK = "TO_CONFIRM"
CANDIDATE_STATUS = "candidate"
SKELETON_SECTIONS = ("**Intent:**", "**Evidence:**", "**Decision:**", "**Failure modes:**", "## Limits",
                     "## Calibration")
LOG_DECISION_LINES = ("- **yes (`true`):**", "- **no (`false`):**", "- **`na`:**")
PROOF = "Proof:"
# Phase 5 review: the candidate carries no text outside the skeleton. At the top of the frontmatter, only these keys; in
# the body, only the title (`# `, one, before the sections), the skeleton headings and, after `## Calibration`, the
# catalog's and the variations one that the discovery writes. No other heading (`#` to `######`), so that no text
# escapes the discovery's checks by sitting in a label
CANDIDATE_KEYS = ("name", "description", "metadata")
SECTIONS_AFTER_CALIBRATION = ("## Link to the study", "## Entry filters", "## Design notes",
                              "## Variations found")
# the section that the discovery writes and only the draft may have: outside candidate mode, it is refused
DRAFT_ONLY_SECTION = "## Variations found"
HEADING = re.compile(r"(?m)^[ ]{0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*$")


def known_headings() -> tuple[str, ...]:
    """The headings the candidate may have besides the title: the skeleton's and those after `## Calibration`."""
    return tuple(s for s in SKELETON_SECTIONS if s.startswith("#")) + SECTIONS_AFTER_CALIBRATION


def is_open(value) -> bool:
    """The value the draft left for later: `TO_CONFIRM` (or empty)."""
    return value is None or (isinstance(value, str) and value.strip() in ("", OPEN_MARK))


def list_items(block: str) -> list[str]:
    """The `- ` items of a block, with the (indented) continuation lines joined."""
    items: list[str] = []
    for line in block.split("\n"):
        if line.startswith("- "):
            items.append(line[2:].strip())
        elif items and line.startswith("  ") and line.strip():
            items[-1] += " " + line.strip()
    return items


def _heading_diagnostics(body: str, start: int, calibration: int) -> list[tuple[str, str]]:
    """The headings outside the skeleton: the title (`# `, with text) only once and before the sections; the known ones
    (`known_headings`) and, those that come after `## Calibration`, only after it. The text of an unknown heading does
    not come back in the message."""
    diag: list[tuple[str, str]] = []
    title_seen = False
    for m in HEADING.finditer(body):
        level, text = len(m.group(1)), (m.group(2) or "").strip()
        if level == 1 and text and not title_seen and m.start() < start:
            title_seen = True
            continue
        heading = f"{m.group(1)} {text}"
        if heading in known_headings() and (heading not in SECTIONS_AFTER_CALIBRATION
                                                     or m.start() > calibration):
            continue
        line = body.count("\n", 0, m.start()) + 1
        diag.append(("candidate-heading-unknown", f"Body line {line}: a draft has only the title (`# `, once, before "
                                                  "the sections) and the skeleton headings."))
    return diag


def candidate_diagnostics(meta, body: str) -> list[tuple[str, str]]:
    """The candidate mode rules on the `metadata` and the body (the frontmatter has already passed the structure)."""
    diag: list[tuple[str, str]] = []
    if not isinstance(meta, dict) or meta.get("status") != CANDIDATE_STATUS:
        diag.append(("candidate-state-required", "A draft must declare `metadata.status: candidate`."))
    body = body.replace("\r\n", "\n")
    positions = []
    for section in SKELETON_SECTIONS:
        found = re.search(r"(?m)^" + re.escape(section) + (r"[ \t]*$" if section.startswith("##") else ""), body)
        if not found:
            diag.append(("candidate-section-missing", f"The draft must have the `{section}` section."))
        positions.append(found.start() if found else None)
    seen = [p for p in positions if p is not None]
    if seen != sorted(seen):
        diag.append(("candidate-section-order", "Sections must follow the catalog skeleton: "
                                                + ", ".join(SKELETON_SECTIONS) + "."))
    diag += _heading_diagnostics(body, seen[0] if seen else len(body),
                                         positions[-1] if positions[-1] is not None else len(body))
    if diag:
        return diag
    intent, evidence, decision, modes, limits, _ = (
        body[positions[i]:positions[i + 1]] if i + 1 < len(positions) else body[positions[i]:]
        for i in range(len(positions)))
    for line in LOG_DECISION_LINES:
        if not re.search(r"(?m)^" + re.escape(line), decision):
            diag.append(("candidate-decision-incomplete", f"`**Decision:**` must say what decides it in the log: `{line}`."))
    failures = list_items(modes)
    if not failures:
        diag.append(("candidate-failure-mode-without-proof", "`**Failure modes:**` needs at least one item."))
    for i, f in enumerate(failures, 1):
        if PROOF not in f:
            diag.append(("candidate-failure-mode-without-proof", f"Failure mode {i} must end with `{PROOF} ...`."))
    if not list_items(limits):
        diag.append(("candidate-limits-empty", "`## Limits` needs at least one item (an `Out of scope` will do)."))
    return diag


def validate_text(text: str, folder_name: str | None = None, candidate: bool = False) -> list[tuple[str, str]]:
    """The diagnostics of a BEHAVIOR.md text. `folder_name`, when given, must be the `name`. With `candidate`, the
    `TO_CONFIRM` values in the metadata pass, and the skeleton rules apply (`candidate_diagnostics`)."""
    diag: list[tuple[str, str]] = []
    if not re.match(r"^---[ \t]*(?:\r?\n|$)", text):
        return diag + [("frontmatter-missing", "BEHAVIOR.md must start with YAML frontmatter delimited by ---.")]
    m = FRONTMATTER.match(text)
    if not m:
        return diag + [("frontmatter-unclosed", "Frontmatter must be closed with ---.")]
    try:
        data = read_yaml(m.group(1))
    except ValueError as e:
        return diag + [("frontmatter-parse-error", str(e))]
    if not isinstance(data, dict) or not data:
        return diag + [("frontmatter-not-mapping", "Frontmatter must be a YAML mapping.")]

    name, desc, meta = data.get("name"), data.get("description"), data.get("metadata")
    if not isinstance(name, str) or not name.strip():
        diag.append(("name-required", "Frontmatter field `name` is required and must be a non-empty string."))
    else:
        if len(name) > MAX_NAME_LENGTH:
            diag.append(("name-too-long", f"`name` must be at most {MAX_NAME_LENGTH} characters."))
        if not NAME_PATTERN.match(name):
            diag.append(("name-invalid", "`name` must use lowercase letters, numbers, and hyphens only."))
        if folder_name is not None and name != folder_name:
            diag.append(("name-directory-mismatch", f"`name` ({name}) must match the directory name ({folder_name})."))
    if not isinstance(desc, str) or not desc.strip():
        diag.append(("description-required", "Frontmatter field `description` is required and must be a non-empty string."))
    elif len(desc) > MAX_DESCRIPTION_LENGTH:
        diag.append(("description-too-long", f"`description` must be at most {MAX_DESCRIPTION_LENGTH} characters."))
    if "metadata" in data and not isinstance(meta, dict):  # present and null is invalid too (index.ts)
        diag.append(("metadata-invalid", "Frontmatter field `metadata` must be a mapping/object when present."))
    elif isinstance(meta, dict):
        # outside the specification: `metadata.layer`, wherever it appears, must be in the format
        if "layer" in meta and not (candidate and is_open(meta["layer"])):
            try:
                read_layer(meta["layer"])
            except ValueError as e:
                diag.append(("layer-invalid", str(e)))
    if not candidate and re.search(r"(?m)^[ ]{0,3}" + re.escape(DRAFT_ONLY_SECTION) + r"[ \t]*$", m.group(2)):
        # phase 7 review: the variations are paraphrases of real conversations; the promoted behavior does not carry them
        diag.append(("variations-outside-draft", f"`{DRAFT_ONLY_SECTION}` belongs only to a discovery draft "
                                                 "(`--candidate`); remove it before the behavior enters the catalog."))
    if candidate:
        outside = set(data) - set(CANDIDATE_KEYS)
        if outside:  # the unknown key does not come back in the message: it may carry data
            diag.append(("candidate-key-unknown", f"{len(outside)} top-level key(s) outside the draft's: "
                                                  + ", ".join(CANDIDATE_KEYS) + "."))
        diag += candidate_diagnostics(meta, m.group(2))
    return diag


LAYERS = ("principle", "flow")


def read_layer(value) -> dict[str, str]:
    """`metadata.layer`: `principle`, `flow` or, in a spec with sections, `section=layer, ...`. Returns
    {section: layer}; without sections, the key is "" (the whole behavior)."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("`metadata.layer` must be a non-empty string.")
    parts = [p.strip() for p in value.split(",")]
    if len(parts) == 1 and "=" not in parts[0]:
        if parts[0] not in LAYERS:
            raise ValueError(f"`metadata.layer` must be one of {', '.join(LAYERS)}: {parts[0]}")
        return {"": parts[0]}
    layers: dict[str, str] = {}
    for p in parts:
        m = re.fullmatch(r"([a-z][a-z0-9-]*)=([a-z]+)", p)
        if not m or m.group(2) not in LAYERS or m.group(1) in layers:
            raise ValueError(f"`metadata.layer` with sections must be `section=principle|flow, ...`: {p}")
        layers[m.group(1)] = m.group(2)
    return layers


def read_spec(directory: Path) -> tuple[dict, str]:
    """Frontmatter and body of a valid spec (used by the tests and, in M08, by the judge).

    Uses the same expression as the validator: a file that ends in `---` with no final line break is valid.
    A missing or unclosed frontmatter raises ValueError."""
    text = (directory / BEHAVIOR_FILE).read_text(encoding="utf-8")
    m = FRONTMATTER.match(text)
    if not m:
        raise ValueError(f"invalid frontmatter in {directory / BEHAVIOR_FILE}")
    return read_yaml(m.group(1)), m.group(2)


def specs(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    if (root / BEHAVIOR_FILE).exists() or root.parent.name == "behaviors":
        return [root]
    return sorted(p for p in root.iterdir() if p.is_dir())


def main(argv: list[str]) -> int:
    candidate = "--candidate" in argv
    argv = [a for a in argv if a != "--candidate"]
    if not argv:
        print(__doc__)
        return 2
    exit_code = 0
    for target in argv:
        if not Path(target).is_dir():
            print(f"{target}:\n  behaviors-directory-missing: Behavior directory not found.")
            exit_code = 1
            continue
        for d in specs(Path(target)):
            diag = validate_directory(d, candidate)
            print(f"{d.name}: {'ok' if not diag else ''}")
            for c, msg in diag:
                print(f"  {c}: {msg}")
            exit_code |= bool(diag)
    return exit_code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
