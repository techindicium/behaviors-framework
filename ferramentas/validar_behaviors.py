"""Validação estrutural de specs Agent Behavior (equivalente ao `agentbehavior validate`).

A CLI oficial (referencias/agentbehavior/packages/agentbehavior) depende do pacote npm `yaml` e de
compilação TypeScript; sem rede, não dá para instalá-la. Este validador reproduz a camada estrutural da
especificação (docs/specification.mdx, "Structural validity") com os mesmos códigos de diagnóstico de
`packages/agentbehavior/src/index.ts`:

  behavior-directory-location-invalid, behavior-file-missing, frontmatter-missing, frontmatter-unclosed,
  frontmatter-parse-error, frontmatter-not-mapping, name-required, name-too-long, name-invalid,
  name-directory-mismatch, description-required, description-too-long, metadata-invalid

O leitor de YAML cobre o subconjunto usado aqui: chaves de primeiro nível `chave: valor` (com ou sem
aspas) e um mapeamento aninhado de um nível (`metadata:` seguido de linhas recuadas `chave: valor`).
Qualquer outra forma vira `frontmatter-parse-error`, para não aceitar o que não sabe ler.

Uso:  python -I ferramentas/validar_behaviors.py <pasta .agents/behaviors ou de um behavior> [...]
Sai com 1 se houver diagnóstico.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

MAX_NAME_LENGTH = 64
MAX_DESCRIPTION_LENGTH = 1024
NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
BEHAVIOR_FILE = "BEHAVIOR.md"


def _escalar(v: str):
    v = v.strip()
    if v == "":
        return None
    if (v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'")):
        return v[1:-1]
    if v in ("{}",):
        return {}
    if v.startswith(("[", "{", "|", ">", "&", "*", "!")):
        raise ValueError(f"forma de YAML não suportada por este validador: {v[:20]}")
    return v


def ler_yaml(texto: str) -> dict:
    dados: dict = {}
    atual = None
    for n, linha in enumerate(texto.splitlines(), 1):
        if not linha.strip() or linha.lstrip().startswith("#"):
            continue
        if linha.startswith((" ", "\t")):
            if atual is None or not isinstance(dados.get(atual), dict):
                raise ValueError(f"linha {n}: recuo fora de um mapeamento")
            m = re.match(r"^\s+([A-Za-z0-9_-]+):\s*(.*)$", linha)
            if not m:
                raise ValueError(f"linha {n}: esperado 'chave: valor'")
            dados[atual][m.group(1)] = _escalar(m.group(2))
            continue
        m = re.match(r"^([A-Za-z0-9_-]+):(?:\s+(.*))?$", linha)
        if not m:
            raise ValueError(f"linha {n}: esperado 'chave: valor'")
        chave, valor = m.group(1), (m.group(2) or "")
        if chave in dados:
            raise ValueError(f"linha {n}: chave repetida '{chave}'")
        if valor.strip() == "":
            dados[chave] = {}
            atual = chave
        else:
            dados[chave] = _escalar(valor)
            atual = None
    return dados


def validar_diretorio(diretorio: Path) -> list[tuple[str, str]]:
    d = diretorio.resolve()
    diag: list[tuple[str, str]] = []
    if d.parent.name != "behaviors" or d.parent.parent.name != ".agents":
        diag.append(("behavior-directory-location-invalid", "Behavior specs must live under .agents/behaviors/<name>/."))
    arq = d / BEHAVIOR_FILE
    nomes = [p.name for p in d.iterdir()] if d.is_dir() else []
    if BEHAVIOR_FILE not in nomes:
        variante = next((n for n in nomes if n.lower() == BEHAVIOR_FILE.lower()), None)
        diag.append(("behavior-file-missing", f"found case variant {variante}" if variante else f"must contain {BEHAVIOR_FILE}"))
        return diag
    texto = arq.read_text(encoding="utf-8")
    if not re.match(r"^---[ \t]*(?:\r?\n|$)", texto):
        return diag + [("frontmatter-missing", "BEHAVIOR.md must start with YAML frontmatter delimited by ---.")]
    m = re.match(r"^---[ \t]*\r?\n(.*?)^---[ \t]*(?:\r?\n|$)", texto, re.S | re.M)
    if not m:
        return diag + [("frontmatter-unclosed", "Frontmatter must be closed with ---.")]
    try:
        dados = ler_yaml(m.group(1))
    except ValueError as e:
        return diag + [("frontmatter-parse-error", str(e))]
    if not isinstance(dados, dict) or not dados:
        return diag + [("frontmatter-not-mapping", "Frontmatter must be a YAML mapping.")]

    nome, desc, meta = dados.get("name"), dados.get("description"), dados.get("metadata")
    if not isinstance(nome, str) or not nome.strip():
        diag.append(("name-required", "Frontmatter field `name` is required and must be a non-empty string."))
    else:
        if len(nome) > MAX_NAME_LENGTH:
            diag.append(("name-too-long", f"`name` must be at most {MAX_NAME_LENGTH} characters."))
        if not NAME_PATTERN.match(nome):
            diag.append(("name-invalid", "`name` must use lowercase letters, numbers, and hyphens only."))
        if nome != d.name:
            diag.append(("name-directory-mismatch", f"`name` ({nome}) must match the directory name ({d.name})."))
    if not isinstance(desc, str) or not desc.strip():
        diag.append(("description-required", "Frontmatter field `description` is required and must be a non-empty string."))
    elif len(desc) > MAX_DESCRIPTION_LENGTH:
        diag.append(("description-too-long", f"`description` must be at most {MAX_DESCRIPTION_LENGTH} characters."))
    if meta is not None and not isinstance(meta, dict):
        diag.append(("metadata-invalid", "Frontmatter field `metadata` must be a mapping/object when present."))
    return diag


def ler_spec(diretorio: Path) -> tuple[dict, str]:
    """Frontmatter e corpo de uma spec válida (usado pelos testes e, no M08, pelo juiz)."""
    texto = (diretorio / BEHAVIOR_FILE).read_text(encoding="utf-8")
    m = re.match(r"^---[ \t]*\r?\n(.*?)^---[ \t]*\r?\n(.*)$", texto, re.S | re.M)
    return ler_yaml(m.group(1)), m.group(2)


def specs(raiz: Path) -> list[Path]:
    if (raiz / BEHAVIOR_FILE).exists() or raiz.parent.name == "behaviors":
        return [raiz]
    return sorted(p for p in raiz.iterdir() if p.is_dir())


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    codigo = 0
    for alvo in argv:
        for d in specs(Path(alvo)):
            diag = validar_diretorio(d)
            print(f"{d.name}: {'ok' if not diag else ''}")
            for c, msg in diag:
                print(f"  {c}: {msg}")
            codigo |= bool(diag)
    return codigo


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
