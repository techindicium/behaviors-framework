"""The company training dashboard (M26, front 3c; `painel-empresa.md` §1 to §7), on the model of the progress
dashboard (D45, D47, D51): **the program computes, the page computes nothing**, with no network, with the PT | EN
button and neutral tokens.

- `dados(tabelas, catalogo, config, mes_ref)` returns the `painel-capacitacao/1`, only with what the company tables
  have (`agregados.py`, from one or more months: the trend and the fronts' Δ read the month from 3 months before and
  the fronts' months). It brings the top (three sentences assembled here, in PT and EN, from the `painel_empresa.*`
  texts of `textos/<idioma>.json`; without `en.json`, EN falls back to PT), the fixed band, views V1 to V6 (V7 belongs
  to 3e), the footer and the two largest gaps. Each view is a ready table: labels, cells with the text and the color
  intensity (on the practice, never on the team), notes;
- `gravar(dados, destino)` replaces the single `<script type="application/json" id="bep-painel">` block of the
  template (`assets/painel-capacitacao.html`) and saves outside git;
- `relatorio_mensal(dados)` is the month's Markdown: the three sentences, the two largest gaps, the fronts and the
  fixed footer.

The Installation configuration (`config`, all optional): `empresa` (the name in the header), `times`
({time_id: nome}), `pessoas_no_programa` ({time_id: quantas}, for V5 and the lock), `frentes_sugeridas`
({dimensão: {pt, en}}).

Imports: only the standard library and the module; nothing from `bep/` (D-P23): the block escaping is that of
`andamento.py`, written anew.

The company tables are in English since 2026-11-25 (`company_behavior_practice`, `company_level`,
`company_coverage`, `company_training_focus`); `dados` brings them back to the internal names (`DE_VOLTA`) and the
rest of the dashboard keeps using those.
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path

import agregados
import contrato
import relatorio
import textos

ESQUEMA = "painel-capacitacao/1"
AQUI = Path(__file__).resolve().parent
MODELO = AQUI / "assets" / "painel-capacitacao.html"
BLOCO = re.compile(r'(<script type="application/json" id="bep-painel">)(.*?)(</script>)', re.S)
DIAS_DEPOIS_DA_FRENTE = 60
TENDENCIA_PONTOS = 10
# the company tables → the internal name of each, and the English column → the internal name
TABELAS_DA_EMPRESA = {"company_behavior_practice": "pratica", "company_level": "nivel",
                      "company_coverage": "cobertura", "company_training_focus": "frente"}
DE_VOLTA = {
    "group_type": "recorte", "group_code": "grupo", "item_type": "item_tipo", "month": "mes_ref",
    "window_start": "janela_inicio", "catalog_version": "versao_catalogo", "measurement_status": "estado_medicao",
    "eligible_people": "pessoas_elegiveis", "practicing_people": "pessoas_praticam", "practice_rate": "taxa_pessoas",
    "capped_triggers": "gatilhos_com_teto", "capped_practiced": "praticou_com_teto", "guided": "conduzidas",
    "suppressed": "suprimida", "suppression_reason": "motivo_supressao", "written_at": "gravado_em",
    "level_band": "faixa", "people": "pessoas", "reassessed_quarter": "reavaliadas_trimestre",
    "moved_up_quarter": "movimento_trimestre", "rule_version": "regra_versao",
    "people_in_roster": "pessoas_no_cadastro", "people_observed": "pessoas_observadas",
    "judged_coverage": "cobertura_julgada", "unreliable": "nao_confiaveis", "sources": "fontes",
    "focus_id": "frente_id", "team_id": "time_id", "focus_type": "tipo", "target_type": "alvo_tipo",
    "target": "alvo", "starts_on": "inicio", "ends_on": "fim", "status": "situacao", "origin": "origem"}


def _de_volta(linhas: list[dict]) -> list[dict]:
    return [{DE_VOLTA.get(k, k): v for k, v in l.items()} for l in linhas]


# the governance floor (dashboard V3): the two level-1 behaviors whose risk is the company's
PISO = ("pessoa-protege-dado-sensivel", "pessoa-ve-antes-de-mandar-agir")


IDIOMAS_DO_PAINEL = ("pt", "en")  # the page's PT | EN button
PREFIXO = "painel_empresa."
DEZ = 10


def L(pt: str, en: str) -> dict:
    """A value in the dashboard's two languages. Only for what is not module text: the data (a number, an id) and the
    name that comes from the Installation configuration (team, suggested front)."""
    return {"pt": pt, "en": en}


def T(chave: str, **valores) -> dict:
    """The `painel_empresa.<chave>` text from `textos/<idioma>.json` (phase 7 review: nothing loose in the source), in
    the dashboard's two languages. A value that is `{pt, en}` goes in each side's language. While `en.json` does not
    exist, or lacks the key, `en` falls back to Portuguese (`textos.py`)."""
    saida = {}
    for idioma in IDIOMAS_DO_PAINEL:
        v = {k: (x[idioma] if isinstance(x, dict) else x) for k, x in valores.items()}
        saida[idioma] = textos.text(PREFIXO + chave, idioma, **v)
    return saida


def _nome_da_dimensao(d: str) -> dict:
    """The dimension name the person reads, the same as in the behaviors dashboard (`textos`, section `dashboard`,
    `dim_<d>`) and in the "Nome nos painéis" column of `CATALOGO.md`."""
    return {i: textos.section("dashboard", i)[f"dim_{d}"] for i in IDIOMAS_DO_PAINEL}


FAIXA = T("faixa")
RODAPE = T("rodape")
SEM_3_E_4 = T("sem_3_e_4", n3=3, n4=4, n2=2)
REGUA = T("regua")
# next to the two largest gaps (V-2 of 7a in 3c: the list does not become a ranking of the bottom teams)
LACUNAS_NOTA = T("lacunas_nota")
COMPARACAO = T("comparacao")
DIMENSAO = {d: _nome_da_dimensao(d) for d in contrato.DIMENSIONS}
FAIXA_NIVEL = {"1": T("faixa_nivel.1", n=1), "2_ou_mais": T("faixa_nivel.2_ou_mais", n=2),
               "sem_evidencia": T("faixa_nivel.sem_evidencia")}
TENDENCIA = {k: T(f"tendencia.{k}") for k in ("subiu", "caiu", "estavel", "poucos_dados", "catalogo_diferente")}
TIPO_FRENTE = {k: T(f"frente.tipo.{k}")
               for k in ("workshop", "trilha", "champions", "desafio", "tempo_protegido", "acesso")}
SITUACAO_FRENTE = {k: T(f"frente.situacao.{k}") for k in ("planejada", "em_andamento", "concluida", "cancelada")}
# every cell hidden for protection (S1-d of 7a in 3c): a single text, which states neither the reason nor a ceiling
PROTEGIDA = T("protegida")
EM_CALIBRACAO = T("em_calibracao")
SEM_DADOS = T("sem_dados")
TRACO = T("traco")


def _texto(v) -> dict:
    return L(str(v), str(v))


def _pessoas(faixa_texto: str | None) -> dict:
    """The count as a band (R5) in both languages."""
    if faixa_texto is None:
        return PROTEGIDA
    if faixa_texto == "0":
        return T("pessoas.nenhuma")
    if faixa_texto == "<5":
        return T("pessoas.ate", n=agregados.K - 1)
    if "-" in faixa_texto:
        a, b = faixa_texto.split("-")
        return T("pessoas.faixa", a=a, b=b)
    return _texto(faixa_texto)


def _de_cada_10(taxa: int) -> int:
    return (taxa + 5) // 10


def _intensidade(taxa: int | None) -> int | None:
    """The color goes on the practice (more people practice, stronger color), from 0 to 4; null without a number."""
    return None if taxa is None else min(4, taxa // 20)


def _celula_pratica(l: dict | None) -> dict:
    if l is None:
        return {"texto": SEM_DADOS, "intensidade": None}
    if l["motivo_supressao"] == "em_calibracao":
        return {"texto": EM_CALIBRACAO, "intensidade": None}
    if l["suprimida"]:
        return {"texto": PROTEGIDA, "intensidade": None}
    x = _de_cada_10(l["taxa_pessoas"])
    return {"texto": T("praticam", x=x, dez=DEZ), "intensidade": _intensidade(l["taxa_pessoas"])}


def _celula(texto: dict) -> dict:
    return {"texto": texto, "intensidade": None}


def _nome_do_grupo(grupo: str, config: dict) -> dict:
    if grupo == agregados.EMPRESA:
        return T("grupo.empresa")
    if grupo == agregados.OUTROS:
        return T("grupo.outros")
    nome = (config.get("times") or {}).get(grupo)
    if isinstance(nome, dict):
        return L(str(nome.get("pt") or grupo), str(nome.get("en") or nome.get("pt") or grupo))
    return _texto(nome or grupo)


def _do_mes(linhas: list[dict], mes: str) -> list[dict]:
    return [l for l in linhas if str(l["mes_ref"])[:10] == mes]


def _grupos_do_mes(cobertura: list[dict]) -> list[str]:
    """Company first; then the teams in alphabetical order and `outros_times` at the end (never a ranking)."""
    times = [l["grupo"] for l in cobertura if l["recorte"] == "time"]
    return [agregados.EMPRESA] + agregados._ordem_dos_grupos(times)


def _indice(linhas: list[dict], *campos) -> dict:
    return {tuple(l[c] for c in campos): l for l in linhas}


def tendencia(agora: dict | None, antes: dict | None) -> str:
    """R8: both windows with a number, the same catalog and a difference of 10 points or more; otherwise `estavel`, or
    `poucos_dados`."""
    if not agora or not antes or agora["suprimida"] or antes["suprimida"]:
        return "poucos_dados"
    if agora["versao_catalogo"] != antes["versao_catalogo"] or agregados.MISTA in (agora["versao_catalogo"],
                                                                                  antes["versao_catalogo"]):
        return "catalogo_diferente"
    d = agora["taxa_pessoas"] - antes["taxa_pessoas"]
    return "estavel" if abs(d) < TENDENCIA_PONTOS else "subiu" if d > 0 else "caiu"


def _topo_forte_fraco(pratica_mes: list[dict]) -> dict:
    dims = [l for l in pratica_mes if l["recorte"] == agregados.EMPRESA and l["item_tipo"] == "dimensao"
            and not l["suprimida"]]
    if len(dims) < 2:
        return T("topo.sem_duas_dimensoes")
    ordem = contrato.DIMENSIONS.index
    forte = max(dims, key=lambda l: (l["taxa_pessoas"], -ordem(l["item"])))
    fraco = min(dims, key=lambda l: (l["taxa_pessoas"], ordem(l["item"])))
    f, w = DIMENSAO[forte["item"]], DIMENSAO[fraco["item"]]
    x, y = _de_cada_10(forte["taxa_pessoas"]), _de_cada_10(fraco["taxa_pessoas"])
    return T("topo.forte_fraco", forte=f, fraco=w, x=x, y=y, dez=DEZ)


def _teto_da_faixa(faixa_texto: str | None) -> int | None:
    if faixa_texto is None:
        return None
    if faixa_texto == "<5":
        return agregados.K - 1
    return int(faixa_texto.split("-")[-1])


def _travas(cobertura_mes: list[dict], config: dict) -> list[tuple[str, int, int]]:
    """[(team, ceiling of the observed people, people in the program)] of the teams in which, even at the top of the
    band, less than half of the program appears in the conversations."""
    programa = config.get("pessoas_no_programa") or {}
    saida = []
    for l in cobertura_mes:
        n = programa.get(l["grupo"])
        teto = _teto_da_faixa(l["pessoas_observadas"])
        if l["recorte"] == "time" and isinstance(n, int) and n > 0 and teto is not None and 2 * teto < n:
            saida.append((l["grupo"], teto, n))
    return sorted(saida, key=lambda t: (t[1] / t[2], t[0]))


def _topo_trava(cobertura_mes: list[dict], config: dict) -> dict:
    if not config.get("pessoas_no_programa"):
        return T("topo.sem_programa")
    travas = _travas(cobertura_mes, config)
    if not travas:
        return T("topo.sem_trava")
    return T("topo.trava", time=_nome_do_grupo(travas[0][0], config))


def _lacunas(pratica_mes: list[dict]) -> list[dict]:
    """The team × dimension cells with a number, from the lowest practice to the highest (without `outros_times`)."""
    ordem = contrato.DIMENSIONS.index
    cels = [l for l in pratica_mes if l["recorte"] == "time" and l["grupo"] != agregados.OUTROS
            and l["item_tipo"] == "dimensao" and not l["suprimida"]]
    return sorted(cels, key=lambda l: (l["taxa_pessoas"], ordem(l["item"]), l["grupo"]))


def _topo_sugestao(lacunas: list[dict], config: dict) -> dict:
    if not lacunas:
        return T("topo.sem_lacuna")
    l = lacunas[0]
    nome, dim = _nome_do_grupo(l["grupo"], config), DIMENSAO[l["item"]]
    frente = (config.get("frentes_sugeridas") or {}).get(l["item"])
    if isinstance(frente, dict) and frente.get("pt"):
        f = L(str(frente["pt"]), str(frente.get("en") or frente["pt"]))
    else:
        f = T("topo.frente_de", dim=dim)
    return T("topo.sugestao", frente=f, time=nome, dim=dim)


def _vista(id_: str, titulo: dict, pergunta: dict, colunas: list[dict], linhas: list[dict],
           notas: list[dict] = (), faixa: dict = FAIXA) -> dict:
    return {"id": id_, "titulo": titulo, "pergunta": pergunta, "faixa": faixa, "colunas": colunas,
            "linhas": linhas, "notas": list(notas)}


def _linha(rotulo: dict, celulas: list[dict], destaque: bool = False) -> dict:
    return {"rotulo": rotulo, "celulas": celulas, "destaque": destaque}


def _pontos(v) -> dict:
    return TRACO if v is None else T("pontos", v=v)


def _v1(cobertura_mes, grupos, config) -> dict:
    idx = _indice(cobertura_mes, "grupo")
    linhas, notas = [], []
    for g in grupos:
        l = idx.get((g,))
        if l is None or l["suprimida"]:
            linhas.append(_linha(_nome_do_grupo(g, config), [_celula(PROTEGIDA)]
                                 + [_celula(TRACO)] * 4))
            continue
        linhas.append(_linha(_nome_do_grupo(g, config), [
            _celula(_pessoas(l["pessoas_observadas"])), _celula(_pontos(l["cobertura_julgada"])),
            _celula(_pontos(l["nao_confiaveis"])), _celula(_texto(l["fontes"] or "—")),
            _celula(_pontos(l["conduzidas"]))]))
        if l["pessoas_observadas"] == "<5" and g != agregados.EMPRESA:
            notas.append(T("v1.nota_poucas", time=_nome_do_grupo(g, config)))
        if l["nao_confiaveis"] is not None and 3 * l["nao_confiaveis"] > 100:
            notas.append(T("v1.nota_nao_confiaveis", time=_nome_do_grupo(g, config)))
    empresa = idx.get((agregados.EMPRESA,))
    if empresa and not empresa["suprimida"]:
        notas.insert(0, T("v1.nota_cadastro", n=_pessoas(empresa["pessoas_no_cadastro"])))
    return _vista("v1", T("v1.titulo"), T("v1.pergunta"),
                  [T(f"v1.col.{c}") for c in ("observadas", "julgadas", "nao_confiaveis", "fontes", "conduzidas")],
                  linhas, notas)


def _v2(pratica_mes, grupos, config) -> dict:
    idx = _indice([l for l in pratica_mes if l["item_tipo"] == "dimensao"], "grupo", "item")
    linhas = [_linha(_nome_do_grupo(g, config), [_celula_pratica(idx.get((g, d))) for d in contrato.DIMENSIONS])
              for g in grupos]
    return _vista("v2", T("v2.titulo"), T("v2.pergunta"), [DIMENSAO[d] for d in contrato.DIMENSIONS], linhas,
                  [T("v2.nota")])


def _v3(pratica_mes, pratica_antes, catalogo) -> dict:
    agora = _indice([l for l in pratica_mes if l["recorte"] == agregados.EMPRESA], "item_tipo", "item")
    antes = _indice([l for l in pratica_antes if l["recorte"] == agregados.EMPRESA], "item_tipo", "item")
    ordem = contrato.DIMENSIONS.index
    linhas, piso_sem_numero = [], []
    for c in sorted(catalogo, key=lambda c: (ordem(c["dimensao"]), c["nivel_esperado"], c["name"])):
        l = agora.get(("comportamento", c["name"]))
        tit = L(c["titulo_pt"], c.get("titulo_en") or c["titulo_pt"])
        com_numero = l is not None and not l["suprimida"]
        if c["name"] in PISO and not com_numero:
            piso_sem_numero.append(tit)
        linhas.append(_linha(tit, [
            _celula(DIMENSAO[c["dimensao"]]), _celula(_texto(c["nivel_esperado"])), _celula_pratica(l),
            _celula(_pessoas(l["pessoas_elegiveis"]) if com_numero else TRACO),
            _celula(TENDENCIA[tendencia(l, antes.get(("comportamento", c["name"])))] if com_numero else TRACO),
            _celula(T("v3.medido") if c["estado"] == "medido" else EM_CALIBRACAO)],
            destaque=c["name"] in PISO))
    notas = [T("v3.nota_ordem")]
    if piso_sem_numero:
        notas.append(T("v3.nota_piso"))
    return _vista("v3", T("v3.titulo"), T("v3.pergunta"),
                  [T(f"v3.col.{c}") for c in ("dimensao", "nivel_esperado", "praticam", "elegiveis", "tendencia",
                                              "estado")], linhas, notas)


def _v4(nivel_mes, grupos, config) -> dict:
    idx = _indice(nivel_mes, "grupo", "faixa")
    linhas = []
    for g in grupos:
        cels = []
        for f in agregados.FAIXAS_NIVEL:
            l = idx.get((g, f))
            cels.append(_celula(PROTEGIDA if l is None or l["suprimida"] else _pessoas(l["pessoas"])))
        l = idx.get((g, "1"))
        mov = None if l is None else l["movimento_trimestre"]
        cels.append(_celula(T("v4.poucas_reavaliacoes") if mov is None else _pontos(mov)))
        linhas.append(_linha(_nome_do_grupo(g, config), cels))
    return _vista("v4", T("v4.titulo"), T("v4.pergunta"),
                  [FAIXA_NIVEL[f] for f in agregados.FAIXAS_NIVEL]
                  + [T("v4.col.subiram", de=1, para=2, meses=3)],
                  linhas, [SEM_3_E_4, REGUA])


def _v5(cobertura_mes, grupos, config) -> dict:
    idx = _indice(cobertura_mes, "grupo")
    programa = config.get("pessoas_no_programa") or {}
    travas = {t for t, _, _ in _travas(cobertura_mes, config)}
    linhas = []
    for g in grupos:
        if g == agregados.EMPRESA:
            continue
        l = idx.get((g,))
        obs = PROTEGIDA if l is None or l["suprimida"] else _pessoas(l["pessoas_observadas"])
        n = programa.get(g)
        linhas.append(_linha(_nome_do_grupo(g, config), [
            _celula(obs), _celula(_texto(n) if isinstance(n, int) else TRACO),
            _celula(T("v5.acesso") if g in travas else TRACO)]))
    return _vista("v5", T("v5.titulo"), T("v5.pergunta"),
                  [T("v5.col.observadas"), T("v5.col.programa"), T("v5.col.trava")], linhas,
                  [T("v5.nota_razao"), T("v5.nota_projetos")])


def _mes_de(dia: date) -> date:
    return agregados.fim_do_mes(f"{dia.year:04d}-{dia.month:02d}")


def _delta(pratica: list[dict], grupo: str, item_tipo: str, item: str, antes: date, depois: date) -> int | None:
    idx = _indice(pratica, "recorte", "grupo", "item_tipo", "item", "mes_ref")
    a = idx.get(("time", grupo, item_tipo, item, antes.isoformat()))
    d = idx.get(("time", grupo, item_tipo, item, depois.isoformat()))
    if not a or not d or a["suprimida"] or d["suprimida"] or a["versao_catalogo"] != d["versao_catalogo"] \
            or a["versao_catalogo"] == agregados.MISTA:
        return None
    return d["taxa_pessoas"] - a["taxa_pessoas"]


def _janelas_da_frente(f: dict) -> tuple[date, date]:
    """The month of the window ending at the start (the last one closed up to it) and that of the one ending 60 days
    after the end."""
    inicio, fim = date.fromisoformat(str(f["inicio"])[:10]), date.fromisoformat(str(f["fim"])[:10])
    antes = _mes_de(inicio)
    if antes != inicio:
        antes = agregados.meses_antes(antes, 1)
    return antes, _mes_de(fim + timedelta(days=DIAS_DEPOIS_DA_FRENTE))


def _sinal(d: int) -> str:
    return f"+{d}" if d > 0 else str(d)


def _frentes_com_delta(frentes: list[dict], pratica: list[dict], mes: date) -> list[dict]:
    """Each `company_training_focus` row with the target team's Δ and the average Δ of the comparison teams (the visible
    ones without the front, with a number in both windows). Computed here, never in the page."""
    times = sorted({l["grupo"] for l in pratica if l["recorte"] == "time" and l["grupo"] != agregados.OUTROS})
    alvos: dict = {}
    for f in frentes:
        alvos.setdefault(f["frente_id"], set()).add(f["time_id"])
    saida = []
    for f in frentes:
        antes, depois = _janelas_da_frente(f)
        r = {**f, "delta": None, "delta_comparacao": None, "situacao_delta": "sem_alvo"}
        if f["alvo_tipo"] != "nenhum":
            if depois > mes:
                r["situacao_delta"] = "janela_aberta"
            else:
                r["delta"] = _delta(pratica, f["time_id"], f["alvo_tipo"], f["alvo"], antes, depois)
                outros = [d for t in times if t not in alvos[f["frente_id"]]
                          for d in [_delta(pratica, t, f["alvo_tipo"], f["alvo"], antes, depois)] if d is not None]
                if outros:
                    r["delta_comparacao"] = round(sum(outros) / len(outros))
                r["situacao_delta"] = "sem_dados" if r["delta"] is None else \
                    "com_comparacao" if outros else "sem_comparacao"
        saida.append(r)
    return saida


def _v6(frentes_delta: list[dict], catalogo, config) -> dict:
    titulos = {c["name"]: L(c["titulo_pt"], c.get("titulo_en") or c["titulo_pt"]) for c in catalogo}
    linhas = []
    for f in sorted(frentes_delta, key=lambda f: (str(f["inicio"]), f["frente_id"], f["time_id"])):
        alvo = DIMENSAO.get(f["alvo"]) if f["alvo_tipo"] == "dimensao" else titulos.get(f["alvo"], TRACO)
        delta = {"sem_alvo": TRACO, "janela_aberta": T("v6.janela_aberta"),
                 "sem_dados": SEM_DADOS}.get(f["situacao_delta"])
        if delta is None:
            delta = T("v6.pontos", d=_sinal(f["delta"]))
        comp = TRACO if f["situacao_delta"] in ("sem_alvo", "janela_aberta", "sem_dados") else \
            T("v6.sem_comparacao") if f["delta_comparacao"] is None else \
            T("v6.pontos", d=_sinal(f["delta_comparacao"]))
        linhas.append(_linha(_texto(f["frente_id"]), [
            _celula(TIPO_FRENTE[f["tipo"]]), _celula(alvo or TRACO), _celula(_nome_do_grupo(f["time_id"], config)),
            _celula(_texto(f"{str(f['inicio'])[:10]} → {str(f['fim'])[:10]}")),
            _celula(SITUACAO_FRENTE[f["situacao"]]), _celula(delta), _celula(comp)]))
    return _vista("v6", T("v6.titulo"), T("v6.pergunta"),
                  [T(f"v6.col.{c}") for c in ("tipo", "alvo", "time", "datas", "situacao", "delta_time",
                                              "delta_outros")], linhas, [COMPARACAO])


# the funnel (D107): the stages of `projeto_funil` (`plataforma/tabelas/funil.py`, written anew here, D-P23)
ETAPA_FUNIL = {e: T(f"funil.etapa.{e}") for e in ("contou_uma_dor", "abriu_projeto", "entender", "sabatina",
                                                  "planejar", "construir", "validar", "publicar", "concluido")}
FAIXA_FUNIL = T("funil.faixa")
REGISTRO_NOTA = T("funil.registro_nota")
SESSOES_MINIMO = 20  # below this, the first stage (in sessions) stays hidden


def _funil_do_mes(linhas: list[dict], fim: date) -> list[dict]:
    """The month snapshot (`mes_foto`, G3): the job rewrites only the current month's; a closed month's stays as it was."""
    return [l for l in linhas if l["mes_foto"] == fim.isoformat()[:7]]


def _rotulo_funil(mes: str, degrau: str) -> dict:
    if degrau == "todos":
        return T("funil.rotulo_todos", mes=mes)
    if degrau == "a_definir":
        return T("funil.rotulo_a_definir", mes=mes)
    return T("funil.rotulo_degrau", mes=mes, degrau=degrau)


def _quantos(faixa_texto: str | None) -> dict | None:
    """The band (R5) of stalled or abandoned; nothing below 5 (the `<5` band includes zero)."""
    return None if faixa_texto in (None, "0", "<5") else _pessoas(faixa_texto)


def _celula_funil(l: dict | None, anterior: dict | None) -> dict:
    if l is None:
        return _celula(TRACO)
    if l["fonte"] == "sem_dado":
        return _celula(SEM_DADOS)
    if l["suprimida"]:
        return _celula(PROTEGIDA)
    if l["chegaram"] is None:
        n = _pessoas(l["chegaram_faixa"])
    else:
        n = _texto(l["chegaram"])
    unidade = T("funil.unidade." + (l["unidade"] if l["unidade"] in ("sessoes", "usuarios") else "outra"))
    partes = [T("funil.chegaram", n=n, unidade=unidade)]
    # the ratio only with both cells visible, in the same unit (F2)
    if anterior and not anterior["suprimida"] and anterior["unidade"] == l["unidade"] and anterior["chegaram"] \
            and l["chegaram"] is not None:
        partes.append(T("funil.razao", x=_de_cada_10(100 * l["chegaram"] // anterior["chegaram"]), dez=DEZ))
    for campo in ("parados", "desistiram"):
        q = _quantos(l.get(campo))
        if q:
            partes.append(T(f"funil.{campo}", n=q))
    return _celula(_juntar(partes))


def _juntar(partes: list[dict]) -> dict:
    return {i: "; ".join(p[i] for p in partes) for i in IDIOMAS_DO_PAINEL}


def _reais(centavos: int) -> dict:
    """The value with each language's separator (pt with a dot for thousands and a comma for cents)."""
    inteiro, resto = divmod(int(centavos), 100)
    pt, en = f"{inteiro:,}".replace(",", ".") + f",{resto:02d}", f"{inteiro:,}.{resto:02d}"
    return T("funil.reais", valor=L(pt, en))


def _celula_tempo(l: dict | None) -> dict:
    if l is None:
        return _celula(TRACO)
    if l["suprimida"]:
        return _celula(PROTEGIDA)
    dias, custo = l["mediana_dias_ate_chegar"], l["mediana_custo_centavos_brl"]
    if dias is None and custo is None:
        return _celula(TRACO)
    partes = []
    if dias is not None:
        partes.append(T("funil.dia", n=dias))
    if custo is not None:
        partes.append(_reais(custo))
    return _celula(_juntar(partes))


def _vistas_funil(funil_mes: list[dict], dias_parado: int | None) -> list[dict]:
    idx = {(l["mes_inicio"], l["degrau"], l["etapa"]): l for l in funil_mes}
    # from the newest month to the oldest; in each month, the first stage, the step to be defined and the steps
    ordem = {"todos": 0, "a_definir": 1}
    chaves = sorted({(l["mes_inicio"], l["degrau"]) for l in funil_mes}, key=lambda k: (ordem.get(k[1], 2), k[1]))
    chaves = sorted(chaves, key=lambda k: k[0], reverse=True)
    etapas = list(ETAPA_FUNIL)
    linhas, tempo, sessoes = [], [], False
    for mes, degrau in chaves:
        celulas, anterior = [], None
        for e in etapas:
            l = idx.get((mes, degrau, e))
            celulas.append(_celula_funil(l, anterior))
            anterior = l
            sessoes = sessoes or bool(l and l["unidade"] == "sessoes" and not l["suprimida"]
                                      and l["fonte"] != "sem_dado")
        linhas.append(_linha(_rotulo_funil(mes, degrau), celulas))
        if degrau != "todos":
            tempo.append(_linha(_rotulo_funil(mes, degrau), [_celula_tempo(idx.get((mes, degrau, e)))
                                                              for e in etapas[1:]]))
    parado = T("funil.parado_dias", n=dias_parado) if dias_parado else T("funil.parado")
    k = agregados.K
    notas = [T("funil.nota_donos", k=k), T("funil.nota_chegar"), parado, T("funil.nota_parados", k=k),
             T("funil.nota_desistiu")]
    if sessoes:
        notas.append(T("funil.nota_sessoes", n=SESSOES_MINIMO))
    if any(l["etapa"] == "contou_uma_dor" and l["fonte"] == "sem_dado" for l in funil_mes):
        notas.append(T("funil.nota_sem_dado"))
    notas.append(REGISTRO_NOTA)
    return [
        _vista("funil", T("funil.titulo"), T("funil.pergunta"),
               [ETAPA_FUNIL[e] for e in etapas], linhas, notas, faixa=FAIXA_FUNIL),
        _vista("funil_tempo", T("funil_tempo.titulo"), T("funil_tempo.pergunta"),
               [ETAPA_FUNIL[e] for e in etapas[1:]], tempo,
               [T("funil_tempo.nota", k=k), REGISTRO_NOTA], faixa=FAIXA_FUNIL),
    ]


def dados(tabelas: dict[str, list[dict]], catalogo: list[dict], config: dict | None, mes_ref) -> dict:
    """The `painel-capacitacao/1` of `mes_ref`, from the company tables (of one or more months)."""
    config = config or {}
    fim = agregados.fim_do_mes(mes_ref)
    mes, antes = fim.isoformat(), agregados.meses_antes(fim, agregados.MESES_TENDENCIA).isoformat()
    da_empresa = {d: _de_volta(tabelas.get(t, [])) for t, d in TABELAS_DA_EMPRESA.items()}
    pratica = da_empresa["pratica"]
    pratica_mes, pratica_antes = _do_mes(pratica, mes), _do_mes(pratica, antes)
    cobertura_mes = _do_mes(da_empresa["cobertura"], mes)
    nivel_mes = _do_mes(da_empresa["nivel"], mes)
    grupos = _grupos_do_mes(cobertura_mes)
    lacunas = _lacunas(pratica_mes)
    frentes = _frentes_com_delta(da_empresa["frente"], pratica, fim)
    gravado = sorted({str(l["gravado_em"]) for l in pratica_mes + cobertura_mes if l.get("gravado_em")})
    versoes = sorted({l["versao_catalogo"] for l in pratica_mes if l.get("versao_catalogo")})
    funil_mes = _funil_do_mes(tabelas.get("projeto_funil", []), fim)
    funil = _vistas_funil(funil_mes, funil_mes[0].get("dias_parado")) if funil_mes else []
    return {
        "esquema": ESQUEMA, "mes_ref": mes, "janela_inicio": (fim - timedelta(days=agregados.JANELA_DIAS)).isoformat(),
        "versao_catalogo": versoes[0] if len(versoes) == 1 else None,
        "atualizado_em": gravado[-1] if gravado else None,
        "empresa": str(config["empresa"]) if config.get("empresa") else None,
        "titulo": T("titulo"),
        "topo": [_topo_forte_fraco(pratica_mes), _topo_trava(cobertura_mes, config),
                 _topo_sugestao(lacunas, config)],
        "faixa": FAIXA,
        "lacunas": [T("lacuna", time=_nome_do_grupo(l["grupo"], config), dim=DIMENSAO[l["item"]],
                      x=_de_cada_10(l["taxa_pessoas"]), dez=DEZ) for l in lacunas[:2]],
        "lacunas_nota": LACUNAS_NOTA,
        "vistas": [_v1(cobertura_mes, grupos, config), _v2(pratica_mes, grupos, config),
                   _v3(pratica_mes, pratica_antes, catalogo), _v4(nivel_mes, grupos, config),
                   _v5(cobertura_mes, grupos, config), _v6(frentes, catalogo, config)] + funil,
        "rodape": RODAPE,
    }


def _escapar(texto: str) -> str:
    """The JSON inside `<script>`: nothing that closes the tag or breaks the JavaScript line (like `andamento.py`)."""
    return (texto.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def pagina(d: dict, modelo: str | Path = MODELO) -> str:
    """The template with the data block replaced. The template must have exactly one block."""
    html = Path(modelo).read_bytes().decode("utf-8").replace("\r\n", "\n")
    if len(BLOCO.findall(html)) != 1:
        raise ValueError("o modelo do painel deve ter exatamente um bloco de dados")
    corpo = _escapar(json.dumps(d, ensure_ascii=False, separators=(",", ":")))
    return BLOCO.sub(lambda m: m.group(1) + corpo + m.group(3), html)


def gravar(d: dict, destino: str | Path, modelo: str | Path = MODELO) -> Path:
    """Saves the page outside git (the dashboard has company data), in LF. Inside a repository, ValueError."""
    destino = Path(destino)
    if relatorio.dentro_de_git(destino):
        raise ValueError("o painel não se grava dentro de um repositório git")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(pagina(d, modelo).encode("utf-8"))
    return destino


def relatorio_mensal(d: dict) -> str:
    """The month report, in Markdown (PT): the three sentences, the band, the two largest gaps, the fronts and the
    fixed footer. No new number: everything comes from `dados`."""
    saida = [f"# {d['titulo']['pt']}: {d['mes_ref'][:7]}", ""]
    if d.get("empresa"):
        saida += [f"{d['empresa']}.", ""]
    saida += [f"{i}. {t['pt']}" for i, t in enumerate(d["topo"], 1)]
    def tx(chave: str, **valores) -> str:
        return textos.text(PREFIXO + chave, "pt", **valores)

    saida += ["", f"> {d['faixa']['pt']}", "", f"## {tx('relatorio.lacunas')}", "", d["lacunas_nota"]["pt"], ""]
    saida += [f"- {l['pt']}" for l in d["lacunas"]] or [f"- {tx('relatorio.sem_lacuna')}"]
    v6 = next(v for v in d["vistas"] if v["id"] == "v6")
    if v6["linhas"]:
        saida += ["", f"## {tx('relatorio.frentes')}", ""]
        for l in v6["linhas"]:
            c = [x["texto"]["pt"] for x in l["celulas"]]
            saida.append("- " + tx("relatorio.frente", frente=l["rotulo"]["pt"], tipo=c[0], alvo=c[1], time=c[2],
                                   situacao=c[4], delta=c[5], comparacao=c[6]))
        saida.append(f"- {COMPARACAO['pt']}")
    saida += ["", "---", "", d["rodape"]["pt"]]
    return "\n".join(saida) + "\n"
