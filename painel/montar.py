"""Monta o painel c1 (fase 6): os blocos do HTML e as consultas prontas para o assistente de dados.

Três usos, sem rede e só com a biblioteca padrão (Python 3.9 ou mais novo):

    python -I painel/montar.py html [--idioma pt]
        troca, em painel/c1-behaviors.html, os dois blocos JSON: os textos (do arquivo de textos do idioma, com o pt
        no lugar do que faltar) e os dados fictícios da demonstração, no formato de saída de cada consulta;
    python -I painel/montar.py verificar [--idioma pt]
        sai com 1 se os blocos do HTML não são os que o `html` gravaria (o teste usa o mesmo caminho);
    python -I painel/montar.py consultas --catalogo C --schema S --saida PASTA [--dialeto ARQUIVO] [--idioma pt]
        grava em PASTA (fora do git) cada consulta com o catálogo e o schema da Instalação e, se houver, as trocas
        do dialeto da plataforma (um arquivo do exemplo de implantação, em instalacao/), mais o
        consultas-para-certificar.json: título, descrição, SQL, acesso e o padrão de cada filtro. Não certifica nem
        compartilha nada: isso é de quem opera o assistente de dados (painel/README.md).

Os dados fictícios são construídos aqui, por hash, com os behaviors do catálogo do módulo (só os nomes, títulos e
dimensões, que não são dado de pessoa) e com times, padrões e trechos inventados. Nada vem de uma tabela real.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
PESSOAS = RAIZ / "plataforma" / "pessoas"
TEXTOS = PESSOAS / "textos"
HTML = AQUI / "c1-behaviors.html"
MANIFESTO = AQUI / "consultas.json"
PREFIXO = "{catalogo}.{schema}"
_NOME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")
_BLOCO = '<script type="application/json" id="{}">'


# ------------------------------------------------------------------------------------------------ as consultas

def manifesto() -> dict:
    return json.loads(MANIFESTO.read_bytes().decode("utf-8"))


def ler_consultas() -> list[dict]:
    """[{id, arquivo, acesso, parametros, sql}], na ordem do manifesto."""
    saida = []
    for c in manifesto()["consultas"]:
        item = dict(c)
        item["sql"] = (AQUI / c["arquivo"]).read_bytes().decode("utf-8").replace("\r\n", "\n")
        saida.append(item)
    return saida


def sem_comentarios(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql)


def _no_nivel_zero(sql: str, palavra: str) -> list[int]:
    """As posições de `palavra` (inteira, sem caixa) fora de parênteses e de aspas."""
    achados, nivel, i, alvo = [], 0, 0, palavra.upper()
    dentro_aspa = False
    while i < len(sql):
        ch = sql[i]
        if ch == "'":
            dentro_aspa = not dentro_aspa
        elif not dentro_aspa:
            if ch == "(":
                nivel += 1
            elif ch == ")":
                nivel -= 1
            elif nivel == 0 and sql[i:i + len(alvo)].upper() == alvo:
                antes = sql[i - 1] if i else " "
                depois = sql[i + len(alvo)] if i + len(alvo) < len(sql) else " "
                if not (antes.isalnum() or antes == "_") and not (depois.isalnum() or depois == "_"):
                    achados.append(i)
        i += 1
    return achados


def _dividir(lista: str) -> list[str]:
    partes, nivel, atual = [], 0, ""
    for ch in lista:
        if ch == "(":
            nivel += 1
        elif ch == ")":
            nivel -= 1
        if ch == "," and nivel == 0:
            partes.append(atual)
            atual = ""
        else:
            atual += ch
    partes.append(atual)
    return [p.strip() for p in partes if p.strip()]


def colunas_de_saida(sql: str) -> list[str]:
    """Os nomes das colunas do SELECT de fora (o último no nível zero): o alias, ou o nome da coluna."""
    s = sem_comentarios(sql)
    selects = _no_nivel_zero(s, "SELECT")
    if not selects:
        raise ValueError("consulta sem SELECT")
    ini = selects[-1] + len("SELECT")
    froms = [f for f in _no_nivel_zero(s, "FROM") if f > ini]
    lista = s[ini:froms[0]] if froms else s[ini:]
    nomes = []
    for item in _dividir(lista):
        m = re.search(r"\bAS\s+([A-Za-z_][A-Za-z0-9_]*)\s*$", item, re.I)
        if not m:
            m = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*$", item)
        nomes.append(m.group(1))
    return nomes


def renderizar(sql: str, catalogo: str, schema: str, dialeto: dict | None = None) -> str:
    """O SQL com o catálogo e o schema da Instalação e as trocas do dialeto. Os nomes passam pela regra dos nomes
    das tabelas (nada de texto livre no SQL); os filtros {{nome}} ficam para o assistente de dados."""
    for valor, onde in ((catalogo, "catalogo"), (schema, "schema")):
        if not _NOME.fullmatch(valor or ""):
            raise ValueError(f"{onde} fora do formato (letras, números e _)")
    prefixo = (dialeto or {}).get("prefixo", PREFIXO)
    saida = sql.replace(PREFIXO, prefixo).replace("{catalogo}", catalogo).replace("{schema}", schema)
    for troca in (dialeto or {}).get("trocas", []):
        saida = re.sub(troca["de"], troca["para"], saida)
    return saida


# ------------------------------------------------------------------------------------------------ os textos

def textos(idioma: str = "pt") -> dict:
    """O arquivo de textos do idioma, com o pt no lugar de cada chave que falta (o en pode cair no pt)."""
    base = json.loads((TEXTOS / "pt.json").read_bytes().decode("utf-8"))
    arquivo = TEXTOS / f"{idioma}.json"
    if idioma == "pt" or not arquivo.is_file():
        return base
    outro = json.loads(arquivo.read_bytes().decode("utf-8"))
    for secao in ("painel", "painel_consultas"):  # as seções do `textos/1` (`plataforma/pessoas/textos.py`)
        junto = dict(base.get(secao, {}))
        junto.update(outro.get(secao, {}))
        base[secao] = junto
    base["idioma"] = idioma
    return base


# ------------------------------------------------------------------------------------------------ os dados fictícios

def _sorte(*partes) -> float:
    """Um número de 0 a 1, sempre o mesmo para as mesmas partes."""
    h = hashlib.sha256("|".join(str(p) for p in partes).encode("utf-8")).hexdigest()
    return int(h[:12], 16) / float(16 ** 12)


def _fim_do_mes(a: int, m: int) -> date:
    return (date(a + m // 12, m % 12 + 1, 1) - timedelta(days=1))


MESES = [_fim_do_mes(2025 + (11 + i) // 12, (11 + i) % 12 + 1) for i in range(12)]  # dez/25 a nov/26
VERSAO_ANTIGA = "5f1c0a9d2b7e"  # fictícia: a versão do catálogo antes da troca, na demonstração
GRUPOS = (("empresa", "empresa"), ("time", "time-ficticio-1"), ("time", "time-ficticio-2"),
          ("time", "time-ficticio-3"), ("time", "outros_times"))
NOMES_DOS_TIMES = {"time-ficticio-1": "Time A (fictício)", "time-ficticio-2": "Time B (fictício)",
                   "time-ficticio-3": "Time C (fictício)"}
ELEGIVEIS = {"empresa": 48, "time-ficticio-1": 21, "time-ficticio-2": 12, "time-ficticio-3": 6, "outros_times": 9}
DESVIO = {"empresa": 0, "time-ficticio-1": 4, "time-ficticio-2": -5, "time-ficticio-3": 7, "outros_times": -2}
BASE = {"pessoa-descreve-o-pedido": 60, "pessoa-orienta-a-correcao": 38, "pessoa-divide-e-acompanha-o-delegado": 50,
        "pessoa-protege-dado-sensivel": 66, "pessoa-reaproveita-o-que-repete": 40, "pessoa-aponta-o-erro": 52,
        "pessoa-confere-antes-de-usar": 47, "pessoa-testa-o-que-vai-reusar": 44,
        "pessoa-pede-o-porque-quando-quer-aprender": 49, "pessoa-ve-antes-de-mandar-agir": 46}
EM_CALIBRACAO = ("pessoa-reaproveita-o-que-repete",)  # na demonstração; os outros fazem de conta que são medidos


def _versao(i: int, atual: str) -> str:
    return VERSAO_ANTIGA if i <= 2 else "mista" if i == 3 else atual


def _faixa(n: int) -> str:
    return str(n) if n >= 20 else "10-19" if n >= 10 else "5-9" if n >= 5 else "<5"


def _catalogo() -> list[dict]:
    sys.path.insert(0, str(PESSOAS))
    try:
        import catalogo
        linhas = catalogo.linhas_comportamento_catalogo()
    finally:
        sys.path.remove(str(PESSOAS))
    demo = []
    for l in linhas:
        l = dict(l)
        medido = l["behavior"] not in EM_CALIBRACAO
        l["measurement_status"], l["gold_set"] = ("medido", "nao_validado") if medido else ("em_calibracao", None)
        demo.append(l)
        antiga = dict(l)
        antiga["catalog_version"] = VERSAO_ANTIGA
        demo.append(antiga)
    return demo


def _historia(grupo: str, b: str, i: int) -> int:
    if grupo == "time-ficticio-2" and b == "pessoa-protege-dado-sensivel" and i >= 7:
        return -(i - 6) * 5
    if grupo == "time-ficticio-1" and b == "pessoa-confere-antes-de-usar":
        return 18
    if grupo == "time-ficticio-1" and b == "pessoa-testa-o-que-vai-reusar":
        return 10
    if grupo == "empresa" and b == "pessoa-orienta-a-correcao":
        return i
    return 0


def _protegida(grupo: str, item: str, i: int) -> bool:
    """A supressão da demonstração: a célula do time pequeno e a que sai junto (em outros_times), sem número."""
    if item == "pessoa-protege-dado-sensivel" and grupo in ("time-ficticio-3", "outros_times"):
        return True
    return item == "responder" and i >= 9 and grupo in ("time-ficticio-3", "outros_times")


def _pratica(cat: list[dict]) -> list[dict]:
    atual = [l for l in cat if l["catalog_version"] != VERSAO_ANTIGA]
    dimensao = {l["behavior"]: l["dimension"] for l in atual}
    linhas = []
    for i, fim in enumerate(MESES):
        versao = _versao(i, atual[0]["catalog_version"])
        for recorte, grupo in GRUPOS:
            taxas = {}
            for b in sorted(BASE):
                taxas[b] = max(5, min(97, int(BASE[b] + DESVIO[grupo] + 1.2 * i + _historia(grupo, b, i)
                                              + 8 * _sorte(grupo, b, i) - 4)))
            itens = [("comportamento", b, taxas[b], b in EM_CALIBRACAO) for b in sorted(BASE)]
            for d in ("delegar", "descrever", "verificar", "responder"):
                medidos = [taxas[b] for b in BASE if dimensao.get(b) == d and b not in EM_CALIBRACAO]
                itens.append(("dimensao", d, int(sum(medidos) / len(medidos)) if medidos else None, not medidos))
            for tipo, item, taxa, calibrando in itens:
                n = ELEGIVEIS[grupo]
                prot = _protegida(grupo, item, i)
                linha = {"group_type": recorte, "group_code": grupo, "item_type": tipo, "item": item,
                         "month": fim.isoformat(), "window_start": (fim - timedelta(days=90)).isoformat(),
                         "catalog_version": versao, "measurement_status": "em_calibracao" if calibrando else "medido",
                         "eligible_people": None, "practicing_people": None, "practice_rate": None,
                         "capped_triggers": None, "capped_practiced": None, "guided": None,
                         "suppressed": calibrando or prot,
                         "suppression_reason": "em_calibracao" if calibrando else "protecao" if prot else None}
                if not linha["suppressed"]:
                    linha["eligible_people"] = _faixa(n)
                    linha["practicing_people"] = _faixa(round(n * taxa / 100))
                    linha["practice_rate"] = taxa
                    linha["guided"] = int(10 * _sorte("conduzidas", grupo, item, i))
                    if grupo in ("empresa", "time-ficticio-1") and tipo == "comportamento":
                        gat = int(n * 4 + 40 * _sorte("gatilhos", grupo, item, i))
                        linha["capped_triggers"] = gat
                        linha["capped_practiced"] = int(gat * (taxa + 6 * _sorte("p", grupo, item, i) - 3) / 100)
                linhas.append(linha)
    return linhas


def _cobertura() -> list[dict]:
    linhas = []
    for i, fim in enumerate(MESES):
        for recorte, grupo in GRUPOS:
            n = ELEGIVEIS[grupo] + 3
            linhas.append({"group_type": recorte, "group_code": grupo, "month": fim.isoformat(),
                           "window_start": (fim - timedelta(days=90)).isoformat(),
                           "people_in_roster": "57" if grupo == "empresa" else None,
                           "people_observed": _faixa(n),
                           "judged_coverage": 82 + int(12 * _sorte("cob", grupo, i)),
                           "unreliable": 3 + int(6 * _sorte("nc", grupo, i)), "sources": "telemetria",
                           "suppressed": False})
    return linhas


def _custo() -> list[dict]:
    linhas = []
    for i, fim in enumerate(MESES[:-1]):  # o último mês ainda não fechou (a folga)
        mes = fim.replace(day=1).isoformat()
        suprimido = i == 0
        conversas = None if suprimido else 120 + 9 * i + int(30 * _sorte("conv", i))
        linhas.append({"month": mes, "stage": "coleta", "usage_origin": "contagem", "model": "nenhum",
                       "people": "<5" if suprimido else "48", "conversations": conversas,
                       "input_tokens": None if suprimido else 0, "output_tokens": None if suprimido else 0,
                       "cache_read_tokens": None if suprimido else 0,
                       "cache_write_5m_tokens": None if suprimido else 0,
                       "cache_write_1h_tokens": None if suprimido else 0, "cost_usd": None, "late": False})
        for etapa, fator in (("juiz", 1.0), ("segunda_leitura", 0.35), ("descoberta", 0.25)):
            entrada = None if suprimido else int(conversas * 26000 * fator)
            saida = None if suprimido else int(conversas * 1800 * fator)
            lido = None if suprimido else int(conversas * 12000 * fator)
            gravado = None if suprimido else int(conversas * 1500 * fator)
            custo = None if suprimido else round((entrada * 3 + saida * 15 + lido * 0.3 + gravado * 3.75) / 1e6, 2)
            linhas.append({"month": mes, "stage": etapa, "usage_origin": "modelo", "model": "modelo-ficticio",
                           "people": "<5" if suprimido else "48", "conversations": None,
                           "input_tokens": entrada, "output_tokens": saida, "cache_read_tokens": lido,
                           "cache_write_5m_tokens": gravado, "cache_write_1h_tokens": None if suprimido else 0,
                           "cost_usd": custo, "late": False})
    return linhas


def _gid(rotulo: str, prefixo: str = "g-") -> str:
    return prefixo + hashlib.sha256(("demo|" + rotulo).encode("utf-8")).hexdigest()[:16]


# Os behaviors novos, variações e trechos fictícios da demonstração (os marcadores são os da máscara do módulo)
PADROES = (
    ("alternativas", "visible", "Pede alternativas antes de decidir", "Pede duas ou três formas de fazer e escolhe uma "
     "antes de a IA seguir.", "good", "new", None, 34, 3, "10-19", "2-4", 0),
    ("falha-anterior", "visible", "Mostra a falha anterior com exemplo", "Cola o resultado errado de antes para a IA "
     "não repetir o mesmo erro.", "good", "new", None, 21, 1, "5-9", "2-4", 3),
    ("escopo", "visible", "Limita o escopo ao que controla", "Diz à IA o que pode mexer e o que fica de fora.",
     "good", "in_review", None, 12, 0, "5-9", None, 5),
    ("tom", "visible", "Revisa o tom antes de mandar a terceiros", "Pede um ajuste de tom no texto que vai para fora da "
     "empresa.", "mixed", "new", None, 8, 0, "3-4", None, 6),
    ("descreve", "catalog_variation", None, None, "good", "catalog_variation", "pessoa-descreve-o-pedido", 27, 2,
     "20+", "5+", 0),
    ("aponta", "catalog_variation", None, None, "good", "catalog_variation", "pessoa-aponta-o-erro", 15, 1, "10-19",
     "2-4", 2),
)
VARIACOES = {
    "alternativas": (("duplicate", "Pede opções antes de escolher", "Quer ver caminhos diferentes antes de decidir.",
                      "good", None),),
    "falha-anterior": (("variation", "Lembra o erro de antes sem o exemplo", "Diz à IA o que deu errado da última vez, "
                        "sem colar o resultado.", "good", None),
                       ("duplicate", "Mostra o erro anterior numa captura", "Descreve o erro antigo com uma captura de "
                        "tela.", "good", None)),
    "descreve": (("catalog", "Pede que a IA pergunte antes de começar", "Abre o pedido pedindo as perguntas que a IA "
                  "precisar.", "good", "Completa a descrição do pedido pelas perguntas da IA."),
                 ("catalog", "Dá o formato da saída com um modelo", "Cola um modelo do resultado esperado.",
                  "good", "É um jeito de descrever o resultado esperado com exemplo.")),
    "aponta": (("catalog", "Cola a mensagem de erro inteira", "Mostra o erro completo, sem cortar.", "good",
                "Aponta o erro com a mensagem que o sistema deu."),),
}
# D122: a contagem de cada variação no total da janela (`new_behavior_variation`, slice window), na ordem do original
# (só no behavior novo visível) e das variações de VARIACOES. (ocorrências do sorteio, pessoas em faixa), ou None na
# célula protegida: em "falha-anterior", as duas variações com poucas pessoas saem ocultas juntas, e o original fica à
# vista. Somam o `sampled_occurrences`
CONTAGEM_VARIACOES = {
    "alternativas": ((26, "10-19"), (8, "5-9")),
    "falha-anterior": ((17, "5-9"), None, None),
    "descreve": ((16, "10-19"), (11, "5-9")),
    "aponta": ((15, "10-19"),),
}
TRECHOS = {  # o veredito como a person_behavior_observation o grava: practiced ou missed
    "pessoa-descreve-o-pedido": (("practiced", None, "Quero o resumo do mês por região, em tabela, como o exemplo que "
                                  "colei abaixo, sem os dados de [pessoa-1].",
                                  "A pessoa diz o resultado esperado e dá um exemplo do formato."),
                                 ("missed", "modos-de-falha:1", "faz o relatório aí",
                                  "O pedido não diz o que entra no relatório nem o formato.")),
    "pessoa-orienta-a-correcao": (("practiced", None, "A margem está errada porque usou o preço de tabela; use o preço "
                                   "com desconto da aba de vendas.", "Diz o que está errado e por quê."),
                                  ("missed", "modos-de-falha:1", "tá errado, refaz",
                                   "Pede de novo sem dizer o que corrigir.")),
    "pessoa-divide-e-acompanha-o-delegado": (("practiced", None, "Primeiro só monte a lista. Eu confiro e depois você "
                                              "calcula o resto.", "Divide o trabalho e põe um ponto de conferência."),
                                             ("missed", "modos-de-falha:2", "faz tudo de uma vez e me manda "
                                              "pronto", "Delegou tudo sem etapa nem conferência.")),
    "pessoa-protege-dado-sensivel": (("practiced", None, "Troquei o nome do cliente e os valores por marcadores antes "
                                      "de colar.", "Tirou o dado sensível antes de mandar."),
                                     ("missed", "modos-de-falha:1", "Segue a planilha completa do cliente, com "
                                      "o documento [documento].", "Colou o dado sensível sem necessidade.")),
    "pessoa-aponta-o-erro": (("practiced", None, "Na linha 12 o total não bate com a soma das parcelas.",
                              "Mostra onde está o erro."),
                             ("missed", "modos-de-falha:1", "não funcionou",
                              "Diz que deu errado sem dizer onde.")),
    "pessoa-confere-antes-de-usar": (("practiced", None, "Conferi os três totais com o sistema de origem antes de "
                                      "mandar; bateram.", "Conferiu os números com a fonte antes de usar."),
                                     ("missed", "modos-de-falha:1", "ok, vou mandar assim para a diretoria",
                                      "Usou o resultado sem conferir.")),
    "pessoa-testa-o-que-vai-reusar": (("practiced", None, "Testa com o fechamento do mês passado, que eu já sei o "
                                       "resultado.", "Testou com um caso de resultado conhecido."),
                                      ("missed", "modos-de-falha:1", "pode publicar para o time",
                                       "Mandou reusar sem testar antes.")),
    "pessoa-pede-o-porque-quando-quer-aprender": (("practiced", None, "Por que você sugeriu agrupar por trimestre e "
                                                   "não por mês?", "Pediu o porquê da sugestão."),
                                                  ("missed", "modos-de-falha:1", "tá, pode ser assim",
                                                   "Aceitou sem entender, e depois disse que queria entender.")),
    "pessoa-ve-antes-de-mandar-agir": (("practiced", None, "Me mostra o plano das mudanças antes de alterar a planilha.",
                                        "Pediu o plano antes de a IA agir."),
                                       ("missed", "modos-de-falha:1", "pode alterar direto a planilha "
                                        "compartilhada", "Mandou agir sem ver o plano.")),
}
TRECHOS_SHADOW = {
    "alternativas": (("Me dá duas ou três formas de fazer antes de eu escolher.",
                      "Pede opções antes de decidir, em vez de aceitar a primeira."),
                     ("Antes de seguir, quais seriam as alternativas?", "Mesma intenção: comparar caminhos.")),
    "falha-anterior": (("Da última vez saiu assim (colei o resultado errado); evita isso.",
                        "Usa o erro anterior como exemplo do que evitar."),),
    "escopo": (("Só mexe na aba do meu time, as outras não são minhas.", "Limita o que a IA pode alterar."),),
    "tom": (("Ajusta o tom, isso vai para [pessoa-2].", "Pede revisão de tom antes de mandar para fora."),),
}


def _pontos(num: int, den: int) -> int:
    return (200 * num + den) // (2 * den)


def _descoberta() -> tuple[list[dict], list[dict]]:
    """(new_behavior, new_behavior_variation no recorte window)."""
    novos, variacoes = [], []
    for (rot, como, tit, desc, lado, sit, rel, sorteio, sinal, pessoas, times, ini) in PADROES:
        ultimo = MESES[-1].replace(day=1).isoformat()
        linhas = []
        if como == "visible":  # o original: só o behavior novo visível tem (a variação do catálogo não tem)
            linhas.append({"variation_id": _gid(rot), "relation": "original", "title": tit, "description": desc,
                           "side": lado, "risk_type": "nenhum", "first_month": None, "fit_reason": None})
        for n, (relacao, vt, vd, vp, motivo) in enumerate(VARIACOES.get(rot, ())):
            linhas.append({"variation_id": _gid(rot + str(n), "v-"), "relation": relacao, "title": vt,
                           "description": vd, "side": vp, "risk_type": "nenhum",
                           "first_month": MESES[ini + 1 + n].replace(day=1).isoformat(), "fit_reason": motivo})
        # sem contagem, o behavior novo não tem variação na demonstração (nem linha do original)
        assert (rot in CONTAGEM_VARIACOES) == (rot in VARIACOES), rot
        if rot in CONTAGEM_VARIACOES:
            assert len(linhas) == len(CONTAGEM_VARIACOES[rot]), rot
            assert sum(c[0] for c in CONTAGEM_VARIACOES[rot] if c) <= sorteio, rot
        for v, conta in zip(linhas, CONTAGEM_VARIACOES.get(rot, ())):
            variacoes.append(dict(v, new_behavior_id=_gid(rot), slice="window", month=ultimo,
                                  discovery_version=None,
                                  sampled_occurrences=conta[0] if conta else None,
                                  pct_of_new_behavior=_pontos(conta[0], sorteio) if conta else None,
                                  distinct_people=conta[1] if conta else None, suppressed=conta is None,
                                  suppression_reason=None if conta else "protecao"))
        boa = sorteio if lado == "good" else sorteio // 2
        novos.append({"new_behavior_id": _gid(rot), "published_as": como, "title": tit, "description": desc,
                      "side": lado, "status": sit, "catalog_behavior": rel,
                      "risk_type": "nenhum", "risk_level": "low", "sampled_occurrences": sorteio,
                      "signal_occurrences": sinal, "good_occurrences": boa,
                      "risky_occurrences": sorteio - boa, "closing_occurrences": None,
                      "distinct_people": pessoas, "distinct_teams": times,
                      "first_month": MESES[ini].replace(day=1).isoformat(),
                      "since_month": None, "last_month": ultimo})
    novos.append({"new_behavior_id": _gid("alerta"), "published_as": "alert",
                  "title": "Cola uma credencial na conversa para a IA testar um acesso",
                  "description": "Põe a chave de acesso no texto do pedido.", "side": None, "status": None,
                  "catalog_behavior": None, "risk_type": "credencial", "risk_level": "critical",
                  "sampled_occurrences": None, "signal_occurrences": None, "good_occurrences": None,
                  "risky_occurrences": None, "closing_occurrences": None, "distinct_people": None,
                  "distinct_teams": None, "first_month": None,
                  "since_month": MESES[8].replace(day=1).isoformat(), "last_month": None})
    return novos, variacoes


def _projetar(linhas: list[dict], colunas: list[str], renomes: dict | None = None) -> dict:
    """{colunas, linhas}: cada linha como lista, na ordem das colunas de saída da consulta."""
    renomes = renomes or {}
    return {"colunas": colunas, "linhas": [[l[renomes.get(c, c)] for c in colunas] for l in linhas]}


def dados_demo() -> dict:
    """Os dados fictícios, no formato de saída de cada consulta (as colunas são as do SELECT dela)."""
    saida = {c["id"]: colunas_de_saida(c["sql"]) for c in ler_consultas()}
    cat = _catalogo()
    pratica, cob, custo = _pratica(cat), _cobertura(), _custo()
    novos, variacoes = _descoberta()
    cob_de = {(l["group_type"], l["group_code"], l["month"]): l for l in cob}
    comp = [l for l in pratica if l["item_type"] == "comportamento"]
    areas = []
    for l in pratica:
        if l["item_type"] != "dimensao":
            continue
        c = cob_de[(l["group_type"], l["group_code"], l["month"])]
        areas.append(dict(l, people_observed=c["people_observed"], judged_coverage=c["judged_coverage"],
                          coverage_suppressed=c["suppressed"]))
    trechos = [{"behavior": b, "verdict": v, "clause_id": cl, "evidence": ev, "rationale": ju}
               for b, ts in sorted(TRECHOS.items()) for v, cl, ev, ju in ts]
    tsh = [{"new_behavior_id": _gid(rot), "reason": "sample", "evidence": ev, "rationale": ju}
           for rot, ts in sorted(TRECHOS_SHADOW.items()) for ev, ju in ts]
    tabelas = {
        "00_meses": ([l for l in cob if l["group_code"] == "empresa"], {}),
        "00_catalogo": (cat, {}),
        "01_custo": (custo, {}),
        "02_areas": (areas, {"dimension": "item"}),
        "03_ranking": (comp, {"behavior": "item"}),
        "04_mapa": (pratica, {}),
        "05_insights": (comp, {"behavior": "item"}),
        "06_shadow": (novos, {}),
        "07_shadow_formas": ([v for v in variacoes if v["relation"] != "original"], {}),
        "07b_shadow_formas_contagem": (variacoes, {}),
        "08_detalhe_behavior": (comp, {"behavior": "item"}),
        "10_trechos_behavior": (trechos, {}),
        "11_trechos_shadow": (tsh, {}),
    }
    consultas = {cid: _projetar(tabelas[cid][0], saida[cid], tabelas[cid][1]) for cid in saida}
    # para o bloco não dobrar de tamanho: a consulta cujas colunas cabem nas de outra, sobre as mesmas linhas, vem
    # como {colunas, de} e o painel a projeta da outra
    for cid in ("03_ranking", "05_insights"):
        if set(saida[cid]) <= set(saida["08_detalhe_behavior"]):
            consultas[cid] = {"colunas": saida[cid], "de": "08_detalhe_behavior"}
    return {"demo": True, "nomes_dos_times": NOMES_DOS_TIMES, "consultas": consultas}


# ------------------------------------------------------------------------------------------------ o HTML

def _json_no_html(obj) -> str:
    """JSON compacto, com `</` escapado para não fechar o bloco."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True).replace("</", "<\\/")


def blocos(idioma: str = "pt") -> dict:
    return {"textos": _json_no_html(textos(idioma)["painel"]), "dados": _json_no_html(dados_demo())}


def ler_bloco(html: str, nome: str) -> str:
    ini = html.index(_BLOCO.format(nome)) + len(_BLOCO.format(nome))
    return html[ini:html.index("</script>", ini)]


def embutir(html: str, novos: dict) -> str:
    for nome, conteudo in novos.items():
        abre = _BLOCO.format(nome)
        if html.count(abre) != 1:
            raise ValueError(f"o HTML tem de ter um bloco {nome}, e um só")
        ini = html.index(abre) + len(abre)
        fim = html.index("</script>", ini)
        html = html[:ini] + conteudo + html[fim:]
    return html


def _ler_html() -> str:
    return HTML.read_bytes().decode("utf-8").replace("\r\n", "\n")


def _consultas_prontas(catalogo: str, schema: str, saida: Path, dialeto: dict | None, idioma: str) -> int:
    man, tx = manifesto(), textos(idioma)["painel_consultas"]
    saida.mkdir(parents=True, exist_ok=True)
    lista = []
    for c in ler_consultas():
        sql = renderizar(c["sql"], catalogo, schema, dialeto)
        (saida / f"{c['id']}.sql").write_bytes(sql.encode("utf-8"))
        lista.append({"id": c["id"], "titulo": tx[c["id"]]["titulo"], "descricao": tx[c["id"]]["descricao"],
                      "acesso": c["acesso"], "sql": sql,
                      "filtros": {p: {"tipo": man["parametros"][p]["tipo"], "padrao": man["parametros"][p]["padrao"]}
                                  for p in c["parametros"]}})
    (saida / "consultas-para-certificar.json").write_bytes(
        (json.dumps(lista, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    return len(lista)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Monta o painel c1 e as consultas do assistente de dados.")
    p.add_argument("uso", choices=("html", "verificar", "consultas"))
    p.add_argument("--idioma", default="pt")
    p.add_argument("--catalogo")
    p.add_argument("--schema")
    p.add_argument("--saida")
    p.add_argument("--dialeto")
    a = p.parse_args(argv)
    if a.uso == "consultas":
        if not (a.catalogo and a.schema and a.saida):
            print("consultas: faltam --catalogo, --schema e --saida", file=sys.stderr)
            return 2
        dialeto = json.loads(Path(a.dialeto).read_bytes().decode("utf-8")) if a.dialeto else None
        try:
            n = _consultas_prontas(a.catalogo, a.schema, Path(a.saida), dialeto, a.idioma)
        except ValueError as e:
            print(f"consultas: {e}", file=sys.stderr)
            return 2
        print(f"{n} consultas gravadas")
        return 0
    html = _ler_html()
    novo = embutir(html, blocos(a.idioma))
    if a.uso == "verificar":
        if novo != html:
            print("o HTML não está em dia: rode `python -I painel/montar.py html`", file=sys.stderr)
            return 1
        return 0
    HTML.write_bytes(novo.encode("utf-8"))
    print("painel/c1-behaviors.html atualizado")
    return 0


if __name__ == "__main__":
    sys.exit(main())
