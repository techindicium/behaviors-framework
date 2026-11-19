"""O painel de capacitação da empresa (M26, frente 3c; `painel-empresa.md` §1 a §7), no modelo do painel de andamento
(D45, D47, D51): **o código calcula, a página não calcula nada**, sem rede, com o botão PT | EN e tokens neutros.

- `dados(tabelas, catalogo, config, mes_ref)` devolve o `painel-capacitacao/1`, só com o que as tabelas da empresa
  têm (`agregados.py`, de um ou mais meses: a tendência e o Δ das frentes leem o mês de 3 meses antes e os das
  frentes). Traz o topo (três frases montadas aqui, em PT e EN), a faixa fixa, as vistas V1 a V6 (a V7 é da 3e), o
  rodapé e as duas maiores lacunas. Cada vista é uma tabela pronta: rótulos, células com o texto e a intensidade da
  cor (sobre a prática, nunca sobre o time), notas;
- `gravar(dados, destino)` troca o único bloco `<script type="application/json" id="bep-painel">` do modelo
  (`assets/painel-capacitacao.html`) e grava fora de git;
- `relatorio_mensal(dados)` é o Markdown do mês: as três frases, as duas maiores lacunas, as frentes e o rodapé fixo.

A configuração da Instalação (`config`, tudo opcional): `empresa` (o nome no cabeçalho), `times` ({time_id: nome}),
`pessoas_no_programa` ({time_id: quantas}, para a V5 e a trava), `frentes_sugeridas` ({dimensão: {pt, en}}).

Imports: só a biblioteca padrão e o módulo; nada de `bep/` (D-P23): o escape do bloco é o do `andamento.py`, escrito
de novo.
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path

import agregados
import contrato
import relatorio

ESQUEMA = "painel-capacitacao/1"
AQUI = Path(__file__).resolve().parent
MODELO = AQUI / "assets" / "painel-capacitacao.html"
BLOCO = re.compile(r'(<script type="application/json" id="bep-painel">)(.*?)(</script>)', re.S)
DIAS_DEPOIS_DA_FRENTE = 60
TENDENCIA_PONTOS = 10
# o piso de governança (painel V3): os dois behaviors de nível 1 cujo risco é da empresa
PISO = ("pessoa-protege-dado-sensivel", "pessoa-ve-antes-de-mandar-agir")


def L(pt: str, en: str) -> dict:
    return {"pt": pt, "en": en}


FAIXA = L("Prática observada nas conversas com a IA, de quem aceitou participar. Não é proficiência testada nem valor "
          "de negócio. Serve para capacitar, nunca para avaliar pessoas. Sem nomes; grupos pequenos não aparecem.",
          "Practice observed in conversations with AI, from people who agreed to take part. It is not tested "
          "proficiency nor business value. It is for enablement, never for evaluating people. No names; small groups "
          "are not shown.")
RODAPE = L("O relatório nunca cita pessoas e não serve para avaliação de desempenho. Mostra onde a empresa precisa de "
           "apoio.",
           "The report never names people and is not for performance reviews. It shows where the company needs "
           "support.")
SEM_3_E_4 = L("O catálogo de hoje não alcança os níveis 3 e 4: esta vista mostra só até o 2.",
              "Today's catalogue does not reach levels 3 and 4: this view only goes up to 2.")
REGUA = L("O nível é uma régua interna de capacitação, em teste. Nunca é meta.",
          "The level is an internal enablement scale, under test. It is never a target.")
# ao lado das duas maiores lacunas (V-2 da 7a na 3c: a lista não vira ranking dos times de baixo)
LACUNAS_NOTA = L("Não compara times; mostra onde a capacitação ajuda mais.",
                 "It does not compare teams; it shows where enablement helps most.")
COMPARACAO = L("Comparação, não prova: outras coisas também mudaram no período.",
               "Comparison, not proof: other things also changed in the period.")
DIMENSAO = {"delegar": L("Delegar", "Delegate"), "descrever": L("Descrever", "Describe"),
            "verificar": L("Verificar", "Verify"), "responder": L("Responder", "Respond")}
FAIXA_NIVEL = {"1": L("Nível 1", "Level 1"), "2_ou_mais": L("2 ou mais", "2 or more"),
               "sem_evidencia": L("Sem evidência", "No evidence")}
TENDENCIA = {"subiu": L("subiu", "up"), "caiu": L("caiu", "down"), "estavel": L("estável", "stable"),
             "poucos_dados": L("poucos dados", "too little data"),
             "catalogo_diferente": L("catálogo mudou", "catalogue changed")}
TIPO_FRENTE = {"workshop": L("Oficina", "Workshop"), "trilha": L("Trilha", "Learning path"),
               "champions": L("Champions", "Champions"), "desafio": L("Desafio", "Challenge"),
               "tempo_protegido": L("Tempo protegido", "Protected time"), "acesso": L("Acesso", "Access")}
SITUACAO_FRENTE = {"planejada": L("planejada", "planned"), "em_andamento": L("em andamento", "in progress"),
                   "concluida": L("concluída", "done"), "cancelada": L("cancelada", "cancelled")}
# toda célula escondida para proteger (S1-d da 7a na 3c): um texto só, que não diz o motivo nem dá um teto
PROTEGIDA = L("oculta, para proteger um grupo pequeno", "hidden, to protect a small group")
EM_CALIBRACAO = L("em calibração", "calibrating")
SEM_DADOS = L("sem dados", "no data")
TRACO = L("—", "—")


def _texto(v) -> dict:
    return L(str(v), str(v))


def _pessoas(faixa_texto: str | None) -> dict:
    """A contagem em faixa (R5) nas duas línguas."""
    if faixa_texto is None:
        return PROTEGIDA
    if faixa_texto == "0":
        return L("nenhuma pessoa", "no one")
    if faixa_texto == "<5":
        return L("até 4", "up to 4")
    if "-" in faixa_texto:
        a, b = faixa_texto.split("-")
        return L(f"{a} a {b}", f"{a} to {b}")
    return _texto(faixa_texto)


def _de_cada_10(taxa: int) -> int:
    return (taxa + 5) // 10


def _intensidade(taxa: int | None) -> int | None:
    """A cor vai sobre a prática (mais gente pratica, cor mais forte), de 0 a 4; nula sem número."""
    return None if taxa is None else min(4, taxa // 20)


def _celula_pratica(l: dict | None) -> dict:
    if l is None:
        return {"texto": SEM_DADOS, "intensidade": None}
    if l["motivo_supressao"] == "em_calibracao":
        return {"texto": EM_CALIBRACAO, "intensidade": None}
    if l["suprimida"]:
        return {"texto": PROTEGIDA, "intensidade": None}
    x = _de_cada_10(l["taxa_pessoas"])
    return {"texto": L(f"{x} de cada 10 praticam", f"{x} in 10 practise"), "intensidade": _intensidade(l["taxa_pessoas"])}


def _celula(texto: dict) -> dict:
    return {"texto": texto, "intensidade": None}


def _nome_do_grupo(grupo: str, config: dict) -> dict:
    if grupo == agregados.EMPRESA:
        return L("Empresa", "Company")
    if grupo == agregados.OUTROS:
        return L("Outros times", "Other teams")
    nome = (config.get("times") or {}).get(grupo)
    if isinstance(nome, dict):
        return L(str(nome.get("pt") or grupo), str(nome.get("en") or nome.get("pt") or grupo))
    return _texto(nome or grupo)


def _do_mes(linhas: list[dict], mes: str) -> list[dict]:
    return [l for l in linhas if str(l["mes_ref"])[:10] == mes]


def _grupos_do_mes(cobertura: list[dict]) -> list[str]:
    """Empresa primeiro; depois os times em ordem alfabética e `outros_times` no fim (nunca ranking)."""
    times = [l["grupo"] for l in cobertura if l["recorte"] == "time"]
    return [agregados.EMPRESA] + agregados._ordem_dos_grupos(times)


def _indice(linhas: list[dict], *campos) -> dict:
    return {tuple(l[c] for c in campos): l for l in linhas}


def tendencia(agora: dict | None, antes: dict | None) -> str:
    """R8: as duas janelas com número, o mesmo catálogo e 10 pontos ou mais de diferença; senão `estavel`, ou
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
        return L("Ainda não há duas dimensões com número: os behaviors estão em calibração ou têm poucas pessoas.",
                 "There are not yet two dimensions with a number: the behaviours are calibrating or have too few "
                 "people.")
    ordem = contrato.DIMENSOES.index
    forte = max(dims, key=lambda l: (l["taxa_pessoas"], -ordem(l["item"])))
    fraco = min(dims, key=lambda l: (l["taxa_pessoas"], ordem(l["item"])))
    f, w = DIMENSAO[forte["item"]], DIMENSAO[fraco["item"]]
    x, y = _de_cada_10(forte["taxa_pessoas"]), _de_cada_10(fraco["taxa_pessoas"])
    return L(f"A empresa é mais forte em {f['pt']} ({x} de cada 10 pessoas praticam) e mais fraca em {w['pt']} "
             f"({y} de cada 10).",
             f"The company is strongest in {f['en']} ({x} in 10 people practise) and weakest in {w['en']} "
             f"({y} in 10).")


def _teto_da_faixa(faixa_texto: str | None) -> int | None:
    if faixa_texto is None:
        return None
    if faixa_texto == "<5":
        return agregados.K - 1
    return int(faixa_texto.split("-")[-1])


def _travas(cobertura_mes: list[dict], config: dict) -> list[tuple[str, int, int]]:
    """[(time, teto das pessoas observadas, pessoas no programa)] dos times em que, mesmo no teto da faixa, menos da
    metade do programa aparece nas conversas."""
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
        return L("Sem a lista de pessoas no programa, o painel não vê trava de acesso.",
                 "Without the list of people in the programme, the dashboard cannot see access barriers.")
    travas = _travas(cobertura_mes, config)
    if not travas:
        return L("Nenhum time tem trava de acesso no período.", "No team has an access barrier in the period.")
    nome = _nome_do_grupo(travas[0][0], config)
    return L(f"Em {nome['pt']}, a maior trava é acesso, e não prática: só uma parte pequena das pessoas do programa "
             f"aparece nas conversas observadas.",
             f"In {nome['en']}, the main barrier is access, not practice: only a small share of the people in the "
             f"programme appear in the observed conversations.")


def _lacunas(pratica_mes: list[dict]) -> list[dict]:
    """As células time × dimensão com número, da menor prática para a maior (sem `outros_times`)."""
    ordem = contrato.DIMENSOES.index
    cels = [l for l in pratica_mes if l["recorte"] == "time" and l["grupo"] != agregados.OUTROS
            and l["item_tipo"] == "dimensao" and not l["suprimida"]]
    return sorted(cels, key=lambda l: (l["taxa_pessoas"], ordem(l["item"]), l["grupo"]))


def _topo_sugestao(lacunas: list[dict], config: dict) -> dict:
    if not lacunas:
        return L("Sem lacuna com número no período: nenhuma sugestão.",
                 "No gap with a number in the period: no suggestion.")
    l = lacunas[0]
    nome, dim = _nome_do_grupo(l["grupo"], config), DIMENSAO[l["item"]]
    frente = (config.get("frentes_sugeridas") or {}).get(l["item"])
    if isinstance(frente, dict) and frente.get("pt"):
        f = L(str(frente["pt"]), str(frente.get("en") or frente["pt"]))
    else:
        f = L(f"uma frente de {dim['pt']}", f"an initiative on {dim['en']}")
    return L(f"Sugestão: {f['pt']} para {nome['pt']} (a lacuna maior em {dim['pt']}).",
             f"Suggestion: {f['en']} for {nome['en']} (the largest gap in {dim['en']}).")


def _vista(id_: str, titulo: dict, pergunta: dict, colunas: list[dict], linhas: list[dict],
           notas: list[dict] = (), faixa: dict = FAIXA) -> dict:
    return {"id": id_, "titulo": titulo, "pergunta": pergunta, "faixa": faixa, "colunas": colunas,
            "linhas": linhas, "notas": list(notas)}


def _linha(rotulo: dict, celulas: list[dict], destaque: bool = False) -> dict:
    return {"rotulo": rotulo, "celulas": celulas, "destaque": destaque}


def _pontos(v) -> dict:
    return TRACO if v is None else L(f"{v}%", f"{v}%")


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
            n = _nome_do_grupo(g, config)
            notas.append(L(f"{n['pt']}: poucas pessoas observadas; não concluir nada sobre o time. O primeiro passo é "
                           f"acesso ou fonte, e não oficina.",
                           f"{n['en']}: few people observed; draw no conclusion about the team. The first step is "
                           f"access or source, not a workshop."))
        if l["nao_confiaveis"] is not None and 3 * l["nao_confiaveis"] > 100:
            notas.append(L(f"{_nome_do_grupo(g, config)['pt']}: mais de um terço das conversas não é confiável; a "
                           f"fonte precisa de N2.",
                           f"{_nome_do_grupo(g, config)['en']}: over a third of the conversations are unreliable; "
                           f"the source needs N2."))
    empresa = idx.get((agregados.EMPRESA,))
    if empresa and not empresa["suprimida"]:
        a = _pessoas(empresa["pessoas_com_aceite"])
        notas.insert(0, L(f"Pessoas com aceite, na empresa inteira: {a['pt']}. A adesão por time não aparece.",
                          f"People who agreed, across the company: {a['en']}. Take-up by team is not shown."))
    return _vista("v1", L("O que o painel enxerga", "What the dashboard sees"),
                  L("Quanto da empresa este painel enxerga, e de que fontes?",
                    "How much of the company does this dashboard see, and from which sources?"),
                  [L("Pessoas observadas", "People observed"),
                   L("Conversas julgadas (das recebidas)", "Conversations judged (of those received)"),
                   L("Não confiáveis", "Unreliable"), L("Fontes", "Sources"),
                   L("Conduzidas pelo BEP (das ocorrências, à parte)", "Guided by BEP (of occurrences, kept apart)")],
                  linhas, notas)


def _v2(pratica_mes, grupos, config) -> dict:
    idx = _indice([l for l in pratica_mes if l["item_tipo"] == "dimensao"], "grupo", "item")
    linhas = [_linha(_nome_do_grupo(g, config), [_celula_pratica(idx.get((g, d))) for d in contrato.DIMENSOES])
              for g in grupos]
    return _vista("v2", L("O mapa de práticas", "Practice map"),
                  L("Em que dimensão cada time já é forte e onde é fraco?",
                    "In which dimension is each team already strong, and where is it weak?"),
                  [DIMENSAO[d] for d in contrato.DIMENSOES], linhas,
                  [L("A cor mais forte quer dizer mais gente praticando, nunca time melhor.",
                     "A stronger colour means more people practising, never a better team.")])


def _v3(pratica_mes, pratica_antes, catalogo) -> dict:
    agora = _indice([l for l in pratica_mes if l["recorte"] == agregados.EMPRESA], "item_tipo", "item")
    antes = _indice([l for l in pratica_antes if l["recorte"] == agregados.EMPRESA], "item_tipo", "item")
    ordem = contrato.DIMENSOES.index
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
            _celula(L("medido", "measured") if c["estado"] == "medido" else EM_CALIBRACAO)],
            destaque=c["name"] in PISO))
    notas = [L("As linhas vão pela dimensão e pelo nível esperado, nunca pela taxa.",
               "Rows follow the dimension and the expected level, never the rate.")]
    if piso_sem_numero:
        notas.append(L("O piso de governança não está sendo visto: falta a fonte. A ação é de fonte, e não de "
                       "oficina.",
                       "The governance floor is not being seen: the source is missing. The action is on the "
                       "source, not a workshop."))
    return _vista("v3", L("As boas práticas, uma a uma", "Good practices, one by one"),
                  L("Quais boas práticas a empresa já tem e quais ainda não?",
                    "Which good practices does the company already have, and which not yet?"),
                  [L("Dimensão", "Dimension"), L("Nível esperado", "Expected level"),
                   L("Pessoas que praticam", "People who practise"), L("Pessoas elegíveis", "Eligible people"),
                   L("Tendência", "Trend"), L("Estado", "Status")], linhas, notas)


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
        cels.append(_celula(L("poucas reavaliações ou oculto", "few reassessments, or hidden") if mov is None
                            else _pontos(mov)))
        linhas.append(_linha(_nome_do_grupo(g, config), cels))
    return _vista("v4", L("Os níveis observados", "Observed levels"),
                  L("Onde as pessoas estão na régua de capacitação, e a régua está se movendo?",
                    "Where are people on the enablement scale, and is it moving?"),
                  [FAIXA_NIVEL[f] for f in agregados.FAIXAS_NIVEL]
                  + [L("Subiram de 1 para 2 ou mais (3 meses)", "Moved from 1 to 2 or more (3 months)")],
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
            _celula(L("acesso", "access") if g in travas else TRACO)]))
    return _vista("v5", L("As travas", "Barriers"),
                  L("O que segura o uso em cada time é falta de prática ou falta de acesso?",
                    "Is what holds back use in each team a lack of practice or a lack of access?"),
                  [L("Pessoas observadas", "People observed"), L("Pessoas no programa", "People in the programme"),
                   L("Trava", "Barrier")], linhas,
                  [L("A razão mistura não usar, não ter acesso e ter recusado o aceite; não é adesão.",
                     "The ratio mixes not using, not having access and having declined; it is not take-up."),
                   L("Projetos parados por etapa: dependem do BEP e não estão ligados nesta versão.",
                     "Stalled projects by stage: they depend on BEP and are not connected in this version.")])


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
    """O mês da janela que termina no início (o último fechado até ele) e o da que termina 60 dias depois do fim."""
    inicio, fim = date.fromisoformat(str(f["inicio"])[:10]), date.fromisoformat(str(f["fim"])[:10])
    antes = _mes_de(inicio)
    if antes != inicio:
        antes = agregados.meses_antes(antes, 1)
    return antes, _mes_de(fim + timedelta(days=DIAS_DEPOIS_DA_FRENTE))


def _sinal(d: int) -> str:
    return f"+{d}" if d > 0 else str(d)


def _frentes_com_delta(frentes: list[dict], pratica: list[dict], mes: date) -> list[dict]:
    """Cada linha de `capacitacao_frente` com o Δ do time-alvo e o Δ médio dos times de comparação (os visíveis sem a
    frente, com número nas duas janelas). Calculado aqui, nunca na página."""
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
        delta = {"sem_alvo": TRACO, "janela_aberta": L("a janela de depois ainda não fechou",
                                                       "the after window has not closed yet"),
                 "sem_dados": SEM_DADOS}.get(f["situacao_delta"])
        if delta is None:
            delta = L(f"{_sinal(f['delta'])} pontos", f"{_sinal(f['delta'])} points")
        comp = TRACO if f["situacao_delta"] in ("sem_alvo", "janela_aberta", "sem_dados") else \
            L("sem comparação", "no comparison") if f["delta_comparacao"] is None else \
            L(f"{_sinal(f['delta_comparacao'])} pontos", f"{_sinal(f['delta_comparacao'])} points")
        linhas.append(_linha(_texto(f["frente_id"]), [
            _celula(TIPO_FRENTE[f["tipo"]]), _celula(alvo or TRACO), _celula(_nome_do_grupo(f["time_id"], config)),
            _celula(_texto(f"{str(f['inicio'])[:10]} → {str(f['fim'])[:10]}")),
            _celula(SITUACAO_FRENTE[f["situacao"]]), _celula(delta), _celula(comp)]))
    return _vista("v6", L("As frentes e o que mudou depois", "Initiatives and what changed afterwards"),
                  L("O que a empresa fez em capacitação, e a prática mudou depois?",
                    "What did the company do on enablement, and did practice change afterwards?"),
                  [L("Tipo", "Type"), L("Alvo", "Target"), L("Time", "Team"), L("Datas", "Dates"),
                   L("Situação", "Status"), L("Δ no time", "Δ in the team"),
                   L("Δ nos outros times", "Δ in other teams")], linhas, [COMPARACAO])


# o funil (D107): as etapas da `projeto_funil` (`plataforma/tabelas/funil.py`, escritas de novo aqui, D-P23)
ETAPA_FUNIL = {"contou_uma_dor": L("Contou uma dor", "Told a pain point"),
               "abriu_projeto": L("Abriu projeto", "Opened a project"), "entender": L("Entender", "Understand"),
               "sabatina": L("Sabatina", "Grilling"), "planejar": L("Planejar", "Plan"),
               "construir": L("Construir", "Build"), "validar": L("Validar", "Validate"),
               "publicar": L("Publicar", "Publish"), "concluido": L("Concluído", "Done")}
FAIXA_FUNIL = L("Projetos do BEP, pelo registro da empresa. Conta projetos e donos de projeto, nunca uma pessoa.",
                "BEP projects, from the company registry. It counts projects and project owners, never a person.")
REGISTRO_NOTA = L("O funil protege quem vê este painel; quem tem acesso ao registro da empresa vê os projetos.",
                  "The funnel protects those who see this dashboard; anyone with access to the company registry "
                  "sees the projects.")


def _funil_do_mes(linhas: list[dict], fim: date) -> list[dict]:
    """A foto do mês (`mes_foto`, G3): o job regrava só a do mês corrente; a de um mês fechado fica como estava."""
    return [l for l in linhas if l["mes_foto"] == fim.isoformat()[:7]]


def _rotulo_funil(mes: str, degrau: str) -> dict:
    if degrau == "todos":
        return L(f"{mes}, todas as conversas", f"{mes}, all conversations")
    if degrau == "a_definir":
        return L(f"{mes}, degrau a definir", f"{mes}, step not chosen yet")
    return L(f"{mes}, degrau {degrau}", f"{mes}, step {degrau}")


def _quantos(faixa_texto: str | None) -> dict | None:
    """A faixa (R5) de parados ou desistentes; nada abaixo de 5 (a faixa `<5` inclui o zero)."""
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
    unidade = {"sessoes": L("sessões", "sessions"), "usuarios": L("usuários", "users")}.get(
        l["unidade"], L("chegaram", "reached"))
    pt, en = [f"{n['pt']} {unidade['pt']}"], [f"{n['en']} {unidade['en']}"]
    # a razão só com as duas células à vista, na mesma unidade (F2)
    if anterior and not anterior["suprimida"] and anterior["unidade"] == l["unidade"] and anterior["chegaram"] \
            and l["chegaram"] is not None:
        x = _de_cada_10(100 * l["chegaram"] // anterior["chegaram"])
        pt.append(f"{x} de cada 10 da etapa anterior")
        en.append(f"{x} in 10 from the previous step")
    for campo, rot in (("parados", L("parados", "stalled")), ("desistiram", L("desistiram", "gave up"))):
        q = _quantos(l.get(campo))
        if q:
            pt.append(f"{q['pt']} {rot['pt']}")
            en.append(f"{q['en']} {rot['en']}")
    return _celula(L("; ".join(pt), "; ".join(en)))


def _reais(centavos: int) -> dict:
    inteiro, resto = divmod(int(centavos), 100)
    return L(f"R$ {inteiro:,}".replace(",", ".") + f",{resto:02d}", f"BRL {inteiro:,}.{resto:02d}")


def _celula_tempo(l: dict | None) -> dict:
    if l is None:
        return _celula(TRACO)
    if l["suprimida"]:
        return _celula(PROTEGIDA)
    dias, custo = l["mediana_dias_ate_chegar"], l["mediana_custo_centavos_brl"]
    if dias is None and custo is None:
        return _celula(TRACO)
    pt, en = [], []
    if dias is not None:
        pt.append(f"dia {dias}")
        en.append(f"day {dias}")
    if custo is not None:
        r = _reais(custo)
        pt.append(r["pt"])
        en.append(r["en"])
    return _celula(L("; ".join(pt), "; ".join(en)))


def _vistas_funil(funil_mes: list[dict], dias_parado: int | None) -> list[dict]:
    idx = {(l["mes_inicio"], l["degrau"], l["etapa"]): l for l in funil_mes}
    # do mês mais novo para o mais antigo; em cada mês, a primeira etapa, o degrau a definir e os degraus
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
    parado = L(f"Parado: sem movimento no registro há {dias_parado} dias ou mais.",
               f"Stalled: no movement in the registry for {dias_parado} days or more.") if dias_parado else \
        L("Parado: sem movimento no registro.", "Stalled: no movement in the registry.")
    notas = [L("Cada célula conta projetos de pelo menos 5 donos diferentes; com menos, fica oculta. A oculta é "
               "sempre o fim da linha, e não há totais.",
               "Each cell counts projects from at least 5 different owners; with fewer, it is hidden. A hidden "
               "cell is always the end of the row, and there are no totals."),
             L("Chegar a uma etapa conta também as anteriores. Vale a última situação do projeto.",
               "Reaching a step also counts the earlier ones. The project's latest status is what counts."),
             parado,
             L("Parados e desistentes só aparecem a partir de 5 na etapa.",
               "Stalled and given-up projects only show from 5 in the step."),
             L("Desistiu: o projeto foi encerrado a pedido. Concluído não é parado nem desistiu.",
               "Gave up: the project was closed on request. Done is neither stalled nor gave up.")]
    if sessoes:
        notas.append(L("A primeira etapa está em sessões, não pessoas; abaixo de 20, fica oculta.",
                       "The first step is in sessions, not people; below 20, it is hidden."))
    if any(l["etapa"] == "contou_uma_dor" and l["fonte"] == "sem_dado" for l in funil_mes):
        notas.append(L("A primeira etapa fica sem dados enquanto a ferramenta de monitoramento não lista as chamadas de "
                       "todas as sessões.",
                       "The first step has no data while the monitoring tool does not list the calls of every "
                       "session."))
    notas.append(REGISTRO_NOTA)
    return [
        _vista("funil", L("Onde os projetos param", "Where projects stop"),
               L("De quem começa, quantos chegam a cada etapa, e onde param ou desistem?",
                 "Of those who start, how many reach each step, and where do they stall or give up?"),
               [ETAPA_FUNIL[e] for e in etapas], linhas, notas, faixa=FAIXA_FUNIL),
        _vista("funil_tempo", L("Tempo e custo por etapa", "Time and cost per step"),
               L("Quantos dias levam até cada etapa, e quanto custa cada uma?",
                 "How many days does it take to reach each step, and what does each one cost?"),
               [ETAPA_FUNIL[e] for e in etapas[1:]], tempo,
               [L("Medianas, só com 5 projetos ou mais. Dias contados do início do projeto; custo do uso na "
                  "etapa, por projeto.",
                  "Medians, only with 5 projects or more. Days counted from the project's start; usage cost in "
                  "the step, per project."), REGISTRO_NOTA], faixa=FAIXA_FUNIL),
    ]


def dados(tabelas: dict[str, list[dict]], catalogo: list[dict], config: dict | None, mes_ref) -> dict:
    """O `painel-capacitacao/1` do `mes_ref`, das tabelas da empresa (de um ou mais meses)."""
    config = config or {}
    fim = agregados.fim_do_mes(mes_ref)
    mes, antes = fim.isoformat(), agregados.meses_antes(fim, agregados.MESES_TENDENCIA).isoformat()
    pratica = tabelas.get("capacitacao_pratica", [])
    pratica_mes, pratica_antes = _do_mes(pratica, mes), _do_mes(pratica, antes)
    cobertura_mes = _do_mes(tabelas.get("capacitacao_cobertura", []), mes)
    nivel_mes = _do_mes(tabelas.get("capacitacao_nivel", []), mes)
    grupos = _grupos_do_mes(cobertura_mes)
    lacunas = _lacunas(pratica_mes)
    frentes = _frentes_com_delta(tabelas.get("capacitacao_frente", []), pratica, fim)
    gravado = sorted({str(l["gravado_em"]) for l in pratica_mes + cobertura_mes if l.get("gravado_em")})
    versoes = sorted({l["versao_catalogo"] for l in pratica_mes if l.get("versao_catalogo")})
    funil_mes = _funil_do_mes(tabelas.get("projeto_funil", []), fim)
    funil = _vistas_funil(funil_mes, funil_mes[0].get("dias_parado")) if funil_mes else []
    return {
        "esquema": ESQUEMA, "mes_ref": mes, "janela_inicio": (fim - timedelta(days=agregados.JANELA_DIAS)).isoformat(),
        "versao_catalogo": versoes[0] if len(versoes) == 1 else None,
        "atualizado_em": gravado[-1] if gravado else None,
        "empresa": str(config["empresa"]) if config.get("empresa") else None,
        "titulo": L("Painel de capacitação", "Enablement dashboard"),
        "topo": [_topo_forte_fraco(pratica_mes), _topo_trava(cobertura_mes, config),
                 _topo_sugestao(lacunas, config)],
        "faixa": FAIXA,
        "lacunas": [L(f"{_nome_do_grupo(l['grupo'], config)['pt']} em {DIMENSAO[l['item']]['pt']}: "
                      f"{_de_cada_10(l['taxa_pessoas'])} de cada 10 praticam.",
                      f"{_nome_do_grupo(l['grupo'], config)['en']} in {DIMENSAO[l['item']]['en']}: "
                      f"{_de_cada_10(l['taxa_pessoas'])} in 10 practise.") for l in lacunas[:2]],
        "lacunas_nota": LACUNAS_NOTA,
        "vistas": [_v1(cobertura_mes, grupos, config), _v2(pratica_mes, grupos, config),
                   _v3(pratica_mes, pratica_antes, catalogo), _v4(nivel_mes, grupos, config),
                   _v5(cobertura_mes, grupos, config), _v6(frentes, catalogo, config)] + funil,
        "rodape": RODAPE,
    }


def _escapar(texto: str) -> str:
    """O JSON dentro de `<script>`: nada que feche a tag nem quebre a linha do JavaScript (como o `andamento.py`)."""
    return (texto.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def pagina(d: dict, modelo: str | Path = MODELO) -> str:
    """O modelo com o bloco de dados trocado. O modelo tem de ter exatamente um bloco."""
    html = Path(modelo).read_bytes().decode("utf-8").replace("\r\n", "\n")
    if len(BLOCO.findall(html)) != 1:
        raise ValueError("o modelo do painel deve ter exatamente um bloco de dados")
    corpo = _escapar(json.dumps(d, ensure_ascii=False, separators=(",", ":")))
    return BLOCO.sub(lambda m: m.group(1) + corpo + m.group(3), html)


def gravar(d: dict, destino: str | Path, modelo: str | Path = MODELO) -> Path:
    """Grava a página fora de git (o painel tem dado da empresa), em LF. Dentro de um repositório, ValueError."""
    destino = Path(destino)
    if relatorio.dentro_de_git(destino):
        raise ValueError("o painel não se grava dentro de um repositório git")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(pagina(d, modelo).encode("utf-8"))
    return destino


def relatorio_mensal(d: dict) -> str:
    """O relatório do mês, em Markdown (PT): as três frases, a faixa, as duas maiores lacunas, as frentes e o rodapé
    fixo. Nenhum número novo: tudo vem do `dados`."""
    saida = [f"# {d['titulo']['pt']}: {d['mes_ref'][:7]}", ""]
    if d.get("empresa"):
        saida += [f"{d['empresa']}.", ""]
    saida += [f"{i}. {t['pt']}" for i, t in enumerate(d["topo"], 1)]
    saida += ["", f"> {d['faixa']['pt']}", "", "## As duas maiores lacunas", "", d["lacunas_nota"]["pt"], ""]
    saida += [f"- {l['pt']}" for l in d["lacunas"]] or ["- Nenhuma lacuna com número no período."]
    v6 = next(v for v in d["vistas"] if v["id"] == "v6")
    if v6["linhas"]:
        saida += ["", "## As frentes", ""]
        for l in v6["linhas"]:
            c = [x["texto"]["pt"] for x in l["celulas"]]
            saida.append(f"- {l['rotulo']['pt']} ({c[0]}, {c[1]}, {c[2]}): {c[4]}; no time, {c[5]}; nos outros, "
                         f"{c[6]}.")
        saida.append(f"- {COMPARACAO['pt']}")
    saida += ["", "---", "", d["rodape"]["pt"]]
    return "\n".join(saida) + "\n"
