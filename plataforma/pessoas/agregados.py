"""Os agregados da empresa (M26, frente 3c; `painel-empresa.md` §2 e §6.1): as quatro tabelas que o painel lê, sem
pessoa, **já com os grupos juntos e as células suprimidas** (a supressão é na escrita, nunca na tela).

Entra o que as tabelas individuais têm (`pessoa`, `conversa_julgada`, `pessoa_ocorrencia`), como listas de
dicionários, e o catálogo (`catalogo.carregar`). Sai `{capacitacao_pratica, capacitacao_nivel, capacitacao_cobertura,
capacitacao_frente}`, nas colunas de `tabelas_pessoas.TABELAS`. Quem grava é o job (a 3b o liga).

As regras (os números são de partida, A_CONFIRMAR, painel §8):
- **a janela:** 90 dias que terminam no `mes_ref`, o último dia do mês (`fim - 90 dias <= dia <= fim`, como o nível);
- **a medida principal, por pessoa** (§2.1): os gatilhos são as ocorrências confirmadas, não conduzidas, `praticou`
  ou `oportunidade`; a pessoa é elegível com 3 gatilhos ou mais e pratica com `praticou` em 2/3 ou mais deles. Na
  dimensão, somam-se só os behaviors `medido` dela; sem nenhum, a célula sai `em_calibracao`;
- **os grupos (R1, R2):** um time aparece sozinho com 5 pessoas ou mais (da `pessoa`, que só tem quem está no cadastro); os
  menores e as pessoas sem time vão a `outros_times`; se ele fica com 1 a 4, o menor time visível entra nele (no
  empate, o primeiro pelo nome), até passar de 4 ou não sobrar time visível;
- **a célula (R3):** com menos de 5 elegíveis, `suprimida` (`menos_de_k_pessoas`), sem número; o behavior em
  calibração, `suprimida` (`em_calibracao`), sem número;
- **a supressão complementar (S1 da 7a):** a empresa é a soma dos grupos, então a célula escondida de um time sairia
  pela diferença. Em cada item da prática, em cada faixa do nível, no movimento (com 10 reavaliadas) e na cobertura,
  se um time está escondido, os menores visíveis saem junto (`complementar`) até os escondidos somarem 5 pessoas e
  serem ao menos dois; sem visível, sai a da empresa. Entre as faixas da empresa, vale o mesmo (o total dela está à
  vista). As colunas exatas (`gatilhos_com_teto`, `praticou_com_teto`, `conduzidas`) somem com a célula;
- **o motivo publicado (S1-d):** `menos_de_k_pessoas` e `complementar` são internos; na tabela, os dois saem como
  `protecao`, para o motivo não dar um teto à célula. A calibração segue com o motivo dela;
- **a taxa por conversa (R4):** os 10 gatilhos mais recentes de cada pessoa no item (pelo dia, pela conversa, pelo
  behavior e pelo `n`); com menos de 20 conversas entre eles, as duas colunas ficam nulas;
- **as contagens de pessoas (R5)** são texto: `<5`, `5-9`, `10-19`, ou o número de 20 em diante. As taxas são
  inteiras, em pontos percentuais (os tipos neutros não têm decimal; painel §8, item 7);
- **o nível (V4, R6, R7):** as faixas `1`, `2_ou_mais` e `sem_evidencia`, pelo `nivel_observado.valor_para_subida` no
  `mes_ref` (só a amostra `completa` dá faixa de número); a faixa com menos de 5 pessoas sai suprimida; o movimento
  conta quem passou de `1` para `2_ou_mais` desde o `mes_ref` de 3 meses antes, e fica nulo com menos de 10
  reavaliadas (com faixa de número nas duas datas);
- **a cobertura (V1):** `pessoas_no_cadastro` só no recorte `empresa`; as conversas viram razões (julgadas e não
  confiáveis sobre as recebidas), nunca contagem, que é vaidade (§5); as conduzidas também, sobre as ocorrências;
- **as frentes (V6):** de um arquivo da configuração (`frentes/1`), sem pessoa. Campo fora da lista recusa a frente
  inteira.

Só biblioteca padrão. Não depende do relógio: o `mes_ref` e o `gravado_em` vêm do chamador.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

import contrato
import nivel_observado
from tabelas_pessoas import TABELAS

K = 5
GATILHOS_ELEGIVEL = 3
TETO = 10
CONVERSAS_TAXA = 20
REAVALIADAS_MIN = 10
JANELA_DIAS = nivel_observado.JANELA_DIAS
MESES_TENDENCIA = 3
EMPRESA = "empresa"
OUTROS = "outros_times"
RECORTES = (EMPRESA, "time")
ITENS = ("comportamento", "dimensao")
FAIXAS_NIVEL = ("1", "2_ou_mais", "sem_evidencia")
# S1-d da 7a: o motivo publicado é um só para as duas supressões que protegem. Publicar `menos_de_k_pessoas` dava um teto
# de 4 à célula, e duas assim, numa conta com sobra de 8, saíam exatas. Os internos ficam só aqui dentro.
MOTIVOS_SUPRESSAO = ("protecao", "em_calibracao")
MOTIVOS_INTERNOS = ("menos_de_k_pessoas", "complementar")
PROTECAO = "protecao"
MISTA = "mista"  # a janela tem conversas julgadas com mais de uma versão do catálogo: não se compara com outra

ESQUEMA_FRENTES = "frentes/1"
TIPOS_FRENTE = ("workshop", "trilha", "champions", "desafio", "tempo_protegido", "acesso")
ALVOS_FRENTE = ("dimensao", "comportamento", "nenhum")
SITUACOES_FRENTE = ("planejada", "em_andamento", "concluida", "cancelada")
CAMPOS_FRENTE = ("frente_id", "tipo", "alvo_tipo", "alvo", "times", "inicio", "fim", "situacao")
_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_MES = re.compile(r"(\d{4})-(\d{2})(?:-(\d{2}))?")


def fim_do_mes(mes_ref) -> date:
    """O último dia do mês de `AAAA-MM` ou de `AAAA-MM-DD` (que tem de ser o último dia). Fora disso, ValueError."""
    m = _MES.fullmatch(str(mes_ref))
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise ValueError("mes_ref deve ser AAAA-MM ou o último dia do mês")
    a, me = int(m.group(1)), int(m.group(2))
    fim = date(a, me, calendar.monthrange(a, me)[1])
    if m.group(3) and int(m.group(3)) != fim.day:
        raise ValueError("mes_ref deve ser AAAA-MM ou o último dia do mês")
    return fim


def meses_antes(fim: date, n: int) -> date:
    """O último dia do mês `n` meses antes do de `fim`."""
    total = fim.year * 12 + fim.month - 1 - n
    a, m = divmod(total, 12)
    return date(a, m + 1, calendar.monthrange(a, m + 1)[1])


def faixa(n: int) -> str:
    """R5: a contagem de pessoas em texto; abaixo de 20, só a faixa."""
    if n >= 20:
        return str(n)
    return "10-19" if n >= 10 else "5-9" if n >= K else "<5"


def pontos(num: int, den: int) -> int | None:
    """A razão em pontos percentuais inteiros, arredondada para cima no meio; nula sem denominador."""
    return (200 * num + den) // (2 * den) if den else None


def _dia(v) -> date:
    return date.fromisoformat(str(v)[:10])


def grupos(pessoas: list[dict]) -> dict[str, str]:
    """{pessoa_id: grupo} pelas regras R1 e R2. O grupo é o `time_id` do time visível, ou `outros_times`."""
    por_time: dict = {}
    for p in pessoas:
        por_time.setdefault(p.get("time_id"), []).append(p["pessoa_id"])
    visiveis = {t: ids for t, ids in por_time.items() if t not in (None, OUTROS) and len(ids) >= K}
    outros = [i for t, ids in por_time.items() if t not in visiveis for i in ids]
    while 0 < len(outros) < K and visiveis:
        menor = min(visiveis, key=lambda t: (len(visiveis[t]), t))
        outros += visiveis.pop(menor)
    g = {i: t for t, ids in visiveis.items() for i in ids}
    g.update({i: OUTROS for i in outros})
    return g


def _ordem_dos_grupos(nomes) -> list[str]:
    """Os times em ordem alfabética, com `outros_times` no fim (nunca ranking)."""
    return sorted(n for n in set(nomes) if n != OUTROS) + ([OUTROS] if OUTROS in nomes else [])


def _recortes(g: dict[str, str]) -> list[tuple[str, str, list[str]]]:
    """[(recorte, grupo, pessoas)]: a empresa inteira e cada grupo do recorte `time`."""
    saida = [(EMPRESA, EMPRESA, sorted(g))]
    for nome in _ordem_dos_grupos(g.values()):
        saida.append(("time", nome, sorted(p for p, x in g.items() if x == nome)))
    return saida


def _na_janela(dia, inicio: date, fim: date) -> bool:
    return inicio <= _dia(dia) <= fim


def versao_da_janela(conversas, catalogo, inicio: date, fim: date) -> str | None:
    """A etiqueta da janela: a versão do catálogo com que as conversas dela foram julgadas, ou `mista` quando há
    mais de uma (auditoria 0.12.2, pessoas-7). Sem conversa julgada na janela, a do catálogo de hoje."""
    vistas = {c["versao_catalogo"] for c in conversas
              if c.get("versao_catalogo") and _na_janela(c["dia"], inicio, fim)}
    if len(vistas) > 1:
        return MISTA
    return vistas.pop() if vistas else (catalogo[0]["versao_catalogo"] if catalogo else None)


def _complementar(times: list[dict], empresa: dict | None, peso, oculta, ocultar, minimo: int = K,
                  parceiro=lambda l: True, ordem=lambda l: l["grupo"], pessoas=None) -> None:
    """S1 da 7a na 3c: a supressão complementar dentro de um item (ou de uma faixa). O recorte `empresa` é a soma dos
    grupos, então a célula escondida de um grupo sairia pela diferença. Se há célula escondida entre os `times`,
    escondem-se também as visíveis de menor `peso` (no empate, a primeira pelo nome do grupo) até as escondidas
    somarem `minimo` ou mais e serem ao menos duas; sem visível para esconder junto, esconde-se a da `empresa`.
    `peso(l)` é a contagem de pessoas por trás da célula; `oculta(l)` diz se ela está escondida; `ocultar(l)` a
    esconde com o motivo `complementar`; `parceiro(l)` diz se a visível pode ser escondida junto (no nível, a faixa
    com zero pessoas nunca é: fica à vista e não protege nada). `ordem(l)` desempata (o nome do grupo; outra tabela
    sem pessoa que reaproveite a regra passa a própria chave).

    Correção da fase 7: o conjunto escondido tem de ter `minimo` pessoas **distintas**. Aqui, os grupos de um recorte
    são disjuntos (cada pessoa está num grupo só, e numa faixa só), e a soma dos pesos já conta pessoas distintas. Quem
    reaproveita a regra com células que dividem pessoas (as formas e os meses dos shadow behaviors) passa `pessoas(l)`, o
    conjunto das pessoas da célula, e a conta passa a ser a da união."""
    escondidas = [l for l in times if oculta(l)]
    if not escondidas:
        return
    visiveis = sorted((l for l in times if not oculta(l) and parceiro(l)), key=lambda l: (peso(l), ordem(l)))

    def poucas() -> bool:
        if pessoas is None:
            return sum(peso(l) for l in escondidas) < minimo
        return len(set().union(*(pessoas(l) for l in escondidas))) < minimo

    while poucas() or len(escondidas) < 2:
        if not visiveis:
            if empresa is not None and not oculta(empresa):
                ocultar(empresa)
            return
        l = visiveis.pop(0)
        ocultar(l)
        escondidas.append(l)


def _pratica(recortes, ocorrencias, catalogo, inicio, fim, base) -> list[dict]:
    gat: dict = {}  # (pessoa, behavior) → [(dia, conversa, behavior, n, praticou)]
    conduzidas: dict = {}  # (pessoa, behavior) → quantas
    for o in ocorrencias:
        if not _na_janela(o["dia"], inicio, fim):
            continue
        chave = (o["pessoa_id"], o["comportamento"])
        if o.get("conduzida"):
            conduzidas[chave] = conduzidas.get(chave, 0) + 1
        elif o["veredito"] in ("praticou", "oportunidade"):
            gat.setdefault(chave, []).append((str(o["dia"])[:10], o["conversa_id"], o["comportamento"], int(o["n"]),
                                              o["veredito"] == "praticou"))
    itens = [("comportamento", c["name"], [c["name"]] if c["estado"] == "medido" else [], c["estado"], [c["name"]])
             for c in catalogo]
    for d in contrato.DIMENSOES:
        dela = [c["name"] for c in catalogo if c["dimensao"] == d]
        medidos = [c["name"] for c in catalogo if c["dimensao"] == d and c["estado"] == "medido"]
        itens.append(("dimensao", d, medidos, "medido" if medidos else "em_calibracao", dela))
    linhas = []
    for recorte, grupo, pessoas in recortes:
        for item_tipo, item, medidos, estado, todos in itens:
            linha = {**base, "recorte": recorte, "grupo": grupo, "item_tipo": item_tipo, "item": item,
                     "estado_medicao": estado, "pessoas_elegiveis": None, "pessoas_praticam": None,
                     "taxa_pessoas": None, "gatilhos_com_teto": None, "praticou_com_teto": None, "conduzidas": None,
                     "suprimida": True, "motivo_supressao": None}
            if not medidos:
                linha["motivo_supressao"] = "em_calibracao"
                linhas.append(linha)
                continue
            elegiveis = praticam = gt = pt = 0
            conversas = set()
            for p in pessoas:
                ls = sorted(x for b in medidos for x in gat.get((p, b), ()))
                if len(ls) >= GATILHOS_ELEGIVEL:
                    elegiveis += 1
                    praticam += 3 * sum(1 for x in ls if x[4]) >= 2 * len(ls)
                ultimos = ls[-TETO:]
                gt += len(ultimos)
                pt += sum(1 for x in ultimos if x[4])
                conversas.update(x[1] for x in ultimos)
            linha["_peso"] = elegiveis
            if elegiveis < K:
                linha["motivo_supressao"] = "menos_de_k_pessoas"
                linhas.append(linha)
                continue
            linha.update(suprimida=False, pessoas_elegiveis=faixa(elegiveis), pessoas_praticam=faixa(praticam),
                         taxa_pessoas=pontos(praticam, elegiveis),
                         conduzidas=sum(conduzidas.get((p, b), 0) for p in pessoas for b in todos))
            if len(conversas) >= CONVERSAS_TAXA:
                linha.update(gatilhos_com_teto=gt, praticou_com_teto=pt)
            linhas.append(linha)

    def ocultar(l: dict) -> None:
        l.update(suprimida=True, motivo_supressao="complementar", pessoas_elegiveis=None, pessoas_praticam=None,
                 taxa_pessoas=None, gatilhos_com_teto=None, praticou_com_teto=None, conduzidas=None)

    for item_tipo, item, medidos, _, _ in itens:
        if not medidos:
            continue
        do_item = [l for l in linhas if (l["item_tipo"], l["item"]) == (item_tipo, item)]
        _complementar([l for l in do_item if l["recorte"] != EMPRESA],
                      next((l for l in do_item if l["recorte"] == EMPRESA), None),
                      lambda l: l["_peso"], lambda l: l["suprimida"], ocultar)
    return linhas


def _cobertura(recortes, conversas, ocorrencias, inicio, fim, base) -> list[dict]:
    linhas = []
    for recorte, grupo, pessoas in recortes:
        dele = set(pessoas)
        cs = [c for c in conversas if c["pessoa_id"] in dele and _na_janela(c["dia"], inicio, fim)]
        linha = {**base, "recorte": recorte, "grupo": grupo, "pessoas_no_cadastro": None, "pessoas_observadas": None,
                 "cobertura_julgada": None, "nao_confiaveis": None, "fontes": None, "conduzidas": None,
                 "suprimida": len(pessoas) < K, "_peso": len(pessoas)}
        if not linha["suprimida"]:
            os_ = [o for o in ocorrencias if o["pessoa_id"] in dele and _na_janela(o["dia"], inicio, fim)]
            linha.update(
                pessoas_no_cadastro=faixa(len(pessoas)) if recorte == EMPRESA else None,
                pessoas_observadas=faixa(len({c["pessoa_id"] for c in cs})),
                _observadas=len({c["pessoa_id"] for c in cs}),
                cobertura_julgada=pontos(sum(1 for c in cs if c["estado"] == "julgada"), len(cs)),
                nao_confiaveis=pontos(sum(1 for c in cs if c["estado"] == "nao_confiavel"), len(cs)),
                fontes=",".join(sorted({c["fonte_tipo"] for c in cs if c.get("fonte_tipo")})),
                # a razão, e não a contagem (V-1 da 7a: a contagem de ocorrências é placar, e era número exato)
                conduzidas=pontos(sum(1 for o in os_ if o.get("conduzida")), len(os_)))
        linhas.append(linha)

    def ocultar(l: dict) -> None:
        l.update(suprimida=True, pessoas_no_cadastro=None, pessoas_observadas=None, cobertura_julgada=None,
                 nao_confiaveis=None, fontes=None, conduzidas=None)

    _complementar([l for l in linhas if l["recorte"] != EMPRESA],
                  next((l for l in linhas if l["recorte"] == EMPRESA), None),
                  lambda l: l["_peso"], lambda l: l["suprimida"], ocultar)

    # fase 7: as métricas que saem das conversas (as razões, as fontes e as conduzidas) são de quem conversou; o k vale
    # para as pessoas observadas, e não para as do cadastro. Com menos de `K` observadas, a linha fica (o cadastro e a
    # faixa das observadas), mas as métricas saem sem valor, com a complementar entre os grupos pelas observadas
    for l in linhas:
        l["_metricas_ocultas"] = l["suprimida"] or l.get("_observadas", 0) < K

    def sem_metricas(l: dict) -> None:
        l.update(_metricas_ocultas=True, cobertura_julgada=None, nao_confiaveis=None, fontes=None, conduzidas=None)

    for l in linhas:
        if l["_metricas_ocultas"]:
            sem_metricas(l)
    _complementar([l for l in linhas if l["recorte"] != EMPRESA],
                  next((l for l in linhas if l["recorte"] == EMPRESA), None),
                  lambda l: l.get("_observadas", 0), lambda l: l["_metricas_ocultas"], sem_metricas)
    return linhas


def faixa_de_nivel(resultado: dict) -> str:
    v = nivel_observado.valor_para_subida(resultado)
    return "sem_evidencia" if v is None else "1" if v == 1 else "2_ou_mais"


def _faixas(pessoas, ocorrencias, conversas, catalogo, em: date) -> dict[str, str]:
    por_o, por_c = {p: [] for p in pessoas}, {p: [] for p in pessoas}
    for o in ocorrencias:
        if o["pessoa_id"] in por_o:
            por_o[o["pessoa_id"]].append(o)
    for c in conversas:
        if c["pessoa_id"] in por_c:
            por_c[c["pessoa_id"]].append(c)
    return {p: faixa_de_nivel(nivel_observado.calcular(por_o[p], catalogo, em.isoformat(), conversas=por_c[p]))
            for p in pessoas}


def _nivel(recortes, ocorrencias, conversas, catalogo, fim, base) -> list[dict]:
    todas = recortes[0][2]
    agora = _faixas(todas, ocorrencias, conversas, catalogo, fim)
    antes = _faixas(todas, ocorrencias, conversas, catalogo, meses_antes(fim, MESES_TENDENCIA))
    # o movimento é do grupo (o mesmo nas três faixas): nulo com menos de 10 reavaliadas, e com a complementar entre
    # os grupos, para o do grupo nulo não sair da diferença com a empresa
    movs = []
    for recorte, grupo, pessoas in recortes:
        reav = [p for p in pessoas if agora[p] != "sem_evidencia" and antes[p] != "sem_evidencia"]
        subiram = sum(1 for p in reav if antes[p] == "1" and agora[p] == "2_ou_mais")
        mov = {"recorte": recorte, "grupo": grupo, "_peso": len(reav), "reavaliadas_trimestre": None,
               "movimento_trimestre": None}
        if len(reav) >= REAVALIADAS_MIN:
            mov.update(reavaliadas_trimestre=faixa(len(reav)), movimento_trimestre=pontos(subiram, len(reav)))
        movs.append(mov)
    _complementar([m for m in movs if m["recorte"] != EMPRESA], movs[0], lambda m: m["_peso"],
                  lambda m: m["movimento_trimestre"] is None,
                  lambda m: m.update(reavaliadas_trimestre=None, movimento_trimestre=None),
                  minimo=REAVALIADAS_MIN)
    linhas = []
    for (recorte, grupo, pessoas), mov in zip(recortes, movs):
        for f in FAIXAS_NIVEL:
            n = sum(1 for p in pessoas if agora[p] == f)
            # a faixa vazia fica à vista ("0"): "ninguém está aqui" é um fato sobre o grupo inteiro, não um grupo pequeno
            mostra = n == 0 or n >= K
            linhas.append({**base, "recorte": recorte, "grupo": grupo, "faixa": f,
                           "pessoas": ("0" if n == 0 else faixa(n)) if mostra else None,
                           "reavaliadas_trimestre": mov["reavaliadas_trimestre"],
                           "movimento_trimestre": mov["movimento_trimestre"], "suprimida": not mostra,
                           "motivo_supressao": None if mostra else "menos_de_k_pessoas",
                           "regra_versao": nivel_observado.REGRA_VERSAO, "_peso": n})

    def ocultar(l: dict) -> None:
        l.update(suprimida=True, motivo_supressao="complementar", pessoas=None)

    def peso(l):
        return l["_peso"]

    def oculta(l):
        return l["suprimida"]

    def com_gente(l):
        return l["_peso"] > 0

    # A supressão nas duas direções, repetida até nada mudar (S1-c da 7a, rodada 3): cada passo pode abrir um caminho
    # no outro sentido. O zero nunca é parceiro: com ele à vista e o total exato, a outra faixa sairia pela diferença.
    # a parceira da coluna precisa de outra faixa com gente no grupo dela: a única com gente vale o total do grupo,
    # voltaria pela conta da linha e deixaria a coluna desprotegida
    com_gente_no_grupo: dict = {}
    for l in linhas:
        if com_gente(l):
            com_gente_no_grupo[(l["recorte"], l["grupo"])] = com_gente_no_grupo.get((l["recorte"], l["grupo"]), 0) + 1

    def parceira_da_coluna(l) -> bool:
        return com_gente(l) and com_gente_no_grupo[(l["recorte"], l["grupo"])] >= 2

    def passo() -> int:
        antes_ = sum(1 for l in linhas if oculta(l))
        for f in FAIXAS_NIVEL:
            # a coluna: em cada faixa, entre os grupos, com a empresa como total
            da_faixa = [l for l in linhas if l["faixa"] == f]
            emp = next((l for l in da_faixa if l["recorte"] == EMPRESA), None)
            times = [l for l in da_faixa if l["recorte"] != EMPRESA]
            _complementar(times, emp, peso, oculta, ocultar, parceiro=parceira_da_coluna)
            # S1-b (rodada 2): a faixa escondida da empresa não volta pela soma dos times; sem time escondido nela,
            # esconde-se junto o menor time visível dela (no empate, o primeiro pelo nome)
            if emp is not None and oculta(emp) and not any(oculta(l) and com_gente(l) for l in times):
                visiveis = sorted((l for l in times if parceira_da_coluna(l)), key=lambda l: (peso(l), l["grupo"]))
                if visiveis:
                    ocultar(visiveis[0])
        for recorte, grupo, _ in recortes:
            # a linha: as faixas de um grupo somam o grupo (o total sai em `pessoas_no_cadastro`, na empresa, e em
            # `pessoas_observadas`, quando todos conversaram)
            _complementar([l for l in linhas if (l["recorte"], l["grupo"]) == (recorte, grupo)], None, peso, oculta,
                          ocultar, parceiro=com_gente)
        return sum(1 for l in linhas if oculta(l)) - antes_

    while passo():
        pass
    return linhas


def faixa_larga(n: int) -> str:
    """S1-c (reforço): o total de um grupo com faixa de nível escondida não sai exato; de 20 em diante, a dezena."""
    if n < 20:
        return faixa(n)
    return f"{n // 10 * 10}-{n // 10 * 10 + 9}"


def _observadas_em_faixa(cobertura: list[dict], nivel: list[dict]) -> None:
    """O `pessoas_observadas` do grupo com alguma faixa de nível escondida sai em `faixa_larga`."""
    com_escondida = {(l["recorte"], l["grupo"]) for l in nivel if l["suprimida"]}
    for l in cobertura:
        if (l["recorte"], l["grupo"]) in com_escondida and l["pessoas_observadas"] is not None:
            l["pessoas_observadas"] = faixa_larga(l["_observadas"])


def ler_frentes(config, catalogo) -> tuple[list[dict], int]:
    """(frentes válidas, quantas recusadas) de um `frentes/1`: {"esquema", "frentes": [{frente_id, tipo, alvo_tipo,
    alvo, times, inicio, fim, situacao}]}. Uma frente com campo fora da lista, ou com valor fora do formato, sai
    inteira (sem pessoa: nem participante, nem facilitador)."""
    if not isinstance(config, dict) or config.get("esquema") != ESQUEMA_FRENTES \
            or not isinstance(config.get("frentes"), list) or set(config) - {"esquema", "frentes"}:
        raise ValueError(f"as frentes devem ser um `{ESQUEMA_FRENTES}`")
    nomes = {c["name"] for c in catalogo}
    validas, recusadas, vistos = [], 0, set()
    for f in config["frentes"]:
        if _frente_ok(f, nomes) and f["frente_id"] not in vistos:
            vistos.add(f["frente_id"])
            validas.append(f)
        else:
            recusadas += 1
    return validas, recusadas


def _frente_ok(f, nomes) -> bool:
    if not isinstance(f, dict) or set(f) != set(CAMPOS_FRENTE):
        return False
    try:
        inicio, fim = date.fromisoformat(f["inicio"]), date.fromisoformat(f["fim"])
    except (TypeError, ValueError):
        return False
    alvo_ok = {"dimensao": f["alvo"] in contrato.DIMENSOES, "comportamento": f["alvo"] in nomes,
               "nenhum": f["alvo"] is None}.get(f["alvo_tipo"], False)
    times = f["times"]
    return (isinstance(f["frente_id"], str) and bool(_ID.fullmatch(f["frente_id"])) and f["tipo"] in TIPOS_FRENTE
            and alvo_ok and f["situacao"] in SITUACOES_FRENTE and inicio <= fim
            and isinstance(times, list) and bool(times) and len(set(map(str, times))) == len(times)
            and all(isinstance(t, str) and _ID.fullmatch(t) for t in times))


def _frentes(frentes, origem, gravado_em) -> list[dict]:
    return [{"frente_id": f["frente_id"], "time_id": t, "tipo": f["tipo"], "alvo_tipo": f["alvo_tipo"],
             "alvo": f["alvo"], "inicio": f["inicio"], "fim": f["fim"], "situacao": f["situacao"], "origem": origem,
             "gravado_em": gravado_em}
            for f in sorted(frentes, key=lambda f: f["frente_id"]) for t in sorted(f["times"])]


def calcular(individuais: dict[str, list[dict]], catalogo: list[dict], mes_ref, gravado_em: str,
             frentes: list[dict] = (), origem_frentes: str | None = None,
             motivos_internos: bool = False) -> dict[str, list[dict]]:
    """As quatro tabelas da empresa no `mes_ref`. `individuais` tem `pessoa`, `conversa_julgada` e
    `pessoa_ocorrencia`; `frentes` vêm do `ler_frentes`. O motivo de supressão sai como `protecao` (S1-d);
    `motivos_internos` só serve aos testes, para ver qual regra escondeu a célula, e o job nunca o passa."""
    fim = fim_do_mes(mes_ref)
    inicio = fim - timedelta(days=JANELA_DIAS)
    # R2 da 7a (3b), sem aceite desde 2026-11-25: conta quem está em `pessoa`; quem pediu para apagar já não tem linha
    # lá (o apagar tira a pessoa de todas as individuais), e as ocorrências e conversas sem pessoa ficam de fora
    pessoas = list(individuais.get("pessoa", []))
    g = grupos(pessoas)
    ocorrencias = [o for o in individuais.get("pessoa_ocorrencia", []) if o["pessoa_id"] in g]
    conversas = [c for c in individuais.get("conversa_julgada", []) if c["pessoa_id"] in g]
    rec = _recortes(g)
    versao = versao_da_janela(conversas, catalogo, inicio, fim)
    base = {"mes_ref": fim.isoformat(), "gravado_em": gravado_em}
    tabelas = {
        "capacitacao_pratica": _pratica(rec, ocorrencias, catalogo, inicio, fim,
                                        {**base, "janela_inicio": inicio.isoformat(), "versao_catalogo": versao}),
        "capacitacao_nivel": _nivel(rec, ocorrencias, conversas, catalogo, fim, base),
        "capacitacao_cobertura": _cobertura(rec, conversas, ocorrencias, inicio, fim,
                                            {**base, "janela_inicio": inicio.isoformat()}),
        "capacitacao_frente": _frentes(frentes, origem_frentes, gravado_em),
    }
    _observadas_em_faixa(tabelas["capacitacao_cobertura"], tabelas["capacitacao_nivel"])
    if not motivos_internos:
        for linhas in tabelas.values():
            for l in linhas:
                if l.get("motivo_supressao") in MOTIVOS_INTERNOS:
                    l["motivo_supressao"] = PROTECAO
    # cada linha nas colunas da tabela, na mesma ordem
    return {nome: [{c: l[c] for c, _ in TABELAS[nome][0]} for l in linhas] for nome, linhas in tabelas.items()}
