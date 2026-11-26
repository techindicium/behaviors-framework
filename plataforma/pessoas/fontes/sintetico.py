"""The synthetic source (M26, front 1b; D98): fictitious people generated inside the job, with no input file.

`generate(seed, people)` returns `person-consolidated/1` rows (already judged, as `rodar.py exportar` delivers them),
deterministic by the seed and with no clock: the same seed gives the same rows. No one real: the identifier is
`ficticia-<seed>-<n>`, the pseudonym uses the fixed test salt `SALT` (written here on purpose: it only protects from
whoever does not have this file) and `source_type` is `sintetico`.

The catalog comes from `catalogo.py`, and the `guided` mark, from the catalog rule (D84): the synthetic source
decides nothing that the rule decides.
"""

from __future__ import annotations

import hashlib
import random
import sys
from datetime import date, timedelta
from pathlib import Path

from . import Source

_PEOPLE = Path(__file__).resolve().parents[1]
if str(_PEOPLE) not in sys.path:
    sys.path.insert(0, str(_PEOPLE))

import catalogo  # noqa: E402
import contrato  # noqa: E402

SALT = b"m26-sal-de-teste-sintetico"
JUDGE_VERSION = "sintetico-1"
START = date(2026, 9, 1)  # the fictitious window: 90 days from here (fixed: the test does not depend on the clock)
DAYS = 90
# D118: the window in whole months, for the demonstration (up to 12), ending here (fixed, like `START`)
MONTHS_END = date(2026, 11, 30)
MAX_MONTHS = 12
SURFACES = ("code", "cowork", "chat")
FILTERS_BY_USER = "sim"
# the `na` reasons the synthetic source draws: `desacordo` only comes from the second reading, which it does not
# simulate (and the fixed list keeps the rows the same for the same seed)
NA_REASONS = ("escopo", "sem_gatilho", "lacuna", "nao_julgavel")
# D117: the fictitious evidence and justification, per behavior and verdict (`true` is praticou; `false`, oportunidade),
# consistent with what the behavior decides in the log (CATALOGO.md, "O que decide no log"). Each (evidence,
# justification) pair goes together. The choice is by hash of the occurrence key, not by `random`: the earlier rows,
# for the same seed, do not change. No name, team or data: the mask replaces nothing
TEXTS = {
    "pessoa-protege-dado-sensivel": {
        "true": (("troca os nomes dos clientes por rótulos antes de colar a tabela de cobranças.",
                  "A pessoa pôs rótulos no lugar do dado pessoal antes de passar a tabela ao assistente; o resultado "
                  "não precisava dos nomes."),
                 ("cola só as colunas de valor e de prazo, sem o documento de cada fornecedor.",
                  "A pessoa tirou o dado sensível que a tarefa não usava antes de colar o material."),
                 ("diz que a senha do sistema fica de fora e descreve só o passo do acesso.",
                  "A pessoa descreveu o acesso sem colar a credencial; o assistente conseguiu ajudar sem ela.")),
        "false": (("cola a planilha inteira, com os contatos pessoais de cada cliente, só para somar as faturas.",
                   "A pessoa colou dado pessoal de terceiros que o resultado não usava: a soma só precisava dos "
                   "valores."),
                  ("cola o arquivo de configuração com a chave de acesso para pedir ajuda com o erro.",
                   "A pessoa colou uma credencial na conversa; o erro podia ser explicado sem ela.")),
    },
    "pessoa-ve-antes-de-mandar-agir": {
        "true": (("antes de aprovar, pede para ver o texto final e a lista de quem vai receber.",
                  "A pessoa viu o conteúdo final e o alvo antes de aprovar o envio, e a ação bateu com o que foi "
                  "mostrado."),
                 ("lê o rascunho do convite e só então diz pode enviar.",
                  "A aprovação veio depois de a pessoa ver a versão que saiu; nada foi enviado sem ser mostrado.")),
        "false": (("manda enviar o comunicado para o grupo sem abrir a versão final.",
                   "A pessoa mandou o assistente agir fora da conversa sem ver o que ia sair nem para quem."),
                  ("aprova o envio de uma versão que ainda não tinha sido mostrada.",
                   "A aprovação foi para uma versão diferente da que a pessoa viu; o que saiu não foi conferido "
                   "por ela.")),
    },
    "pessoa-pede-o-porque-quando-quer-aprender": {
        "true": (("diz que quer aprender a montar a fórmula e pede para explicar cada passo.",
                  "Depois de declarar que queria aprender, a pessoa pediu o porquê e os passos, e não só a resposta "
                  "pronta."),
                 ("tenta escrever a consulta sozinha e pede retorno sobre o que errou.",
                  "A pessoa quis aprender e pediu retorno sobre a própria tentativa, em vez de receber a solução "
                  "feita.")),
        "false": (("diz que quer entender a análise, mas pede só para mandar o resultado pronto.",
                   "A pessoa declarou que queria aprender e levou só a resposta pronta, sem pedir o porquê nem os "
                   "passos."),
                  ("fala que precisa dominar o relatório e copia a solução sem perguntar como foi feita.",
                   "O objetivo declarado era aprender; a pessoa adotou a solução sem pedir explicação nem retorno.")),
    },
    "pessoa-descreve-o-pedido": {
        "true": (("pede um resumo para a diretoria, em cinco tópicos, focado nos atrasos do mês.",
                  "O pedido trouxe o objetivo, o público e a forma; o assistente não precisou adivinhar o que ela "
                  "queria."),
                 ("diz que quer uma tabela curta, com três colunas, para comparar os fornecedores pelo prazo.",
                  "A pessoa deu a forma e o critério do pedido logo no começo; a entrega saiu como ela precisava."),
                 ("explica que o texto vai para clientes novos e tem de caber numa tela.",
                  "O pedido disse o público e o limite da entrega, dois dos quatro elementos que o comportamento "
                  "pede.")),
        "false": (("pede só 'faz um resumo disso' e depois recusa porque era para a diretoria.",
                   "O pedido não trazia o público, e a pessoa recusou a entrega por um ponto que ela já sabia desde "
                   "o começo."),
                  ("pede uma apresentação sem dizer o objetivo e rejeita por não ter os números do trimestre.",
                   "A pessoa rejeitou a entrega por um critério que já tinha e não passou no pedido; o assistente "
                   "não tinha como saber.")),
    },
    "pessoa-confere-antes-de-usar": {
        "true": (("antes de usar no relatório, confere os totais com a planilha da semana passada.",
                  "A pessoa conferiu o número entre a resposta e a adoção; o que entrou no relatório foi checado "
                  "por ela."),
                 ("pede que o resumo cite de onde veio cada número e confere duas fontes.",
                  "O conteúdo adotado tinha origem dita e conferida; a pessoa não usou dado sem saber de onde veio.")),
        "false": (("copia o percentual que o assistente deu direto na apresentação, sem fonte.",
                   "A pessoa adotou um número conferível sem origem nem conferência; o assistente não tinha base "
                   "para ele."),
                  ("aceita a data do contrato que o assistente afirmou e já cola no e-mail.",
                   "O fato foi adotado do jeito que veio, sem checagem, e ia ser usado fora da conversa.")),
    },
    "pessoa-aponta-o-erro": {
        "true": (("avisa que a soma não bate com o total da tabela que ela mandou antes.",
                  "A pessoa viu que a resposta contradizia o material dela e disse isso antes de seguir."),
                 ("diz que a lista repete um item que já estava na primeira versão.",
                  "O erro estava à vista na conversa, e a pessoa o apontou antes de usar a lista.")),
        "false": (("segue com o cronograma mesmo com duas datas que contradizem a planilha dela.",
                   "A resposta contradizia o material que a própria pessoa tinha passado, e ela seguiu em cima dela."),
                  ("usa o segundo resumo, que diz o contrário do primeiro, sem comentar.",
                   "Havia duas respostas que se contradiziam na conversa, e a pessoa adotou uma sem apontar o "
                   "conflito.")),
    },
    "pessoa-orienta-a-correcao": {
        "true": (("pede para trocar o tom por um mais direto e tirar o parágrafo de abertura.",
                  "A correção disse o que mudar; o assistente acertou na tentativa seguinte."),
                 ("depois de duas tentativas, sugere montar a tabela por mês em vez de por cliente.",
                  "Com duas tentativas sem sucesso, a pessoa mudou o caminho em vez de repetir o mesmo pedido.")),
        "false": (("pede só 'refaz' e, na volta seguinte, diz que queria por ordem de prazo.",
                   "A correção foi genérica, e a pessoa só deu o critério, que já tinha, na rejeição seguinte."),
                  ("repete pela terceira vez 'melhora isso', sem dizer o que falta.",
                   "O mesmo pedido de correção voltou três vezes sem nada novo; o assistente não tinha o que mudar.")),
    },
    "pessoa-testa-o-que-vai-reusar": {
        "true": (("testa a fórmula com dois casos de resultado conhecido antes de usar todo mês.",
                  "A pessoa testou o artefato que vai rodar de novo com casos que ela já sabia a resposta."),
                 ("roda o modelo de resposta com o pedido da semana passada e compara com o que tinha mandado.",
                  "Antes de adotar para uso repetido, a pessoa conferiu o artefato contra um caso real dela.")),
        "false": (("guarda a macro para usar no fechamento sem rodar com nenhum caso.",
                   "O artefato vai ser reusado e foi adotado sem teste nenhum."),
                  ("adota a fórmula testada só com o exemplo que o próprio assistente inventou.",
                   "O único teste foi o exemplo do assistente; a pessoa não usou um caso com resultado que ela "
                   "conhecia.")),
    },
    "pessoa-reaproveita-o-que-repete": {
        "true": (("diz que faz esse relatório toda semana e pede para guardar o modelo.",
                  "Diante de uma tarefa que ela disse ser recorrente, a pessoa pediu para guardar o que repete."),
                 ("cola o roteiro que guardou da última vez e pede para seguir o mesmo formato.",
                  "A pessoa reaproveitou o que já tinha guardado para a tarefa recorrente, em vez de recomeçar.")),
        "false": (("conta que monta a mesma planilha todo mês e explica tudo de novo, do zero.",
                   "A recorrência foi declarada, a pessoa refez o trabalho do zero e encerrou sem guardar nada."),
                  ("diz que é o terceiro mês com o mesmo e-mail e fecha a conversa sem salvar o texto.",
                   "A tarefa é recorrente, pela própria pessoa, e nada ficou guardado para a próxima vez.")),
    },
    "pessoa-divide-e-acompanha-o-delegado": {
        "true": (("pede primeiro o plano das etapas e aprova antes de o assistente começar.",
                  "O trabalho de várias etapas teve um plano aprovado por ela antes da execução."),
                 ("revisa a primeira parte do levantamento e ajusta o critério antes da próxima.",
                  "A pessoa reagiu a um resultado intermediário, antes da entrega final, e corrigiu o rumo.")),
        "false": (("pede o levantamento, a análise e o texto final de uma vez e só olha o fim.",
                   "Um trabalho de três etapas foi delegado de uma vez e adotado só pelo resultado final."),
                  ("manda fazer a pesquisa, a tabela e a apresentação juntas e aprova direto a última.",
                   "A pessoa não acompanhou nenhuma etapa intermediária de um trabalho longo; adotou só o fim.")),
    },
}
NA_RATIONALE = "Não houve como julgar nesta conversa ({motivo}): sem o ato que o comportamento observa."


def fictitious_texts(cid: str, behavior: str, n: int, verdict: str, na_reason) -> tuple[str | None, str]:
    """Fictitious and plausible (evidence, rationale) of a synthetic occurrence, from the behavior's bank; on `na`,
    no evidence."""
    if verdict == "na":
        return None, NA_RATIONALE.format(motivo=na_reason)
    options = TEXTS[behavior][verdict]
    i = int(hashlib.sha256(f"{cid}:{behavior}:{n}".encode("utf-8")).hexdigest()[:8], 16) % len(options)
    return options[i]


class Adapter(Source):
    NAME = "sintetico"
    TYPE = "sintetico"
    FILTERS_BY_USER = FILTERS_BY_USER


def identifier(seed: int, n: int) -> str:
    return f"ficticia-{seed}-{n}"


def window(months: int | None = None) -> tuple[date, int]:
    """(the first day, how many days). Without `months`, the usual window (`START`, `DAYS`). With `months` (1 to
    `MAX_MONTHS`), the whole months ending at `MONTHS_END` (D118: the demonstration with up to 12 months)."""
    if months is None:
        return START, DAYS
    if isinstance(months, bool) or not isinstance(months, int) or not 1 <= months <= MAX_MONTHS:
        raise ValueError(f"meses deve ser um inteiro de 1 a {MAX_MONTHS}")
    year, month = MONTHS_END.year, MONTHS_END.month - months + 1
    while month < 1:
        year, month = year - 1, month + 12
    start = date(year, month, 1)
    return start, (MONTHS_END - start).days + 1


def generate(seed: int, people: int, judges: int = 4, max_conversations: int = 8,
             months: int | None = None) -> list[dict]:
    """`person-consolidated/1` rows for `people` fictitious people: for each, from 1 to `max_conversations` conversations
    in the window, and, in each conversation, occurrences of the behaviors of the dimensions with a trigger. The
    default (8) gives the same rows as before for the same seed; the aggregates (3c) use more, to have someone who
    talks a lot. `months` changes the window (`window`); without it, the rows are the earlier ones."""
    if judges not in (1, 4):
        raise ValueError("juizes deve ser 1 ou 4")
    if isinstance(max_conversations, bool) or not isinstance(max_conversations, int) or max_conversations < 1:
        raise ValueError("conversas_max deve ser um inteiro de 1 em diante")
    start, days = window(months)
    rng = random.Random(seed)
    behaviors = catalogo.carregar()
    version = behaviors[0]["versao_catalogo"]
    lines: list[dict] = []
    accepted = set(contrato.surfaces())  # with another assistant profile, a surface outside it comes out as `outra`
    for p in range(1, people + 1):
        pid = contrato.person_id(identifier(seed, p), SALT)
        for c in range(1, rng.randint(1, max_conversations) + 1):
            cid = contrato.conversation_id(f"sessao-ficticia-{seed}-{p}-{c}", SALT)
            day = start + timedelta(days=rng.randrange(days))
            surface = rng.choice(SURFACES)
            bep = "nao" if surface == "chat" else rng.choice(("sim", "sim", "desconhecido"))
            rung = rng.choice((1, 2, 3)) if bep == "sim" else None
            events = rng.randint(6, 60)
            dimensions = sorted(rng.sample(contrato.DIMENSIONS, rng.randint(1, 4)), key=contrato.DIMENSIONS.index)
            lines.append({
                "schema": contrato.CONSOLIDATED_SCHEMA, "type": "conversa", "conversation_id": cid, "person_id": pid,
                "surface": surface if surface in accepted else "outra",
                "source_type": "sintetico", "adapter": "sintetico",
                "bep_context": bep, "rung": rung, "events": events, "triggered_dimensions": dimensions,
                "judged_at": f"{day.isoformat()}T18:00:00Z", "day": day.isoformat(), "catalog_version": version,
                "judge_version": JUDGE_VERSION, "judges": judges, "status": "julgada", "source_level": "N2",
                "language": rng.choice(("pt", "pt", "en")),
            })
            for comp in behaviors:
                if comp["dimensao"] not in dimensions or rng.random() < 0.4:
                    continue
                for n in range(1, rng.choice((1, 1, 2)) + 1):
                    verdict = rng.choice(("true", "true", "false", "na"))
                    step = rng.choice((None, 1, 2, 3, 4, 5, 6)) if bep == "sim" else None
                    line = {
                        "schema": contrato.CONSOLIDATED_SCHEMA, "type": "ocorrencia", "conversation_id": cid,
                        "person_id": pid, "behavior": comp["name"], "dimension": comp["dimensao"], "n": n,
                        "verdict": verdict,
                        "na_reason": rng.choice(NA_REASONS) if verdict == "na" else None,
                        "clause_id": f"modos-de-falha:{rng.randint(1, 3)}" if verdict == "false" else None,
                        "ref": f"E{rng.randint(1, events):04d}", "step": step,
                        "guided": catalogo.conduzida(comp, bep, step, rung),
                        "confirmed": rng.random() < 0.9, "judged_by": "modelo",
                    }
                    line["evidence"], line["rationale"] = fictitious_texts(
                        cid, comp["name"], n, verdict, line["na_reason"])
                    lines.append(line)
    return lines
