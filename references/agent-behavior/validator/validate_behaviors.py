"""Validação estrutural de specs Agent Behavior (equivalente ao `agentbehavior validate`).

A CLI oficial (referencias/agentbehavior/packages/agentbehavior) depende do pacote npm `yaml` e de
compilação TypeScript; sem rede, não dá para instalá-la. Este validador reproduz a camada estrutural da
especificação (docs/specification.mdx, "Structural validity") com os mesmos códigos de diagnóstico de
`packages/agentbehavior/src/index.ts`:

  behavior-directory-location-invalid, behavior-file-missing, frontmatter-missing, frontmatter-unclosed,
  frontmatter-parse-error, frontmatter-not-mapping, name-required, name-too-long, name-invalid,
  name-directory-mismatch, description-required, description-too-long, metadata-invalid,
  behaviors-directory-missing

Mais três do BEP, fora da especificação: layer-required (`metadata.layer` ausente num spec com
`metadata.catalog: bep-v1`) e layer-invalid (`metadata.layer` fora do formato `principle`, `flow` ou
`secao=camada, ...`), do M19; rungs-invalid (`metadata.untriggered_rungs` fora de `1`, `2`, `4`), do M22. E um do
behaviors-framework: variations-outside-draft (a seção `## Variations found` fora do modo candidato).

O **modo candidato** (`--candidate`; `validate_text(..., candidate=True)`), do behaviors-framework: o rascunho que a
descoberta cega devolve, com `metadata.status: candidate`, fora de `.agents/behaviors/`. Aceita `TO_CONFIRM` nos campos
que o observador não sabe preencher e cobra o esqueleto do catálogo, com mais oito códigos: candidate-state-required,
candidate-section-missing, candidate-section-order, candidate-decision-incomplete,
candidate-failure-mode-without-proof, candidate-limits-empty, candidate-key-unknown (chave de topo fora de `name`,
`description` e `metadata`) e candidate-heading-unknown (cabeçalho fora do título e do esqueleto).

O leitor de YAML cobre o subconjunto usado aqui: chaves de primeiro nível `chave: valor` (com ou sem
aspas) e um mapeamento aninhado de um nível (`metadata:` seguido de linhas recuadas `chave: valor`).
Qualquer outra forma vira `frontmatter-parse-error`, para não aceitar o que não sabe ler.

Como no YAML da referência:
  - valor sem aspas `true`, `false`, `null`, `~` ou número não é texto (`name: 123` dá `name-required`);
  - ` #` num valor sem aspas começa um comentário (`name: x-y # id` vale como `x-y`), e depois de um
    valor entre aspas também (`name: "x-y" # id` vale como `x-y`);
  - `chave:` sem filhos é nulo (`metadata:` vazio dá `metadata-invalid`);
  - pasta inexistente dá `behaviors-directory-missing`.

Divergências conhecidas da referência, todas em formas que os BEHAVIOR.md do BEP não usam:
  - escalares multilinha (`|`, `>`), listas, âncoras e tags são recusados (`frontmatter-parse-error`);
  - recuo com tab é aceito (o YAML recusa);
  - frontmatter vazio (`---` seguido de `---`) dá `frontmatter-not-mapping` (a referência dá
    `frontmatter-unclosed`);
  - arquivos soltos em `.agents/behaviors/` não geram o aviso `behavior-entry-not-directory`;
  - chamado com uma pasta que não é `.agents/behaviors` nem um behavior, valida cada subpasta.

Uso (a partir da pasta do plugin):
  python -I skills/revisar-conduta/scripts/validar_behaviors.py <pasta .agents/behaviors ou de um behavior> [...]
No repositório da V1, `python -I ferramentas/validar_behaviors.py` é um atalho para este arquivo.
Sai com 1 se houver diagnóstico. O juiz (juiz.py) usa este validador para os comportamentos da Instalação.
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
        if m:  # valor entre aspas, com ou sem comentário depois
            return m.group(2)
    v = _strip_comment(v)
    if v == "":
        return None
    if v in ("{}",):
        return {}
    if v.startswith(("[", "{", "|", ">", "&", "*", "!")):
        raise ValueError(f"forma de YAML não suportada por este validador: {v[:20]}")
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
                raise ValueError(f"linha {n}: recuo fora de um mapeamento")
            m = re.match(r"^\s+([A-Za-z0-9_-]+):\s*(.*)$", line)
            if not m:
                raise ValueError(f"linha {n}: esperado 'chave: valor'")
            data[current][m.group(1)] = _scalar(m.group(2))
            continue
        m = re.match(r"^([A-Za-z0-9_-]+):(?:\s+(.*))?$", line)
        if not m:
            raise ValueError(f"linha {n}: esperado 'chave: valor'")
        key, value = m.group(1), (m.group(2) or "")
        if key in data:
            raise ValueError(f"linha {n}: chave repetida '{key}'")
        if _strip_comment(value) == "":
            data[key] = {}
            opened.add(key)
            current = key
        else:
            data[key] = _scalar(value)
            current = None
    for key in opened:  # `chave:` sem filhos é nulo, como no YAML
        if data[key] == {}:
            data[key] = None
    return data


def validate_directory(directory: Path, candidate: bool = False) -> list[tuple[str, str]]:
    """Os diagnósticos de uma pasta de behavior. Com `candidate` (o rascunho da descoberta, fora do catálogo), o lugar
    da pasta não é cobrado e valem as regras do modo candidato (`validate_text`)."""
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


# O modo candidato (fase 5 do behaviors-framework, decisão 7): o rascunho que a descoberta cega devolve, no esqueleto
# do catálogo, com `metadata.status: candidate`. Os campos que o observador não sabe preencher ficam em aberto, com
# `TO_CONFIRM` (no metadata ou no corpo); a skill `build-behavior` os completa. O esqueleto é cobrado: as seções na
# ordem, as três linhas do que decide no log, cada modo de falha com a prova e ao menos um limite.
OPEN_MARK = "TO_CONFIRM"
CANDIDATE_STATUS = "candidate"
SKELETON_SECTIONS = ("**Intent:**", "**Evidence:**", "**Decision:**", "**Failure modes:**", "## Limits",
                     "## Calibration")
LOG_DECISION_LINES = ("- **yes (`true`):**", "- **no (`false`):**", "- **`na`:**")
PROOF = "Proof:"
# Crítica da fase 5: o candidato não traz texto fora do esqueleto. No topo do frontmatter, só estas chaves; no corpo,
# só o título (`# `, um, antes das seções), os cabeçalhos do esqueleto e, depois da `## Calibration`, os do catálogo e
# o das variações que a descoberta escreve. Nenhum outro cabeçalho (`#` a `######`), para nenhum texto escapar das
# conferências da descoberta por estar num rótulo
CANDIDATE_KEYS = ("name", "description", "metadata")
SECTIONS_AFTER_CALIBRATION = ("## Link to the study", "## Entry filters", "## Design notes",
                              "## Variations found")
# a seção que a descoberta escreve e só o rascunho pode ter: fora do modo candidato, é recusada
DRAFT_ONLY_SECTION = "## Variations found"
HEADING = re.compile(r"(?m)^[ ]{0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*$")


def known_headings() -> tuple[str, ...]:
    """Os cabeçalhos que o candidato pode ter, além do título: os do esqueleto e os de depois da `## Calibration`."""
    return tuple(s for s in SKELETON_SECTIONS if s.startswith("#")) + SECTIONS_AFTER_CALIBRATION


def is_open(value) -> bool:
    """O valor que o rascunho deixou para depois: `TO_CONFIRM` (ou vazio)."""
    return value is None or (isinstance(value, str) and value.strip() in ("", OPEN_MARK))


def list_items(block: str) -> list[str]:
    """Os itens `- ` de um bloco, com as linhas de continuação (recuadas) juntas."""
    items: list[str] = []
    for line in block.split("\n"):
        if line.startswith("- "):
            items.append(line[2:].strip())
        elif items and line.startswith("  ") and line.strip():
            items[-1] += " " + line.strip()
    return items


def _heading_diagnostics(body: str, start: int, calibration: int) -> list[tuple[str, str]]:
    """Os cabeçalhos fora do esqueleto: o título (`# `, com texto) só uma vez e antes das seções; os conhecidos
    (`cabecalhos_conhecidos`) e, os de depois da `## Calibration`, só depois dela. O texto do cabeçalho desconhecido não
    volta na mensagem."""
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
    """As regras do modo candidato sobre o `metadata` e o corpo (o frontmatter já passou na estrutura)."""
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
    """Os diagnósticos do texto de um BEHAVIOR.md. `folder_name`, quando dado, tem de ser o `name`. Com `candidate`,
    os valores `TO_CONFIRM` do metadata passam, e valem as regras do esqueleto (`candidate_diagnostics`)."""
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
    if "metadata" in data and not isinstance(meta, dict):  # presente e nulo também é inválido (index.ts)
        diag.append(("metadata-invalid", "Frontmatter field `metadata` must be a mapping/object when present."))
    elif isinstance(meta, dict):
        # Extensão do BEP (M19), fora da especificação: `metadata.layer` é obrigatória no catálogo do BEP e, onde
        # aparecer, precisa estar no formato. Os comportamentos da Instalação podem não ter o campo.
        if "layer" in meta and not (candidate and is_open(meta["layer"])):
            try:
                read_layer(meta["layer"])
            except ValueError as e:
                diag.append(("layer-invalid", str(e)))
        elif "layer" not in meta and meta.get("catalog") == "bep-v1":
            diag.append(("layer-required", "`metadata.layer` (principle | flow | section=layer, ...) is required in "
                                           "the BEP catalog."))
        if "untriggered_rungs" in meta and not (candidate and is_open(meta["untriggered_rungs"])):
            try:
                read_rungs(meta["untriggered_rungs"])
            except ValueError as e:
                diag.append(("rungs-invalid", str(e)))
    if not candidate and re.search(r"(?m)^[ ]{0,3}" + re.escape(DRAFT_ONLY_SECTION) + r"[ \t]*$", m.group(2)):
        # crítica da fase 7: as variações são paráfrases de conversas reais; o behavior promovido não as leva
        diag.append(("variations-outside-draft", f"`{DRAFT_ONLY_SECTION}` belongs only to a discovery draft "
                                                 "(`--candidate`); remove it before the behavior enters the catalog."))
    if candidate:
        outside = set(data) - set(CANDIDATE_KEYS)
        if outside:  # a chave desconhecida não volta na mensagem: pode trazer um dado
            diag.append(("candidate-key-unknown", f"{len(outside)} top-level key(s) outside the draft's: "
                                                  + ", ".join(CANDIDATE_KEYS) + "."))
        diag += candidate_diagnostics(meta, m.group(2))
    return diag


LAYERS = ("principle", "flow")
# M22: degraus em que o código pode dar `na` sem modelo (juiz leve). Só os sem time (1, 2 e 4, conducao.md §12).
LIGHT_RUNGS = (1, 2, 4)


def read_rungs(value) -> list[int]:
    """`metadata.untriggered_rungs` (M22): `1` ou `1, 2, 4`. Só degraus sem time; outro valor é inválido."""
    parts = [str(value).strip()] if isinstance(value, int) and not isinstance(value, bool) else \
        [p.strip() for p in value.split(",")] if isinstance(value, str) and value.strip() else None
    if not parts or not all(p.isdigit() and int(p) in LIGHT_RUNGS for p in parts) or len(set(parts)) != len(parts):
        raise ValueError(f"`metadata.untriggered_rungs` must list distinct steps among "
                         f"{', '.join(map(str, LIGHT_RUNGS))}: {value!r}")
    return sorted(int(p) for p in parts)


def read_layer(value) -> dict[str, str]:
    """`metadata.layer` (M19): `principle`, `flow` ou, num spec com seções, `secao=camada, ...`. Devolve
    {secao: camada}; sem seções, a chave é "" (o behavior inteiro)."""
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
    """Frontmatter e corpo de uma spec válida (usado pelos testes e, no M08, pelo juiz).

    Usa a mesma expressão do validador: um arquivo que termina em `---` sem quebra final é válido.
    Frontmatter ausente ou sem fechamento levanta ValueError."""
    text = (directory / BEHAVIOR_FILE).read_text(encoding="utf-8")
    m = FRONTMATTER.match(text)
    if not m:
        raise ValueError(f"frontmatter inválido em {directory / BEHAVIOR_FILE}")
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
