"""O catálogo de behaviors de pessoas (`pessoas-v1`): leitura e validação (M26, frente 1a; D76, D82, D84).

O catálogo é do módulo de enablement de pessoas, e esta é a única peça que o lê: o motor do juiz de pessoas, a regra do
nível observado, as tabelas e o job leem por aqui, nunca pelo leitor do `juiz.py` da conduta (que trocaria
`nivel: pessoa` por `todos` em silêncio).

Duas validações, e um behavior só entra se passar nas duas:
  - a estrutural, a do formato Agent Behavior (`validar_behaviors.validar_diretorio`, que vem pelo `juiz_comum.py`),
    menos o lugar da pasta: aqui o catálogo não está em `.agents/behaviors/`;
  - a dos valores fechados do `CATALOGO.md` ("Valores fechados"): campo que falta ou valor fora da lista é erro.

Onde a pasta fica (D76): `--catalogo` vence; sem ele, `catalogo/` ao lado deste arquivo (o repositório); sem ela,
`.agents/pessoas/` na raiz do plugin, a primeira pasta acima com `.claude-plugin/` (o pacote, onde este arquivo fica em
`ferramentas/`). Sem nenhuma, falha alto.

Imports: só a biblioteca padrão e o `juiz_comum.py` (vizinho), que traz o validador do formato. É uma das peças que o
pacote do BEP leva.

Uso:
  python -I catalogo.py [--catalogo <pasta>]     uma linha por behavior; sai com 1 se houver erro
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
import juiz_comum  # noqa: E402  (o validador estrutural, o do formato Agent Behavior)

vb = juiz_comum.vb
NOME_DO_CATALOGO = "pessoas-v1"
ARQUIVO_DO_CATALOGO = "CATALOGO.md"
# o título em inglês de cada behavior (o painel é PT | EN): num arquivo à parte, porque o `metadata` do BEHAVIOR.md
# não aceita chave fora da lista
ARQUIVO_TITULOS_EN = "titulos_en.json"
ESQUEMA_TITULOS_EN = "titulos-en/1"
PREFIXO = "pessoa-"
# o único diagnóstico estrutural que não vale aqui: o lugar da pasta (o catálogo não está em .agents/behaviors/)
LUGAR_DA_PASTA = "behavior-directory-location-invalid"

DIMENSOES = ("delegar", "descrever", "verificar", "responder")
# fase 5 (decisão 7 do prompt do repositório): `candidato` é o rascunho que a descoberta cega devolve, no formato, com
# campos em aberto. Ele nunca entra no julgamento: o `carregar` (o juiz, o nível, as tabelas) e as duas versões só
# veem os `ESTADOS_JULGADOS`. A skill `construir-behavior` o leva a `em_calibracao`
CANDIDATO = "candidato"
ESTADOS = (CANDIDATO, "em_calibracao", "medido")
ESTADOS_JULGADOS = ("em_calibracao", "medido")
ETAPAS = (1, 2, 3, 4, 5, 6)
DEGRAUS = (1, 2, 3, 4, 5, 6)
# os valores fechados (CATALOGO.md); `conduzido_*` e `nivel_esperado` têm regra própria, abaixo
FECHADOS = {
    "quem": ("pessoa",),
    "nivel": ("pessoa",),
    "camada": ("principio",),
    "catalogo": (NOME_DO_CATALOGO,),
    "dimensao": DIMENSOES,
    "contexto": ("todos", "bep"),
    "pilar_estudo": None,  # texto livre curto (o pilar do estudo), só obrigatório
    "forca_grau": ("forte", "forte-limiar", "emergente", "em-disputa", "opiniao"),
    "forca_origem": ("ind", "com", "nenhuma"),
    "forca_tipo": ("medido", "prescricao", "vocabulario"),
    "ponte_log": ("direta", "parcial"),
    "fonte_minima": ("N2",),
    "estado": ESTADOS_JULGADOS,
}
OBRIGATORIOS = tuple(FECHADOS) + ("nivel_esperado", "conduzido_etapas", "conduzido_degraus")
# A marca do gabarito (decisões, "três pontos que o plano conjunto deixou abertos"): o `medido` provisório, sobre um
# gabarito ainda não validado, leva `gabarito: nao_validado`. Obrigatória com `medido`; proibida com `em_calibracao`.
GABARITOS = ("validado", "nao_validado")
# toda chave do `metadata` está aqui: uma chave desconhecida (um erro de digitação) é erro, e não some em silêncio
CONHECIDOS = OBRIGATORIOS + ("gabarito",)
# só no candidato: de onde veio e o que a descoberta viu (`parece` e `risco_tipo`, cujas listas são da descoberta). A
# skill `construir-behavior` os tira ao levar o rascunho a `em_calibracao`
CAMPOS_DO_CANDIDATO = ("origem", "parece", "risco_tipo")
CONTEXTOS_BEP = ("sim", "nao", "desconhecido")


def _raiz_do_plugin(aqui: Path) -> Path | None:
    for p in aqui.parents:
        if (p / ".claude-plugin").is_dir():
            return p
    return None


def achar_pasta(pasta: str | Path | None = None) -> Path:
    """A pasta do catálogo: `pasta` (o `--catalogo`), senão `catalogo/` vizinha, senão `.agents/pessoas/` na raiz do
    plugin. Sem nenhuma, FileNotFoundError."""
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
    """A pasta tem um rascunho `estado: candidato` (lido sem validar; o frontmatter ilegível não é candidato)."""
    try:
        fm, _ = vb.ler_spec(d)
    except (ValueError, OSError):
        return False
    meta = fm.get("metadata")
    return isinstance(meta, dict) and meta.get("estado") == CANDIDATO


def _pastas_julgadas(raiz: Path) -> list[Path]:
    """As pastas que entram no julgamento: todas menos as dos candidatos."""
    return [d for d in _pastas(raiz) if not _e_candidato(d)]


def erros_do_candidato(texto: str, nome_da_pasta: str | None = None) -> list[str]:
    """Os erros de um rascunho `estado: candidato` (decisão 7): o formato no modo candidato do validador (o esqueleto,
    com `A_CONFIRMAR` aceito), o prefixo do `name` e, dos campos do catálogo, só os preenchidos: o valor tem de estar na
    lista. Chave fora do catálogo e dos `CAMPOS_DO_CANDIDATO` é erro; a marca do gabarito não existe aqui. Vazia quando
    passa. O `parece` e o `risco_tipo` são conferidos pela descoberta, dona das listas deles."""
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
    """`"3,4,5,6"` ou `2` em (3, 4, 5, 6); números distintos da lista; vazio ou outra forma é ValueError."""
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
    """Os erros de um behavior, nos dois validadores, e o dicionário dele quando não há erro."""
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
    """Os erros do catálogo, nos dois validadores, um por linha (`<behavior>: <erro>`); vazia quando tudo passa. O
    rascunho `candidato` que estiver na pasta é conferido pelas regras dele (`erros_do_candidato`) e não conta como
    behavior: o catálogo sem nenhum julgado é erro."""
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
    """Um título em inglês, texto não vazio, para cada behavior julgado, e nenhum fora de `aceitos` (os julgados e os
    candidatos da pasta: o candidato pode já ter o dele)."""
    titulos = _ler_titulos_en(raiz)
    if titulos is None:
        return [f"{ARQUIVO_TITULOS_EN}: falta o arquivo, ou ele não é `{ESQUEMA_TITULOS_EN}`"]
    erros = [f"{ARQUIVO_TITULOS_EN}: falta o título de {n}" for n in nomes
             if not isinstance(titulos.get(n), str) or not titulos[n].strip()]
    fora = set(titulos) - set(nomes if aceitos is None else aceitos)
    erros += [f"{ARQUIVO_TITULOS_EN}: {n[:60]} não é um behavior do catálogo" for n in sorted(fora)]
    return erros


NAO_E_DAQUI = "- **Não é daqui:**"  # só o classificador da descoberta lê (3e-r3)


def separar_do_classificador(corpo: str) -> tuple[str, str]:
    """O corpo em duas partes: (o que o juiz vê, os itens "Não é daqui"). O corte é pelo item, com a regra do
    `descoberta.limites_do_behavior`: a linha que começa com o marcador e as de continuação seguintes (dois espaços
    na frente e algum texto). P1 da 7a: cortar só a linha deixava a continuação no texto do juiz e na versão dele.
    Como lá, a linha em branco não encerra o item (P2): ela fica, e a continuação depois dela sai.
    É a única função do corte: o `texto_citavel` e as duas versões passam por ela."""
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


SECAO_DAS_REGRAS = "## Regras comuns aos 10"  # a única parte do CATALOGO.md que entra na versao_catalogo


def regras_do_catalogo(texto: str) -> str:
    """A seção das regras comuns do `CATALOGO.md`, do cabeçalho até o próximo `## ` (vazia se não houver). O resto do
    arquivo (as tabelas, com o título e o nome das dimensões, a matriz e os candidatos) é documentação."""
    linhas, fica, dentro = texto.replace("\r\n", "\n").split("\n"), [], False
    for linha in linhas:
        if linha.startswith("## "):
            dentro = linha.strip() == SECAO_DAS_REGRAS
        if dentro:
            fica.append(linha)
    return "\n".join(fica).strip()


def sem_titulo(corpo: str) -> str:
    """O corpo do `BEHAVIOR.md` sem a primeira linha `# <título>` (o título pt, que é rótulo e não regra)."""
    return re.sub(r"^# .*(\n|$)", "", corpo.replace("\r\n", "\n"), count=1, flags=re.M)


def versao_catalogo(pasta: str | Path | None = None) -> str:
    """12 hexadecimais do sha256 do que muda o julgamento, sem diferença de fim de linha (como a versão do catálogo da
    conduta, D53): a seção das regras comuns do `CATALOGO.md` e cada `BEHAVIOR.md`, pelo nome, sem o título. É a versão
    que manda julgar de novo (o par com a `versao_juiz`), e por isso fica de fora o que não muda o julgamento:
    - os títulos (o `# ` de cada `BEHAVIOR.md`, a coluna do nome no `CATALOGO.md` e o `titulos_en.json`) e o resto do
      `CATALOGO.md` (decisão do dono do produto, "só as regras", na crítica da fase 7: trocar um rótulo não pode
      apagar a tendência do painel nem mandar julgar tudo de novo);
    - as linhas "Não é daqui", que só o classificador lê (N2 da 7a na 3e-r3). Mexer só nelas muda a
      `versao_descoberta`, e não esta."""
    raiz = achar_pasta(pasta)
    cat = raiz / ARQUIVO_DO_CATALOGO
    textos = [regras_do_catalogo(cat.read_text(encoding="utf-8")) if cat.is_file() else ""]
    for d in _pastas_julgadas(raiz):
        corpo = separar_do_classificador((d / vb.BEHAVIOR_FILE).read_text(encoding="utf-8"))[0]
        textos += [d.name, sem_titulo(corpo)]
    return _hash(textos)


def versao_descoberta(pasta: str | Path | None = None) -> str:
    """12 hexadecimais da versão do que o classificador da descoberta lê: a `versao_catalogo` (a intenção e os "Fora
    daqui" estão nela) mais as linhas "Não é daqui" de cada behavior, pelo nome. Muda sem refazer o juiz."""
    raiz = achar_pasta(pasta)
    textos = [versao_catalogo(raiz)]
    for d in _pastas_julgadas(raiz):
        textos += [d.name, separar_do_classificador((d / vb.BEHAVIOR_FILE).read_text(encoding="utf-8"))[1]]
    return _hash(textos)


def carregar(pasta: str | Path | None = None) -> list[dict]:
    """Um dicionário por behavior, na ordem do nome. Falha alto (ValueError) se algum não passa nos dois validadores."""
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
    """As linhas da tabela `behavior_catalog` (uma por behavior nesta versão do catálogo). As listas vão como
    texto separado por vírgula (`"3,4,5,6"`, `"todos"`, `""` em `nenhum`; D98); `measured_on` é nulo nesta fase."""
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
    """O dicionário de dimensões: cada uma das quatro com os nomes dos seus behaviors, em ordem."""
    mapa: dict[str, list[str]] = {d: [] for d in DIMENSOES}
    for c in carregar(pasta):
        mapa[c["dimensao"]].append(c["name"])
    return mapa


def conduzida(comp: dict, bep: str, etapa: int | None, degrau: int | None) -> bool:
    """A marca de prática conduzida (D84), pelos campos fechados do behavior:
    - sem etapa conduzida no behavior, ou numa conversa sem o BEP (`bep = "nao"`): nunca;
    - `bep = "desconhecido"`, ou `"sim"` sem etapa: sempre (o lado seguro);
    - `bep = "sim"` com etapa: a etapa na lista e, se os degraus não são `todos`, o degrau na lista; sem o degrau
      nesse caso, sempre (o lado seguro).
    `bep` fora de `sim | nao | desconhecido` é ValueError: um erro do conversor não passa por "desconhecido"."""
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
    """O corpo do behavior antes de `## Calibração`, sem os itens "Não é daqui": o único texto de onde sai a cláusula
    de um `false`. O "Não é daqui" é do classificador e fica no fim dos Limites, então os índices `limites:<n>` não
    mudam."""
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
