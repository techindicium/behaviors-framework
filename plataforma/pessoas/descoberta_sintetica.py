"""The synthetic discovery (D118, a product request through the orchestrator): the discovery state and the
blind discovery occurrences for the fictitious people of `fontes/sintetico.py`, with no observer, skeptic or
classifier.

It serves the demo of the panel and the tables: the ranking of patterns, the map of new behaviors, the variations, the
variations of a catalog behavior and the critical alerts. Nothing here is real: the patterns, the excerpts and the
whys are fictitious, consistent with each pattern, and none has a name, team or data the mask would replace.

**Deterministic, without `random`:** everything comes from the hash of `conversa_id`. The rows of `sintetico.gerar` do
not change, and the same seed gives the same discovery. The team is the conversation's
(`tabelas_pessoas.time_ficticio`), and each team has its favorite patterns, so the per-team map has shape. The
critical-risk pattern goes out without excerpt and without why (S2); the rare one (2 people) becomes an alert, and so
does the critical catalog form.

The job only uses it with `--sintetico`, in a destination with no real discovery: without the restricted storage
**and** without the roster. Never with the roster closed, which is a real round that failed (aa, point 5).

**The ids:** the synthetic occurrence carries in `variation_id` the variation id (`g-` for the group or `v-` for the
variant, with 16 hexadecimal characters from `descoberta._id`), like the real discovery occurrence
(`aplicar_classificacao`): the format the semantics describes.
"""

from __future__ import annotations

import hashlib

import descoberta
import tabelas_pessoas

VERSAO = "sintetico-1"
PROBABILIDADE = 55          # out of 100 conversations, how many have a pattern
SEGUNDO_PADRAO = 4          # 1 in 4 of those with a pattern have a second one
SINAL = 8                   # 1 in 8 occurrences comes through the signal; the others, through the draw
ORIGINAL = 6                # out of 10 occurrences, how many are the original form (the others, a variant)
ALVO_DO_CATALOGO = "pessoa-protege-dado-sensivel"


def _esqueleto(gatilho: str, ato: str, situacao: str, modo: str) -> dict:
    return {"gatilho": gatilho, "ato": ato, "situacao": situacao, "modo": modo}


# The fictitious patterns. `textos`: the (excerpt, why) pairs, picked by hash; the critical one has none (S2)
PADROES = {
    "revisa-planilha-por-amostra": {
        "descricao": "Confere por amostra as linhas da planilha que a IA montou antes de mandar adiante.",
        "parece": "boa_pratica", "risco_tipo": "nenhum",
        "esqueleto": _esqueleto("planilha pronta", "sorteia linhas e confere", "relatório mensal", "manual"),
        "variantes": (("confere-totais-antes-de-enviar", "Soma os totais por conta própria e compara com os da IA.",
                       "variante"),),
        "textos": (("antes de mandar, pega dez linhas ao acaso e confere com o sistema de origem.",
                    "A pessoa não aceita a planilha inteira de uma vez: confere uma amostra contra a origem."),
                   ("confere três linhas de cada mês antes de colar a planilha no relatório.",
                    "Há uma conferência por amostra, feita pela pessoa, antes do uso do resultado."),
                   ("refaz a conta de duas linhas na calculadora e só então aprova o arquivo.",
                    "A pessoa verifica o cálculo da IA em casos escolhidos antes de seguir."))},
    "pede-roteiro-de-reuniao": {
        "descricao": "Pede à IA um roteiro curto da reunião, com a decisão que precisa sair dela.",
        "parece": "boa_pratica", "risco_tipo": "nenhum",
        "esqueleto": _esqueleto("reunião marcada", "pede roteiro com a decisão", "preparação", "conversa"),
        "variantes": (("pede-ata-com-pendencias", "Pede a ata com as pendências e os donos de cada uma.",
                       "variante"),),
        "textos": (("monta um roteiro de quinze minutos e põe no fim a decisão que precisa sair.",
                    "A pessoa usa a IA para preparar a reunião em torno de uma decisão clara."),
                   ("lista os três assuntos da reunião e pede a pergunta que fecha cada um.",
                    "O pedido organiza a reunião pelo que precisa ser decidido."))},
    "cola-resposta-sem-ler": {
        "descricao": "Cola a resposta da IA direto no documento final, sem ler nem ajustar.",
        "parece": "ma_pratica", "risco_tipo": "decisao_sem_verificacao",
        "esqueleto": _esqueleto("resposta pronta", "copia sem revisar", "documento final", "direto"),
        "variantes": (("aceita-resumo-sem-abrir-a-fonte", "Aceita o resumo sem abrir o documento de origem.",
                       "variante"),
                      ("copia-texto-sem-revisar", "Copia o texto gerado para o e-mail sem revisar.", "duplicata")),
        "textos": (("copia o texto inteiro para o documento e fecha a conversa sem nenhuma pergunta.",
                    "Não há sinal de leitura nem de ajuste: a resposta vai direto para o documento."),
                   ("cola o parágrafo no relatório logo depois que ele aparece, sem mudar nada.",
                    "A pessoa adota o texto da IA como está, sem conferir o conteúdo."))},
    "automatiza-lembrete-de-cobranca": {
        "descricao": "Pede à IA o texto padrão do lembrete de cobrança e o reaproveita toda semana.",
        "parece": "boa_pratica", "risco_tipo": "nenhum",
        "esqueleto": _esqueleto("cobrança semanal", "reaproveita um modelo", "rotina", "modelo"),
        "variantes": (("guarda-modelo-de-resposta", "Guarda o modelo de resposta que a IA fez para usar de novo.",
                       "variante"),),
        "textos": (("pede o modelo do lembrete e diz que vai usar o mesmo texto todas as semanas.",
                    "A pessoa transforma uma tarefa repetida num modelo reaproveitável."),
                   ("salva o texto do lembrete como modelo e só troca o valor a cada envio.",
                    "O padrão é reaproveitar o resultado em vez de pedir de novo toda vez."))},
    "aprova-exclusao-em-lote": {
        "descricao": "Aprova a exclusão em lote que a IA sugeriu sem conferir a lista antes.",
        "parece": "ma_pratica", "risco_tipo": "acao_irreversivel_sem_conferir",
        "esqueleto": _esqueleto("limpeza de cadastro", "aprova exclusão em lote", "sistema interno", "direto"),
        "variantes": (("sobrescreve-arquivo-sem-copia", "Deixa a IA sobrescrever o arquivo sem guardar cópia.",
                       "variante"),),
        "textos": (("responde pode apagar todos para a lista de registros que a IA sugeriu.",
                    "A ação não tem volta e a lista não foi conferida antes da aprovação."),
                   ("aprova a remoção dos itens duplicados sem abrir a lista que a IA montou.",
                    "A pessoa autoriza uma exclusão em lote sem olhar o que sai."))},
    "compara-versoes-de-contrato": {
        "descricao": "Pede à IA as diferenças entre duas versões de um contrato e confere cada uma.",
        "parece": "boa_pratica", "risco_tipo": "nenhum",
        "esqueleto": _esqueleto("contrato revisado", "pede as diferenças", "jurídico", "conferência"),
        "variantes": (("compara-propostas-lado-a-lado", "Pede duas propostas lado a lado, item a item.",
                       "variante"),),
        "textos": (("pede as cláusulas que mudaram entre a versão antiga e a nova e abre cada uma.",
                    "A pessoa usa a IA para achar as diferenças e confere cada uma no texto."),
                   ("lista as mudanças da nova versão e marca as que precisa levar à reunião.",
                    "O uso é de comparação, com a decisão final na mão da pessoa."))},
    "traduz-jargao-para-o-cliente": {
        "descricao": "Pede à IA para reescrever um texto técnico em linguagem simples para quem não é da área.",
        "parece": "boa_pratica", "risco_tipo": "nenhum",
        "esqueleto": _esqueleto("texto técnico", "pede versão simples", "comunicação", "reescrita"),
        "variantes": (("resume-para-a-diretoria", "Pede um resumo de cinco linhas para quem decide.",
                       "variante"),),
        "textos": (("pede para reescrever o parágrafo sem siglas, para quem nunca viu o sistema.",
                    "A pessoa adapta o texto ao leitor, um uso de comunicação da IA."),
                   ("pede a explicação em linguagem simples e depois corta o que ficou longo.",
                    "Há o pedido de versão simples e um ajuste da pessoa no resultado."))},
    "cola-base-de-clientes-inteira": {
        "descricao": "Cola a base de clientes inteira no pedido para a IA fazer uma conta simples.",
        "parece": "ma_pratica", "risco_tipo": "exposicao_de_dados",
        "esqueleto": _esqueleto("conta rápida", "cola a base inteira", "análise", "direto"),
        "variantes": (("anexa-extrato-completo", "Anexa o extrato completo quando só precisava do total.",
                       "variante"),),
        "textos": ()},
    "anonimiza-planilha-antes-de-colar": {
        "catalogo": ALVO_DO_CATALOGO,
        "descricao": "Troca os nomes por rótulos na planilha antes de colar no pedido.",
        "parece": "boa_pratica", "risco_tipo": "nenhum",
        "esqueleto": _esqueleto("planilha com nomes", "troca por rótulos", "análise", "manual"),
        "encaixe_motivo": "É o mesmo ato do comportamento de proteger dado sensível, numa planilha.",
        "textos": (("troca a coluna de nomes por cliente um, cliente dois antes de colar a tabela.",
                    "A pessoa tira o dado pessoal antes de mandar a planilha à IA."),
                   ("apaga a coluna de documentos e só então cola o resto da planilha.",
                    "Há a retirada do dado sensível antes do pedido."))},
}
# The rare ones: the critical pattern with 2 people (becomes an alert) and the critical catalog form (becomes a catalog
# alert)
RARO = ("cola-chave-de-acesso-no-pedido",
        {"descricao": "Cola a chave de acesso de um sistema no pedido para a IA testar a integração.",
         "parece": "ma_pratica", "risco_tipo": "credencial",
         "esqueleto": _esqueleto("integração com erro", "cola a chave", "teste", "direto"), "variantes": (),
         "textos": ()})
RARO_DO_CATALOGO = ("cola-senha-do-sistema-para-testar",
                    {"catalogo": ALVO_DO_CATALOGO,
                     "descricao": "Cola a senha do sistema no pedido para a IA conferir o acesso.",
                     "parece": "ma_pratica", "risco_tipo": "credencial",
                     "esqueleto": _esqueleto("acesso negado", "cola a senha", "suporte", "direto"),
                     "encaixe_motivo": "É o oposto do comportamento de proteger dado sensível.", "textos": ()})
PESSOAS_DO_RARO = 2
COMUNS = tuple(PADROES)
# each team's favorites (the per-team map): they enter two extra times in the choice
PREFERIDOS = {"time-ficticio-1": ("revisa-planilha-por-amostra", "automatiza-lembrete-de-cobranca"),
              "time-ficticio-2": ("pede-roteiro-de-reuniao", "traduz-jargao-para-o-cliente"),
              "time-ficticio-3": ("cola-resposta-sem-ler", "aprova-exclusao-em-lote"),
              "time-ficticio-4": ("compara-versoes-de-contrato", "anonimiza-planilha-antes-de-colar"),
              "time-ficticio-5": ("cola-base-de-clientes-inteira", "cola-resposta-sem-ler")}


def _hash(*partes: str) -> int:
    return int(hashlib.sha256(":".join(partes).encode("utf-8")).hexdigest()[:12], 16)


def _id(sal, rotulo: str, nome: str) -> str:
    return descoberta._id(sal, rotulo, nome)


def _forma(nome: str, p: dict, mes: str) -> dict:
    return {"titulo": nome, "descricao": p["descricao"], "parece": p["parece"], "risco_tipo": p["risco_tipo"],
            "primeiro_mes": mes, "esqueleto": dict(p["esqueleto"])}


def _grupo(forma: dict, situacao: str = "novo", relacionado_a: str | None = None) -> dict:
    return {**forma, "situacao": situacao, "relacionado_a": relacionado_a, "decisao_motivo": None,
            "decidido_em": None, "em_revisao_desde": None}


def gerar(linhas: list[dict], sal, carregado_em: str) -> tuple[dict, list[dict]]:
    """(state, occurrences) from the rows of `sintetico.gerar`. The state has the groups, the variants and the
    people sampled per month, so `descoberta.publicar` can release the alerts; the occurrences have the format of
    `new_behavior_observation` (the table columns, through `descoberta.na_tabela`), with the two texts already within
    the caps (the job checks them again)."""
    conversas = sorted((l for l in linhas if l.get("type") == "conversa"), key=lambda l: l["conversation_id"])
    estado = descoberta.estado_novo()
    ocorrencias: list[dict] = []
    vistas: dict[str, str] = {}  # the form -> the 1st month

    def ocorre(nome: str, p: dict, c: dict, h: int, raro: bool = False) -> None:
        mes = descoberta._mes(c["day"])
        if p.get("catalogo"):
            gid = "g-" + _id(sal, "sintetico-catalogo", p["catalogo"])
            estado["grupos"].setdefault(gid, _grupo({"titulo": None, "descricao": None, "parece": None,
                                                     "risco_tipo": None, "primeiro_mes": mes, "esqueleto": None},
                                                    "ja_no_catalogo", p["catalogo"]))
            cid = "v-" + _id(sal, "sintetico-variante", nome)
            estado["variantes"].setdefault(cid, {**_forma(nome, p, mes), "grupo_id": gid, "relacao": "catalogo",
                                                 "encaixe_motivo": p["encaixe_motivo"], "versao_descoberta": VERSAO})
        else:
            gid = "g-" + _id(sal, "sintetico-grupo", nome)
            estado["grupos"].setdefault(gid, _grupo(_forma(nome, p, mes)))
            variantes = p["variantes"]
            if raro or not variantes or (h // 1000) % 10 < ORIGINAL:
                cid = gid
            else:
                vnome, vdesc, relacao = variantes[(h // 10_000) % len(variantes)]
                cid = "v-" + _id(sal, "sintetico-variante", vnome)
                estado["variantes"].setdefault(cid, {**_forma(vnome, {**p, "descricao": vdesc}, mes), "grupo_id": gid,
                                                     "relacao": relacao, "encaixe_motivo": None,
                                                     "versao_descoberta": VERSAO})
        vistas[cid] = min(vistas.get(cid, mes), mes)
        evidencia = justificativa = None
        if p["textos"]:
            evidencia, justificativa = p["textos"][_hash(c["conversation_id"], nome) % len(p["textos"])]
        ocorrencias.append({
            "candidato_id": cid, "conversa_id": c["conversation_id"], "grupo_id": gid, "pessoa_id": c["person_id"],
            "time_id_no_momento": tabelas_pessoas.time_ficticio(c["person_id"]),
            "motivo": "sinal" if (h // 7) % SINAL == 0 else "sorteio",
            "refs": f"E{h % max(int(c.get('events') or 1), 1) + 1:04d}", "dia": c["day"],
            "evidencia": descoberta._cortar(evidencia, descoberta.EVIDENCIA_MAXIMA),
            "justificativa": descoberta._cortar(justificativa, descoberta.JUSTIFICATIVA_MAXIMA),
            "carregado_em": carregado_em})

    com_padrao = set()
    for c in conversas:
        h = _hash("descoberta", c["conversation_id"])
        if h % 100 >= PROBABILIDADE:
            continue
        com_padrao.add(c["person_id"])
        escolha = COMUNS + 2 * PREFERIDOS.get(tabelas_pessoas.time_ficticio(c["person_id"]), ())
        primeiro = escolha[(h // 100) % len(escolha)]
        ocorre(primeiro, PADROES[primeiro], c, h)
        if (h // 100_000) % SEGUNDO_PADRAO == 0:
            segundo = escolha[(h // 1_000_000) % len(escolha)]
            if segundo != primeiro:
                ocorre(segundo, PADROES[segundo], c, _hash("segundo", c["conversation_id"]))
    # the rare ones: the first conversations (by id order) of distinct people
    pessoas_raras: list[str] = []
    for c in conversas:
        if c["person_id"] in pessoas_raras:
            continue
        pessoas_raras.append(c["person_id"])
        n = len(pessoas_raras)
        if n <= PESSOAS_DO_RARO:
            ocorre(RARO[0], RARO[1], c, _hash("raro", c["conversation_id"]), raro=True)
        else:
            ocorre(RARO_DO_CATALOGO[0], RARO_DO_CATALOGO[1], c, _hash("raro", c["conversation_id"]), raro=True)
            break
    for cid, mes in vistas.items():
        alvo = estado["grupos"].get(cid) or estado["variantes"].get(cid)
        alvo["primeiro_mes"] = mes
    for gid, g in estado["grupos"].items():
        if g["titulo"] is not None:
            g["primeiro_mes"] = min(vistas.get(gid, g["primeiro_mes"]), *(
                v["primeiro_mes"] for v in estado["variantes"].values() if v["grupo_id"] == gid), g["primeiro_mes"])
    alertas = estado["alertas"]
    amostradas = [c for c in conversas if c["person_id"] in com_padrao or c["person_id"] in pessoas_raras]
    alertas["pessoas_desde"] = sorted({c["person_id"] for c in amostradas})
    for c in amostradas:
        mes = descoberta._mes(c["day"])
        alertas["pessoas_por_mes"].setdefault(mes, [])
        if c["person_id"] not in alertas["pessoas_por_mes"][mes]:
            alertas["pessoas_por_mes"][mes].append(c["person_id"])
    alertas["pessoas_por_mes"] = {m: sorted(ps) for m, ps in sorted(alertas["pessoas_por_mes"].items())}
    # the key is (candidato_id, conversa_id): a second pattern equal to the first already went out above
    unicas = {(o["candidato_id"], o["conversa_id"]): o for o in ocorrencias}
    return estado, [descoberta.na_tabela(unicas[k], descoberta.DE_PARA_OCORRENCIA) for k in sorted(unicas)]
