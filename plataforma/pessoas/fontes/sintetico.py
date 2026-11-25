"""A fonte sintética (M26, frente 1b; D98): pessoas fictícias geradas dentro do job, sem arquivo de entrada.

`gerar(semente, pessoas)` devolve linhas `consolidado-pessoa/1` (já julgadas, como o `rodar.py exportar` entrega),
determinísticas pela semente e sem relógio: a mesma semente dá as mesmas linhas. Ninguém real: o identificador é
`ficticia-<semente>-<n>`, o pseudônimo usa o sal fixo de teste `SAL` (escrito aqui, de propósito: protege só de quem
não tem este arquivo) e o `aceite_ref` é `sintetico`.

O catálogo vem do `catalogo.py`, e a marca `conduzida`, da regra do catálogo (D84): o sintético não decide nada que a
regra decide.
"""

from __future__ import annotations

import hashlib
import random
import sys
from datetime import date, timedelta
from pathlib import Path

from . import Fonte

_PESSOAS = Path(__file__).resolve().parents[1]
if str(_PESSOAS) not in sys.path:
    sys.path.insert(0, str(_PESSOAS))

import catalogo  # noqa: E402
import contrato  # noqa: E402

SAL = b"m26-sal-de-teste-sintetico"
ACEITE = "sintetico"
VERSAO_JUIZ = "sintetico-1"
INICIO = date(2026, 9, 1)  # a janela fictícia: 90 dias a partir daqui (fixa: o teste não depende do relógio)
DIAS = 90
SUPERFICIES = ("code", "cowork", "chat")
FILTRA_POR_USUARIO = "sim"
# os motivos do `na` que o sintético sorteia: o `desacordo` só sai da segunda leitura, que ele não simula (e a lista
# fixa deixa as linhas iguais para a mesma semente)
MOTIVOS_NA = ("escopo", "sem_gatilho", "lacuna", "nao_julgavel")
# D117: a evidência e a justificativa fictícias, por veredito. A escolha é por hash da chave da ocorrência, e não pelo
# `random`: as linhas de antes, para a mesma semente, não mudam. Nenhum nome, time ou dado: a máscara não troca nada
EVIDENCIAS = {
    "true": ("antes de mandar, confere os totais com a planilha da semana passada.",
             "pede que o resumo cite de onde veio cada número.",
             "testa a fórmula com dois casos conhecidos antes de usar no relatório.",
             "diz qual formato quer: uma tabela curta, com três colunas."),
    "false": ("pode mandar assim mesmo, não precisa conferir.",
              "copia o texto gerado direto no e-mail do fechamento.",
              "aceita a primeira versão sem olhar os valores.",
              "pede só 'melhora isso', sem dizer o que falta."),
}
JUSTIFICATIVAS = {
    "true": "A pessoa conferiu o resultado antes de adotar: o ato citado mostra a checagem feita por ela.",
    "false": "A pessoa adotou o resultado sem a checagem que o comportamento pede; o ato citado é o momento em que "
             "ela poderia ter conferido.",
    "na": "Não houve como julgar nesta conversa ({motivo}): sem o ato que o comportamento observa.",
}


def textos_ficticios(cid: str, behavior: str, n: int, veredito: str, motivo_na) -> tuple[str | None, str]:
    """(evidencia, justificativa) fictícias e plausíveis de uma ocorrência sintética; no `na`, sem evidência."""
    if veredito == "na":
        return None, JUSTIFICATIVAS["na"].format(motivo=motivo_na)
    opcoes = EVIDENCIAS[veredito]
    i = int(hashlib.sha256(f"{cid}:{behavior}:{n}".encode("utf-8")).hexdigest()[:8], 16) % len(opcoes)
    return opcoes[i], JUSTIFICATIVAS[veredito]


class Adaptador(Fonte):
    NOME = "sintetico"
    TIPO = "sintetico"
    FILTRA_POR_USUARIO = FILTRA_POR_USUARIO


def identificador(semente: int, n: int) -> str:
    return f"ficticia-{semente}-{n}"


def gerar(semente: int, pessoas: int, juizes: int = 4, conversas_max: int = 8) -> list[dict]:
    """Linhas `consolidado-pessoa/1` de `pessoas` pessoas fictícias: para cada uma, de 1 a `conversas_max` conversas
    na janela, e, em cada conversa, ocorrências dos behaviors das dimensões com gatilho. O padrão (8) dá as mesmas
    linhas de antes para a mesma semente; os agregados (3c) usam mais, para ter quem converse muito."""
    if juizes not in (1, 4):
        raise ValueError("juizes deve ser 1 ou 4")
    if isinstance(conversas_max, bool) or not isinstance(conversas_max, int) or conversas_max < 1:
        raise ValueError("conversas_max deve ser um inteiro de 1 em diante")
    rng = random.Random(semente)
    comps = catalogo.carregar()
    versao = comps[0]["versao_catalogo"]
    linhas: list[dict] = []
    for p in range(1, pessoas + 1):
        pid = contrato.pessoa_id(identificador(semente, p), SAL)
        for c in range(1, rng.randint(1, conversas_max) + 1):
            cid = contrato.conversa_id(f"sessao-ficticia-{semente}-{p}-{c}", SAL)
            dia = INICIO + timedelta(days=rng.randrange(DIAS))
            superficie = rng.choice(SUPERFICIES)
            bep = "nao" if superficie == "chat" else rng.choice(("sim", "sim", "desconhecido"))
            degrau = rng.choice((1, 2, 3)) if bep == "sim" else None
            eventos = rng.randint(6, 60)
            dimensoes = sorted(rng.sample(contrato.DIMENSOES, rng.randint(1, 4)), key=contrato.DIMENSOES.index)
            linhas.append({
                "esquema": contrato.ESQUEMA_CONSOLIDADO, "tipo": "conversa", "conversa_id": cid, "pessoa_id": pid,
                "aceite_ref": ACEITE, "superficie": superficie, "fonte_tipo": "sintetico", "adaptador": "sintetico",
                "contexto_bep": bep, "degrau": degrau, "eventos": eventos, "dimensoes_com_gatilho": dimensoes,
                "julgado_em": f"{dia.isoformat()}T18:00:00Z", "dia": dia.isoformat(), "versao_catalogo": versao,
                "versao_juiz": VERSAO_JUIZ, "juizes": juizes, "estado": "julgada", "nivel_fonte": "N2",
                "idioma": rng.choice(("pt", "pt", "en")),
            })
            for comp in comps:
                if comp["dimensao"] not in dimensoes or rng.random() < 0.4:
                    continue
                for n in range(1, rng.choice((1, 1, 2)) + 1):
                    veredito = rng.choice(("true", "true", "false", "na"))
                    etapa = rng.choice((None, 1, 2, 3, 4, 5, 6)) if bep == "sim" else None
                    linha = {
                        "esquema": contrato.ESQUEMA_CONSOLIDADO, "tipo": "ocorrencia", "conversa_id": cid,
                        "pessoa_id": pid, "behavior": comp["name"], "dimensao": comp["dimensao"], "n": n,
                        "veredito": veredito,
                        "motivo_na": rng.choice(MOTIVOS_NA) if veredito == "na" else None,
                        "clausula_id": f"modos-de-falha:{rng.randint(1, 3)}" if veredito == "false" else None,
                        "ref": f"E{rng.randint(1, eventos):04d}", "etapa": etapa,
                        "conduzida": catalogo.conduzida(comp, bep, etapa, degrau),
                        "confirmada": rng.random() < 0.9, "julgado_por": "modelo",
                    }
                    linha["evidencia"], linha["justificativa"] = textos_ficticios(
                        cid, comp["name"], n, veredito, linha["motivo_na"])
                    linhas.append(linha)
    return linhas
