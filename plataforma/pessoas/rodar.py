"""The command line for phase 1 of the people module (M26, front 1d; `construcao-pmo/marcos/M26/1d-escopo.md`).

`select` picks, programmatically, the Code sessions in which the person used BEP, and only the interactive ones
(those from `claude -p` belong to a simulated person and stay out, counted). For each one, in this order: extracts
(the meter's extractor, in strict mode), converts to `conversation/2`, masks (with the names from the local list) and
checks (the whole local list). Only then does it save, in `<saida>/conversas/<conversa_id>.jsonl`, and only the
masked version.

Privacy (D85; 7a review, P1 and P2):
  - nothing is shown on screen beyond counts per reason: not the session id, nor the file name, nor the message of an
    exception (the extractor's one carries the file name, which is the raw id);
  - a session with leftovers in the check is skipped and counted, and the run goes on. No one opens the raw session to
    find the value: the way is to add values to the list and run again;
  - the local list, the salt and the exclusion folder stay outside git.

Usage:
  python -I rodar.py select --root <projects> --output <fase1-local> --forbidden <json> --salt <arquivo>
                                [--exclude-folder <pasta>]... [--from-folder <pasta>]...
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
_METER = HERE.parents[1] / "medidor"
if str(_METER) not in sys.path:
    sys.path.insert(0, str(_METER))

import catalogo  # noqa: E402
import contrato  # noqa: E402
import extrator  # noqa: E402
import juiz_pessoas as jp  # noqa: E402
import mascara  # noqa: E402
import medidor_pessoas as mp  # noqa: E402
import modelo_juiz as mj  # noqa: E402
import relatorio  # noqa: E402

INTERACTIVE = "cli"
BEP_COMMAND = re.compile(r"<command-name>\s*/bep:[a-z]")


# ------------------------------------------------------------------------------------------------ selecionar (select)

def session_profile(path: Path) -> tuple[bool, bool]:
    """(used BEP, is interactive), by structure only: the `Skill` call with `bep:` or a typed `/bep:`; the
    `entrypoint` of the lines. No text is kept."""
    used_bep = interactive = False
    for line in path.read_bytes().decode("utf-8", "replace").splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        interactive = interactive or d.get("entrypoint") == INTERACTIVE
        msg = d.get("message")
        if used_bep or not isinstance(msg, dict):
            continue
        c = msg.get("content")
        blocks = c if isinstance(c, list) else [{"type": "text", "text": c}] if isinstance(c, str) else []
        for b in blocks:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use" and b.get("name") == "Skill" and \
                    str((b.get("input") or {}).get("skill") or "").startswith(contrato.consumer_prefix()):
                used_bep = True
            elif d.get("type") == "user" and b.get("type") == "text":
                t = str(b.get("text") or "")
                used_bep = used_bep or bool(BEP_COMMAND.search(t)) or bool(contrato.consumer_command().match(t))
    return used_bep, interactive


def read_forbidden(path) -> dict:
    """The local list (`names`, `users`, `emails`, `organizations`), each key a list of texts."""
    d = json.loads(Path(path).read_bytes().decode("utf-8"))
    if not isinstance(d, dict) or set(d) - set(mascara.FORBIDDEN_KEYS) or \
            not all(isinstance(d.get(k, []), list) for k in mascara.FORBIDDEN_KEYS):
        raise SystemExit("a lista de valores proibidos deve ter só as chaves names, users, emails e organizations")
    return {k: [str(v) for v in d.get(k, [])] for k in mascara.FORBIDDEN_KEYS}


def read_salt(path) -> bytes:
    salt = Path(path).read_bytes().strip()
    if not salt:
        raise SystemExit("o arquivo do sal está vazio")
    return salt


def candidates(root: Path | None, from_folders: list[Path], excluded: set[str]) -> list[Path]:
    """The `.jsonl` files in `<raiz>/*/`, without the excluded ones (by file name, without opening it), plus those of
    the given folders. The exclusion only applies to the root: the session 1 folder comes in via `--from-folder` and is
    removed from the root via `--exclude-folder`."""
    found = [a for a in (sorted(root.glob("*/*.jsonl")) if root else []) if a.stem not in excluded]
    for p in from_folders:
        found += sorted(p.glob("*.jsonl"))
    return found


PERSON_N = re.compile(r"\[pessoa-(\d+)\]")


def mask_numbers(before: list[dict], after: list[dict], names: list[str]) -> dict[str, int]:
    """R5-2 of 7a, numbers only: how many `[pessoa-N]` came out (and how many distinct N) and how many distinct names
    from the local list were in the conversation before the mask. A high ratio of N per list name is noise for the
    judge."""
    marks = PERSON_N.findall(json.dumps(after, ensure_ascii=False))
    from_list = sum(1 for n in names if mascara.check(before, {"names": [n]}) > 0)
    return {"pessoa_n": len(marks), "pessoa_n_distintos": len(set(marks)), "nomes_da_lista": from_list}


STOP_GROUPS = ("cabecalho", "pessoa", "assistente", "ferramenta", "subagente", "outro")


def event_group(ev: dict) -> str:
    """Where the leftover is: the person's words, the assistant's, the tool (the call, the result or the failure), what
    the subagent did inside or the rest (thinking, notification, widget, skill)."""
    if ev.get("agent_id") and ev.get("type") not in ("agente_inicio", "agente_fim"):
        return "subagente"
    kind = ev.get("type")
    if kind == "mensagem_pessoa":
        return "pessoa"
    if kind == "mensagem_condutor":
        return "assistente"
    if kind in ("ferramenta", "ferramenta_resultado", "ferramenta_falhou"):
        return "ferramenta"
    return "outro"


def diagnose_stop(conversation: list[dict], forbidden: dict) -> dict:
    """Orchestrator decision (c): where the check found leftovers, as counts only, with no value or position.
    {"por_categoria": {categoria: {grupo: sobras}}, "no_enxuto": sobras}. `no_enxuto` is what would remain in the
    events of the slim dossier with the excerpts (what the judge would read)."""
    groups = {"cabecalho": [conversation[0]]}
    for ev in conversation[1:]:
        groups.setdefault(event_group(ev), []).append(ev)
    by_category = {}
    for category in sorted(forbidden):
        only = {category: forbidden[category]}
        by_category[category] = {g: mascara.check(groups[g], only) for g in STOP_GROUPS if g in groups}
    return {"por_categoria": by_category, "no_enxuto": mascara.check(jp.slim_events(conversation[1:], True), forbidden)}


def prepare_one(path: Path, forbidden: dict, numbers: list | None = None,
                 stops: list | None = None) -> tuple[list[dict] | None, str, str | None]:
    """(the masked and slim `conversation/2`, "gravada", the raw session id) or (None, the reason, None). The check applies
    to what the judge reads (`jp.slim_events` with the excerpts); the whole conversation is not saved. The raw id only
    serves the HMAC of the file name and is read before the mask. It never returns error text. For a saved
    conversation, the mask numbers go to `numeros`; for a stop by the check, the diagnosis goes to `paradas`."""
    try:
        raw = extrator.read_code(path, strict=True)
    except extrator.FormatChanged:
        return None, "formato_mudou", None
    except Exception as e:  # the type only (the message may carry the raw id)
        return None, f"erro_na_extracao:{type(e).__name__}", None
    try:  # D6 of 7a: the rest of the preparation also skips and counts, by error type only
        session = raw["header"]["key"]["claude_session"]
        rows = [raw["header"]] + raw["events"]
        source = {"type": "conversa_pronta", "adapter": "arquivo", "adapter_version": extrator.VERSION}
        conversation = contrato.convert_1_to_2(rows, {"bep": "sim", "rung": None, "source": source,
                                                   "surface": "code"})
        before = conversation
        whole = mascara.mask_conversation(conversation, names=forbidden["names"])
        # orchestrator decision: saves and checks what the judge reads, the slim version with the excerpts
        conversation = [whole[0]] + jp.slim_events(whole[1:], True)
        if mascara.check(conversation, forbidden):
            if stops is not None:
                stops.append(diagnose_stop(whole, forbidden))
            return None, "parada_pela_conferencia", None
        if contrato.validate_conversation(conversation):
            return None, "fora_do_conversa_2", None
        if numbers is not None:
            numbers.append(mask_numbers(before, conversation, forbidden["names"]))
    except Exception as e:
        return None, f"erro_no_preparo:{type(e).__name__}", None
    return conversation, "gravada", session


def select(root: Path | None, output: Path, forbidden: dict, salt: bytes, exclude_folders: list[Path],
               from_folders: list[Path], numbers: list | None = None,
               stops: list | None = None) -> Counter:
    """The count per reason. Saves only what is masked and checked, by `conversa_id` (HMAC). The mask numbers of each
    saved conversation go to `numeros`, and the diagnosis of each stop to `paradas`, in order, without its name."""
    excluded = {p.stem for folder in exclude_folders for p in folder.glob("*.jsonl")}
    count: Counter = Counter()
    count["excluidas_pela_pasta"] = sum(1 for a in (sorted(root.glob("*/*.jsonl")) if root else [])
                                        if a.stem in excluded)
    for file_path in candidates(root, from_folders, excluded):
        used_bep, interactive = session_profile(file_path)
        if not used_bep:
            continue
        count["com_o_bep"] += 1
        if not interactive:
            count["simuladas_fora"] += 1
            continue
        conversation, reason, session = prepare_one(file_path, forbidden, numbers, stops)
        count[reason] += 1
        if conversation is not None:
            contrato.write_jsonl(conversation, output / "conversas" / f"{contrato.conversation_id(session, salt)}.jsonl")
    return count


# ------------------------------------------------------------------------------------------------ the run answer key

CASE_DOMAIN = "caso"
ID_SUFFIX = re.compile(r"-[tfn][12]\b")  # the end of the case id, which states the expected verdict


def neutral_answer_key(conversations: Path, salt: bytes, map_file: Path) -> int:
    """D1 of 7a: copies the 60 conversations from `pessoas-v1` to `conversas/`, each with a neutral name (the first 12
    hex digits of the HMAC of the case id with the run salt), also in the header `claude_session`. The map
    {nome: caso}, which only `pontuar` reads, goes to `mapa`, outside git. Refuses a copy that still carries the case id."""
    if relatorio.inside_git(map_file):
        raise SystemExit("o mapa dos casos fica fora de git")
    names = {}
    for c in mp.read_answer_key()["cases"]:
        name = contrato._hmac(CASE_DOMAIN, c["case"], salt)[:12]
        rows = contrato.read_jsonl(mp.ANSWER_KEY / c["file"])
        rows[0]["key"]["claude_session"] = f"gabarito-{name}"
        # the case id is also in the fictitious ids (the subagents' `agent_id`, `ag-divide-t1-03`): it becomes the name
        rows = [json.loads(json.dumps(l, ensure_ascii=False).replace(c["case"], name)) for l in rows]
        raw_text = json.dumps(rows, ensure_ascii=False)
        if c["case"] in raw_text or ID_SUFFIX.search(raw_text):
            raise SystemExit("uma conversa do gabarito ainda traz o id do caso")
        contrato.write_jsonl(rows, conversations / f"{name}.jsonl")
        names[name] = c["case"]
    if len(names) != len(mp.read_answer_key()["cases"]):
        raise SystemExit("dois casos com o mesmo nome neutro: troque o sal da rodada")
    map_file.parent.mkdir(parents=True, exist_ok=True)
    map_file.write_bytes((json.dumps(names, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    return len(names)


# ------------------------------------------------------------------------------------------------ prepare and consolidate

DOSSIERS_FILE, SECOND_READINGS_FILE = "dossies.txt", "segundas.txt"
NO_SECOND_READING_NO_LOAD = "rodada sem segunda leitura: só para medição, não carrega"


def prepare_all(conversations: Path, output: Path, judges: int) -> Counter:
    """One folder P per conversation (`<saida>/<nome do arquivo>/`) and the list of dossiers in `<saida>/dossies.txt`,
    with the path of each P and the dimension: it is from this list that the orchestrator builds the requests. The
    conversation is already masked."""
    count, rows = Counter(), []
    for file_path in sorted(conversations.glob("*.jsonl")):
        P = output / file_path.stem
        for d in jp.prepare(contrato.read_jsonl(file_path), P, judges, file_path.stem):
            rows.append(f"{d.parent.name}\t{P.resolve()}")
        count["conversas"] += 1
    count["dossies"] = len(rows)
    output.mkdir(parents=True, exist_ok=True)
    (output / DOSSIERS_FILE).write_bytes("".join(l + "\n" for l in rows).encode("utf-8"))
    return count


def consolidate_all(output: Path, close: bool = False, no_second_reading: str | None = None) -> Counter:
    """Consolidates each P of `saida`; the missing second readings go to `<saida>/segundas.txt`, like the dossiers.
    With `sem_segunda` (the reason), no second reading is requested (the measurement run under the cap)."""
    count, second_readings = Counter(), []
    for P in mp.p_folders(output):
        r = jp.consolidate(P, close, no_second_reading=no_second_reading)
        count[r["status"]] += 1
        second_readings += [f"{d}\t{P.resolve()}" for d in r["second"]]
        if no_second_reading and r["status"] == "consolidado":
            # 3e-r1: what was left out for lack of the second reading, for the measurement report
            left_out = [o for o in jp._read_json(P / jp.RESULT_FILE)["occurrences"] if not o["confirmed"]]
            count["nao_confirmadas_sem_segunda"] += len(left_out)
            count["falsos_sem_segunda"] += sum(1 for o in left_out if o["verdict"] == "false")
    (output / SECOND_READINGS_FILE).write_bytes("".join(l + "\n" for l in second_readings).encode("utf-8"))
    count["segundas_pedidas"] = len(second_readings)
    return count


# ------------------------------------------------------------------------------------------------ exportar (export)

# D117: the evidence and justification of each occurrence, and the consolidation of a P, live in `modelo_juiz.py`, the
# same path as the session-less judge (phase 4); the earlier names stay here
CODE_RATIONALE = mj.CODE_RATIONALE
_truncate = mj._truncate
judgment_texts = mj.judgment_texts
_occurrence_texts = mj._occurrence_texts


def export(output: Path, person_id: str, judged_at: str) -> list[dict]:
    """The `person-consolidated/1` of all consolidated P of `saida` (`modelo_juiz.rows_from_folder`, one per P): the
    conversation row and only the confirmed occurrences, with text only in the evidence and the justification (D117;
    the conversation already came masked). The name of each P is the `conversa_id` (the HMAC); one that is not an HMAC,
    or is not complete, stays out.

    3e-r1 (orchestrator decision C): a result consolidated with `sem_segunda` is for measurement only and never loads;
    exportar refuses it entirely, and nothing goes to the tables or the dashboard."""
    rows = []
    for P in mp.p_folders(output):
        try:
            rows += mj.rows_from_folder(P, person_id, judged_at)
        except mj.NoSecondReading:
            raise SystemExit(NO_SECOND_READING_NO_LOAD) from None
    errors = contrato.validate_consolidated(rows)
    if errors:
        raise SystemExit(f"o consolidado não passou no contrato ({len(errors)} erro(s)); nada foi gravado")
    return rows


def reports(consolidated: Path, folder: Path) -> int:
    """One 1c report per consolidated conversation, numbered in file order (the name does not carry the HMAC).
    `relatorio.gravar` refuses a folder inside git."""
    rows = contrato.read_jsonl(consolidated)
    behaviors = catalogo.load()
    ids = list(dict.fromkeys(l["conversation_id"] for l in rows if l["type"] == "conversa"))
    for n, cid in enumerate(ids, 1):
        text = relatorio.conversation_report([l for l in rows if l["conversation_id"] == cid], behaviors, n)
        relatorio.write(text, folder / f"conversa-{n:02d}.md")
    return len(ids)


def score_on_screen(outputs: list[Path], usage: Path | None, map_file: Path | None, result: Path | None,
                    left_out_for_cost: list[str] | None = None) -> int:
    """The `medidor_pessoas.score` scoreboard and the M1 recommendation. On screen, only behavior names and numbers
    (and the ids of the answer key cases cut for cost, which are fictitious)."""
    if not outputs:
        raise SystemExit("measure --score: dê ao menos uma --output")
    roots = {p.name: p for p in outputs}
    rows = contrato.read_jsonl(usage) if usage else None
    names = jp._read_json(map_file) if map_file else None
    r = mp.score(roots, mp.read_answer_key(), consumption_lines=rows, name_map=names, left_out_for_cost=left_out_for_cost)
    print(f"casos: {r['cases']} (prova: {r['holdout_cases']}); rodadas: {r['runs']}; marca: {r['mark']}")
    if r["left_out_for_cost"]:
        print(f"fora da rodada por custo: {', '.join(r['left_out_for_cost'])}")
    for key, t in r["by_behavior"].items():
        p = r["by_behavior_holdout"].get(key) or {"hits": 0, "cases": 0}
        mark = f"; medido provisório ({r['mark']}, gabarito não validado)" if key in r["provisional_measured"] \
            else ""
        print(f"{key}: {t['hits']}/{t['cases']} (prova {p['hits']}/{p['cases']}; false errado "
              f"{t['wrong_false']}, ato certo {t['right_act']}, sem resultado {t['no_result']}){mark}")
    rec = r["prefilter_recall"]
    print(f"recall do pré-filtro: {rec.get('with_trigger', 0)}/{rec.get('cases', 0)}")
    for key, g in r["spend"].items():
        print(f"gasto {key}: {g['agents']} agentes, custo {g['cost']}, espera média {g['mean_wait']} s")
    if set(mp.CONFIGS) <= set(roots):
        r["recommendation"] = mp.recommend(r)
        judges = r["recommendation"]["judges"]
        print(f"recomendação (o dono do produto escolhe): {'nenhuma' if judges is None else f'{judges} juiz(es)'}; "
              f"{r['recommendation']['reason']}")
    if result:
        result.parent.mkdir(parents=True, exist_ok=True)
        result.write_bytes((json.dumps(r, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    return 0


# ------------------------------------------------------------------------------------------------ the command line

def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="A fase 1 do módulo de pessoas (só contagens na tela)")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--conversations", type=Path, required=True, help="a pasta das conversas mascaradas")
    p.add_argument("--output", type=Path, required=True, help="a pasta da configuração (uma P por conversa)")
    p.add_argument("--judges", type=int, choices=jp.JUDGES, required=True)
    c = sub.add_parser("consolidate")
    c.add_argument("--output", type=Path, required=True)
    c.add_argument("--close", action="store_true")
    c.add_argument("--no-second-reading", metavar="MOTIVO",
                   help="consolida sem pedir a segunda leitura; os escolhidos ficam com confirmada falso e o motivo")
    e = sub.add_parser("export")
    e.add_argument("--output", type=Path, required=True)
    e.add_argument("--salt", type=Path, required=True)
    e.add_argument("--person", type=Path, required=True, help="um arquivo com o identificador da pessoa (uma linha)")
    e.add_argument("--path", type=Path, required=True, help="onde gravar o person-consolidated/1")
    e.add_argument("--judged-at")
    r = sub.add_parser("report")
    r.add_argument("--consolidated", type=Path, required=True)
    r.add_argument("--folder", type=Path, required=True, help="onde gravar um relatório por conversa (fora de git)")
    m = sub.add_parser("measure")
    m.add_argument("--estimate", action="store_true", help="só o previsto, antes de rodar (M4)")
    m.add_argument("--first-only", action="store_true", help="com --estimate, a rodada sem a segunda leitura")
    m.add_argument("--agent-type", choices=sorted(mp.FIXED_BY_TYPE), default=mp.DEFAULT_TYPE,
                   help="com --estimate, o tipo de agente que vai rodar (o custo fixo de cada um)")
    m.add_argument("--product-per-agent", type=int,
                   help="com --estimate, o modo calibrado: o produto medido por agente numa rodada anterior")
    m.add_argument("--output", type=Path, action="append", default=[], help="uma pasta de configuração (repetível)")
    m.add_argument("--subagents", type=Path, help="a pasta subagents/ da sessão que rodou os juízes")
    m.add_argument("--prices", type=Path, help="a tabela de preços (JSON com date e per_million)")
    m.add_argument("--usage", type=Path, help="onde gravar o consumo, uma linha por agente (com --score, lê)")
    m.add_argument("--score", action="store_true",
                   help="o placar contra o gabarito pessoas-v1 nas --output (o nome da pasta é a configuração)")
    m.add_argument("--map-file", type=Path, help="com --score, o mapa dos nomes neutros (o do comando answer-key)")
    m.add_argument("--left-out-for-cost", help="com --score, os casos da prova cortados por custo (ids, por vírgula)")
    g = sub.add_parser("answer-key", help="as conversas do pessoas-v1 com nomes neutros, para a rodada (D1)")
    g.add_argument("--conversations", type=Path, required=True)
    g.add_argument("--run-salt", type=Path, required=True)
    g.add_argument("--map-file", type=Path, required=True, help="o mapa {nome: caso}, fora de git")
    m.add_argument("--result", type=Path, help="com --score, onde gravar o placar inteiro (JSON)")
    s = sub.add_parser("select")
    s.add_argument("--root", type=Path, help="a pasta das transcrições do Code (uma subpasta por projeto)")
    s.add_argument("--from-folder", type=Path, action="append", default=[], help="uma pasta de `.jsonl` a mais")
    s.add_argument("--exclude-folder", type=Path, action="append", default=[],
                   help="as sessões cujos `.jsonl` estão nesta pasta ficam fora da --root (pelo nome)")
    s.add_argument("--output", type=Path, required=True)
    s.add_argument("--forbidden", type=Path, required=True)
    s.add_argument("--salt", type=Path, required=True)
    a = ap.parse_args(argv)
    if a.command == "select":
        if not a.root and not a.from_folder:
            raise SystemExit("dê a --root ou uma --from-folder")
        numbers: list = []
        stops: list = []
        count = select(a.root, a.output, read_forbidden(a.forbidden), read_salt(a.salt), a.exclude_folder,
                           a.from_folder, numbers, stops)
        for reason in sorted(count):
            print(f"{reason}: {count[reason]}")
        for i, n in enumerate(numbers, 1):  # R5-2: numbers only, without the conversation name
            print(f"conversa {i}: [pessoa-N] {n['pessoa_n']} ({n['pessoa_n_distintos']} distintos); "
                  f"nomes da lista achados {n['nomes_da_lista']}")
        for i, p in enumerate(stops, 1):  # decision (c): counts only, with no value, position or conversation name
            parts = [f"{category} " + ", ".join(f"{g} {n}" for g, n in groups.items() if n)
                      for category, groups in p["por_categoria"].items() if any(groups.values())]
            print(f"parada {i}: {'; '.join(parts) or 'nenhuma categoria sozinha'}; no dossiê enxuto {p['no_enxuto']}")
        return 1 if count["parada_pela_conferencia"] else 0
    if a.command in ("prepare", "consolidate"):
        count = prepare_all(a.conversations, a.output, a.judges) if a.command == "prepare" else \
            consolidate_all(a.output, a.close, a.no_second_reading)
        for k in sorted(count):
            print(f"{k}: {count[k]}")
        return 0
    if a.command == "export":
        identity = Path(a.person).read_bytes().decode("utf-8").strip()
        rows = export(a.output, contrato.person_id(identity, read_salt(a.salt)), a.judged_at or _now())
        contrato.write_jsonl(rows, a.path)
        print(f"conversas: {sum(l['type'] == 'conversa' for l in rows)}")
        print(f"ocorrencias: {sum(l['type'] == 'ocorrencia' for l in rows)}")
        return 0
    if a.command == "answer-key":
        print(f"casos: {neutral_answer_key(a.conversations, read_salt(a.run_salt), a.map_file)}")
        return 0
    if a.command == "report":
        print(f"relatorios: {reports(a.consolidated, a.folder)}")
        return 0
    if a.estimate:
        r = mp.estimate(a.output, HERE / "juiz-pessoas.md", a.first_only, a.agent_type, a.product_per_agent)
        print(f"subagentes, {'só a primeira leitura' if a.first_only else 'no pior caso'}: {r['subagents']}")
        print(f"tokens da rodada: {r['tokens']} (teto {mp.TOKEN_CAP})")
        print(f"tokens em 3 rodadas: {r['tokens_3_runs']}")
        print("teto: passou, não rode" if r["over_cap"] else "teto: ok")
        return 2 if r["over_cap"] else 0
    if a.score:
        return score_on_screen(a.output, a.usage, a.map_file, a.result,
                               [c for c in (a.left_out_for_cost or "").split(",") if c])
    if not (a.subagents and a.prices and a.usage):
        raise SystemExit("medir: --subagents, --prices e --usage (ou --estimate com --output)")
    prices = json.loads(a.prices.read_bytes().decode("utf-8"))
    rows = mp.consumption(a.subagents, prices)
    contrato.write_jsonl(rows, a.usage)
    print(f"agentes: {len(rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
