"""The people behaviors catalog (`pessoas-v1`): loading and validation (M26, front 1a; D76, D82, D84).

The catalog belongs to the people enablement module, and this is the only piece that reads it: the people judge's
engine, the observed level rule, the tables and the job read through here, never through the conduct `juiz.py`
reader (which would silently swap `nivel: pessoa` for `todos`).

Two validations, and a behavior only gets in if it passes both:
  - the structural one, that of the Agent Behavior format (`validar_behaviors.validar_diretorio`, which comes through
    `juiz_comum.py`), except for the folder location: here the catalog is not in `.agents/behaviors/`;
  - that of the closed values of `CATALOGO.md` ("Valores fechados"): a missing field or a value outside the list is an
    error.

Where the folder is (D76): `--catalogo` wins; without it, `catalogo/` next to this file (the repository); without
that, `.agents/pessoas/` at the plugin root, the first folder above with `.claude-plugin/` (the package, where this
file sits in `ferramentas/`). Without any, it fails loudly.

Imports: only the standard library and `juiz_comum.py` (neighbor), which brings the format validator. It is one of the
pieces the BEP package carries.

Usage:
  python -I catalogo.py [--catalogo <pasta>]     one line per behavior; exits with 1 if there is an error
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
if str(AQUI) not in sys.path:
    sys.path.insert(0, str(AQUI))
import juiz_comum  # noqa: E402  (the structural validator, that of the Agent Behavior format)

vb = juiz_comum.vb
NOME_DO_CATALOGO = "pessoas-v1"
ARQUIVO_DO_CATALOGO = "CATALOGO.md"
# the English title of each behavior (the panel is PT | EN): in a separate file, because the `metadata` of BEHAVIOR.md
# does not accept a key outside the list
ARQUIVO_TITULOS_EN = "titulos_en.json"
ESQUEMA_TITULOS_EN = "titulos-en/1"
PREFIXO = "pessoa-"
# the only structural diagnostic that does not hold here: the folder location (the catalog is not in .agents/behaviors/)
LUGAR_DA_PASTA = "behavior-directory-location-invalid"

DIMENSOES = ("delegar", "descrever", "verificar", "responder")
# phase 5 (decision 7 of the repository prompt): `candidato` is the draft the blind discovery returns, in the format,
# with open fields. It never enters the judgment: `carregar` (the judge, the level, the tables) and the two versions
# only see the `ESTADOS_JULGADOS`. The `construir-behavior` skill takes it to `em_calibracao`
CANDIDATO = "candidato"
ESTADOS = (CANDIDATO, "em_calibracao", "medido")
ESTADOS_JULGADOS = ("em_calibracao", "medido")
ETAPAS = (1, 2, 3, 4, 5, 6)
DEGRAUS = (1, 2, 3, 4, 5, 6)
# the closed values (CATALOGO.md); `conduzido_*` and `nivel_esperado` have their own rule, below
FECHADOS = {
    "quem": ("pessoa",),
    "nivel": ("pessoa",),
    "camada": ("principio",),
    "catalogo": (NOME_DO_CATALOGO,),
    "dimensao": DIMENSOES,
    "contexto": ("todos", "bep"),
    "pilar_estudo": None,  # short free text (the study's pillar), only required
    "forca_grau": ("forte", "forte-limiar", "emergente", "em-disputa", "opiniao"),
    "forca_origem": ("ind", "com", "nenhuma"),
    "forca_tipo": ("medido", "prescricao", "vocabulario"),
    "ponte_log": ("direta", "parcial"),
    "fonte_minima": ("N2",),
    "estado": ESTADOS_JULGADOS,
}
OBRIGATORIOS = tuple(FECHADOS) + ("nivel_esperado", "conduzido_etapas", "conduzido_degraus")
# The gold set mark (decisions, "três pontos que o plano conjunto deixou abertos"): the provisional `medido`, over a
# gold set not yet validated, carries `gabarito: nao_validado`. Required with `medido`; forbidden with `em_calibracao`.
GABARITOS = ("validado", "nao_validado")
# every `metadata` key is here: an unknown key (a typo) is an error, and does not silently disappear
CONHECIDOS = OBRIGATORIOS + ("gabarito",)
# only in the candidate: where it came from and what discovery saw (`parece` and `risco_tipo`, whose lists belong to
# discovery). The `construir-behavior` skill removes them when taking the draft to `em_calibracao`
CAMPOS_DO_CANDIDATO = ("origem", "parece", "risco_tipo")
CONTEXTOS_BEP = ("sim", "nao", "desconhecido")


def _raiz_do_plugin(aqui: Path) -> Path | None:
    for p in aqui.parents:
        if (p / ".claude-plugin").is_dir():
            return p
    return None


def achar_pasta(pasta: str | Path | None = None) -> Path:
    """The catalog folder: `pasta` (the `--catalogo`), else the neighboring `catalogo/`, else `.agents/pessoas/` at the
    plugin root. Without any, FileNotFoundError."""
    if pasta is not None:
        p = Path(pasta)
        if not p.is_dir():
            raise FileNotFoundError(f"catálogo de pessoas não encontrado em {p}")
        return p
    if (AQUI / "catalogo").is_dir():
        return AQUI / "catalogo"
    raiz = _raiz_do_plugin(AQUI)
    if raiz is not None and (raiz / ".agents" / "pessoas").is_dir():
        return raiz / ".agents" / "pessoas"
    raise FileNotFoundError("catálogo de pessoas não encontrado: nem catalogo/ ao lado de catalogo.py, nem "
                            ".agents/pessoas/ na raiz do plugin; use --catalogo")


def _pastas(raiz: Path) -> list[Path]:
    return sorted(p for p in raiz.iterdir() if p.is_dir() and (p / vb.BEHAVIOR_FILE).is_file())


def _e_candidato(d: Path) -> bool:
    """The folder has an `estado: candidato` draft (loaded without validating; an unreadable frontmatter is not a candidate)."""
    try:
        fm, _ = vb.ler_spec(d)
    except (ValueError, OSError):
        return False
    meta = fm.get("metadata")
    return isinstance(meta, dict) and meta.get("estado") == CANDIDATO


def _pastas_julgadas(raiz: Path) -> list[Path]:
    """The folders that enter the judgment: all except the candidates'."""
    return [d for d in _pastas(raiz) if not _e_candidato(d)]


def erros_do_candidato(texto: str, nome_da_pasta: str | None = None) -> list[str]:
    """The errors of an `estado: candidato` draft (decision 7): the format in the validator's candidate mode (the
    skeleton, with `A_CONFIRMAR` accepted), the `name` prefix and, of the catalog fields, only the filled ones: the value
    must be in the list. A key outside the catalog and the `CAMPOS_DO_CANDIDATO` is an error; the gold set mark does not
    exist here. Empty when it passes. `parece` and `risco_tipo` are checked by discovery, which owns their lists."""
    erros = [f"{c}: {m}" for c, m in vb.validar_texto(texto, nome_da_pasta, candidato=True)]
    if erros:
        return erros
    m = vb.FRONTMATTER.match(texto)
    fm = vb.ler_yaml(m.group(1))
    meta = fm.get("metadata") if isinstance(fm.get("metadata"), dict) else {}
    if not fm["name"].startswith(PREFIXO):
        erros.append(f"`name` deve começar com `{PREFIXO}`")
    for campo in sorted(set(meta) - set(OBRIGATORIOS) - set(CAMPOS_DO_CANDIDATO)):
        erros.append(f"`metadata.{campo[:40]}` não é um campo do candidato")
    for campo, valores in FECHADOS.items():
        v = meta.get(campo)
        if campo == "estado" or vb.em_aberto(v):
            continue
        if valores is None:
            if not isinstance(v, str):
                erros.append(f"`metadata.{campo}` deve ser texto: {v!r}")
        elif v not in valores:
            erros.append(f"`metadata.{campo}` fora da lista ({', '.join(valores)}): {v!r}")
    nivel = meta.get("nivel_esperado")
    if not vb.em_aberto(nivel) and (isinstance(nivel, bool) or nivel not in (1, 2, 3, 4)):
        erros.append(f"`metadata.nivel_esperado` deve ser 1, 2, 3 ou 4: {nivel!r}")
    if not vb.em_aberto(meta.get("conduzido_etapas")) and not vb.em_aberto(meta.get("conduzido_degraus")):
        erros += _conduzido(meta)[2]
    return erros


def _lista(valor, permitidos: tuple[int, ...]) -> tuple[int, ...]:
    """`"3,4,5,6"` or `2` into (3, 4, 5, 6); distinct numbers from the list; empty or any other form is ValueError."""
    if isinstance(valor, bool):
        raise ValueError(repr(valor))
    partes = [str(valor).strip()] if isinstance(valor, int) else \
        [p.strip() for p in valor.split(",")] if isinstance(valor, str) and valor.strip() else None
    if not partes or not all(p.isdigit() and int(p) in permitidos for p in partes) or len(set(partes)) != len(partes):
        raise ValueError(repr(valor))
    return tuple(sorted(int(p) for p in partes))


def _conduzido(meta: dict) -> tuple[tuple[int, ...], str | tuple[int, ...], list[str]]:
    erros: list[str] = []
    etapas_bruto, degraus_bruto = meta.get("conduzido_etapas"), meta.get("conduzido_degraus")
    etapas: tuple[int, ...] = ()
    degraus: str | tuple[int, ...] = ()
    if etapas_bruto != "nenhum":
        try:
            etapas = _lista(etapas_bruto, ETAPAS)
        except ValueError:
            erros.append(f"`conduzido_etapas` deve ser `nenhum` ou etapas distintas entre 1 e 6: {etapas_bruto!r}")
    if degraus_bruto == "todos":
        degraus = "todos"
    elif degraus_bruto != "nenhum":
        try:
            degraus = _lista(degraus_bruto, DEGRAUS)
        except ValueError:
            erros.append(f"`conduzido_degraus` deve ser `nenhum`, `todos` ou degraus distintos entre 1 e 6: "
                         f"{degraus_bruto!r}")
    if not erros and (etapas_bruto == "nenhum") != (degraus_bruto == "nenhum"):
        erros.append("`conduzido_etapas` e `conduzido_degraus` valem `nenhum` juntos, ou nenhum dos dois")
    return etapas, degraus, erros


def _validar_um(d: Path) -> tuple[dict | None, list[str]]:
    """A behavior's errors, in both validators, and its dictionary when there is no error."""
    erros = [f"{c}: {m}" for c, m in vb.validar_diretorio(d) if c != LUGAR_DA_PASTA]
    if erros:
        return None, erros
    fm, corpo = vb.ler_spec(d)
    meta = fm.get("metadata") if isinstance(fm.get("metadata"), dict) else {}
    if not fm["name"].startswith(PREFIXO):
        erros.append(f"`name` deve começar com `{PREFIXO}`")
    for campo in OBRIGATORIOS:
        if campo not in meta or meta[campo] is None or meta[campo] == "":
            erros.append(f"falta `metadata.{campo}`")
    for campo in sorted(set(meta) - set(CONHECIDOS)):
        erros.append(f"`metadata.{campo[:40]}` não é um campo do catálogo")
    gabarito = meta.get("gabarito")
    if "gabarito" in meta and gabarito not in GABARITOS:
        erros.append(f"`metadata.gabarito` fora da lista ({', '.join(GABARITOS)}): {gabarito!r}")
    elif meta.get("estado") == "medido" and gabarito is None:
        erros.append("`metadata.gabarito` (validado | nao_validado) é obrigatório com `estado: medido`")
    elif meta.get("estado") == "em_calibracao" and "gabarito" in meta:
        erros.append("`metadata.gabarito` só existe com `estado: medido`")
    for campo, valores in FECHADOS.items():
        v = meta.get(campo)
        if v is None or v == "":
            continue
        if valores is None:
            if not isinstance(v, str):
                erros.append(f"`metadata.{campo}` deve ser texto: {v!r}")
        elif v not in valores:
            erros.append(f"`metadata.{campo}` fora da lista ({', '.join(valores)}): {v!r}")
    nivel_esperado = meta.get("nivel_esperado")
    if "nivel_esperado" in meta and (isinstance(nivel_esperado, bool) or nivel_esperado not in (1, 2, 3, 4)):
        erros.append(f"`metadata.nivel_esperado` deve ser 1, 2, 3 ou 4: {nivel_esperado!r}")
    etapas, degraus = (), ()
    if "conduzido_etapas" in meta and "conduzido_degraus" in meta:
        etapas, degraus, e = _conduzido(meta)
        erros += e
    corpo_sem = corpo.replace("\r\n", "\n")
    if corpo_sem.count("\n## Calibração") != 1:
        erros.append("o corpo deve ter um `## Calibração` (o corte do texto citável)")
    elif "**Modos de falha:**" not in corpo_sem.split("\n## Calibração")[0]:
        erros.append("os `**Modos de falha:**` devem vir antes de `## Calibração`")
    if erros:
        return None, erros
    titulo = re.search(r"^# (.+)$", corpo_sem, re.M)
    return {
        "name": fm["name"], "titulo_pt": titulo.group(1).strip() if titulo else None,
        "descricao": fm["description"], "arquivo": str(d / vb.BEHAVIOR_FILE),
        "nivel_esperado": nivel_esperado, "dimensao": meta["dimensao"], "estado": meta["estado"],
        "gabarito": meta.get("gabarito"), "contexto": meta["contexto"], "conduzido_etapas": etapas, "conduzido_degraus": degraus,
        "pilar_estudo": meta["pilar_estudo"], "forca_grau": meta["forca_grau"], "forca_origem": meta["forca_origem"],
        "forca_tipo": meta["forca_tipo"], "ponte_log": meta["ponte_log"], "fonte_minima": meta["fonte_minima"],
    }, []


def validar(pasta: str | Path | None = None) -> list[str]:
    """The catalog's errors, in both validators, one per line (`<behavior>: <erro>`); empty when everything passes. A
    `candidato` draft in the folder is checked by its own rules (`erros_do_candidato`) and does not count as a
    behavior: a catalog with no judged behavior is an error."""
    raiz = achar_pasta(pasta)
    erros: list[str] = []
    if not (raiz / ARQUIVO_DO_CATALOGO).is_file():
        erros.append(f"{ARQUIVO_DO_CATALOGO}: falta o arquivo do catálogo")
    julgadas = _pastas_julgadas(raiz)
    if not julgadas:
        erros.append(f"{raiz}: nenhum behavior")
    for d in _pastas(raiz):
        if d in julgadas:
            erros += [f"{d.name}: {e}" for e in _validar_um(d)[1]]
        else:
            texto = (d / vb.BEHAVIOR_FILE).read_text(encoding="utf-8")
            erros += [f"{d.name}: {e}" for e in erros_do_candidato(texto, d.name)]
    return erros + _erros_titulos_en(raiz, [d.name for d in julgadas], [d.name for d in _pastas(raiz)])


def _ler_titulos_en(raiz: Path):
    try:
        dados = json.loads((raiz / ARQUIVO_TITULOS_EN).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(dados, dict) or dados.get("esquema") != ESQUEMA_TITULOS_EN \
            or not isinstance(dados.get("titulos"), dict):
        return None
    return dados["titulos"]


def _erros_titulos_en(raiz: Path, nomes: list[str], aceitos: list[str] | None = None) -> list[str]:
    """One English title, non-empty text, for each judged behavior, and none outside `aceitos` (the folder's judged
    behaviors and candidates: a candidate may already have its own)."""
    titulos = _ler_titulos_en(raiz)
    if titulos is None:
        return [f"{ARQUIVO_TITULOS_EN}: falta o arquivo, ou ele não é `{ESQUEMA_TITULOS_EN}`"]
    erros = [f"{ARQUIVO_TITULOS_EN}: falta o título de {n}" for n in nomes
             if not isinstance(titulos.get(n), str) or not titulos[n].strip()]
    fora = set(titulos) - set(nomes if aceitos is None else aceitos)
    erros += [f"{ARQUIVO_TITULOS_EN}: {n[:60]} não é um behavior do catálogo" for n in sorted(fora)]
    return erros


NAO_E_DAQUI = "- **Não é daqui:**"  # only the discovery classifier reads it (3e-r3)


def separar_do_classificador(corpo: str) -> tuple[str, str]:
    """The body in two parts: (what the judge sees, the "Não é daqui" items). The cut is by item, with the rule of
    `descoberta.limites_do_behavior`: the line that starts with the marker and the following continuation lines (two
    spaces in front and some text). P1 of 7a: cutting only the line left the continuation in the judge's text and in
    its version. As there, a blank line does not end the item (P2): it stays, and the continuation after it goes.
    It is the only cutting function: `texto_citavel` and the two versions go through it."""
    fica, sai, dentro = [], [], False
    for linha in corpo.replace("\r\n", "\n").split("\n"):
        if not linha.strip():
            fica.append(linha)
            continue
        dentro = linha.startswith(NAO_E_DAQUI) or (dentro and linha.startswith("  "))
        (sai if dentro else fica).append(linha)
    return "\n".join(fica), "\n".join(sai)


def _hash(textos: list[str]) -> str:
    h = hashlib.sha256()
    for t in textos:
        h.update(t.replace("\r\n", "\n").encode("utf-8") + b"\0")
    return h.hexdigest()[:12]


SECAO_DAS_REGRAS = "## Regras comuns aos 10"  # the only part of CATALOGO.md that goes into versao_catalogo


def regras_do_catalogo(texto: str) -> str:
    """The common rules section of `CATALOGO.md`, from the heading to the next `## ` (empty if there is none). The rest
    of the file (the tables, with the title and the dimension names, the matrix and the candidates) is documentation."""
    linhas, fica, dentro = texto.replace("\r\n", "\n").split("\n"), [], False
    for linha in linhas:
        if linha.startswith("## "):
            dentro = linha.strip() == SECAO_DAS_REGRAS
        if dentro:
            fica.append(linha)
    return "\n".join(fica).strip()


def sem_titulo(corpo: str) -> str:
    """The body of `BEHAVIOR.md` without the first `# <título>` line (the pt title, which is a label and not a rule)."""
    return re.sub(r"^# .*(\n|$)", "", corpo.replace("\r\n", "\n"), count=1, flags=re.M)


def versao_catalogo(pasta: str | Path | None = None) -> str:
    """12 hexadecimals of the sha256 of what changes the judgment, regardless of line endings (like the conduct catalog
    version, D53): the common rules section of `CATALOGO.md` and each `BEHAVIOR.md`, by name, without the title. It is
    the version that triggers judging again (the pair with `versao_juiz`), and that is why what does not change the
    judgment is left out:
    - the titles (the `# ` of each `BEHAVIOR.md`, the name column in `CATALOGO.md` and `titulos_en.json`) and the rest
      of `CATALOGO.md` (the product owner's decision, "só as regras", in the phase 7 critique: changing a label must
      not erase the panel's trend or trigger judging everything again);
    - the "Não é daqui" lines, which only the classifier reads (N2 of 7a on 3e-r3). Changing only them changes
      `versao_descoberta`, and not this one."""
    raiz = achar_pasta(pasta)
    cat = raiz / ARQUIVO_DO_CATALOGO
    textos = [regras_do_catalogo(cat.read_text(encoding="utf-8")) if cat.is_file() else ""]
    for d in _pastas_julgadas(raiz):
        corpo = separar_do_classificador((d / vb.BEHAVIOR_FILE).read_text(encoding="utf-8"))[0]
        textos += [d.name, sem_titulo(corpo)]
    return _hash(textos)


def versao_descoberta(pasta: str | Path | None = None) -> str:
    """12 hexadecimals of the version of what the discovery classifier reads: `versao_catalogo` (the intent and the
    "Fora daqui" are in it) plus each behavior's "Não é daqui" lines, by name. It changes without redoing the judge."""
    raiz = achar_pasta(pasta)
    textos = [versao_catalogo(raiz)]
    for d in _pastas_julgadas(raiz):
        textos += [d.name, separar_do_classificador((d / vb.BEHAVIOR_FILE).read_text(encoding="utf-8"))[1]]
    return _hash(textos)


def carregar(pasta: str | Path | None = None) -> list[dict]:
    """One dictionary per behavior, in name order. Fails loudly (ValueError) if any does not pass both validators."""
    erros = validar(pasta)
    if erros:
        raise ValueError("catálogo de pessoas inválido:\n" + "\n".join(erros))
    raiz = achar_pasta(pasta)
    versao, da_descoberta = versao_catalogo(raiz), versao_descoberta(raiz)
    titulos = _ler_titulos_en(raiz)
    comps = []
    for d in _pastas_julgadas(raiz):
        comp, _ = _validar_um(d)
        comp["versao_catalogo"], comp["versao_descoberta"] = versao, da_descoberta
        comp["titulo_en"] = titulos[comp["name"]].strip()
        comps.append(comp)
    return comps


def _texto_lista(valor) -> str:
    return valor if isinstance(valor, str) else ",".join(str(n) for n in valor)


def linhas_comportamento_catalogo(pasta: str | Path | None = None) -> list[dict]:
    """The rows of the `behavior_catalog` table (one per behavior in this catalog version). The lists go as
    comma-separated text (`"3,4,5,6"`, `"todos"`, `""` for `nenhum`; D98); `measured_on` is null in this phase."""
    return [{
        "behavior": c["name"], "catalog_version": c["versao_catalogo"], "title_pt": c["titulo_pt"],
        "title_en": c["titulo_en"], "dimension": c["dimensao"], "expected_level": c["nivel_esperado"],
        "study_pillar": c["pilar_estudo"], "origin": "core", "context": c["contexto"],
        "guided_steps": _texto_lista(c["conduzido_etapas"]),
        "guided_rungs": _texto_lista(c["conduzido_degraus"]),
        "evidence_grade": c["forca_grau"], "evidence_source": c["forca_origem"], "evidence_type": c["forca_tipo"],
        "log_visibility": c["ponte_log"], "measurement_status": c["estado"], "gold_set": c["gabarito"],
        "measured_on": None,
    } for c in carregar(pasta)]


def mapa_dimensoes(pasta: str | Path | None = None) -> dict[str, list[str]]:
    """The dimensions dictionary: each of the four with the names of its behaviors, in order."""
    mapa: dict[str, list[str]] = {d: [] for d in DIMENSOES}
    for c in carregar(pasta):
        mapa[c["dimensao"]].append(c["name"])
    return mapa


def conduzida(comp: dict, bep: str, etapa: int | None, degrau: int | None) -> bool:
    """The guided practice mark (D84), by the behavior's closed fields:
    - without a guided stage in the behavior, or in a conversation without the BEP (`bep = "nao"`): never;
    - `bep = "desconhecido"`, or `"sim"` without a stage: always (the safe side);
    - `bep = "sim"` with a stage: the stage in the list and, if the rungs are not `todos`, the rung in the list; without
      the rung in that case, always (the safe side).
    `bep` outside `sim | nao | desconhecido` is ValueError: a converter error does not pass as "desconhecido"."""
    if bep not in CONTEXTOS_BEP:
        raise ValueError("contexto.bep deve ser sim, nao ou desconhecido")
    etapas, degraus = comp["conduzido_etapas"], comp["conduzido_degraus"]
    if not etapas or bep == "nao":
        return False
    if bep != "sim" or etapa is None:
        return True
    if etapa not in etapas:
        return False
    if degraus == "todos":
        return True
    return degrau is None or degrau in degraus


def texto_citavel(comp: dict) -> str:
    """The behavior's body before `## Calibração`, without the "Não é daqui" items: the only text the clause of a
    `false` comes from. The "Não é daqui" belongs to the classifier and sits at the end of the Limites, so the
    `limites:<n>` indices do not change."""
    _, corpo = vb.ler_spec(Path(comp["arquivo"]).parent)
    return separar_do_classificador(corpo.replace("\r\n", "\n").split("\n## Calibração")[0])[0]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Lê e valida o catálogo de behaviors de pessoas.")
    ap.add_argument("--catalogo", help="a pasta do catálogo (sem ela, a vizinha ou a do plugin)")
    a = ap.parse_args(argv)
    try:
        raiz = achar_pasta(a.catalogo)
    except FileNotFoundError as e:
        print(e)
        return 1
    erros = validar(raiz)
    if erros:
        print("\n".join(erros))
        return 1
    for c in carregar(raiz):
        marca = f", gabarito {c['gabarito']}" if c["gabarito"] else ""
        print(f"{c['name']}: ok ({c['dimensao']}, nível {c['nivel_esperado']}, {c['estado']}{marca})")
    print(f"versão do catálogo: {versao_catalogo(raiz)}; da descoberta: {versao_descoberta(raiz)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
