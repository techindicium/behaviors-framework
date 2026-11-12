"""Validação estrutural de specs Agent Behavior (equivalente ao `agentbehavior validate`).

A CLI oficial (referencias/agentbehavior/packages/agentbehavior) depende do pacote npm `yaml` e de
compilação TypeScript; sem rede, não dá para instalá-la. Este validador reproduz a camada estrutural da
especificação (docs/specification.mdx, "Structural validity") com os mesmos códigos de diagnóstico de
`packages/agentbehavior/src/index.ts`:

  behavior-directory-location-invalid, behavior-file-missing, frontmatter-missing, frontmatter-unclosed,
  frontmatter-parse-error, frontmatter-not-mapping, name-required, name-too-long, name-invalid,
  name-directory-mismatch, description-required, description-too-long, metadata-invalid,
  behaviors-directory-missing

Mais três do BEP, fora da especificação: camada-required (`metadata.camada` ausente num spec com
`metadata.catalogo: bep-v1`) e camada-invalid (`metadata.camada` fora do formato `principio`, `fluxo` ou
`secao=camada, ...`), do M19; degraus-invalid (`metadata.degraus_sem_gatilho` fora de `1`, `2`, `4`), do M22.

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


NAO_TEXTO = {"true": True, "false": False, "null": None, "~": None}
NUMERO = re.compile(r"^[-+]?(\d+(\.\d*)?|\.\d+)([eE][-+]?\d+)?$")


def _sem_comentario(v: str) -> str:
    return re.split(r"(?:^|\s)#", v, maxsplit=1)[0].strip()


def _escalar(v: str):
    v = v.strip()
    if v[:1] in ("\"", "'"):
        m = re.match(r"""^(["'])(.*?)\1\s*(?:#.*)?$""", v)
        if m:  # valor entre aspas, com ou sem comentário depois
            return m.group(2)
    v = _sem_comentario(v)
    if v == "":
        return None
    if v in ("{}",):
        return {}
    if v.startswith(("[", "{", "|", ">", "&", "*", "!")):
        raise ValueError(f"forma de YAML não suportada por este validador: {v[:20]}")
    if v.lower() in NAO_TEXTO:
        return NAO_TEXTO[v.lower()]
    if NUMERO.match(v):
        return float(v) if any(c in v for c in ".eE") else int(v)
    return v


def ler_yaml(texto: str) -> dict:
    dados: dict = {}
    abertos: set[str] = set()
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
        if _sem_comentario(valor) == "":
            dados[chave] = {}
            abertos.add(chave)
            atual = chave
        else:
            dados[chave] = _escalar(valor)
            atual = None
    for chave in abertos:  # `chave:` sem filhos é nulo, como no YAML
        if dados[chave] == {}:
            dados[chave] = None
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
    m = FRONTMATTER.match(texto)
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
    if "metadata" in dados and not isinstance(meta, dict):  # presente e nulo também é inválido (index.ts)
        diag.append(("metadata-invalid", "Frontmatter field `metadata` must be a mapping/object when present."))
    elif isinstance(meta, dict):
        # Extensão do BEP (M19), fora da especificação: `metadata.camada` é obrigatória no catálogo do BEP e, onde
        # aparecer, precisa estar no formato. Os comportamentos da Instalação podem não ter o campo.
        if "camada" in meta:
            try:
                ler_camada(meta["camada"])
            except ValueError as e:
                diag.append(("camada-invalid", str(e)))
        elif meta.get("catalogo") == "bep-v1":
            diag.append(("camada-required", "`metadata.camada` (principio | fluxo | secao=camada, ...) is required in "
                                            "the BEP catalog."))
        if "degraus_sem_gatilho" in meta:
            try:
                ler_degraus(meta["degraus_sem_gatilho"])
            except ValueError as e:
                diag.append(("degraus-invalid", str(e)))
    return diag


CAMADAS = ("principio", "fluxo")
# M22: degraus em que o código pode dar `na` sem modelo (juiz leve). Só os sem time (1, 2 e 4, conducao.md §12).
DEGRAUS_LEVES = (1, 2, 4)


def ler_degraus(valor) -> list[int]:
    """`metadata.degraus_sem_gatilho` (M22): `1` ou `1, 2, 4`. Só degraus sem time; outro valor é inválido."""
    partes = [str(valor).strip()] if isinstance(valor, int) and not isinstance(valor, bool) else \
        [p.strip() for p in valor.split(",")] if isinstance(valor, str) and valor.strip() else None
    if not partes or not all(p.isdigit() and int(p) in DEGRAUS_LEVES for p in partes) or len(set(partes)) != len(partes):
        raise ValueError(f"`metadata.degraus_sem_gatilho` must list distinct steps among "
                         f"{', '.join(map(str, DEGRAUS_LEVES))}: {valor!r}")
    return sorted(int(p) for p in partes)


def ler_camada(valor) -> dict[str, str]:
    """`metadata.camada` (M19): `principio`, `fluxo` ou, num spec com seções, `secao=camada, ...`. Devolve
    {secao: camada}; sem seções, a chave é "" (o behavior inteiro)."""
    if not isinstance(valor, str) or not valor.strip():
        raise ValueError("`metadata.camada` must be a non-empty string.")
    partes = [p.strip() for p in valor.split(",")]
    if len(partes) == 1 and "=" not in partes[0]:
        if partes[0] not in CAMADAS:
            raise ValueError(f"`metadata.camada` must be one of {', '.join(CAMADAS)}: {partes[0]}")
        return {"": partes[0]}
    camadas: dict[str, str] = {}
    for p in partes:
        m = re.fullmatch(r"([a-z][a-z0-9-]*)=([a-z]+)", p)
        if not m or m.group(2) not in CAMADAS or m.group(1) in camadas:
            raise ValueError(f"`metadata.camada` with sections must be `secao=principio|fluxo, ...`: {p}")
        camadas[m.group(1)] = m.group(2)
    return camadas


def ler_spec(diretorio: Path) -> tuple[dict, str]:
    """Frontmatter e corpo de uma spec válida (usado pelos testes e, no M08, pelo juiz).

    Usa a mesma expressão do validador: um arquivo que termina em `---` sem quebra final é válido.
    Frontmatter ausente ou sem fechamento levanta ValueError."""
    texto = (diretorio / BEHAVIOR_FILE).read_text(encoding="utf-8")
    m = FRONTMATTER.match(texto)
    if not m:
        raise ValueError(f"frontmatter inválido em {diretorio / BEHAVIOR_FILE}")
    return ler_yaml(m.group(1)), m.group(2)


def specs(raiz: Path) -> list[Path]:
    if not raiz.is_dir():
        return []
    if (raiz / BEHAVIOR_FILE).exists() or raiz.parent.name == "behaviors":
        return [raiz]
    return sorted(p for p in raiz.iterdir() if p.is_dir())


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    codigo = 0
    for alvo in argv:
        if not Path(alvo).is_dir():
            print(f"{alvo}:\n  behaviors-directory-missing: Behavior directory not found.")
            codigo = 1
            continue
        for d in specs(Path(alvo)):
            diag = validar_diretorio(d)
            print(f"{d.name}: {'ok' if not diag else ''}")
            for c, msg in diag:
                print(f"  {c}: {msg}")
            codigo |= bool(diag)
    return codigo


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
