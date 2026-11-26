"""The blind discovery (M26, front 3e; architecture §4, revised by D108 and by E1 to E8 of 7a).

What people already do with AI that the catalog does not map yet. In this order, per round:
1. **the sample** (`sample`): 1 in 5 of the judged conversations with 4 turns or more, by the hash of `conversa_id`;
   and, always, the conversation with a mask signal **in what the person put in** (E4: their messages and the result
   of reading a file they asked for; never the assistant text nor a tool it called on its own). The conversation the
   hash draws is `sorteio`, with priority; the other is `signal` (E3). D116 (2): the **closing** (`fecho`) is the third
   origin, that of the candidates the plugin session found at the closing of a project and sent up through the
   practice bridge; they enter at step 4, with the debate already closed, and are counted apart
   (`ocorrencias_fecho`), adding to the other origins only in the K people;
2. **the observer** and **the skeptic**, blind: the request carries no catalog, no `name`, no judgment, nor the table
   of risk levels, only the list of `risco_tipo` (D108) and the EMPTY template of `BEHAVIOR.md`. Since phase 5
   (decision 7), each pattern is a draft `estado: candidato` in the catalog format, and the skeptic checks it field by
   field; a draft out of format counts in `recusado_por_formato` and does not enter;
3. **the logic closes the debate** (`close_debate`): only a `mantido` or `reescrito` with the literal proof checked,
   the paraphrase without 5 consecutive words from an event, without anything the mask replaces and without a
   forbidden term (E2) becomes a candidate. Each refusal is counted by reason (E6). The forbidden term (3e-r1,
   orchestrator decision): the identifier of a roster team, on its own, when it is not a common area word; one that is
   ("comercial") only in context ("time comercial", "área comercial"); and the Installation list. The skeptic
   receives the list in the request and rewrites without it;
4. **the classifier**, with the catalog and the 10 most similar groups: `duplicata_de`, `variante_de`,
   `ja_no_catalogo` or `novo`, with the fit reason in one sentence, which the enablement team reads in the variant
   (3e-r1). It receives the candidate's draft and each group's, and may return the group's consolidated draft
   (`consolidate_draft`). It never writes to the catalog;
5. **the 2nd pass** (`prepare_merge`, orchestrator decision): with 2 or more `novo` in the round, the classifier
   runs again, each new one against the new ones before it in the round, so that two of the same pattern become a
   single group. The cost goes to the `descoberta` stage, like the rest;
6. **the consolidation** (`consolidate`): the group, the variant and the occurrence; the count, always recalculated
   from the occurrence; the risk from the Core table, which the Installation only hardens; the publication.

**What lives where:**
- the state (the groups, the variants and the held alerts) lives in the restricted storage
  (`<restrito>/descoberta/estado.json`). Until it is published, the alert exists only there (E2);
- `new_behavior_observation` is **individual** (E1): it has the person and the conversation, and is read only through
  the individual query;
- `new_behavior` (the new behavior) and `new_behavior_variation` (its variations) are what the enablement team reads,
  with no person or conversation. Only a group with 3 people (`K_PEOPLE`), a released alert and a variation of a
  catalog behavior (`ja_no_catalogo`) with 3 people (E8) get in. The published new behavior carries the draw
  occurrences per side (the good and the risky of the same behavior are not mixed into a single count; 3e-r1);
- `new_behavior_variation` (D122 and the 2026-11-25 merge, `count_variations`) has each variation of those groups,
  with the description, per month and over the window, with suppression on write (the `k_variations`, the complementary
  suppression among the variations, among the sides and among the months); a critical variation never has a row,
  and a closed month freezes (`frozen_since`);
- the tables speak English (names and reading labels); the state and the agents keep the inner codes, and the swap is
  at the boundary (`to_table`, `from_table`);
- the critical alert goes out with 1 occurrence, with no area, person, count, day or `ref`, and only when the sample
  accumulated since the last alert has 5 people (`K_ALERT`); otherwise, it is held for the next round (E2,
  orchestrator decision). It carries only the month;
- the ids are HMAC with the salt and a label of their own: without the salt, the id cannot be traced back to the
  conversation (E2);
- the round folder (`<restrito>/descoberta/rodadas/<dia>/`), with the masked text in the requests, is removed at
  consolidation.

**Manual and automatic mode:** the same files. `prepare_observer`, `prepare_skeptic`,
`prepare_classifier` and `prepare_merge` write the requests and the lists `pedidos-<etapa>.txt` (the format of
`dossies.txt`); the orchestrator session writes the answers to `respostas/<etapa>/<chave>.json`, or
`answer_with_model` writes them through `modelo.judge_dossiers`. The summary has counts only.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import re
import secrets
import shutil
import unicodedata
from pathlib import Path

import agregados
import catalogo
import contrato
import mascara
import modelo as modelo_mod

STATE_SCHEMA = "discovery-state/1"
QUEUE_SCHEMA = "discovery-queue/1"
AGENTS = Path(__file__).resolve().parent / "agentes"

RISK_TYPES = ("exposicao_de_dados", "credencial", "acao_irreversivel_sem_conferir", "decisao_sem_verificacao",
               "regra_da_empresa", "nenhum")
# E8: the order of the levels is this constant, from most to least severe, and never that of a dictionary
RISK_LEVELS = ("critico", "alto", "medio", "baixo")
# the Core table (D108, item 4; deviation 2, a starting point the product owner validates at the end). The Installation
# only hardens it
RISK_LEVEL = {"credencial": "critico", "exposicao_de_dados": "critico", "acao_irreversivel_sem_conferir": "alto",
               "decisao_sem_verificacao": "medio", "regra_da_empresa": "medio", "nenhum": "baixo"}
SIDES = ("boa_pratica", "ma_pratica")
SKEPTIC_DECISIONS = ("mantido", "reescrito", "descartado")
CLASSES = ("duplicata_de", "variante_de", "ja_no_catalogo", "novo")
STATUSES = ("novo", "em_revisao", "promovido", "descartado", "ja_no_catalogo")
TEAM_DECISIONS = ("em_revisao", "promovido", "descartado")
# D116 (2): `fecho` is the candidate that the plugin session found at the closing of a project and sent up through the
# practice bridge. It is a biased slice (only BEP projects, closed): counted apart, and added to the draw only in the K
# people
REASONS = ("sorteio", "sinal", "fecho")
STAGES = ("observador", "cetico", "classificador", "juntar")
PUBLISHED_AS = ("visivel", "alerta", "ja_no_catalogo")

SAMPLE_EVERY = 5             # 1 in 5
MIN_TURNS = 4       # the person's messages
K_PEOPLE = 3           # E8: the group (and the `ja_no_catalogo`) appears with 3 distinct people
K_ALERT = 5            # E2: the alert goes out when the sample since the last alert has 5 people
# D122: the `new_behavior_variation` cell with fewer than K_FORMAS distinct people goes out without a number. The
# default is the group's (A_CONFIRMAR by the product owner); the Installation only hardens it (`descoberta.k_variations` in
# the config)
K_VARIATIONS = K_PEOPLE
VARIATION_SLICES = ("mes", "janela")
PROTECTION = "protecao"
MAX_PATTERNS = 5
# E6, revised in 3e-r1: copying is measured in words (lowercase, no accents, no punctuation). The 12-character rule
# refused trivial excerpts ("um relatorio", " de cobranca") and knocked out the risk shadows of synthetic round r1
COPY_WORDS = 5      # the summary counts `recusado_por_copia`
MIN_EXCERPT = 3
MAX_REASON = 300     # the fit reason is one sentence
# 3e-r2 (orchestrator, after h1 and s1): the long reason goes back to the agent once; on the second time, the candidate
# goes on with this reason instead of being lost
LONG_REASON_ERROR = (f"o `reason` passou de {MAX_REASON} caracteres: uma frase sobre o alvo, "
                     "sem listar o catálogo")
REASON_TOO_LONG = "motivo longo demais"
STAGES_WITH_REASON = ("classificador", "juntar")
SIMILAR_COUNT = 10
DAYS_IN_REVIEW = 30
# D118 (product decision, following D117): the occurrence carries the excerpt that supports the pattern and the short
# why, under the same caps as `person_behavior_observation` (`contrato.MAX_EVIDENCE` and
# `contrato.MAX_RATIONALE`; a test checks). The whole conversation never goes into the tables; the critical-risk
# pattern goes without both (S2)
MAX_EVIDENCE = 200
MAX_RATIONALE = 1000

# E4: the signal counts the mask's marks only in what the person put in
SIGNAL_MARKS = {"credencial": "[credencial]", "documento": "[documento]", "email": "[email]"}

# E2, revised in 3e-r1: a team identifier that is a common area word (no accents, lowercase) is forbidden only after
# one of these context words; on its own, it shows up in any work paraphrase ("fechamento financeiro")
COMMON_AREA_WORDS = {
    "comercial", "vendas", "venda", "financeiro", "financas", "operacoes", "operacao", "marketing", "juridico", "rh",
    "pessoas", "ti", "tecnologia", "compras", "suprimentos", "logistica", "produto", "produtos", "dados", "suporte",
    "atendimento", "cobranca", "fiscal", "contabilidade", "contabil", "controladoria", "engenharia", "qualidade",
    "seguranca", "administrativo", "administracao", "estrategia", "inovacao", "projetos", "planejamento",
    "tesouraria", "faturamento", "credito", "riscos", "auditoria", "comunicacao", "relacionamento", "sucesso",
    "cliente", "clientes", "parcerias", "expansao", "pesquisa", "desenvolvimento", "infraestrutura", "manutencao",
    "producao", "industrial", "sustentabilidade", "governanca", "compliance", "receita", "custos", "orcamento",
    "contas", "pagar", "receber", "a", "de", "do", "da", "dos", "das", "e",
    "sales", "finance", "operations", "legal", "hr", "it", "data", "support", "product", "engineering", "people"}
TEAM_CONTEXT_WORDS = ("time", "area", "equipe", "setor", "departamento", "squad", "nucleo", "gerencia", "diretoria",
                    "team")
PARAPHRASE_FIELDS = ("name", "intent", "trigger", "action", "situation", "mode")
PATTERN_FIELDS = PARAPHRASE_FIELDS + ("side", "why", "risk_type", "quotes")
_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_REF = re.compile(r"^E\d{4,6}$")
_EVENT_TEXT_FIELDS = ("text", "summary", "input", "questions")

# Phase 5, decision 7 of the repository prompt: discovery speaks Agent Behavior. The observer returns each pattern as a
# `BEHAVIOR.md` draft with `estado: candidato`, from the EMPTY template (never a catalog behavior: the blindness holds).
# The skeptic checks it field by field; the classifier compares it with the catalog and keeps one consolidated draft per
# group. A draft out of format (the validator's candidate mode, `catalogo.candidate_errors`) does not join the group:
# it counts in `recusado_por_formato`. An answer in the old format (the paraphrase fields) is still accepted, and the
# logic writes it into the template (`draft_from_fields`); this is the closing path, which comes from the plugin
DRAFT_TEMPLATE = AGENTS / "modelo-behavior.md"
_TEMPLATE_MARK = re.compile(r"<[^<>\n]{3,}>")
_REF_IN_TEXT = re.compile(r"\bE\d{4,6}\b")
_LABEL = re.compile(r"^(?:#+\s*|-\s+)?(?:\*\*[^*\n]+\*\*:?\s*)?")
LOG_DECISION_LABEL = "O que decide no log:"


# ------------------------------------------------------------------------------------------------ texts and ids

def _strip_accents(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))


def _joined(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip()


def _cut(text, cap: int):
    """The text on a single line and up to `teto` characters (the cut ends in an ellipsis); empty becomes None."""
    if not isinstance(text, str) or not text.strip():
        return None
    t = _joined(unicodedata.normalize("NFC", text))
    return t if len(t) <= cap else t[:cap - 1].rstrip() + "…"


def _words(t: str) -> list[str]:
    return re.findall(r"\w+", _strip_accents(t).casefold().replace("_", " "))


def _id(salt, label: str, *parts: str) -> str:
    """HMAC with the salt and the discovery label (E2): without the salt, the id cannot be traced back to the
    conversation."""
    key = salt if isinstance(salt, bytes) else str(salt).encode("utf-8")
    return hmac.new(key, "|".join(("descoberta", label) + parts).encode("utf-8"),
                    hashlib.sha256).hexdigest()[:16]


def _event_text(ev: dict) -> str:
    out: list[str] = []
    for k in _EVENT_TEXT_FIELDS:
        v = ev.get(k)
        if isinstance(v, str):
            out.append(v)
        elif v is not None:
            out.append(json.dumps(v, ensure_ascii=False))
    return "\n".join(out)


def _month(day: str) -> str:
    return day[:7] + "-01"


def _json_bytes(data) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")


def _read_json(path: Path):
    return json.loads(path.read_bytes().decode("utf-8"))


# ------------------------------------------------------------------------------------------------ 1. the sample

def sampled(conversation_id: str) -> bool:
    """1 in `SAMPLE_EVERY`, by the hash of `conversa_id` (which is already an HMAC): no real random draw, no clock."""
    return int(hashlib.sha256(f"descoberta|amostra|{conversation_id}".encode("utf-8")).hexdigest()[:8], 16) % SAMPLE_EVERY == 0


def turn_count(lines: list[dict]) -> int:
    return sum(1 for ev in lines[1:] if isinstance(ev, dict) and ev.get("type") == "mensagem_pessoa")


def reads() -> frozenset:
    """The tools that only read, from the assistant profile (phase 3: no tool name in the core): those in
    `leitura` that are not also for writing, delegation or sending (the same order as `juiz_pessoas.effect`)."""
    f = contrato.profile("assistant")["tools"]
    return frozenset(f["leitura"]) - frozenset(f["gravacao"] + f["delegacao"] + f["envio"])


def _read_path(ev: dict) -> str:
    """The name of the file the read points to, from the file fields of the assistant profile; empty when it
    does not point to a file (then it is not the reading of a file the person asked for)."""
    entry = ev.get("input") if isinstance(ev.get("input"), dict) else {}
    path = next((entry[c] for c in contrato.profile("assistant")["fields"]["file"]
                    if isinstance(entry.get(c), str) and entry[c]), None)
    if not isinstance(path, str):
        summary = ev.get("summary") if isinstance(ev.get("summary"), str) else ""
        path = summary[len("arquivo: "):] if summary.startswith("arquivo: ") else ""
    return re.split(r"[\\/]", path.strip())[-1]


def person_texts(lines: list[dict]) -> list[str]:
    """E4: what the person put into the conversation. Counts their message and the result of reading a file
    whose name they wrote earlier (the file they asked to read). Does not count the assistant text nor a tool it called
    on its own. The attachments of `conversation/2` carry no content (only type and how many), so there is nothing to count
    in them."""
    texts, said, requested = [], [], set()
    read_only = reads()
    for ev in lines[1:]:
        if not isinstance(ev, dict):
            continue
        kind = ev.get("type")
        if kind == "mensagem_pessoa" and isinstance(ev.get("text"), str):
            texts.append(ev["text"])
            said.append(ev["text"].casefold())
        elif kind == "ferramenta" and ev.get("tool") in read_only and not ev.get("agent_id"):
            name = _read_path(ev).casefold()
            if name and any(name in f for f in said):
                requested.add(ev.get("tool_use_id"))
        elif kind == "ferramenta_resultado" and ev.get("tool_use_id") in requested and isinstance(ev.get("text"), str):
            texts.append(ev["text"])
    return texts


def signal(lines: list[dict]) -> dict[str, int]:
    """The second pass, counting only, by author (E4): the marks the mask left in what the person put in. The
    conversation already comes masked; nothing is replaced here."""
    texts = person_texts(lines)
    return {kind: sum(t.count(mark) for t in texts) for kind, mark in SIGNAL_MARKS.items()}


def sample(conversations: list[dict], judged=()) -> tuple[list[dict], dict]:
    """([{conversation_id, person_id, day, reason}], summary). `conversations`: [{conversation_id, person_id, day,
    lines}], masked, already from the roster, source N2 and within the cap. `judged`: the judged `conversation_id`s."""
    judged = set(judged)
    chosen = []
    for c in sorted(conversations, key=lambda c: c["conversation_id"]):
        cid = c["conversation_id"]
        if cid in judged and turn_count(c["lines"]) >= MIN_TURNS and sampled(cid):
            reason = "sorteio"
        elif any(signal(c["lines"]).values()):
            reason = "sinal"
        else:
            continue
        chosen.append({"conversation_id": cid, "person_id": c["person_id"], "day": day_of(c), "reason": reason})
    summary = {"collected": len(conversations), "sampled": len(chosen),
               "by_draw": sum(e["reason"] == "sorteio" for e in chosen),
               "by_signal": sum(e["reason"] == "sinal" for e in chosen)}
    return chosen, summary


def day_of(c: dict) -> str:
    if c.get("day"):
        return str(c["day"])[:10]
    for ev in c["lines"][1:]:
        if isinstance(ev, dict) and isinstance(ev.get("at"), str):
            return ev["at"][:10]
    raise ValueError("a conversa não tem dia")


# ------------------------------------------------------------------------------------------------ the draft

def empty_template() -> str:
    """The empty `BEHAVIOR.md` template, the only piece of the format the blind ones receive."""
    return DRAFT_TEMPLATE.read_bytes().decode("utf-8").replace("\r\n", "\n")


def _parts(text: str) -> tuple[dict, dict, str]:
    """(frontmatter, metadata, body) of a draft that already passed the format check."""
    m = catalogo.vb.FRONTMATTER.match(text)
    fm = catalogo.vb.read_yaml(m.group(1))
    meta = fm.get("metadata") if isinstance(fm.get("metadata"), dict) else {}
    return fm, meta, m.group(2).replace("\r\n", "\n")


def _normalized(text) -> str:
    return text.replace("\r\n", "\n").strip() + "\n" if isinstance(text, str) else ""


def draft_errors(text) -> list[str]:
    """The errors of a discovery draft: the validator's candidate mode and the catalog rules
    (`catalogo.candidate_errors`), plus the discovery ones: no `<...>` from the template left over, no event `id` in
    the text (the proof goes in `quotes`), `origin: descoberta`, and `side` and `risk_type` from the lists
    here."""
    if not isinstance(text, str) or not text.strip():
        return ["o rascunho é o texto de um BEHAVIOR.md"]
    text = _normalized(text)
    errors = catalogo.candidate_errors(text)
    if errors:
        return errors
    if _TEMPLATE_MARK.search(text):
        errors.append("ficou um `<...>` do modelo sem preencher")
    if _REF_IN_TEXT.search(text):
        errors.append("o rascunho não cita o `id` de um evento: a prova vai nas `quotes`")
    _, meta, body = _parts(text)
    # phase 5 critique: the agents' draft has only the template skeleton; the catalog sections come in the skill
    # `construir-behavior`, and the forms found, from the logic (`behavior_draft`)
    if any(f"{m.group(1)} {(m.group(2) or '').strip()}" in catalogo.vb.SECTIONS_AFTER_CALIBRATION
           for m in catalogo.vb.HEADING.finditer(body)):
        errors.append("o rascunho tem só as seções do modelo")
    if meta.get("origin") != "descoberta":
        errors.append("`metadata.origin` é `descoberta`")
    if meta.get("side") not in SIDES:
        errors.append(f"`metadata.side` fora da lista ({', '.join(SIDES)})")
    if meta.get("risk_type") not in RISK_TYPES:
        errors.append(f"`metadata.risk_type` fora da lista ({', '.join(RISK_TYPES)})")
    return errors


def _blocks(body: str) -> dict[str, str]:
    """The text of each skeleton section (`vb.SKELETON_SECTIONS`), without the label, and the title (`#`)."""
    vb = catalogo.vb
    found = []
    for section in vb.SKELETON_SECTIONS:
        m = re.search(r"(?m)^" + re.escape(section) + (r"[ \t]*$" if section.startswith("##") else ""), body)
        found.append((m.start(), m.end(), section))
    blocks = {}
    for i, (_, end, section) in enumerate(found):
        until = found[i + 1][0] if i + 1 < len(found) else len(body)
        blocks[section] = body[end:until].strip()
    title = re.search(r"(?m)^# (.+)$", body[:found[0][0]])
    blocks["#"] = title.group(1).strip() if title else ""
    return blocks


def _line_starting(block: str, label: str) -> str:
    for line in block.split("\n"):
        if line.startswith(label):
            return line[len(label):].strip()
    return ""


def draft_fields(text: str) -> dict:
    """The paraphrase the rest of the discovery uses (the `name` of the similar groups, the title and the skeleton
    of the state), read from a draft that already passed `draft_errors`. The `action` is the decision line on the
    side of `side`: the `sim` of the good practice, the `não` of the bad one."""
    vb = catalogo.vb
    fm, meta, body = _parts(_normalized(text))
    blocks = _blocks(body)
    decision = blocks["**Decisão:**"]
    yes, no, _ = (_line_starting(decision, r) for r in vb.LOG_DECISION_LINES)
    modes = vb.list_items(blocks["**Modos de falha:**"])
    return {"name": fm["name"][len(catalogo.PREFIX):], "intent": fm["description"],
            "trigger": " ".join(blocks["**Intenção:**"].split()),
            "action": yes if meta["side"] == "boa_pratica" else no,
            "situation": " ".join(decision.split(LOG_DECISION_LABEL)[0].split()),
            "mode": modes[0], "side": meta["side"], "risk_type": meta["risk_type"]}


def _in_closed_list(key: str, value) -> bool:
    """A `metadata` value that is in a closed list (from the catalog or from the discovery): not free text."""
    closed = {**catalogo.CLOSED_VALUES, "status": catalogo.STATUSES, "origin": ("descoberta",), "side": SIDES,
                "risk_type": RISK_TYPES}
    return isinstance(closed.get(key), tuple) and value in closed[key]


def draft_texts(text: str) -> list[str]:
    """The free text of a draft, without the template labels: every text value of the frontmatter (at the top
    and in `metadata`), except `A_CONFIRMAR` and what is in a closed list, and each line of the body, including the
    headings (except the skeleton ones, which are fixed). This is where the paraphrase checks apply (the mask, the
    forbidden terms and the copy). Phase 5 critique: before, the `## ` headings and the top keys other than `name` and
    `description` escaped all three."""
    fm, meta, body = _parts(_normalized(text))
    open_value = catalogo.vb.OPEN_MARK
    texts = [v for k, v in fm.items() if k != "metadata" and isinstance(v, str) and v != open_value]
    texts += [v for k, v in meta.items() if isinstance(v, str) and v != open_value and not _in_closed_list(k, v)]
    fixed = set(catalogo.vb.known_headings()) | {LOG_DECISION_LABEL}
    for line in body.split("\n"):
        if not line.strip() or " ".join(line.split()) in fixed:
            continue
        rest = _LABEL.sub("", line.strip(), count=1).strip()
        if rest and rest != catalogo.vb.OPEN_MARK:
            texts.append(rest)
    return texts


def _title(name: str) -> str:
    t = name.replace("-", " ").strip()
    return t[:1].upper() + t[1:]


def _no_quotes(t: str) -> str:
    return " ".join(str(t).replace('"', "'").split())


def draft_from_fields(c: dict) -> str:
    """The draft, in the template, of a pattern in the old format (the paraphrase fields): the closing one, which
    comes from the plugin, and that of the groups from before decision 7. What the paraphrase does not say stays
    `A_CONFIRMAR`."""
    vb = catalogo.vb
    open_mark, good = vb.OPEN_MARK, c["side"] == "boa_pratica"
    _, template_meta, _ = _parts(empty_template())
    meta = {**template_meta, "side": c["side"], "risk_type": c["risk_type"]}
    mode = _no_quotes(c["mode"])
    if vb.PROOF not in mode:
        mode = f"{mode.rstrip('.')}. {vb.PROOF} {open_mark}"
    yes, no, na = vb.LOG_DECISION_LINES
    lines = ["---", f"name: {catalogo.PREFIX}{c['name']}", f'description: "{_no_quotes(c["intent"])}"',
              "metadata:"] + [f"  {k}: {v}" for k, v in meta.items()] + [
        "---", "", f"# {_title(c['name'])}", "",
        f"**Intenção:** {_no_quotes(c['intent'])} {_no_quotes(c['trigger'])}", "",
        "**Evidência:**", f"- {open_mark}", "", f"**Decisão:** {_no_quotes(c['situation'])}", "", LOG_DECISION_LABEL,
        f"{yes} {_no_quotes(c['action']) if good else open_mark}", f"{no} {open_mark if good else _no_quotes(c['action'])}",
        f"{na} {open_mark}", "", "**Modos de falha:**", f"- {mode}", "", "## Limites", "",
        f"- **Fora de escopo (`na`):** {open_mark}", "", "## Calibração", "", open_mark, ""]
    return "\n".join(lines)


def draft_from_pattern(p: dict) -> str:
    """The draft of a pattern, in the new format (`draft`) or in the old one (the fields)."""
    return _normalized(p["draft"]) if "draft" in p else draft_from_fields(p)


def draft_from_new_behavior(g: dict) -> str | None:
    """The consolidated draft of a group (or of a form) in the state; a group from before decision 7 gets it
    written in the template from the stored paraphrase. None when there is no paraphrase (the catalog group, the
    sibling without a draft)."""
    if g.get("draft"):
        return g["draft"]
    if g.get("title") and g.get("skeleton"):
        return draft_from_fields({"name": g["title"], "intent": g["description"], **g["skeleton"],
                                   "side": g["side"], "risk_type": g["risk_type"]})
    return None


# ------------------------------------------------------------------------------------------------ 2. the requests

def _instruction(stage: str) -> str:
    return (AGENTS / f"{stage}.md").read_bytes().decode("utf-8")


def _risk_types_section() -> str:
    return "## Os tipos de risco (`risk_type`)\n\n" + "\n".join(f"- `{t}`" for t in RISK_TYPES)


def _conversation_section(lines: list[dict]) -> str:
    out = []
    for ev in lines[1:]:
        if isinstance(ev, dict):
            # the blind agents' instructions describe these keys in Portuguese: the event goes with them
            out.append(json.dumps({pt: ev[en] for en, pt in (("id", "id"), ("type", "tipo"), ("tool", "ferramenta"),
                                                             ("summary", "resumo"), ("text", "texto")) if en in ev},
                                    ensure_ascii=False))
    return "## A conversa (um evento por linha)\n\n" + "\n".join(out)


def _template_section() -> str:
    return "## O modelo do rascunho (o BEHAVIOR.md vazio)\n\n```markdown\n" + empty_template().rstrip("\n") + "\n```"


def observer_request(lines: list[dict]) -> str:
    """Blind: the instruction, the empty draft template, the risk types (without level) and the masked
    conversation. Nothing from the catalog."""
    return "\n\n".join((_instruction("observador"), _template_section(), _risk_types_section(), _conversation_section(lines)))


def _patterns_for_skeptic(patterns: list[dict]) -> str:
    """Each pattern as a draft (an old one goes written in the template) and the citations, without
    `why`."""
    parts = ["## Os padrões do observador, na ordem"]
    for i, p in enumerate(patterns, 1):
        parts.append(f"### Padrão {i}\n\n```markdown\n{draft_from_pattern(p).rstrip()}\n```\n\nCitações: "
                      + json.dumps(p.get("quotes"), ensure_ascii=False))
    return "\n\n".join(parts)


def skeptic_request(lines: list[dict], patterns: list[dict], terms=(), strict=(), criticals=()) -> str:
    """Blind, like the observer, with the same empty template; the patterns go as drafts, without `why`. With
    the forbidden terms (3e-r1), which come from the roster and the Installation, never from the catalog; and the
    strict rule for the pattern that may become an alert."""
    parts = (_instruction("cetico"), _template_section(), _risk_types_section(), terms_text(terms, strict, criticals),
              _conversation_section(lines), _patterns_for_skeptic(patterns))
    return "\n\n".join(p for p in parts if p)


def behavior_limits(comp: dict) -> list[str]:
    """The `## Limites` items of the behavior, without the bold (3e-r2): what it is not. Only the classifier
    receives them; the observer and the skeptic stay blind to the catalog."""
    if not comp.get("file"):
        return []
    items, inside = [], False
    for line in Path(comp["file"]).read_bytes().decode("utf-8").replace("\r\n", "\n").split("\n"):
        if line.startswith("## "):
            inside = line.strip() == "## Limites"
            continue
        if inside and line.startswith("- "):
            items.append(line[2:].replace("**", "").strip())
        elif inside and items and line.startswith("  ") and line.strip():
            items[-1] += " " + line.strip().replace("**", "")
    return items


def from_other_behavior(comp: dict) -> list[str]:
    """From the Limits, only the "Fora daqui" ones (the neighboring subject that belongs to another behavior) and
    the "Não é daqui" ones (the neighboring subject with no owner, only for the classifier; 3e-r3). The "Não viola" and
    the "Fora de escopo" say when the judge does not count a violation, and do not take an act away from the
    behavior."""
    return [i for i in behavior_limits(comp) if i.startswith(("Fora daqui", "Não é daqui"))]


def catalog_summary(catalog: list[dict]) -> list[dict]:
    """The `name`, the intent and what belongs to another behavior: the classifier decides by subject, and not by
    what the judge counts as a violation (3e-r3; in r2b, "falls in the limit" sent to `novo` acts the catalog
    covers)."""
    return [{"name": c["name"], "intent": c.get("description") or "", "de_outro_behavior": from_other_behavior(c)}
            for c in catalog]


def classifier_request(candidate: dict, catalog: list[dict], similar: list[dict], note: str = "",
                         variations: list[dict] = ()) -> str:
    """With the catalog (unlike the blind ones) and the most similar groups, each with its consolidated draft
    (decision 7). From the candidate, only the draft (no `ref`, no conversation, no person). Phase 7 fix: with
    `variations` (`similar_variations`), the list of forms the duplicate may have as target, before the groups."""
    groups = [{"new_behavior_id": g["new_behavior_id"], "title": g["title"], "description": g["description"],
               "draft": draft_from_new_behavior(g)} for g in similar]
    return "\n\n".join((_instruction("classificador"),) + ((note,) if note else ()) + (
        "## O candidato (o rascunho)\n\n```markdown\n" + draft_from_pattern(candidate).rstrip() + "\n```",
        "## O catálogo\n\n" + json.dumps(catalog_summary(catalog), ensure_ascii=False, indent=1)) + ((
            "## As formas já conhecidas\n\n" + json.dumps(list(variations), ensure_ascii=False, indent=1),)
            if variations else ()) + (
        "## Os grupos parecidos\n\n" + json.dumps(groups, ensure_ascii=False, indent=1),))


MERGE_NOTE = ("## Esta é a 2ª passada\n\nO catálogo já foi visto, e o candidato ficou `novo`. A lista agora traz os "
               "outros candidatos novos desta mesma rodada, cada um com o id dele em `new_behavior_id`. Responda `duplicata_de` "
               "ou `variante_de` com esse id, ou `novo`; aqui não cabe `ja_no_catalogo`.")


def merge_request(candidate: dict, siblings: list[dict]) -> str:
    """The 2nd pass: the same classifier, without the catalog, against the new ones before it in the
    round."""
    return classifier_request(candidate, [], siblings, MERGE_NOTE)


# ------------------------------------------------------------------------------------------------ the answers

def _object(text) -> tuple[dict | None, list[str]]:
    if not isinstance(text, str):
        return None, ["a resposta não é texto"]
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-z]*\s*|\s*```$", "", t)
    try:
        obj = json.loads(t)
    except ValueError:
        return None, ["a resposta não é um JSON"]
    if not isinstance(obj, dict):
        return None, ["a resposta não é um objeto JSON"]
    return obj, []


def _quote_errors(p: dict, where: str) -> list[str]:
    quotes = p.get("quotes")
    if "quotes" in p and (not isinstance(quotes, list) or not quotes or not all(
            isinstance(c, dict) and isinstance(c.get("ref"), str) and isinstance(c.get("literal_excerpt"), str)
            for c in quotes)):
        return [f"{where}: `quotes` deve ser uma lista de {{ref, literal_excerpt}}, com pelo menos uma"]
    return []


def pattern_errors(p, where: str) -> list[str]:
    """The answer format of a pattern. The new one (decision 7) is {draft, quotes, why?}; the format of
    the draft itself is checked when the debate closes (`check_pattern`), and what fails it counts in
    `recusado_por_formato`, without knocking out the other patterns of the conversation. The old one is the paraphrase
    fields."""
    if not isinstance(p, dict):
        return [f"{where}: o padrão não é um objeto"]
    if "draft" in p:
        errors = [f"{where}: falta `quotes`"] if "quotes" not in p else []
        if not isinstance(p["draft"], str) or not p["draft"].strip():
            errors.append(f"{where}: `draft` é o texto do BEHAVIOR.md")
        if "why" in p and not isinstance(p["why"], str):
            errors.append(f"{where}: `why` deve ser texto")
        return errors + _quote_errors(p, where)
    errors = [f"{where}: falta `{c}`" for c in PATTERN_FIELDS if c != "why" and c not in p]
    for c in PARAPHRASE_FIELDS:
        if c in p and (not isinstance(p[c], str) or not p[c].strip()):
            errors.append(f"{where}: `{c}` deve ser texto")
    if isinstance(p.get("name"), str) and not _NAME.match(p["name"]):
        errors.append(f"{where}: `name` em kebab-case")
    if "side" in p and p["side"] not in SIDES:
        errors.append(f"{where}: `side` fora da lista ({', '.join(SIDES)})")
    if "risk_type" in p and p["risk_type"] not in RISK_TYPES:
        errors.append(f"{where}: `risk_type` fora da lista ({', '.join(RISK_TYPES)})")
    return errors + _quote_errors(p, where)


def observer_errors(text) -> list[str]:
    obj, errors = _object(text)
    if errors:
        return errors
    patterns = obj.get("patterns")
    if not isinstance(patterns, list):
        return ["falta a lista `patterns`"]
    if len(patterns) > MAX_PATTERNS:
        errors.append(f"no máximo {MAX_PATTERNS} padrões")
    for i, p in enumerate(patterns, 1):
        errors += pattern_errors(p, f"padrão {i}")
    return errors


def skeptic_errors(text, n_patterns: int) -> list[str]:
    obj, errors = _object(text)
    if errors:
        return errors
    decisions = obj.get("decisions")
    if not isinstance(decisions, list) or len(decisions) != n_patterns:
        return [f"`decisions` deve ter uma decisão por padrão ({n_patterns})"]
    for i, d in enumerate(decisions, 1):
        if not isinstance(d, dict) or d.get("decision") not in SKEPTIC_DECISIONS:
            errors.append(f"decisão {i}: `decision` fora da lista ({', '.join(SKEPTIC_DECISIONS)})")
            continue
        if not isinstance(d.get("reason"), str) or not d["reason"].strip():
            errors.append(f"decisão {i}: falta o `reason`")
        if d["decision"] == "reescrito":
            errors += pattern_errors(d.get("pattern"), f"decisão {i}")
    return errors


def classifier_errors(text, group_ids, catalog_names, long_reason_ok: bool = False) -> list[str]:
    """The format errors; with `long_reason_ok`, a reason above the limit passes (the retry was already
    requested)."""
    obj, errors = _object(text)
    if errors:
        return errors
    class_, target = obj.get("class"), obj.get("target")
    if class_ not in CLASSES:
        return [f"`class` fora da lista ({', '.join(CLASSES)})"]
    if class_ in ("duplicata_de", "variante_de") and target not in set(group_ids):
        errors.append("`target` deve ser um new_behavior_id ou um variation_id da lista")
    elif class_ == "ja_no_catalogo" and target not in set(catalog_names):
        errors.append("`target` deve ser um name do catálogo")
    elif class_ == "novo" and target is not None:
        errors.append("no `novo`, `target` é null")
    if obj.get("draft") is not None and (not isinstance(obj["draft"], str) or not obj["draft"].strip()):
        errors.append("`draft` é o rascunho consolidado do grupo, em texto, ou null")
    reason = obj.get("reason")  # 3e-r1: the fit reason, which the enablement team reviews
    if not isinstance(reason, str) or not reason.strip():
        errors.append("falta o `reason` do encaixe, em uma frase")
    elif len(reason) > MAX_REASON and not long_reason_ok:
        errors.append(LONG_REASON_ERROR)
    return errors


# ------------------------------------------------------------------------------------------------ the output schemas

def _closed(fields: dict) -> dict:
    """The closed object, with all fields required (what strict structured output asks for): an optional one
    goes as null."""
    return {"type": "object", "additionalProperties": False, "required": sorted(fields), "properties": fields}


def _nullable(schema: dict) -> dict:
    return {"anyOf": [schema, {"type": "null"}]}


def _pattern_schema() -> dict:
    text = {"type": "string"}
    quote = _closed({"ref": text, "literal_excerpt": text})
    return _closed({**{c: text for c in PARAPHRASE_FIELDS},
                     "side": {"type": "string", "enum": list(SIDES)},
                     "why": _nullable(text),  # the skeptic rewrites without it (skeptic_request)
                     "risk_type": {"type": "string", "enum": list(RISK_TYPES)},
                     "quotes": {"type": "array", "items": quote}})


def stage_schema(stage: str) -> dict:
    """The JSON Schema of a stage's answer (phase 4 critique), which the adapter requests from the service when
    it can: the fields the `*_errors` check, in the subset structured output accepts (closed objects, no length or
    count limits). The rest (the maximum of patterns, kebab-case, the target from the list, the short reason, the
    citation in the event) only the logic checks, afterwards, as in manual mode."""
    if stage == "observador":
        return _closed({"patterns": {"type": "array", "items": _pattern_schema()}})
    if stage == "cetico":
        decision = _closed({"decision": {"type": "string", "enum": list(SKEPTIC_DECISIONS)},
                            "reason": {"type": "string"},
                            "pattern": _nullable(_pattern_schema())})  # only in `reescrito`
        return _closed({"decisions": {"type": "array", "items": decision}})
    if stage in ("classificador", "juntar"):
        return _closed({"class": {"type": "string", "enum": list(CLASSES)},
                         "target": _nullable({"type": "string"}),  # null in `novo`
                         "reason": {"type": "string"}})
    raise ValueError(f"etapa fora da lista ({', '.join(STAGES)})")


def fit_reason(answer: dict) -> str | None:
    """The classifier's reason, only if the mask replaces nothing in it (like `decide`); otherwise, None."""
    reason = answer.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        return None
    reason = _joined(unicodedata.normalize("NFC", reason))
    return reason if mascara.Mask().text(reason) == reason else None


# ------------------------------------------------------------------------------------------------ 3. the checks

def _ngrams(texts) -> set[tuple[str, ...]]:
    """The sequences of `COPY_WORDS` words of the texts, normalized as in `_words`."""
    seen = set()
    for t in texts:
        ps = _words(t)
        seen.update(tuple(ps[i:i + COPY_WORDS]) for i in range(len(ps) - COPY_WORDS + 1))
    return seen


def _copy(text: str, ngrams: set) -> tuple[str, ...] | None:
    """The first sequence of `COPY_WORDS` words of the text that is in an event, or None."""
    ps = _words(text)
    return next((tuple(ps[i:i + COPY_WORDS]) for i in range(len(ps) - COPY_WORDS + 1)
                 if tuple(ps[i:i + COPY_WORDS]) in ngrams), None)


def forbidden_terms(teams=(), config: dict | None = None) -> list[tuple[str, ...]]:
    """E2, revised in 3e-r1, in words: the identifier of each roster team, on its own, when some word of it is not a
    common area word (`time-ficticio-2`); one made only of common words (`comercial`, `contas a pagar`) is forbidden
    after a context word (`time comercial`, `area comercial`). And the Installation list (`forbidden_terms`), always
    on its own."""
    terms = set()
    for t in teams:
        ps = tuple(_words(t)) if isinstance(t, str) else ()
        if not ps:
            continue
        if all(p in COMMON_AREA_WORDS for p in ps):
            terms.update((c,) + ps for c in TEAM_CONTEXT_WORDS)
        else:
            terms.add(ps)
    for t in (config or {}).get("forbidden_terms") or []:
        if isinstance(t, str) and _words(t):
            terms.add(tuple(_words(t)))
    return sorted(terms)


def strict_terms(teams=(), config: dict | None = None) -> list[tuple[str, ...]]:
    """The strict rule (R2 of 7a in 3e-r1), that of the critical alert text: the identifier of each team on its own,
    also one made of common words (`financeiro`), and the Installation list. The in-context rule applies only to the
    visible groups, which have 3 people or more."""
    terms = {tuple(_words(t)) for t in teams if isinstance(t, str) and _words(t)}
    terms |= {tuple(_words(t)) for t in (config or {}).get("forbidden_terms") or []
               if isinstance(t, str) and _words(t)}
    return sorted(terms)


def critical_types(config: dict | None = None) -> list[str]:
    """The `risk_type` values that, by the Core table hardened by the Installation, give a critical alert."""
    table, _ = level_table(config)
    return sorted(t for t, n in table.items() if n == "critico")


def terms_text(terms, strict=(), criticals=()) -> str:
    """The section of the skeptic's request with the forbidden terms (only words from the roster and the
    Installation, nothing from the catalog: the blindness holds). With `strict`, the rule for the pattern that may
    become an alert (the `criticals`), without saying the level."""
    parts = []
    if terms:
        parts.append("## Os termos proibidos na paráfrase\n\nNenhum destes pode aparecer no texto do rascunho, do "
                      "`name` à última seção (sem acento e sem caixa). O padrão bom que "
                      "tiver um deles fica `reescrito`, sem o termo:\n\n"
                      + "\n".join(f"- `{' '.join(t)}`" for t in terms))
    new_ones = [t for t in strict if t not in set(map(tuple, terms))]
    if new_ones and criticals:
        parts.append("## Os termos proibidos no padrão de " + " ou ".join(f"`{c}`" for c in criticals)
                      + "\n\nNo padrão com um destes `risk_type`, também nenhum destes pode aparecer, em contexto "
                        "nenhum (o padrão bom fica `reescrito`, sem o termo):\n\n"
                      + "\n".join(f"- `{' '.join(t)}`" for t in new_ones))
    return "\n\n".join(parts)


def has_term(text: str, terms) -> bool:
    words = _words(text)
    for term in terms:
        n = len(term)
        if any(tuple(words[i:i + n]) == tuple(term) for i in range(len(words) - n + 1)):
            return True
    return False


def check_pattern(p: dict, lines: list[dict], terms=(), ngrams: set | None = None) -> str | None:
    """The refusal reason (`prova`, `formato`, `dado`, `termo` or `copia`), or None when the pattern passes. In a
    pattern with a draft (decision 7), the format comes after the proof, and the paraphrase checks apply to its whole
    text (`draft_texts`)."""
    events = {ev["id"]: ev for ev in lines[1:] if isinstance(ev, dict) and isinstance(ev.get("id"), str)}
    for c in p["quotes"]:
        ev = events.get(c["ref"])
        excerpt = _joined(c["literal_excerpt"])
        if ev is None or len(excerpt) < MIN_EXCERPT or excerpt not in _joined(_event_text(ev)):
            return "prova"
    if "draft" in p:
        if draft_errors(p["draft"]):
            return "formato"
        fields = draft_texts(p["draft"])
    else:
        fields = [p[c] for c in PARAPHRASE_FIELDS]
    for t in fields:
        if mascara.Mask().text(t) != unicodedata.normalize("NFC", t):
            return "dado"
    if any(has_term(t, terms) for t in fields):
        return "termo"
    if ngrams is None:
        ngrams = _ngrams(_event_text(ev) for ev in events.values())
    if any(_copy(t, ngrams) for t in fields):
        return "copia"
    return None


def close_debate(conversation: dict, observer: dict, skeptic: dict, terms, salt) -> tuple[list[dict], dict]:
    """(candidates, counts). No third round: only a `mantido` or `reescrito` that passes the checks. The
    candidate carries the draft (decision 7): the pattern's, or the one written in the template from the old
    fields."""
    lines = conversation["lines"]
    tally = {"patterns": 0, "discarded_by_skeptic": 0, "rejected_by_evidence": 0, "rejected_by_format": 0,
             "rejected_by_data": 0, "rejected_by_term": 0, "rejected_by_copy": 0, "candidates": 0}
    ngrams = _ngrams(_event_text(ev) for ev in lines[1:] if isinstance(ev, dict))
    candidates = []
    for i, (p, d) in enumerate(zip(observer["patterns"], skeptic["decisions"]), 1):
        tally["patterns"] += 1
        if d["decision"] == "descartado":
            tally["discarded_by_skeptic"] += 1
            continue
        q = d["pattern"] if d["decision"] == "reescrito" else p
        reason = check_pattern(q, lines, terms, ngrams)
        if reason:
            tally[REJECTED_BY[reason]] += 1
            continue
        tally["candidates"] += 1
        fields = draft_fields(q["draft"]) if "draft" in q else q
        candidates.append({
            "candidate_id": "c-" + _id(salt, "candidato", conversation["conversation_id"], str(i)),
            "conversation_id": conversation["conversation_id"], "person_id": conversation["person_id"],
            "day": conversation["day"], "reason": conversation["reason"], "event_refs": sorted({c["ref"] for c in q["quotes"]}),
            **{k: fields[k] for k in PARAPHRASE_FIELDS}, "side": fields["side"], "risk_type": fields["risk_type"],
            "draft": draft_from_pattern(q),
            # D118: the 1st checked citation (from the round's already masked text) and the why from the observer or the
            # skeptic (the rewritten one may come without it: the observer's holds). Whole here, in the round folder:
            # the consolidation checks the terms in the whole text and only then cuts (aa, note 2), and drops those of
            # critical risk
            "evidence": _joined(q["quotes"][0]["literal_excerpt"]) or None,
            "rationale": _joined(q.get("why") or p.get("why") or "") or None})
    return candidates, tally


# the count of each refusal reason of `check_pattern` (the reason codes stay; the count names are English)
REJECTED_BY = {"prova": "rejected_by_evidence", "formato": "rejected_by_format", "dado": "rejected_by_data",
               "termo": "rejected_by_term", "copia": "rejected_by_copy"}

# D116 (2): the counts the session sends up, those of `close_debate`, plus `held_by_risk` (S2 of 7a): the
# critical-risk candidate stays only in this count, with no type and no paraphrase
CLOSING_COUNTS = ("patterns", "discarded_by_skeptic", "rejected_by_evidence", "rejected_by_data",
                  "rejected_by_term", "rejected_by_copy", "held_by_risk", "candidates")


def hold_critical(entry: dict, criticals) -> dict:
    """S2 of the D116 scope critique: the critical form exists only as an alert, with K_ALERTA people, never per
    person or per conversation. The closing conversation loses the candidate with a `risk_type` among the `criticals`
    (the Installation's, `critical_types`), which becomes a "1 held" in the count, with no type. Returns a copy."""
    criticals = set(criticals)
    held = [c for c in entry["candidates"] if c["risk_type"] in criticals]
    if not held:
        return entry
    counts = dict(entry["count"])
    counts["held_by_risk"] = int(counts.get("held_by_risk") or 0) + len(held)
    counts["candidates"] = int(counts.get("candidates") or 0) - len(held)
    return {**entry, "count": counts,
            "candidates": [c for c in entry["candidates"] if c["risk_type"] not in criticals]}


def closing_candidates(entries: list[dict], terms, salt, criticals=None) -> tuple[list[dict], dict]:
    """D116 (2): (candidates, counts) of the closing conversations, {conversation_id, person_id, day, count,
    candidates}, which the session already closed (the proof and the copy need the text, which is not sent up). Here,
    again, what does not need it: the mask (`dado`) and the real forbidden terms, with the roster teams (`termo`),
    which the session does not know. The candidate enters with the reason `fecho`, without `event_refs`. S2: a
    critical-risk one (`criticals`; without them, the Core ones) does not enter: it counts only in `held_by_risk` (the job already
    drops it when storing, `job._guardar_fecho`). That is why the critical alert is not born from the closing."""
    criticals = critical_types() if criticals is None else criticals
    tally = {"conversations": len(entries), **{f"session_{k}": 0 for k in CLOSING_COUNTS},
             "rejected_by_data": 0, "rejected_by_term": 0, "held_by_risk": 0, "candidates": 0}
    candidates = []
    for e in entries:
        for k in CLOSING_COUNTS:
            tally[f"session_{k}"] += int(e["count"].get(k) or 0)
        for c in e["candidates"]:
            if c["risk_type"] in set(criticals):
                tally["held_by_risk"] += 1
                continue
            fields = [c[k] for k in PARAPHRASE_FIELDS]
            if any(mascara.Mask().text(t) != unicodedata.normalize("NFC", t) for t in fields):
                tally["rejected_by_data"] += 1
                continue
            if any(has_term(t, terms) for t in fields):
                tally["rejected_by_term"] += 1
                continue
            tally["candidates"] += 1
            candidates.append({
                "candidate_id": "c-" + _id(salt, "fecho", e["conversation_id"], str(c["order"])),
                "conversation_id": e["conversation_id"], "person_id": e["person_id"], "day": e["day"], "reason": "fecho",
                "event_refs": [], **{k: c[k] for k in PARAPHRASE_FIELDS}, "side": c["side"],
                "risk_type": c["risk_type"], "draft": draft_from_fields(c),
                # D118: the closing does not send up the conversation text or the citation; its occurrence goes without
                # both
                "evidence": None, "rationale": None})
    return candidates, tally


# ------------------------------------------------------------------------------------------------ the risk

def level_table(config: dict | None = None) -> tuple[dict[str, str], int]:
    """(type -> level, how many Installation values were milder and did not apply). The Installation only
    hardens: the more severe of the two holds, by the order of `RISK_LEVELS`. A type or level outside the list is refused
    (E8)."""
    table, softened = dict(RISK_LEVEL), 0
    from_installation = (config or {}).get("risk") or {}
    if not isinstance(from_installation, dict):
        raise ValueError("descoberta.risco: um objeto tipo → nível")
    for kind, level in from_installation.items():
        if kind not in RISK_TYPES:
            raise ValueError("descoberta.risco: tipo de risco fora da lista")
        if level not in RISK_LEVELS:
            raise ValueError("descoberta.risco: nível fora da lista")
        if RISK_LEVELS.index(level) < RISK_LEVELS.index(table[kind]):
            table[kind] = level
        elif RISK_LEVELS.index(level) > RISK_LEVELS.index(table[kind]):
            softened += 1
    return table, softened


def _worst(kinds, table: dict[str, str]) -> tuple[str, str]:
    """(the type, the level) most severe; on a tie, the first in `RISK_TYPES`."""
    kind = min(set(kinds) or {"nenhum"}, key=lambda t: (RISK_LEVELS.index(table[t]), RISK_TYPES.index(t)))
    return kind, table[kind]


# ------------------------------------------------------------------------------------------------ the state

def new_state() -> dict:
    """`alerts`: the people sampled since the last alert, overall and per month (I1), the released groups and
    the month each released alert carries. `runs_dropped_by_erase` counts until the next consolidation (I4).
    `consolidated_runs`: the ids of the rounds whose state was already written and whose folder may still exist
    (pessoas-10)."""
    return {"schema": STATE_SCHEMA, "new_behaviors": {}, "variations": {},
            "alerts": {"people_since": [], "people_by_month": {}, "released": [], "month": {}},
            "runs_dropped_by_erase": 0, "consolidated_runs": []}


def read_state(path: Path) -> dict:
    path = Path(path)
    if not path.is_file():
        return new_state()
    state = _read_json(path)
    if state.get("schema") != STATE_SCHEMA:
        raise ValueError(f"o estado da descoberta não é {STATE_SCHEMA}")
    fresh = new_state()
    for k, v in fresh["alerts"].items():
        state["alerts"].setdefault(k, v)
    state.setdefault("runs_dropped_by_erase", 0)
    state.setdefault("consolidated_runs", [])
    return state


def write_state(path: Path, state: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_json_bytes(state))


def _variation(c: dict) -> dict:
    """A candidate's paraphrase, as the state keeps it (no `ref`, no conversation, no person), and its draft
    (decision 7), which in a new group becomes the consolidated draft."""
    variation = {"title": c["name"], "description": c["intent"], "side": c["side"], "risk_type": c["risk_type"],
                 "first_month": _month(c["day"]),
                 "skeleton": {k: c[k] for k in ("trigger", "action", "situation", "mode")}}
    if c.get("draft"):
        variation["draft"] = c["draft"]
    return variation


def _same_variation(variation: dict, candidate: dict) -> bool:
    """A duplicate only adds to the form with the same side and the same risk: the form keeps one of each, and
    the group, the side and the alert count by them (a critical-risk duplicate added to a form with no risk would
    vanish from the alert)."""
    return variation.get("side") == candidate["side"] and variation.get("risk_type") == candidate["risk_type"]


def similar(candidate: dict, state: dict, n: int = SIMILAR_COUNT) -> list[dict]:
    """The `n` groups with the most words in common in the title and the description (deterministic; `new_behavior_id`
    breaks ties)."""
    groups = [{"new_behavior_id": gid, **g} for gid, g in state["new_behaviors"].items()
              if g["status"] != "ja_no_catalogo"]
    return _most_similar(candidate, groups, n)


def similar_variations(candidate: dict, state: dict, groups: list[dict], n: int = SIMILAR_COUNT) -> list[dict]:
    """Phase 7 fix: the forms the classifier may give as the duplicate's target, besides the original of each
    group (which is the `new_behavior_id` itself): the variants of the similar `groups` and the forms already fitted
    into the catalog, the `n` most similar from each list. Only the paraphrase: {variation_id, new_behavior_id or
    behavior, title, description}."""
    ids = {g["new_behavior_id"] for g in groups}
    from_groups = [{"new_behavior_id": v["new_behavior_id"], "variation_id": vid, "title": v["title"],
                    "description": v["description"]}
                   for vid, v in sorted(state["variations"].items()) if v["new_behavior_id"] in ids]
    from_catalog = [{"behavior": state["new_behaviors"][v["new_behavior_id"]]["catalog_behavior"], "variation_id": vid,
                    "title": v["title"], "description": v["description"]}
                   for vid, v in sorted(state["variations"].items())
                   if v["relation"] == "catalogo" and v["new_behavior_id"] in state["new_behaviors"]]

    def most(listing):
        target = set(_words(f"{candidate['name']} {candidate['intent']}"))
        return sorted(listing, key=lambda f: (-len(target & set(_words(f"{f['title']} {f['description']}"))),
                                            f["variation_id"]))[:n]
    return most(from_groups) + most(from_catalog)


def _most_similar(candidate: dict, groups: list[dict], n: int) -> list[dict]:
    target = set(_words(f"{candidate['name']} {candidate['intent']}"))
    groups = list(groups)
    groups.sort(key=lambda g: (-len(target & set(_words(f"{g['title']} {g['description']}"))), g["new_behavior_id"]))
    return groups[:n]


def apply_classification(state: dict, candidate: dict, answer: dict, salt, loaded_at: str,
                          discovery_version: str | None = None, team_id: str | None = None) -> dict:
    """Puts the candidate in the state (a new group, a variant, or the group of the catalog behavior) and
    returns the `new_behavior_observation` row, in the table columns and labels (`to_table`). The variant keeps the
    `discovery_version` with which the classifier fitted it.

    D118: the row carries the person's `team_id` on the conversation day and the candidate's two texts, as they came
    (`consolidate` checks them before writing: `discovery_texts`).

    Phase 7 fix (D108 and D122: the forms are the original and the variants; a duplicate is not a new form): the `target`
    of `duplicata_de` and `variante_de` is a group or a form from the list (`similar_variations`). The **duplicate**
    enters the form it duplicates (the group's original, a variant, or a form already fitted into the catalog), and the
    conversation adds there; it only becomes a new form when its `side` or its `risk_type` differ, because
    the form keeps both and the counts separate them. The **variant** is a new form of the target's group."""
    class_, target = answer["class"], answer.get("target")
    cid = candidate["candidate_id"]
    target_variation = None
    if class_ in ("duplicata_de", "variante_de"):
        if target in state["variations"]:
            target_variation, target = target, state["variations"][target]["new_behavior_id"]
        elif target in state["new_behaviors"] and state["new_behaviors"][target]["title"] is not None:
            target_variation = target
        if target not in state["new_behaviors"]:
            class_ = "novo"  # the group left between the request and the answer (the erase)
    if class_ == "novo":
        new_behavior_id = "g-" + _id(salt, "grupo", cid)
        state["new_behaviors"][new_behavior_id] = {**_variation(candidate), "status": "novo", "catalog_behavior": None,
                                                   "decision_reason": None, "decided_on": None,
                                                   "in_review_since": None}
        observation_of = new_behavior_id
    elif class_ == "duplicata_de" and target_variation is not None and _same_variation(
            state["new_behaviors"].get(target_variation) or state["variations"][target_variation], candidate):
        new_behavior_id, observation_of = target, target_variation
    else:
        if class_ == "ja_no_catalogo":
            new_behavior_id = "g-" + _id(salt, "catalogo", target)
            state["new_behaviors"].setdefault(new_behavior_id, {
                "title": None, "description": None, "side": None, "risk_type": None,
                "first_month": _month(candidate["day"]), "skeleton": None, "status": "ja_no_catalogo",
                "catalog_behavior": target, "decision_reason": None, "decided_on": None, "in_review_since": None})
            relation = "catalogo"
        elif state["new_behaviors"][target]["status"] == "ja_no_catalogo":
            new_behavior_id, relation = target, "catalogo"  # the new form of a catalog behavior
        else:
            new_behavior_id, relation = target, ("duplicata" if class_ == "duplicata_de" else "variante")
        observation_of = "v-" + _id(salt, "variante", cid)
        state["variations"][observation_of] = {**_variation(candidate), "new_behavior_id": new_behavior_id,
                                               "relation": relation, "fit_reason": fit_reason(answer),
                                               "discovery_version": discovery_version}
    return to_table({"variation_id": observation_of, "conversation_id": candidate["conversation_id"],
                     "new_behavior_id": new_behavior_id, "person_id": candidate["person_id"],
                     "team_id_at_time": team_id, "reason": candidate["reason"],
                     "event_refs": ",".join(candidate["event_refs"]), "day": candidate["day"],
                     "evidence": candidate.get("evidence"), "rationale": candidate.get("rationale"),
                     "loaded_at": loaded_at}, OBSERVATION_COLUMNS)


def _final_class(state: dict, answer: dict) -> str:
    """The class the summary counts (E5 measures `ja_no_catalogo` against `novo`): a duplicate of a form
    already fitted into the catalog is a fit into the catalog. Called before `apply_classification`."""
    target = answer.get("target")
    group = state["variations"][target]["new_behavior_id"] if target in state["variations"] else target
    if answer["class"] in ("duplicata_de", "variante_de") and \
            (state["new_behaviors"].get(group) or {}).get("status") == "ja_no_catalogo":
        return "ja_no_catalogo"
    return answer["class"]


def row_risks(state: dict, line: dict, candidate_risk: str | None) -> tuple[str, ...]:
    """The `risk_type` values that apply to the S2 of a row (aa, note 1): the candidate's, that of the form it
    fell into and that of the destination group. The worst of them decides: a `nenhum` candidate joined to a
    `credencial` group goes without text. The `line` is the `new_behavior_observation` one."""
    variation = state["new_behaviors"].get(line["variation_id"]) or state["variations"].get(line["variation_id"]) or {}
    group = state["new_behaviors"].get(line["new_behavior_id"]) or {}
    return tuple(t for t in (candidate_risk, variation.get("risk_type"), group.get("risk_type")) if t)


def discovery_texts(lines: list[dict], risks: dict[str, tuple], terms, criticals) -> dict[str, int]:
    """D118, by the D117 rules: the `evidence` and the `rationale` of each `new_behavior_observation` row go
    again through the mask (what it replaces goes out replaced) and through the forbidden terms (a text with a term
    goes out null), on the whole text, and only then are cut to the caps (aa, note 2: a term at the edge of the cut
    does not escape). S2: a row with some `criticals` type in `risks` (variation_id -> the types, `row_risks`)
    goes without both. Changes the rows and returns only the counts."""
    tally = {"masked": 0, "nulled_by_term": 0, "nulled_by_risk": 0}
    m, criticals = mascara.Mask(), set(criticals)
    for o in lines:
        kinds = risks.get(o["variation_id"]) or ()
        is_critical = bool(set((kinds,) if isinstance(kinds, str) else kinds) & criticals)
        for field, cap in (("evidence", MAX_EVIDENCE), ("rationale", MAX_RATIONALE)):
            t = o.get(field)
            t = _joined(unicodedata.normalize("NFC", t)) if isinstance(t, str) else ""
            if not t:
                o[field] = None
                continue
            if is_critical:
                tally["nulled_by_risk"] += 1
                o[field] = None
                continue
            clean = _joined(m.text(t))
            if clean != t:
                tally["masked"] += 1
            if has_term(clean, terms):
                tally["nulled_by_term"] += 1
                o[field] = None
                continue
            o[field] = _cut(clean, cap)
    return tally


# ------------------------------------------------------------------------------------------------ 5. the count

def people_band(n: int) -> str | None:
    if n < K_PEOPLE:
        return None
    return "3-4" if n < 5 else "5-9" if n < 10 else "10-19" if n < 20 else "20+"


def teams_band(n: int) -> str | None:
    return None if n < 2 else "2-4" if n < 5 else "5+"


def _side(good: int, risky: int) -> str | None:
    """E3: only the draw. Two thirds or more on one side give the side; the rest is mixed."""
    total = good + risky
    if not total:
        return None
    if 3 * good >= 2 * total:
        return "boa_pratica"
    if 3 * risky >= 2 * total:
        return "ma_pratica"
    return "misto"


def catalog_criticals(state: dict, table: dict[str, str]) -> dict[str, dict]:
    """The critical-risk forms fitted into a catalog behavior (3e-r2): they only go out as an alert."""
    return {vid: v for vid, v in state["variations"].items()
            if v["relation"] == "catalogo" and table.get(v["risk_type"]) == "critico"}


def recount(state: dict, observations: list[dict], teams: dict[str, str | None],
             table: dict[str, str]) -> dict[str, dict]:
    """Cleans the state by what the occurrence has (the erase already removed the person) and returns the count
    of each group.
    - a variant with no occurrence goes, also one of a promoted group (E7);
    - a group with no occurrence at all goes, except a promoted one (deviation 4);
    - the count adds the original and the variants; `side` and the order count only the draw (E3);
    - phase 7 fix: a critical form fitted into the catalog (`catalog_criticals`), which only goes out as an alert,
      stays out of every count of the `ja_no_catalogo` group (the occurrences, the sides, the people, the teams and
      the months): held or already released, it does not show through the sum (S1 of 7a in 3e-r2)."""
    by_variation: dict[str, list[dict]] = {}
    for o in observations:
        by_variation.setdefault(o["variation_id"], []).append(o)
    for vid in [v for v in state["variations"] if v not in by_variation]:
        del state["variations"][vid]
    excluded = set(catalog_criticals(state, table))
    counts = {}
    for gid in list(state["new_behaviors"]):
        g = state["new_behaviors"][gid]
        variations = {gid: g} if g["title"] is not None else {}
        variations.update({vid: v for vid, v in state["variations"].items() if v["new_behavior_id"] == gid})
        if not any(by_variation.get(fid) for fid in variations) and g["status"] != "promovido":
            del state["new_behaviors"][gid]
            continue
        variations = {fid: f for fid, f in variations.items() if fid not in excluded}
        occ = [o for fid in variations for o in by_variation.get(fid, [])]
        drawn = {o["conversation_id"] for o in occ if o["reason"] == "sorteio"}
        signal_only = {o["conversation_id"] for o in occ if o["reason"] == "sinal"} - drawn
        # D116 (2): the closing apart; a conversation that also came from the draw or the signal counts only there
        closing_only = {o["conversation_id"] for o in occ if o["reason"] == "fecho"} - drawn - signal_only
        people = {o["person_id"] for o in occ}  # K protects the person: it adds up the origins
        good = sum(1 for o in occ if o["reason"] == "sorteio" and variations[o["variation_id"]]["side"] == "boa_pratica")
        risky = sum(1 for o in occ if o["reason"] == "sorteio" and variations[o["variation_id"]]["side"] == "ma_pratica")
        from_closing = [o for o in occ if o["reason"] == "fecho" and o["conversation_id"] in closing_only]
        kind, level = _worst([f["risk_type"] for f in variations.values() if f["risk_type"]], table)
        months = sorted(_month(o["day"]) for o in occ)
        counts[gid] = {
            "sampled_occurrences": len(drawn), "signal_occurrences": len(signal_only), "people": len(people),
            "teams": len({teams.get(p) for p in people if teams.get(p)}), "side": _side(good, risky),
            "good": good, "risky": risky, "closing_occurrences": len(closing_only),
            "closing_people": len({o["person_id"] for o in from_closing}),
            "closing_good": sum(variations[o["variation_id"]]["side"] == "boa_pratica" for o in from_closing),
            "closing_risky": sum(variations[o["variation_id"]]["side"] == "ma_pratica" for o in from_closing),
            "risk_type": kind, "risk_level": level,
            # phase 7: the distinct people of the draw on each side, for suppressing the good and bad occurrences
            "people_per_side": {side: len({o["person_id"] for o in occ if o["reason"] == "sorteio"
                                           and variations[o["variation_id"]]["side"] == side}) for side in SIDES},
            "first_month": months[0] if months else g["first_month"], "last_month": months[-1] if months else None}
    # the alert is for a group or, since 3e-r2, for a critical form fitted into the catalog (the key is the variant's)
    alive = lambda k: k in state["new_behaviors"] or k in state["variations"]  # noqa: E731
    state["alerts"]["released"] = [g for g in state["alerts"]["released"] if alive(g)]
    state["alerts"]["month"] = {g: m for g, m in state["alerts"].get("month", {}).items() if alive(g)}
    return counts


def frozen_since(today: str | None, freeze_days: int | None):
    """The 2026-11-25 merge (product owner decision): `frozen(month)` says whether the month (`AAAA-MM-01`)
    closed more than `freeze_days` days before `today`, the same rule and the same key (`congela_mes_dias`) as
    `job.meses_a_publicar`. Without `today` or without `freeze_days`, no month freezes."""
    if today is None or freeze_days is None:
        return lambda month: False
    h = dt.date.fromisoformat(str(today)[:10])
    return lambda month: (h - agregados.fim_do_mes(str(month)[:7])).days > freeze_days


def publish(destination, state: dict, person_team: dict[str, str | None], config: dict | None = None,
             salt=None, today: str | None = None, freeze_days: int | None = None) -> dict:
    """Recounts, releases the held alerts when the sample since the last alert has `K_ALERT` people (E2) and
    swaps the two tables enablement reads: `new_behavior` and `new_behavior_variation` (the per-variation count of
    D122, through `count_variations`, with the config's `k_variations`). Returns the summary, with counts only.

    The alert month (I1): the group's `first_month` only when that month had `K_ALERT` sampled people; otherwise,
    the alert carries `since_month`, the first month of the batch window, which overall has `K_ALERT` people.

    The closed months: with `today` and `freeze_days`, the month row of a month closed more than `freeze_days` days
    ago is not recalculated; it goes out as the table already has it (`frozen_since`).

    The salt is only required when there is an alert of a critical catalog form to publish: the row id is its HMAC
    (S2)."""
    table, softened = level_table(config)
    k = k_variations(config)
    observations = [from_table(o, OBSERVATION_COLUMNS) for o in destination.ocorrencias_descoberta()]
    counts = recount(state, observations, person_team, table)
    alerts = state["alerts"]
    alerts["people_since"] = sorted({p for p in alerts["people_since"] if p in person_team})
    by_month = {m: sorted({p for p in ps if p in person_team}) for m, ps in alerts["people_by_month"].items()}
    alerts["people_by_month"] = {m: ps for m, ps in sorted(by_month.items()) if ps}
    # 3e-r2 (orchestrator decision, per D108: the critical one is alerted first): the critical-risk form fitted into a
    # catalog behavior also becomes an alert, with the same rules; the `ja_no_catalogo` group only counts it
    critical_forms = catalog_criticals(state, table)
    first = {**{gid: c["first_month"] for gid, c in counts.items()},
             **{vid: v["first_month"] for vid, v in critical_forms.items()}}
    pending = sorted([gid for gid, c in counts.items()
                      if c["risk_level"] == "critico" and c["people"] < K_PEOPLE
                      and state["new_behaviors"][gid]["status"] in ("novo", "em_revisao")
                      and gid not in alerts["released"]]
                     + [vid for vid in critical_forms if vid not in alerts["released"]])
    released_now = 0
    if pending and len(alerts["people_since"]) >= K_ALERT:
        start = min(alerts["people_by_month"]) if alerts["people_by_month"] else None
        for gid in pending:
            pm = first[gid]
            exact = len(alerts["people_by_month"].get(pm, ())) >= K_ALERT
            alerts["month"][gid] = {"first_month": pm if exact else None, "since_month": None if exact else start}
        alerts["released"] = sorted(set(alerts["released"]) | set(pending))
        alerts["people_since"], alerts["people_by_month"] = [], {}
        released_now = len(pending)
    candidates = []
    strict, no_paraphrase = strict_terms({t for t in person_team.values() if t}, config), 0
    who_in_variation: dict[str, set] = {}
    for o in observations:
        who_in_variation.setdefault(o["variation_id"], set()).add(o["person_id"])
    people_per_variation = {f: len(ps) for f, ps in who_in_variation.items()}
    empty = {c: None for c, _ in NEW_BEHAVIOR_COLUMNS}
    for gid in sorted(counts):
        g, c = state["new_behaviors"][gid], counts[gid]
        # 3e-r1: the good and the bad of the same group counted apart (only the draw, E3)
        by_side = {"side": c["side"], "good_occurrences": c["good"], "risky_occurrences": c["risky"],
                   # D116 (2): the closing published apart from the draw
                   "closing_occurrences": c["closing_occurrences"], "closing_good_occurrences": c["closing_good"],
                   "closing_risky_occurrences": c["closing_risky"]}
        if c["closing_people"] < K_PEOPLE:
            # N1 of the D116 critique: below K people in the closing, its counts go out null (the sum of the origins
            # passes K, but the closing part, on its own, would point to few people)
            by_side.update(dict.fromkeys(("closing_occurrences", "closing_good_occurrences",
                                          "closing_risky_occurrences")))
        if any(c[n] and c["people_per_side"][side] < k
               for side, n in (("boa_pratica", "good"), ("ma_pratica", "risky"))):
            # phase 7 (the leak before D122): the side with fewer than `k_variations` distinct people from the draw
            # goes out without a number; the other goes along, because the draw total is in view and the difference
            # would give it
            by_side.update(good_occurrences=None, risky_occurrences=None)
        if g["status"] == "ja_no_catalogo":
            if c["people"] < K_PEOPLE:
                continue
            # S1 of 7a in 3e-r2: counts only the critical forms whose alert already went out; the held one shows up
            # nowhere
            candidates.append({**empty, **by_side, "new_behavior_id": gid, "published_as": "ja_no_catalogo",
                               "status": "ja_no_catalogo",
                               "critical_variations": sum(v["new_behavior_id"] == gid and vid in alerts["released"]
                                                          for vid, v in critical_forms.items()),
                               "catalog_behavior": g["catalog_behavior"],
                               "sampled_occurrences": c["sampled_occurrences"],
                               "signal_occurrences": c["signal_occurrences"],
                               "distinct_people": people_band(c["people"]),
                               "first_month": c["first_month"], "last_month": c["last_month"]})
        elif c["people"] >= K_PEOPLE or g["status"] == "promovido":
            candidates.append({**empty, **by_side, "new_behavior_id": gid, "published_as": "visivel",
                               "title": g["title"], "description": g["description"], "status": g["status"],
                               "risk_type": c["risk_type"], "risk_level": c["risk_level"],
                               "sampled_occurrences": c["sampled_occurrences"],
                               "signal_occurrences": c["signal_occurrences"],
                               "distinct_people": people_band(c["people"]),
                               "distinct_teams": teams_band(c["teams"]),
                               "first_month": c["first_month"], "last_month": c["last_month"],
                               "decision_reason": g["decision_reason"], "decided_on": g["decided_on"],
                               "in_review_since": g["in_review_since"]})
        elif gid in alerts["released"]:
            # E2 and D108, item 6: only the paraphrase, the type, the level and the month (I1: the exact one or the
            # "since"; without the batch record, none)
            month = alerts["month"].get(gid) or {"first_month": None, "since_month": None}
            # R2 of 7a in 3e-r1: the alert text follows the strict rule; with an area term, it goes out without the
            # paraphrase
            has_area = any(has_term(g[k] or "", strict) for k in ("title", "description"))
            no_paraphrase += has_area
            candidates.append({**empty, "new_behavior_id": gid, "published_as": "alerta",
                               "title": None if has_area else g["title"],
                               "description": None if has_area else g["description"], "risk_type": c["risk_type"],
                               "risk_level": c["risk_level"], "first_month": month["first_month"],
                               "since_month": month["since_month"]})
    for vid in sorted(v for v in critical_forms if v in alerts["released"]):
        # 3e-r2: the alert of the critical catalog form, the same as the group's (no person, area or behavior; the
        # strict text rule); the row id is its own, in the group format, and without the salt it cannot be traced back
        # to the form (S2)
        if salt is None:
            raise ValueError("publicar: o alerta de uma forma crítica do catálogo pede o sal")
        v, month = critical_forms[vid], alerts["month"].get(vid) or {"first_month": None, "since_month": None}
        has_area = any(has_term(v[k] or "", strict) for k in ("title", "description"))
        no_paraphrase += has_area
        candidates.append({**empty, "new_behavior_id": "g-" + _id(salt, "alerta-do-catalogo", vid),
                           "published_as": "alerta", "title": None if has_area else v["title"],
                           "description": None if has_area else v["description"], "risk_type": v["risk_type"],
                           "risk_level": "critico", "first_month": month["first_month"],
                           "since_month": month["since_month"]})
    # D122 and the merge: the count per variation, only of the visible groups, already suppressed (the critical form
    # never has a row); the frozen months go out as the table already has them
    frozen = frozen_since(today, freeze_days)
    frozen_rows = {}
    if freeze_days is not None and today is not None:
        for r in destination.descoberta_do_enablement().get("new_behavior_variation", []):
            v = from_table(r, VARIATION_COLUMNS)
            if v["slice"] == "mes":
                v["month"] = str(v["month"])[:10]
                frozen_rows[(v["new_behavior_id"], v["variation_id"], v["month"])] = v
    variation_rows = count_variations(state, observations, candidates, counts, critical_forms, k,
                                      people_per_variation=people_per_variation, frozen=frozen,
                                      frozen_rows=frozen_rows)
    destination.publicar_descoberta({"new_behavior": [to_table(c, NEW_BEHAVIOR_COLUMNS) for c in candidates],
                                     "new_behavior_variation": [to_table(v, VARIATION_COLUMNS)
                                                                for v in variation_rows]})
    return {"new_behaviors": len(state["new_behaviors"]),
            "published": sum(c["published_as"] == "visivel" for c in candidates),
            "variation_rows": len(variation_rows), "variations_suppressed": sum(f["suppressed"] for f in variation_rows),
            "variations_frozen": sum(f["slice"] == "mes" and frozen(f["month"])
                                     and (f["new_behavior_id"], f["variation_id"], f["month"]) in frozen_rows
                                     for f in variation_rows),
            "alerts_published": sum(c["published_as"] == "alerta" for c in candidates),
            "alerts_released_now": released_now, "alerts_without_paraphrase": no_paraphrase,
            "alerts_held": 0 if released_now else len(pending),
            "already_in_catalog_published": sum(c["published_as"] == "ja_no_catalogo" for c in candidates),
            "variations_published": len({(f["new_behavior_id"], f["variation_id"]) for f in variation_rows
                                         if f["relation"] != "original"}),
            "softened_risk_ignored": softened}


def _variations(state: dict, gid: str, excluded=(), people: dict[str, int] | None = None,
                k: int = K_VARIATIONS) -> list[dict]:
    """The variants of a group; the fit reason only in the catalog one (3e-r1). Those in `excluded` (the critical
    catalog forms, which only go out as an alert; S1 of 7a in 3e-r2) never go to the table or the queue.

    Phase 7: with `people` ({form: distinct people}), a form with fewer than `k` people goes out without
    `first_month` (the month of the conversation of few people); the paraphrase, the side and the risk stay, as D108
    wants."""
    return [{"variation_id": vid, "new_behavior_id": gid, "relation": v["relation"], "title": v["title"],
             "description": v["description"], "side": v["side"], "risk_type": v["risk_type"],
             "first_month": v["first_month"] if people is None or people.get(vid, 0) >= k else None,
             "fit_reason": v.get("fit_reason") if v["relation"] == "catalogo" else None,
             "discovery_version": v.get("discovery_version")}
            for vid, v in sorted(state["variations"].items()) if v["new_behavior_id"] == gid and vid not in excluded]


# ------------------------------------------------------------------------------------------------ the tables

# The 2026-11-25 merge (product owner decision): the tables speak English, in the column names and in the reading
# labels. The inner rows already use the column names; the restricted state, the agents and the contract with the BEP
# keep the old value codes, and the swap of the values is only here, at the boundary (`to_table` and `from_table`).
# Each column is (the column, the neutral type), in table order (`tabelas_pessoas` repeats the columns; there is a
# test). `suppression_reason` and `risk_type` keep their values (the reason is the same as in the company tables; the
# risk type comes from the Installation config)
NEW_BEHAVIOR_COLUMNS = (
    ("new_behavior_id", "texto"), ("published_as", "texto"), ("title", "texto"), ("description", "texto"),
    ("side", "texto"), ("status", "texto"), ("catalog_behavior", "texto"), ("risk_type", "texto"),
    ("risk_level", "texto"), ("sampled_occurrences", "inteiro"), ("signal_occurrences", "inteiro"),
    ("good_occurrences", "inteiro"), ("risky_occurrences", "inteiro"), ("critical_variations", "inteiro"),
    ("closing_occurrences", "inteiro"), ("closing_good_occurrences", "inteiro"),
    ("closing_risky_occurrences", "inteiro"), ("distinct_people", "texto"), ("distinct_teams", "texto"),
    ("first_month", "data"), ("since_month", "data"), ("last_month", "data"), ("decision_reason", "texto"),
    ("decided_on", "data"), ("in_review_since", "data"))
VARIATION_COLUMNS = (
    ("new_behavior_id", "texto"), ("variation_id", "texto"), ("slice", "texto"), ("month", "data"),
    ("relation", "texto"), ("title", "texto"), ("description", "texto"), ("side", "texto"), ("risk_type", "texto"),
    ("first_month", "data"), ("fit_reason", "texto"), ("discovery_version", "texto"),
    ("sampled_occurrences", "inteiro"), ("pct_of_new_behavior", "inteiro"), ("distinct_people", "texto"),
    ("suppressed", "logico"), ("suppression_reason", "texto"))
OBSERVATION_COLUMNS = (
    ("variation_id", "texto"), ("conversation_id", "texto"), ("new_behavior_id", "texto"), ("person_id", "texto"),
    ("team_id_at_time", "texto"), ("reason", "texto"), ("event_refs", "texto"), ("day", "data"),
    ("evidence", "texto"), ("rationale", "texto"), ("loaded_at", "data_hora"))
# the reading labels, by column: the inner value -> the value in the table
TABLE_VALUES = {
    "side": {"boa_pratica": "good", "ma_pratica": "risky", "misto": "mixed"},
    "published_as": {"visivel": "visible", "alerta": "alert", "ja_no_catalogo": "catalog_variation"},
    "status": {"novo": "new", "em_revisao": "in_review", "promovido": "promoted", "descartado": "discarded",
               "ja_no_catalogo": "catalog_variation"},
    "relation": {"original": "original", "duplicata": "duplicate", "variante": "variation", "catalogo": "catalog"},
    "slice": {"mes": "month", "janela": "window"},
    "risk_level": {"critico": "critical", "alto": "high", "medio": "medium", "baixo": "low"},
    "reason": {"sorteio": "sample", "sinal": "signal", "fecho": "closing"},
}
_FROM_TABLE_VALUES = {c: {v: k for k, v in m.items()} for c, m in TABLE_VALUES.items()}


def to_table(line: dict, columns) -> dict:
    """The inner row in the table's columns and labels."""
    return {c: TABLE_VALUES.get(c, {}).get(line.get(c), line.get(c)) for c, _ in columns}


def from_table(line: dict, columns) -> dict:
    """The table row back in the inner codes."""
    return {c: _FROM_TABLE_VALUES.get(c, {}).get(line.get(c), line.get(c)) for c, _ in columns}


# ------------------------------------------------------------------------------------------------ D122: the variations


def k_variations(config: dict | None = None) -> int:
    """The k of `new_behavior_variation` (`descoberta.k_variations`): an integer from `K_VARIATIONS` up. Lower, or of
    the wrong type, is refused: the Installation only hardens."""
    v = (config or {}).get("k_variations", K_VARIATIONS)
    if isinstance(v, bool) or not isinstance(v, int) or v < K_VARIATIONS:
        raise ValueError(f"discovery.k_variations: um inteiro de {K_VARIATIONS} em diante (a Instalação só endurece)")
    return v


def _points(num: int, den: int) -> int | None:
    """The share in whole percentage points, rounded half up (like `agregados.pontos`)."""
    return (200 * num + den) // (2 * den) if den else None


def _cell(gid: str, fid: str, cut: str, month: str, occ: list[dict], side, k: int) -> dict:
    """Phase 7 (the N1 of D116, the other way round): the published number is the draw's, and so k counts the
    distinct people of the draw (`_quem`). The published people band is that of all origins, which is greater or
    equal."""
    who = frozenset(o["person_id"] for o in occ if o["reason"] == "sorteio")
    return {"new_behavior_id": gid, "variation_id": fid, "slice": cut, "month": month,
            "_occ": len({o["conversation_id"] for o in occ if o["reason"] == "sorteio"}), "_who": who,
            "_people": len({o["person_id"] for o in occ}), "_side": side, "suppressed": len(who) < k,
            "_reason": "menos_de_k_pessoas" if len(who) < k else None}


# what the row keeps from a frozen row (the count); the description comes from the current variation
_COUNT_FIELDS = ("sampled_occurrences", "pct_of_new_behavior", "distinct_people", "suppressed", "suppression_reason")


def count_variations(state: dict, observations: list[dict], candidates: list[dict], counts: dict[str, dict],
                     critical_forms: dict[str, dict], k: int = K_VARIATIONS, internal_reasons: bool = False,
                     people_per_variation: dict[str, int] | None = None, frozen=lambda month: False,
                     frozen_rows: dict | None = None) -> list[dict]:
    """D122 and the 2026-11-25 merge: the `new_behavior_variation` rows (in the inner names; `publish` passes
    them through `to_table`), already with suppression (it happens on write, never on screen). One row per variation
    and slice, with its description (the title, the description, the side, the risk, the first month, the fit reason
    and the version), which used to go in a separate table (the variant, before the merge).

    - **the universe:** only a group published as `visivel` or `ja_no_catalogo`, and with `K_PEOPLE` people or more
      (a promoted one below that, which `new_behavior` shows, stays out, and so do its variations). The alert and the
      held group have no row;
    - **the variations:** the original (`relation` `original`; its occurrence has the `new_behavior_id` in
      `variation_id`; `ja_no_catalogo` has none) and each published variant (its id in `variation_id`). A variation
      with no occurrence has no row. The critical catalog form (`critical_forms`), which only goes out as an alert,
      never has a row;
    - **the description:** the usual one (D108: the paraphrase, the side and the risk stay in view, also in a
      suppressed row). The variant's `first_month` goes out null below `k` distinct people from all origins
      (`people_per_variation`); the original's always goes out null (the group's is in `new_behavior`);
    - **the grain:** one row per variation and month (`slice` `mes`, `month` is the first day of the month) and one
      for the window total (`slice` `janela`, `month` is the group's `last_month`). The window is that of
      `new_behavior_observation` (all stored occurrences);
    - **the count:** the draw conversations (E3); the people band is that of all origins. `pct_of_new_behavior`, only
      in the window, is the share of the group's `sampled_occurrences`;
    - **a cell** with fewer than `k` distinct people **from the draw** goes out without a number
      (`menos_de_k_pessoas`; phase 7, the N1 of D116 the other way round: the published number is the draw's, and the
      other origins do not protect it);
    - **the complementary suppression** (`agregados._complementar`, the hidden ones with `k` **distinct** draw people
      in the union, phase 7, and being at least two), repeated until nothing changes: (1) among the windows of the
      variations of each `side`, because `new_behavior` publishes the group's good and risky occurrences, which are
      the sums of the variations of each side; (2) among the windows of all the group's variations, whose sum is the
      published group; (3) among the months of a variation, with the window as the total. A variation with a hidden
      window has no open month row: its window may already be public (the only variation of a side is the group's
      good or risky sum), and the months would split it;
    - **the frozen months** (`frozen(month)`, the rule of `job.meses_a_publicar`): the row of a closed month goes out
      with the count the table already has (`frozen_rows`, {(group, form, month): the inner row}), and only the
      description is renewed. In the complementary step (3), a visible frozen one is not hidden (`parceiro`) and a
      hidden frozen one counts as hidden with the current people. The cell of a closed month the table does not have
      yet (the first publication, or a variation that only now passed k) goes out calculated, like the never-published
      month of `job.meses_a_publicar`: there is no earlier version to keep. Only a still-published variation carries
      the frozen ones;
    - **the published reason** is `protecao`, so as not to give a ceiling to the cell; `internal_reasons` only serves
      the tests."""
    frozen_rows = frozen_rows or {}
    by_variation: dict[str, list[dict]] = {}
    for o in observations:
        by_variation.setdefault(o["variation_id"], []).append(o)
    group_windows: dict[str, list[dict]] = {}   # the windows of each group
    variation_cells: list[tuple[dict, list[dict]]] = []   # (the window, the months) of each published variation
    description: dict[tuple[str, str], dict] = {}
    for cand in candidates:
        gid = cand["new_behavior_id"]
        if cand["published_as"] not in ("visivel", "ja_no_catalogo") or counts[gid]["people"] < K_PEOPLE:
            continue
        g, c = state["new_behaviors"][gid], counts[gid]
        variations = [(gid, {"relation": "original", "title": g["title"], "description": g["description"],
                         "side": g["side"], "risk_type": g["risk_type"], "first_month": None,
                         "fit_reason": None, "discovery_version": None})] if g["title"] is not None else []
        # phase 7: the critical catalog form left every count of the group (`recount`): it does not enter even hidden
        variations += [(v["variation_id"], {x: v[x] for x in ("relation", "title", "description", "side", "risk_type",
                                                         "first_month", "fit_reason", "discovery_version")})
                   for v in _variations(state, gid, excluded=critical_forms, people=people_per_variation, k=k)]
        for fid, desc in variations:
            occ = by_variation.get(fid, [])
            if not occ:
                continue
            description[(gid, fid)] = desc
            window = _cell(gid, fid, "janela", c["last_month"], occ, desc["side"], k)
            group_windows.setdefault(gid, []).append(window)
            months: dict[str, list[dict]] = {}
            for o in occ:
                months.setdefault(_month(o["day"]), []).append(o)
            for (ag, af, am) in frozen_rows:  # the frozen month the table has, even with no occurrence now (the erase)
                if (ag, af) == (gid, fid) and frozen(am):
                    months.setdefault(am, [])
            cells = []
            for m, os_ in sorted(months.items()):
                cell = _cell(gid, fid, "mes", m, os_, desc["side"], k)
                if frozen(m) and (gid, fid, m) in frozen_rows:
                    old = frozen_rows[(gid, fid, m)]
                    cell["_frozen"] = old
                    cell["suppressed"] = bool(old["suppressed"])
                    cell["_reason"] = "congelada" if cell["suppressed"] else None
                cells.append(cell)
            variation_cells.append((window, cells))

    def weight(l):
        return len(l["_who"])

    def who(l):
        return l["_who"]

    def is_hidden(l):
        return l["suppressed"]

    def hide(l):
        l["suppressed"], l["_reason"] = True, l["_reason"] or "complementar"

    def variation_order(l):
        return l["_occ"], l["variation_id"]

    def month_order(l):
        return l["_occ"], l["month"]

    def is_open(l):
        return "_frozen" not in l   # the frozen one does not change: the visible one does not get hidden along

    def step() -> int:
        before = sum(is_hidden(l) for ls in group_windows.values() for l in ls) + sum(
            is_hidden(m) for _, ms in variation_cells for m in ms)
        for windows in group_windows.values():
            # each side first (its sum is in new_behavior); then the group, which is the sum of the two
            for side in sorted({str(l["_side"]) for l in windows}):
                agregados._complementar([l for l in windows if str(l["_side"]) == side], None, weight, is_hidden, hide,
                                        minimo=k, ordem=variation_order, pessoas=who)
            agregados._complementar(windows, None, weight, is_hidden, hide, minimo=k, ordem=variation_order, pessoas=who)
        for window, months in variation_cells:
            agregados._complementar(months, window, weight, is_hidden, hide, minimo=k, ordem=month_order, pessoas=who,
                                    parceiro=is_open)
        after = sum(is_hidden(l) for ls in group_windows.values() for l in ls) + sum(
            is_hidden(m) for _, ms in variation_cells for m in ms)
        return after - before

    while step():
        pass
    lines = []
    for window, months in variation_cells:
        gid, fid = window["new_behavior_id"], window["variation_id"]
        desc = description[(gid, fid)]
        total = counts[gid]["sampled_occurrences"]
        for l in [window] + months:
            key = {"new_behavior_id": gid, "variation_id": fid, "slice": l["slice"], "month": l["month"], **desc}
            if not is_open(l):
                if l["_frozen"] is not None:
                    lines.append({**key, **{x: l["_frozen"][x] for x in _COUNT_FIELDS}})
                continue
            if l is not window and window["suppressed"]:
                # a variation with a hidden window has no open month row: the months would split the window
                continue
            visible = not l["suppressed"]
            reason = None if visible else (l["_reason"] if internal_reasons else PROTECTION)
            lines.append({
                **key, "sampled_occurrences": l["_occ"] if visible else None,
                "pct_of_new_behavior": _points(l["_occ"], total) if visible and l["slice"] == "janela" else None,
                "distinct_people": people_band(l["_people"]) if visible else None,
                "suppressed": not visible, "suppression_reason": reason})
    lines.sort(key=lambda l: (l["new_behavior_id"], l["variation_id"], VARIATION_SLICES.index(l["slice"]), l["month"]))
    return [{c: l[c] for c, _ in VARIATION_COLUMNS} for l in lines]


# ------------------------------------------------------------------------------------------------ the queue (V7)

def queue(tables: dict, as_of: str) -> dict:
    """`queue-descoberta/1`, only from what enablement reads (`descoberta_do_enablement`): the alerts, the open
    patterns (by level, then by draw occurrences), the `ja_no_catalogo` ones and the V7 counts. The fields are a closed
    list: nothing else passes. The tables come in English and go back to the inner codes (`from_table`); the variants
    are the window rows of `new_behavior_variation` that are not the original."""
    lines = [from_table(r, NEW_BEHAVIOR_COLUMNS) for r in tables["new_behavior"]]
    variant_rows = [v for v in (from_table(r, VARIATION_COLUMNS) for r in tables["new_behavior_variation"])
                    if v["slice"] == "janela" and v["relation"] != "original"]
    order = lambda r: (RISK_LEVELS.index(r["risk_level"]) if r["risk_level"] in RISK_LEVELS else len(RISK_LEVELS),  # noqa: E731
                       -(r["sampled_occurrences"] or 0), r["new_behavior_id"])
    alerts = [{k: r[k] for k in ("new_behavior_id", "title", "description", "risk_type", "risk_level", "since_month")}
              | {"month": r["first_month"]}
              for r in sorted((r for r in lines if r["published_as"] == "alerta"), key=order)]
    open_rows = [r for r in lines if r["published_as"] == "visivel" and r["status"] in ("novo", "em_revisao")]
    patterns = [{k: r[k] for k in ("new_behavior_id", "title", "description", "side", "status", "risk_type",
                                  "risk_level", "sampled_occurrences", "signal_occurrences", "good_occurrences",
                                  "risky_occurrences", "closing_occurrences", "closing_good_occurrences",
                                  "closing_risky_occurrences", "distinct_people", "distinct_teams",
                                  "first_month", "last_month")}
               | {"variations": [{"title": v["title"], "description": v["description"], "relation": v["relation"]}
                                for v in variant_rows if v["new_behavior_id"] == r["new_behavior_id"]]}
               for r in sorted(open_rows, key=order)]
    catalog_rows = [{"behavior": r["catalog_behavior"], "distinct_people": r["distinct_people"],
                 "sampled_occurrences": r["sampled_occurrences"], "signal_occurrences": r["signal_occurrences"],
                 "side": r["side"], "good_occurrences": r["good_occurrences"],
                 "risky_occurrences": r["risky_occurrences"], "critical_variations": r["critical_variations"],
                 "closing_occurrences": r["closing_occurrences"],
                 "closing_good_occurrences": r["closing_good_occurrences"],
                 "closing_risky_occurrences": r["closing_risky_occurrences"],
                     "fits": [{"title": v["title"], "side": v["side"], "reason": v["fit_reason"]}
                              for v in variant_rows if v["new_behavior_id"] == r["new_behavior_id"]]}
                    for r in sorted((r for r in lines if r["published_as"] == "ja_no_catalogo"),
                                    key=lambda r: r["catalog_behavior"])]
    limit = _days_before(as_of[:10], DAYS_IN_REVIEW)
    return {"schema": QUEUE_SCHEMA, "month": _month(as_of[:10]), "alerts": alerts, "patterns": patterns,
            "already_in_catalog": catalog_rows,
            "new_this_month": sum(1 for r in open_rows
                                  if r["status"] == "novo" and r["first_month"] == _month(as_of[:10])),
            "in_review_over_30_days": sum(1 for r in open_rows if r["status"] == "em_revisao"
                                          and r["in_review_since"] and r["in_review_since"] < limit)}


def _days_before(day: str, n: int) -> str:
    """Date arithmetic only: the day comes from `em`, never from the clock."""
    return (dt.date.fromisoformat(day) - dt.timedelta(days=n)).isoformat()


FOOTER = {"pt": "Esta fila nunca cita pessoas e não serve para avaliação de desempenho.",
          "en": "This queue never names people and is not for performance evaluation."}


def _or_protected(n, t: dict) -> str:
    """The count, or the protection word when it went out without a number (phase 7: the sides below k)."""
    return t["protegido"] if n is None else str(n)


def queue_markdown(f: dict) -> str:
    """The queue report, in PT and EN, with the fixed footer."""
    parts = []
    def when(a: dict, t: dict) -> str:
        if a["month"]:
            return a["month"][:7]
        return f"{t['desde']} {a['since_month'][:7]}" if a["since_month"] else t["sem_mes"]

    for language, t in (("pt", {"title": "Padrões novos", "alerts": "Alertas de risco crítico", "patterns": "Padrões",
                              "catalogo": "Já no catálogo", "nenhum": "Nenhum.", "desde": "desde",
                              "sem_mes": "sem mês", "boa": "boa prática", "ma": "má prática",
                              "sem_motivo": "sem motivo", "critical_forms": "formas críticas",
                              "sem_parafrase": "sem paráfrase (o texto daria a área)", "protegido": "protegido"}),
                      ("en", {"title": "New patterns", "alerts": "Critical-risk alerts", "patterns": "Patterns",
                              "catalogo": "Already in the catalog", "nenhum": "None.", "desde": "since",
                              "sem_mes": "no month", "boa": "good practice", "ma": "bad practice",
                              "sem_motivo": "no reason", "critical_forms": "critical forms",
                              "sem_parafrase": "no paraphrase (the text would reveal the area)",
                              "protegido": "protected"})):
        parts += [f"# {t['title']} ({f['month'][:7]})", "", f"## {t['alerts']}", ""]
        parts += [(f"- **{a['title']}** ({a['risk_type']}, {a['risk_level']}, {when(a, t)}): {a['description']}"
                    if a["title"] is not None else
                    f"- **`{a['risk_type']}`** ({a['risk_level']}, {when(a, t)}): {t['sem_parafrase']}")
                   for a in f["alerts"]] or [t["nenhum"]]
        parts += ["", f"## {t['patterns']}", ""]
        parts += [f"- **{p['title']}** ({p['risk_level']}; {p['side']}; {p['distinct_people']}): "
                   f"{p['description']}" for p in f["patterns"]] or [t["nenhum"]]
        parts += ["", f"## {t['catalogo']}", ""]
        for c in f["already_in_catalog"]:
            parts.append(f"- `{c['behavior']}` ({c['side']}; {c['distinct_people']}; "
                          f"{t['boa']} {_or_protected(c['good_occurrences'], t)}, "
                          f"{t['ma']} {_or_protected(c['risky_occurrences'], t)}"
                          + (f", {t['critical_forms']} {c['critical_variations']}" if c["critical_variations"] else "") + ")")
            parts += [f"  - {e['title']} ({e['side']}): {e['reason'] or t['sem_motivo']}" for e in c["fits"]]
        if not f["already_in_catalog"]:
            parts.append(t["nenhum"])
        parts += ["", f"_{FOOTER[language]}_", ""]
    return "\n".join(parts)


# ------------------------------------------------------------------------------------------------ the team decision

def decide(state: dict, new_behavior_id: str, status: str, reason: str, as_of: str) -> None:
    """The enablement team's decision. The reason goes through the mask and is refused if it replaces
    anything."""
    g = state["new_behaviors"].get(new_behavior_id)
    if g is None or g["status"] == "ja_no_catalogo":
        raise ValueError("decidir: grupo que não existe, ou do catálogo")
    if status not in TEAM_DECISIONS:
        raise ValueError("decidir: situação fora da lista")
    if not isinstance(reason, str) or not reason.strip() or mascara.Mask().text(reason) != \
            unicodedata.normalize("NFC", reason):
        raise ValueError("decidir: o motivo é texto sem dado de pessoa")
    g.update(status=status, decision_reason=reason, decided_on=as_of[:10])
    if status == "em_revisao":
        g["in_review_since"] = as_of[:10]


def consolidate_draft(state: dict, new_behavior_id: str, text, terms=()) -> bool:
    """Decision 7: swaps the group's consolidated draft for the one the classifier returned, if it passes the
    format (`draft_errors`), the mask and the forbidden terms, and keeps the group's `name`, `side` and
    `risk_type` (the state's risk does not change through here). Otherwise, the group keeps the draft it had. Returns
    whether it swapped."""
    g = state["new_behaviors"].get(new_behavior_id)
    if not g or g.get("title") is None or draft_errors(text):
        return False
    text = _normalized(text)
    fm, meta, _ = _parts(text)
    if (fm["name"], meta["side"], meta["risk_type"]) != (catalogo.PREFIX + g["title"], g["side"],
                                                             g["risk_type"]):
        return False
    for t in draft_texts(text):
        if mascara.Mask().text(t) != unicodedata.normalize("NFC", t) or has_term(t, terms):
            return False
    g["draft"] = text
    return True


def behavior_draft(state: dict, new_behavior_id: str) -> str:
    """The group's provisional `BEHAVIOR.md`, `estado: candidato` (decision 7), with no `ref` or excerpt: the
    consolidated draft (a group from before the decision gets it written in the template), with the forms found at the
    end. The skill `construir-behavior` takes it to the catalog, in calibration; the step is human (the D36 and D58
    filters, built cases and the review request)."""
    g = state["new_behaviors"][new_behavior_id]
    if g["title"] is None:
        raise ValueError("rascunho: o grupo do catálogo não tem rascunho")
    variations = [v for _, v in sorted(state["variations"].items()) if v["new_behavior_id"] == new_behavior_id]
    lines = [draft_from_new_behavior(g).rstrip("\n"), "", "## Formas encontradas", ""]
    lines += [f"- **{v['title']}** ({v['relation']}): {v['description']}" for v in variations] or ["Nenhuma."]
    return "\n".join(lines) + "\n"


def write_draft(restricted: Path, state: dict, new_behavior_id: str) -> Path:
    destination = Path(restricted) / "descoberta" / "candidatos" / new_behavior_id / "BEHAVIOR.md"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(behavior_draft(state, new_behavior_id).encode("utf-8"))
    return destination


def tidy_drafts(restricted: Path, state: dict) -> dict:
    """I2: after recounting, deletes the draft folder of a group that left the state and rewrites a draft that
    changed (that of a promoted group that lost a variant through the erase, for example). Only touches drafts that
    already exist."""
    base = Path(restricted) / "descoberta" / "candidatos"
    tally = {"drafts_deleted": 0, "drafts_rewritten": 0}
    for folder in (sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else ()):
        g = state["new_behaviors"].get(folder.name)
        if g is None or g["title"] is None:
            shutil.rmtree(folder)
            tally["drafts_deleted"] += 1
            continue
        file, text = folder / "BEHAVIOR.md", behavior_draft(state, folder.name).encode("utf-8")
        if not file.is_file() or file.read_bytes() != text:
            file.write_bytes(text)
            tally["drafts_rewritten"] += 1
    return tally


# ------------------------------------------------------------------------------------------------ the round

def run_dir(restricted: Path, as_of: str) -> Path:
    return Path(restricted) / "descoberta" / "rodadas" / as_of[:10]


def state_file(restricted: Path) -> Path:
    return Path(restricted) / "descoberta" / "estado.json"


def _write_request(run: Path, stage: str, key: str, text: str) -> str:
    path = run / "pedidos" / stage / f"{key}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return str(path)


def _write_list(run: Path, stage: str, paths: list[str]) -> None:
    (run / f"pedidos-{stage}.txt").write_bytes("".join(f"{stage}\t{c}\n" for c in paths).encode("utf-8"))


def _answer(run: Path, stage: str, key: str) -> str | None:
    path = run / "respostas" / stage / f"{key}.json"
    return path.read_bytes().decode("utf-8") if path.is_file() else None


def write_answer(run: Path, stage: str, key: str, text: str) -> None:
    path = Path(run) / "respostas" / stage / f"{key}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _from_sample(run: Path, conversations: list[dict]) -> list[dict]:
    by_id = {c["conversation_id"]: c for c in conversations}
    return [{**by_id[a["conversation_id"]], **a} for a in _read_json(run / "amostra.json") if a["conversation_id"] in by_id]


def prepare_observer(run: Path, conversations: list[dict], judged=()) -> dict:
    """Step 1: the sample and the observer requests."""
    run = Path(run)
    chosen, summary = sample(conversations, judged)
    run.mkdir(parents=True, exist_ok=True)
    (run / RUN_ID_FILE).write_bytes(secrets.token_hex(8).encode("utf-8"))  # A1 of 7a: the day is not unique
    (run / "amostra.json").write_bytes(_json_bytes(chosen))
    by_id = {c["conversation_id"]: c for c in conversations}
    _write_list(run, "observador", [_write_request(run, "observador", e["conversation_id"],
                                                        observer_request(by_id[e["conversation_id"]]["lines"]))
                                         for e in chosen])
    return summary


def prepare_skeptic(run: Path, conversations: list[dict], terms=(), strict=(), criticals=()) -> dict:
    """Step 3: checks the observer's answer and writes the skeptic request (only for those that found some
    pattern), with the forbidden terms (3e-r1) and the strict rule for the pattern that may become an alert."""
    run = Path(run)
    tally, paths = {"no_answer": 0, "out_of_format": 0, "no_pattern": 0, "requests": 0}, []
    for c in _from_sample(run, conversations):
        text = _answer(run, "observador", c["conversation_id"])
        if text is None:
            tally["no_answer"] += 1
        elif observer_errors(text):
            tally["out_of_format"] += 1
        elif not _object(text)[0]["patterns"]:
            tally["no_pattern"] += 1
        else:
            tally["requests"] += 1
            paths.append(_write_request(run, "cetico", c["conversation_id"],
                                        skeptic_request(c["lines"], _object(text)[0]["patterns"], terms, strict,
                                                        criticals)))
    _write_list(run, "cetico", paths)
    return tally


VERSION_FILE = "versao_descoberta.txt"
RUN_ID_FILE = "id.txt"
# D116 (2): the closing conversations the round takes to the classifier, [{conversation_id, person_id, day, count,
# candidates}], with the paraphrase only (the job puts them in the round when it opens, `job._parte_descoberta`)
CLOSING_FILE = "fecho.json"


def read_closing(run: Path) -> list[dict]:
    file_path = Path(run) / CLOSING_FILE
    return _read_json(file_path) if file_path.is_file() else []


def write_closing(run: Path, entries: list[dict]) -> None:
    run = Path(run)
    run.mkdir(parents=True, exist_ok=True)
    (run / CLOSING_FILE).write_bytes(_json_bytes(entries))


def _run_id(run: Path) -> str | None:
    file_path = Path(run) / RUN_ID_FILE
    return file_path.read_bytes().decode("utf-8").strip() or None if file_path.is_file() else None


def prepare_classifier(run: Path, conversations: list[dict], catalog: list[dict], state: dict, terms,
                       salt, criticals=None) -> dict:
    """Step 5: closes the debate and writes the classifier request for each candidate. The `criticals` (the
    Installation's; without them, the Core's) stay out of the closing here too (S2 of 7a): a closing stored before the
    Installation hardened a type does not give birth to an alert."""
    run = Path(run)
    tally = {"no_skeptic_answer": 0, "skeptic_out_of_format": 0}
    candidates, paths = [], []
    for c in _from_sample(run, conversations):
        observer_text = _answer(run, "observador", c["conversation_id"])
        if observer_text is None or observer_errors(observer_text) or not _object(observer_text)[0]["patterns"]:
            continue
        observer = _object(observer_text)[0]
        skeptic_text = _answer(run, "cetico", c["conversation_id"])
        if skeptic_text is None:
            tally["no_skeptic_answer"] += 1
            continue
        if skeptic_errors(skeptic_text, len(observer["patterns"])):
            tally["skeptic_out_of_format"] += 1
            continue
        new_ones, c_tally = close_debate(c, observer, _object(skeptic_text)[0], terms, salt)
        for k, v in c_tally.items():
            tally[k] = tally.get(k, 0) + v
        candidates += new_ones
    # D116 (2): the closing candidates enter here, with no observer or skeptic in the round (the session already did
    # them)
    from_closing, tally["fecho"] = closing_candidates(read_closing(run), terms, salt, criticals)
    candidates += from_closing
    for cand in candidates:
        listing = similar(cand, state)
        variations = similar_variations(cand, state, listing)
        # the targets the answer may give: the groups (the original of each) and the forms in the list (phase 7)
        cand["similar"] = [g["new_behavior_id"] for g in listing] + [f["variation_id"] for f in variations]
        paths.append(_write_request(run, "classificador", cand["candidate_id"],
                                    classifier_request(cand, catalog, listing, variations=variations)))
    (run / "candidatos.json").write_bytes(_json_bytes(candidates))
    (run / "contagens.json").write_bytes(_json_bytes(tally))
    # N2 of 7a in 3e-r3: the version of what the classifier read in these requests, so each form takes it to the table
    (run / VERSION_FILE).write_bytes((catalog[0]["discovery_version"] if catalog else "").encode("utf-8"))
    _write_list(run, "classificador", paths)
    return tally


def _asked_again(run: Path) -> dict[str, list[str]]:
    """The requests that already went back to the agent because of the long reason, per stage."""
    file_path = Path(run) / "de-novo.json"
    return _read_json(file_path) if file_path.is_file() else {}


def _mark_asked_again(run: Path, stage: str, key: str) -> None:
    marked = _asked_again(run)
    marked[stage] = sorted(set(marked.get(stage, [])) | {key})
    (Path(run) / "de-novo.json").write_bytes(_json_bytes(marked))


def _only_long_reason(text, targets, catalog_names) -> bool:
    return (classifier_errors(text, targets, catalog_names) == [LONG_REASON_ERROR]
            and not classifier_errors(text, targets, catalog_names, long_reason_ok=True))


def _classification(run: Path, stage: str, key: str, targets, catalog_names=()) -> dict | None:
    """The valid answer, or None. One that only has the long reason, after the retry, goes on with
    `REASON_TOO_LONG`."""
    text = _answer(run, stage, key)
    if text is None:
        return None
    if not classifier_errors(text, targets, catalog_names):
        return _object(text)[0]
    if key in _asked_again(run).get(stage, []) and _only_long_reason(text, targets, catalog_names):
        return {**_object(text)[0], "reason": REASON_TOO_LONG}
    return None


def _targets(run: Path, stage: str, key: str, catalog_names=()) -> tuple[list, list]:
    """(groups, catalog names) against which the request's answer is checked."""
    if stage == "juntar":
        return _read_json(Path(run) / "juntar.json")[key], []
    cand = next(c for c in _read_json(Path(run) / "candidatos.json") if c["candidate_id"] == key)
    return cand["similar"], list(catalog_names)


def ask_again(run: Path, stage: str, catalog_names=()) -> int:
    """The manual mode of the long reason (3e-r2): an answer that fails only on it goes back to the agent once.
    The request gets the second-try note with the error, the answer is removed and the request stays pending. Returns
    how many went back."""
    run = Path(run)
    if stage not in STAGES_WITH_REASON or not (run / f"pedidos-{stage}.txt").is_file():
        return 0
    already = set(_asked_again(run).get(stage, []))
    n = 0
    for line in (run / f"pedidos-{stage}.txt").read_bytes().decode("utf-8").splitlines():
        if not line.strip():
            continue
        path = Path(line.split("\t", 1)[1])
        key = path.stem
        text = _answer(run, stage, key)
        if key in already or text is None or not _only_long_reason(text, *_targets(run, stage, key, catalog_names)):
            continue
        path.write_bytes((path.read_bytes().decode("utf-8") + "\n\n" + modelo_mod.SECOND_ROUND_NOTE
                             + "\n- " + LONG_REASON_ERROR).encode("utf-8"))
        (run / "respostas" / stage / f"{key}.json").unlink()
        _mark_asked_again(run, stage, key)
        n += 1
    return n


def prepare_merge(run: Path) -> dict:
    """Step 6, the 2nd pass: with 2 or more `novo` candidates in the round, writes the request of each new one,
    from the second on, against the new ones before it (the most similar, up to `SIMILAR_COUNT`). Without this, two of the
    same pattern in the same round became two groups, because the 1st pass only sees the groups from before the
    round."""
    run = Path(run)
    candidates = _read_json(run / "candidatos.json") if (run / "candidatos.json").is_file() else []
    new_ones = [c for c in candidates
                if (_classification(run, "classificador", c["candidate_id"], c["similar"]) or {}).get("class") == "novo"]
    siblings, paths = {}, []
    if len(new_ones) >= 2:
        for i, cand in enumerate(new_ones[1:], 1):
            before = [{"new_behavior_id": n["candidate_id"], "title": n["name"], "description": n["intent"],
                       "draft": n.get("draft")} for n in new_ones[:i]]
            listing = _most_similar(cand, before, SIMILAR_COUNT)
            siblings[cand["candidate_id"]] = [g["new_behavior_id"] for g in listing]
            paths.append(_write_request(run, "juntar", cand["candidate_id"], merge_request(cand, listing)))
    (run / "juntar.json").write_bytes(_json_bytes(siblings))
    _write_list(run, "juntar", paths)
    return {"new": len(new_ones), "requests": len(paths)}


def validator(run: Path, stage: str, key: str, catalog_names=()):
    """The format validator of a request (the one of `judge_dossiers`, which has the second try)."""
    run = Path(run)
    if stage == "observador":
        return observer_errors
    if stage == "cetico":
        n = len(_object(_answer(run, "observador", key))[0]["patterns"])
        return lambda t: skeptic_errors(t, n)
    targets, names = _targets(run, stage, key, catalog_names)
    rounds: list[list[str]] = []

    def validate(t) -> list[str]:
        """On the retry requested only for the long reason (3e-r2), the long reason passes; `consolidate` swaps
        it."""
        errors = classifier_errors(t, targets, names, long_reason_ok=rounds[-1:] == [[LONG_REASON_ERROR]])
        rounds.append(errors)
        return errors
    return validate


def answer_with_model(run: Path, stage: str, model, budget: int | None, catalog_names=(),
                         system: str = "", usages: list | None = None) -> dict:
    """The automatic mode of a step: one `modelo.judge_dossiers` per request, with its validator, and the token
    budget deducted on each one. Each call carries the stage schema (`stage_schema`), and the answer goes through
    the validator anyway. Writes the valid answers. {summary, usage}; the usage goes to the cost in the `descoberta`
    stage. Phase 7 critique: a request that already has an answer (a round that stopped at the budget and continues in
    another load) is not paid for again; and `usages`, when given, receives the usage of each request as soon as it
    comes back (it is not lost in an exception)."""
    run = Path(run)
    schema = stage_schema(stage)
    listing = (run / f"pedidos-{stage}.txt").read_bytes().decode("utf-8")
    requests, _ = modelo_mod.read_dossiers(listing)
    summary = {"requests": len(requests), "answered": 0, "no_answer": 0, "over_budget": 0, "tokens": 0}
    usage: dict[str, dict] = {}
    for i, (_, path) in enumerate(requests):
        key = Path(path).stem
        if (run / "respostas" / stage / f"{key}.json").is_file():
            summary["answered"] += 1
            continue
        remaining = None if budget is None else budget - summary["tokens"]
        if remaining is not None and remaining <= 0:
            summary["over_budget"] = sum(not (run / "respostas" / stage / f"{Path(c).stem}.json").is_file()
                                               for _, c in requests[i:])
            break
        r = modelo_mod.judge_dossiers([(stage, path)], model, validator(run, stage, key, catalog_names),
                                      remaining, system, schema=schema)
        if usages is not None:
            usages.extend(r["usage"])
        summary["tokens"] += r["summary"]["tokens"]
        for j in r["judged"]:
            write_answer(run, stage, key, j["text"])
            summary["answered"] += 1
            if stage in STAGES_WITH_REASON and j["rounds"] > 1 and _only_long_reason(
                    j["text"], *_targets(run, stage, key, catalog_names)):
                _mark_asked_again(run, stage, key)
        summary["no_answer"] += not r["judged"]
        for u in r["usage"]:
            acc = usage.setdefault(u["model"], {**{k: 0 for k in u if k not in ("dimension", "model")},
                                               "stage": "descoberta", "model": u["model"]})
            for k, v in u.items():
                if k not in ("dimension", "model"):
                    acc[k] += v
    return {"summary": summary, "usage": [usage[m] for m in sorted(usage)]}


def consolidate(run: Path, destination, state_path: Path, salt, catalog_names, config: dict | None,
               loaded_at: str, individual_texts: bool = True, freeze_days: int | None = None) -> dict:
    """Step 7: applies the classifier answers (the 2nd pass joins a new one to the group of an earlier new one
    in the round), writes the occurrences, publishes and deletes the round folder (which has the masked text). The
    summary carries the final classes, to measure `ja_no_catalogo` against `novo` (E5), and how many the 2nd pass
    joined.
    With `individual_texts` off (the Installation key), the occurrence goes out without the excerpt and without the
    why. With `freeze_days`, the closed months of the variations are not recalculated (`publish`, with the day of
    `loaded_at`)."""
    run = Path(run)
    state = read_state(state_path)
    # pessoas-10 of the 0.12.2 audit: the round id (written when it opens; the day is not enough, A1 of 7a) goes to the
    # state in the same write as its sum. If the folder was left over (the failure came after the state and before the
    # rmtree), it is just removed: the sample does not enter the alerts again. The list keeps only the ids of the
    # folders that still exist
    rid = _run_id(run)
    open_runs = {_run_id(r) for r in run.parent.iterdir()} if run.parent.is_dir() else set()
    state["consolidated_runs"] = [i for i in state["consolidated_runs"] if i in open_runs]
    if rid and rid in state["consolidated_runs"]:
        shutil.rmtree(run)
        state["consolidated_runs"].remove(rid)
        write_state(state_path, state)
        return {"already_consolidated": True}
    candidates = _read_json(run / "candidatos.json") if (run / "candidatos.json").is_file() else []
    tally = _read_json(run / "contagens.json") if (run / "contagens.json").is_file() else {}
    siblings = _read_json(run / "juntar.json") if (run / "juntar.json").is_file() else {}
    version = (run / VERSION_FILE).read_bytes().decode("utf-8").strip() if (run / VERSION_FILE).is_file() else ""
    classes = {k: 0 for k in CLASSES}
    lines, unclassified, merged_count, too_long, variation_of_new, risks = [], 0, 0, 0, {}, {}
    consolidated = {True: 0, False: 0}  # decision 7: the consolidated draft the classifier returned
    # D118: the team on the conversation day, by the same rule as `person_behavior_observation` (that of
    # `judged_conversation`; without it, the person's); and the terms with the roster teams, as in the skeptic
    individual = destination.individuais()
    person_team = {p["person_id"]: p.get("team_id") for p in individual["person"]}
    team_of_conversation = {c["conversation_id"]: c.get("team_id_at_time")
                        for c in individual.get("judged_conversation", [])}
    terms = forbidden_terms(sorted({t for t in person_team.values() if t}), config)
    for cand in candidates:
        cid = cand["candidate_id"]
        answer = _classification(run, "classificador", cid, cand["similar"], catalog_names)
        if answer is None:
            unclassified += 1
            continue
        is_new = answer["class"] == "novo"
        if is_new and cid in siblings:
            merged = _classification(run, "juntar", cid, siblings[cid])
            if merged and merged["class"] != "novo" and merged["target"] in variation_of_new:
                # phase 7: the target is the form the earlier new one fell into (the duplicate adds to it; the variant
                # goes to its group)
                answer, merged_count = {**merged, "target": variation_of_new[merged["target"]]}, merged_count + 1
        classes[_final_class(state, answer)] += 1
        too_long += answer.get("reason") == REASON_TOO_LONG
        team_id = team_of_conversation.get(cand["conversation_id"]) or person_team.get(cand["person_id"])
        line = apply_classification(state, cand, answer, salt, loaded_at, version or None, team_id)
        if answer["class"] in ("duplicata_de", "variante_de") and answer.get("draft") is not None:
            ok = consolidate_draft(state, line["new_behavior_id"], answer["draft"], terms)
            consolidated[ok] += 1
        if is_new:  # the next one that joins this one goes to its form, even if it joined another
            variation_of_new[cid] = line["variation_id"]
        lines.append(line)
        risks[line["variation_id"]] = row_risks(state, line, cand["risk_type"])
    texts = discovery_texts(lines, risks, terms, critical_types(config))
    if not individual_texts:
        texts["disabled"] = sum(o.get(c) is not None for o in lines for c in ("evidence", "rationale"))
        for o in lines:
            o["evidence"] = o["rationale"] = None
    if lines:
        destination.gravar_ocorrencias_descoberta(lines)
    sampled_rows = _read_json(run / "amostra.json") if (run / "amostra.json").is_file() else []
    sampled_rows += read_closing(run)  # D116 (2): whoever came through the closing counts in the alert people, as in K
    alerts = state["alerts"]
    alerts["people_since"] = sorted(set(alerts["people_since"]) | {a["person_id"] for a in sampled_rows})
    for a in sampled_rows:  # I1: per month, so the alert only carries the month that had `K_ALERT` people
        month = _month(a["day"])
        alerts["people_by_month"][month] = sorted(set(alerts["people_by_month"].get(month, [])) | {a["person_id"]})
    published = publish(destination, state, person_team, config, salt=salt, today=loaded_at[:10],
                         freeze_days=freeze_days)
    drafts = tidy_drafts(Path(state_path).parent.parent, state)
    dropped, state["runs_dropped_by_erase"] = state["runs_dropped_by_erase"], 0
    if rid:
        state["consolidated_runs"].append(rid)
    write_state(state_path, state)
    shutil.rmtree(run)
    if rid:  # the folder is gone: the id goes too (if this write fails, the next consolidation removes it)
        state["consolidated_runs"].remove(rid)
        write_state(state_path, state)
    return {**tally, "classes": classes, "unclassified": unclassified, "merged_in_run": merged_count,
            "reasons_too_long": too_long, "observations": len(lines), "runs_dropped_by_erase": dropped,
            "drafts_consolidated": consolidated[True], "drafts_consolidated_rejected": consolidated[False],
            "texts": texts, **drafts, **published}


def republish(restricted: Path, destination, config: dict | None = None, salt=None, today: str | None = None,
               freeze_days: int | None = None) -> dict:
    """Recounts from the state and publishes, outside the consolidation. Without a state, nothing. Counts only.

    Phase 7 ("clean and delay", product owner decision): the job no longer calls it after the erase (that was
    pessoas-4 of the 0.12.2 audit), because a publication of the erase alone, compared with the previous one, would
    isolate the person. The count without them goes out at the next consolidation, together with what it brings. It
    stays for the tests and for a manual use by the admin."""
    path = state_file(restricted)
    if not path.is_file():
        return {}
    state = read_state(path)
    person_team = {p["person_id"]: p.get("team_id") for p in destination.individuais()["person"]}
    published = publish(destination, state, person_team, config, salt=salt, today=today, freeze_days=freeze_days)
    drafts = tidy_drafts(Path(restricted), state)
    write_state(path, state)
    return {**drafts, **published}


def remove_people(restricted: Path, person_ids) -> int:
    """The erase in the restricted storage (the merge calls it together with `custo_rodada.remove_people`):
    removes the people from the accumulated alert sample (overall and per month, I1) and deletes any not yet
    consolidated round that has a conversation of theirs, with the others' conversations (the safe side). Returns how
    many rounds were removed and counts them in the state, for the summary of the next consolidation (I4). The
    occurrences leave through `DO_APAGAR`; the next publication recounts and tidies the drafts (I2)."""
    excluded, n = set(person_ids), 0
    base = Path(restricted) / "descoberta" / "rodadas"
    for run in (sorted(base.iterdir()) if base.is_dir() else ()):
        a = run / "amostra.json"
        if any(x["person_id"] in excluded for x in (_read_json(a) if a.is_file() else []) + read_closing(run)):
            shutil.rmtree(run)
            n += 1
    path = state_file(restricted)
    if path.is_file() or n:
        state = read_state(path)
        alerts = state["alerts"]
        alerts["people_since"] = [p for p in alerts["people_since"] if p not in excluded]
        alerts["people_by_month"] = {m: [p for p in ps if p not in excluded] for m, ps in alerts["people_by_month"].items()
                                      if any(p not in excluded for p in ps)}
        state["runs_dropped_by_erase"] += n
        write_state(path, state)
    return n
