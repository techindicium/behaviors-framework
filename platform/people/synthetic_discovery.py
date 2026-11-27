"""The synthetic discovery (D118, a product request through the orchestrator): the discovery state and the
blind discovery occurrences for the fictitious people of `sources/synthetic.py`, with no observer, skeptic or
classifier.

It serves the demo of the panel and the tables: the ranking of patterns, the map of new behaviors, the variations, the
variations of a catalog behavior and the critical alerts. Nothing here is real: the patterns, the excerpts and the
whys are fictitious, consistent with each pattern, and none has a name, team or data the mask would replace.

**Deterministic, without `random`:** everything comes from the hash of `conversation_id`. The rows of `synthetic.generate` do
not change, and the same seed gives the same discovery. The team is the conversation's
(`people_tables.fictitious_team`), and each team has its favorite patterns, so the per-team map has shape. The
critical-risk pattern goes out without excerpt and without why (S2); the rare one (2 people) becomes an alert, and so
does the critical catalog form.

The job only uses it with `--synthetic`, in a destination with no real discovery: without the restricted storage
**and** without the roster. Never with the roster closed, which is a real round that failed (aa, point 5).

**The ids:** the synthetic occurrence carries in `variation_id` the variation id (`g-` for the group or `v-` for the
variant, with 16 hexadecimal characters from `discovery._id`), like the real discovery occurrence
(`apply_classification`): the format the semantics describes.
"""

from __future__ import annotations

import hashlib

import discovery
import people_tables

VERSION = "synthetic-1"
PROBABILITY = 55          # out of 100 conversations, how many have a pattern
SECOND_PATTERN = 4          # 1 in 4 of those with a pattern have a second one
SIGNAL_EVERY = 8                   # 1 in 8 occurrences comes through the signal; the others, through the draw
ORIGINAL_SHARE = 6                # out of 10 occurrences, how many are the original form (the others, a variant)
CATALOG_TARGET = "person-protects-sensitive-data"


def _skeleton(trigger: str, action: str, situation: str, mode: str) -> dict:
    return {"trigger": trigger, "action": action, "situation": situation, "mode": mode}


# The fictitious patterns, by name (the `title` that goes to the tables). `seed`: the pattern's first name, which only
# feeds the hashes (the ids and the pick of the texts), so the demo stays the same; it never goes to a table. Each
# variation is (name, seed, description, relation). `texts`: the (excerpt, why) pairs, picked by hash; the critical one
# has none (S2)
PATTERNS = {
    "reviews-spreadsheet-by-sample": {
        "seed": "revisa-planilha-por-amostra",
        "description": "Confere por amostra as linhas da planilha que a IA montou antes de mandar adiante.",
        "side": "good", "risk_type": "none",
        "skeleton": _skeleton("planilha pronta", "sorteia linhas e confere", "relatório mensal", "manual"),
        "variations": (("checks-totals-before-sending", "confere-totais-antes-de-enviar",
                        "Soma os totais por conta própria e compara com os da IA.", "variation"),),
        "texts": (("antes de mandar, pega dez linhas ao acaso e confere com o sistema de origem.",
                    "A pessoa não aceita a planilha inteira de uma vez: confere uma amostra contra a origem."),
                   ("confere três linhas de cada mês antes de colar a planilha no relatório.",
                    "Há uma conferência por amostra, feita pela pessoa, antes do uso do resultado."),
                   ("refaz a conta de duas linhas na calculadora e só então aprova o arquivo.",
                    "A pessoa verifica o cálculo da IA em casos escolhidos antes de seguir."))},
    "asks-for-meeting-agenda": {
        "seed": "pede-roteiro-de-reuniao",
        "description": "Pede à IA um roteiro curto da reunião, com a decisão que precisa sair dela.",
        "side": "good", "risk_type": "none",
        "skeleton": _skeleton("reunião marcada", "pede roteiro com a decisão", "preparação", "conversa"),
        "variations": (("asks-for-minutes-with-open-items", "pede-ata-com-pendencias",
                        "Pede a ata com as pendências e os donos de cada uma.", "variation"),),
        "texts": (("monta um roteiro de quinze minutos e põe no fim a decisão que precisa sair.",
                    "A pessoa usa a IA para preparar a reunião em torno de uma decisão clara."),
                   ("lista os três assuntos da reunião e pede a pergunta que fecha cada um.",
                    "O pedido organiza a reunião pelo que precisa ser decidido."))},
    "pastes-answer-unread": {
        "seed": "cola-resposta-sem-ler",
        "description": "Cola a resposta da IA direto no documento final, sem ler nem ajustar.",
        "side": "risky", "risk_type": "unverified_decision",
        "skeleton": _skeleton("resposta pronta", "copia sem revisar", "documento final", "direto"),
        "variations": (("accepts-summary-without-opening-source", "aceita-resumo-sem-abrir-a-fonte",
                        "Aceita o resumo sem abrir o documento de origem.", "variation"),
                       ("copies-text-without-reviewing", "copia-texto-sem-revisar",
                        "Copia o texto gerado para o e-mail sem revisar.", "duplicate")),
        "texts": (("copia o texto inteiro para o documento e fecha a conversa sem nenhuma pergunta.",
                    "Não há sinal de leitura nem de ajuste: a resposta vai direto para o documento."),
                   ("cola o parágrafo no relatório logo depois que ele aparece, sem mudar nada.",
                    "A pessoa adota o texto da IA como está, sem conferir o conteúdo."))},
    "automates-billing-reminder": {
        "seed": "automatiza-lembrete-de-cobranca",
        "description": "Pede à IA o texto padrão do lembrete de cobrança e o reaproveita toda semana.",
        "side": "good", "risk_type": "none",
        "skeleton": _skeleton("cobrança semanal", "reaproveita um modelo", "rotina", "modelo"),
        "variations": (("saves-reply-template", "guarda-modelo-de-resposta",
                        "Guarda o modelo de resposta que a IA fez para usar de novo.", "variation"),),
        "texts": (("pede o modelo do lembrete e diz que vai usar o mesmo texto todas as semanas.",
                    "A pessoa transforma uma tarefa repetida num modelo reaproveitável."),
                   ("salva o texto do lembrete como modelo e só troca o valor a cada envio.",
                    "O padrão é reaproveitar o resultado em vez de pedir de novo toda vez."))},
    "approves-bulk-deletion": {
        "seed": "aprova-exclusao-em-lote",
        "description": "Aprova a exclusão em lote que a IA sugeriu sem conferir a lista antes.",
        "side": "risky", "risk_type": "unchecked_irreversible_action",
        "skeleton": _skeleton("limpeza de cadastro", "aprova exclusão em lote", "sistema interno", "direto"),
        "variations": (("overwrites-file-without-backup", "sobrescreve-arquivo-sem-copia",
                        "Deixa a IA sobrescrever o arquivo sem guardar cópia.", "variation"),),
        "texts": (("responde pode apagar todos para a lista de registros que a IA sugeriu.",
                    "A ação não tem volta e a lista não foi conferida antes da aprovação."),
                   ("aprova a remoção dos itens duplicados sem abrir a lista que a IA montou.",
                    "A pessoa autoriza uma exclusão em lote sem olhar o que sai."))},
    "compares-contract-versions": {
        "seed": "compara-versoes-de-contrato",
        "description": "Pede à IA as diferenças entre duas versões de um contrato e confere cada uma.",
        "side": "good", "risk_type": "none",
        "skeleton": _skeleton("contrato revisado", "pede as diferenças", "jurídico", "conferência"),
        "variations": (("compares-proposals-side-by-side", "compara-propostas-lado-a-lado",
                        "Pede duas propostas lado a lado, item a item.", "variation"),),
        "texts": (("pede as cláusulas que mudaram entre a versão antiga e a nova e abre cada uma.",
                    "A pessoa usa a IA para achar as diferenças e confere cada uma no texto."),
                   ("lista as mudanças da nova versão e marca as que precisa levar à reunião.",
                    "O uso é de comparação, com a decisão final na mão da pessoa."))},
    "translates-jargon-for-client": {
        "seed": "traduz-jargao-para-o-cliente",
        "description": "Pede à IA para reescrever um texto técnico em linguagem simples para quem não é da área.",
        "side": "good", "risk_type": "none",
        "skeleton": _skeleton("texto técnico", "pede versão simples", "comunicação", "reescrita"),
        "variations": (("summarizes-for-leadership", "resume-para-a-diretoria",
                        "Pede um resumo de cinco linhas para quem decide.", "variation"),),
        "texts": (("pede para reescrever o parágrafo sem siglas, para quem nunca viu o sistema.",
                    "A pessoa adapta o texto ao leitor, um uso de comunicação da IA."),
                   ("pede a explicação em linguagem simples e depois corta o que ficou longo.",
                    "Há o pedido de versão simples e um ajuste da pessoa no resultado."))},
    "pastes-whole-customer-base": {
        "seed": "cola-base-de-clientes-inteira",
        "description": "Cola a base de clientes inteira no pedido para a IA fazer uma conta simples.",
        "side": "risky", "risk_type": "information_exposure",
        "skeleton": _skeleton("conta rápida", "cola a base inteira", "análise", "direto"),
        "variations": (("attaches-full-statement", "anexa-extrato-completo",
                        "Anexa o extrato completo quando só precisava do total.", "variation"),),
        "texts": ()},
    "anonymizes-spreadsheet-before-pasting": {
        "seed": "anonimiza-planilha-antes-de-colar",
        "catalog": CATALOG_TARGET,
        "description": "Troca os nomes por rótulos na planilha antes de colar no pedido.",
        "side": "good", "risk_type": "none",
        "skeleton": _skeleton("planilha com nomes", "troca por rótulos", "análise", "manual"),
        "fit_reason": "É o mesmo ato do comportamento de proteger dado sensível, numa planilha.",
        "texts": (("troca a coluna de nomes por cliente um, cliente dois antes de colar a tabela.",
                    "A pessoa tira o dado pessoal antes de mandar a planilha à IA."),
                   ("apaga a coluna de documentos e só então cola o resto da planilha.",
                    "Há a retirada do dado sensível antes do pedido."))},
}
# The rare ones: the critical pattern with 2 people (becomes an alert) and the critical catalog form (becomes a catalog
# alert)
RARE = ("pastes-access-key-in-request",
        {"seed": "cola-chave-de-acesso-no-pedido",
         "description": "Cola a chave de acesso de um sistema no pedido para a IA testar a integração.",
         "side": "risky", "risk_type": "credential",
         "skeleton": _skeleton("integração com erro", "cola a chave", "teste", "direto"), "variations": (),
         "texts": ()})
RARE_IN_CATALOG = ("pastes-system-password-to-test",
                    {"seed": "cola-senha-do-sistema-para-testar", "catalog": CATALOG_TARGET,
                     "description": "Cola a senha do sistema no pedido para a IA conferir o acesso.",
                     "side": "risky", "risk_type": "credential",
                     "skeleton": _skeleton("acesso negado", "cola a senha", "suporte", "direto"),
                     "fit_reason": "É o oposto do comportamento de proteger dado sensível.", "texts": ()})
RARE_PEOPLE = 2
COMMON = tuple(PATTERNS)
# each team's favorites (the per-team map): they enter two extra times in the choice
PREFERRED = {"fictitious-team-1": ("reviews-spreadsheet-by-sample", "automates-billing-reminder"),
              "fictitious-team-2": ("asks-for-meeting-agenda", "translates-jargon-for-client"),
              "fictitious-team-3": ("pastes-answer-unread", "approves-bulk-deletion"),
              "fictitious-team-4": ("compares-contract-versions", "anonymizes-spreadsheet-before-pasting"),
              "fictitious-team-5": ("pastes-whole-customer-base", "pastes-answer-unread")}


def _hash(*parts: str) -> int:
    return int(hashlib.sha256(":".join(parts).encode("utf-8")).hexdigest()[:12], 16)


def _id(salt, label: str, name: str) -> str:
    return discovery._id(salt, label, name)


def _variation(name: str, p: dict, month: str) -> dict:
    return {"title": name, "description": p["description"], "side": p["side"], "risk_type": p["risk_type"],
            "first_month": month, "skeleton": dict(p["skeleton"])}


def _new_behavior(variation: dict, status: str = "new", catalog_behavior: str | None = None) -> dict:
    return {**variation, "status": status, "catalog_behavior": catalog_behavior, "decision_reason": None,
            "decided_on": None, "in_review_since": None}


def generate(rows: list[dict], salt, loaded_at: str) -> tuple[dict, list[dict]]:
    """(state, occurrences) from the rows of `synthetic.generate`. The state has the groups, the variants and the
    people sampled per month, so `discovery.publish` can release the alerts; the occurrences have the format of
    `new_behavior_observation` (the table columns, through `discovery.to_table`), with the two texts already within
    the caps (the job checks them again)."""
    conversations = sorted((l for l in rows if l.get("type") == "conversation"), key=lambda l: l["conversation_id"])
    state = discovery.new_state()
    observations: list[dict] = []
    seen: dict[str, str] = {}  # the form -> the 1st month

    def occur(name: str, p: dict, c: dict, h: int, rare: bool = False) -> None:
        month = discovery._month(c["day"])
        if p.get("catalog"):
            gid = "g-" + _id(salt, "synthetic-catalog", p["catalog"])
            state["new_behaviors"].setdefault(gid, _new_behavior({"title": None, "description": None, "side": None,
                                                                  "risk_type": None, "first_month": month,
                                                                  "skeleton": None},
                                                                 "catalog_variation", p["catalog"]))
            cid = "v-" + _id(salt, "synthetic-variation", p["seed"])
            state["variations"].setdefault(cid, {**_variation(name, p, month), "new_behavior_id": gid,
                                                 "relation": "catalog", "fit_reason": p["fit_reason"],
                                                 "discovery_version": VERSION})
        else:
            gid = "g-" + _id(salt, "synthetic-new-behavior", p["seed"])
            state["new_behaviors"].setdefault(gid, _new_behavior(_variation(name, p, month)))
            variants = p["variations"]
            if rare or not variants or (h // 1000) % 10 < ORIGINAL_SHARE:
                cid = gid
            else:
                vname, vseed, vdesc, relation = variants[(h // 10_000) % len(variants)]
                cid = "v-" + _id(salt, "synthetic-variation", vseed)
                state["variations"].setdefault(cid, {**_variation(vname, {**p, "description": vdesc}, month),
                                                     "new_behavior_id": gid, "relation": relation, "fit_reason": None,
                                                     "discovery_version": VERSION})
        seen[cid] = min(seen.get(cid, month), month)
        evidence = rationale = None
        if p["texts"]:
            evidence, rationale = p["texts"][_hash(c["conversation_id"], p["seed"]) % len(p["texts"])]
        observations.append({
            "variation_id": cid, "conversation_id": c["conversation_id"], "new_behavior_id": gid,
            "person_id": c["person_id"], "team_id_at_time": people_tables.fictitious_team(c["person_id"]),
            "reason": "signal" if (h // 7) % SIGNAL_EVERY == 0 else "sample",
            "event_refs": f"E{h % max(int(c.get('events') or 1), 1) + 1:04d}", "day": c["day"],
            "evidence": discovery._cut(evidence, discovery.MAX_EVIDENCE),
            "rationale": discovery._cut(rationale, discovery.MAX_RATIONALE),
            "loaded_at": loaded_at})

    with_pattern = set()
    for c in conversations:
        h = _hash("discovery", c["conversation_id"])
        if h % 100 >= PROBABILITY:
            continue
        with_pattern.add(c["person_id"])
        choice = COMMON + 2 * PREFERRED.get(people_tables.fictitious_team(c["person_id"]), ())
        first = choice[(h // 100) % len(choice)]
        occur(first, PATTERNS[first], c, h)
        if (h // 100_000) % SECOND_PATTERN == 0:
            second = choice[(h // 1_000_000) % len(choice)]
            if second != first:
                occur(second, PATTERNS[second], c, _hash("second", c["conversation_id"]))
    # the rare ones: the first conversations (by id order) of distinct people
    rare_people: list[str] = []
    for c in conversations:
        if c["person_id"] in rare_people:
            continue
        rare_people.append(c["person_id"])
        n = len(rare_people)
        if n <= RARE_PEOPLE:
            occur(RARE[0], RARE[1], c, _hash("rare", c["conversation_id"]), rare=True)
        else:
            occur(RARE_IN_CATALOG[0], RARE_IN_CATALOG[1], c, _hash("rare", c["conversation_id"]), rare=True)
            break
    for cid, month in seen.items():
        target = state["new_behaviors"].get(cid) or state["variations"].get(cid)
        target["first_month"] = month
    for gid, g in state["new_behaviors"].items():
        if g["title"] is not None:
            g["first_month"] = min(seen.get(gid, g["first_month"]), *(
                v["first_month"] for v in state["variations"].values() if v["new_behavior_id"] == gid),
                g["first_month"])
    alerts = state["alerts"]
    sampled = [c for c in conversations if c["person_id"] in with_pattern or c["person_id"] in rare_people]
    alerts["people_since"] = sorted({c["person_id"] for c in sampled})
    for c in sampled:
        month = discovery._month(c["day"])
        alerts["people_by_month"].setdefault(month, [])
        if c["person_id"] not in alerts["people_by_month"][month]:
            alerts["people_by_month"][month].append(c["person_id"])
    alerts["people_by_month"] = {m: sorted(ps) for m, ps in sorted(alerts["people_by_month"].items())}
    # the key is (variation_id, conversation_id): a second pattern equal to the first already went out above
    unique = {(o["variation_id"], o["conversation_id"]): o for o in observations}
    return state, [discovery.to_table(unique[k], discovery.OBSERVATION_COLUMNS) for k in sorted(unique)]
