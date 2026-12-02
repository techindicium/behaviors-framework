"""The continuous human audit of the judge: every month, an authorized person re-judges a blind sample of the judge's
verdicts, and the agreement between the person and the judge goes to the `judge_audit` table.

```
<restricted>/audit/<YYYY-MM>/sample.json    the month's blind sample, written once by the job
<restricted>/audit/<YYYY-MM>/answers.json   the person's answers: {"<item>": "practiced" | "missed" | "na"}
<restricted>/audit/<YYYY-MM>/key.json       the job's own check of each item (never handed to the auditor)
```

**The sample.** Built once per month, after the month ended and its `month_freeze_days` passed (the judgments of the
month have arrived), from the `person_behavior_observation` rows of the month that still have their excerpt. It is
deterministic and uses no clock and no random generator: the order of the rows is a hash of the month and of the row's
key (`item_id`), never the salt. It is stratified by behavior and by the judge's verdict: the same share for every
behavior, and inside each behavior one verdict in turn, the lowest hash first, until `audit_sample_size` items (how
many items a behavior gets does not tell its verdicts). Each item carries only its opaque id, the behavior, its title
and definition from the catalog, and the masked excerpt; never the judge's verdict, its reason, the person, the team,
the day or the conversation. The items are in hash order, so the position does not reveal the stratum. Next to the
sample, `key.json` keeps a hash of each item's verdict at the draw; it is never handed to the auditor. Once written, the
sample does not change between loads, except that an item whose row left the tables (deletion) or whose verdict changed
under the same key (re-judgment) leaves the file and its id goes to `removed`, so that its excerpt does not outlast
the row and an answer is never compared with a verdict the auditor did not audit.

**The answers.** The answers file is checked whole on each load: an item that is not in the sample, or a value outside
`practiced`, `missed`, `na`, refuses the file with a fixed message that names only the month folder, and the table is
not written in that load. An answer to an item in `removed` is ignored. Not every item needs an answer.

**The table.** One row per month and behavior with at least one answered item still in the tables: the items audited,
the agreements, the agreement in percentage points, and each kind of disagreement. With fewer items than the minimum
group (`min_group_size`), the percentage is null (`suppression_reason` = `few_items`). It has no person. Every number
is counted here, from the closed verdicts of the table and the closed values of the answers file; no text is read for
a number.

**Privacy.** The audit only runs with `individual_texts` on: with it off, the sample files are deleted (they carry
excerpts), the table is emptied and the job reports a fixed warning. A month folder goes with the texts' retention
(`retention.texts_days`, counted from the month's last day), and with it the month's row.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from pathlib import Path

import restricted_layout as layout

FORMAT = "judge-audit-sample/1"
SAMPLE = "sample.json"
ANSWERS = "answers.json"
KEY = "key.json"  # item → `fingerprint`; stays in the restricted storage, never handed to the auditor
VERDICTS = ("practiced", "missed", "na")
DEFAULT_SIZE = 50
FEW_ITEMS = "few_items"
# (judge, person) → the column of the disagreement
DISAGREEMENT = {(j, h): f"judge_{j}_human_{h}" for j in VERDICTS for h in VERDICTS if j != h}
_MONTH = re.compile(r"\d{4}-(?:0[1-9]|1[0-2])")

REFUSED = ("the audit answers file of {months} was refused: each key must be an item of that month's sample and each "
           "value practiced, missed or na; nothing of the audit was written")
INVALID_JSON = ("the audit answers file of {months} was refused: it is not a JSON object of item to answer; nothing of "
                "the audit was written")
TEXTS_OFF = ("the audit is off because individual_texts is off: the sample needs the excerpts; the sample files were "
             "deleted and the agreement table emptied")


def check_size(n) -> int:
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise ValueError("audit_sample_size: an integer from 0 up (0 turns the audit off)")
    return n


def month_end(month: str) -> dt.date:
    """`YYYY-MM` → the month's last day."""
    y, m = int(month[:4]), int(month[5:7])
    return dt.date(y + m // 12, m % 12 + 1, 1) - dt.timedelta(days=1)


def item_id(month: str, row: dict) -> str:
    """The opaque id of an observation in the month's sample: a hash of the month and of the row's key. It is also the
    order of the draw. It does not use the salt."""
    key = "|".join(("judge-audit", month, str(row["conversation_id"]), str(row["behavior"]), str(row["n"])))
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def _rows_of_month(observations: list[dict], month: str) -> list[dict]:
    return [o for o in observations if str(o.get("day") or "")[:7] == month]


def _hash(*parts) -> str:
    return hashlib.sha256("|".join(("judge-audit",) + parts).encode("utf-8")).hexdigest()


def _interleave(queues: list[list]) -> list:
    """One from each queue in turn, until all are empty."""
    out, depth = [], 0
    while any(depth < len(q) for q in queues):
        out += [q[depth] for q in queues if depth < len(q)]
        depth += 1
    return out


def draw(observations: list[dict], month: str, size: int) -> list[dict]:
    """The rows of the month's sample: those with an excerpt and a known verdict. The same share for every behavior
    (one behavior in turn), so how many items a behavior gets does not tell how many verdicts it has; inside each
    behavior, one verdict in turn, the lowest `item_id` first. The turns of the behaviors and of the verdicts follow a
    hash of the month and of their names, never the alphabet, so a cut last round favors no verdict."""
    by_behavior: dict[str, dict[str, list]] = {}
    for o in _rows_of_month(observations, month):
        if o.get("verdict") in VERDICTS and isinstance(o.get("evidence"), str) and o["evidence"].strip():
            by_behavior.setdefault(o["behavior"], {}).setdefault(o["verdict"], []).append((item_id(month, o), o))
    lanes = []
    for b in sorted(by_behavior, key=lambda b: _hash(month, b)):
        verdicts = by_behavior[b]
        lanes.append(_interleave([sorted(verdicts[v], key=lambda x: x[0])
                                  for v in sorted(verdicts, key=lambda v: _hash(month, b, v))]))
    chosen = _interleave(lanes)[:size]
    return [o for _, o in sorted(chosen, key=lambda x: x[0])]


def fingerprint(month: str, row: dict) -> str:
    """What the item was judged at the draw, as a hash kept apart from the sample (`KEY`): a re-judgment that changes the
    verdict under the same key takes the item out. Never in the file the auditor receives."""
    return _hash("key", month, item_id(month, row), str(row["verdict"]))[:16]


def sample_items(rows: list[dict], month: str, catalog: list[dict], language: str) -> list[dict]:
    """The items of the sample file: the id, the behavior, its title and definition, the excerpt. Nothing else."""
    by_name = {b["name"]: b for b in catalog}
    items = []
    for o in rows:
        b = by_name.get(o["behavior"], {})
        items.append({"item": item_id(month, o), "behavior": o["behavior"],
                      "title": b.get(f"title_{language}") or b.get("title_pt"),
                      "definition": b.get("description"), "excerpt": o["evidence"]})
    return items


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8"))


def _no_repeats(pairs):
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("repeated key")
    return dict(pairs)


def _read_json(path: Path):
    """UTF-8, with or without the mark some editors put at the start; a repeated key is invalid JSON here."""
    return json.loads(path.read_bytes().decode("utf-8-sig"), object_pairs_hook=_no_repeats)


def base(restricted) -> Path:
    return Path(restricted) / layout.AUDIT


def month_folders(restricted) -> list[Path]:
    b = base(restricted)
    return sorted(p for p in b.iterdir() if p.is_dir() and _MONTH.fullmatch(p.name)) if b.is_dir() else []


def months_due(observations: list[dict], today: str, freeze_days: int, texts_days: int) -> list[str]:
    """The months with observations whose sample is due: the month ended and its `freeze_days` passed, and its texts
    have not expired yet."""
    t = dt.date.fromisoformat(today)
    months = sorted({str(o.get("day") or "")[:7] for o in observations if _MONTH.fullmatch(str(o.get("day") or "")[:7])})
    return [m for m in months if freeze_days < (t - month_end(m)).days <= texts_days]


def build_samples(restricted, observations: list[dict], catalog: list[dict], today: str, size: int,
                  freeze_days: int, texts_days: int, language: str) -> list[str]:
    """Writes the sample of each due month that has none yet and has at least one item. Returns the months written."""
    written = []
    for month in months_due(observations, today, freeze_days, texts_days):
        path = base(restricted) / month / SAMPLE
        if path.exists():
            continue
        rows = draw(observations, month, size)
        if not rows:
            continue
        _write_json(base(restricted) / month / KEY, {item_id(month, o): fingerprint(month, o) for o in rows})
        _write_json(path, {"format": FORMAT, "month": month_end(month).isoformat(), "language": language,
                           "items": sample_items(rows, month, catalog, language), "removed": []})
        written.append(month)
    return written


def prune(restricted, observations: list[dict]) -> int:
    """Keeps each sample in step with the tables: an item whose row left them (deletion) or whose verdict changed under
    the same key (re-judgment, checked against `KEY`) leaves the file and its id goes to `removed`; an item whose row
    lost its excerpt (the texts' retention) loses it too. Returns how many items changed."""
    n = 0
    for folder in month_folders(restricted):
        path = folder / SAMPLE
        if not path.is_file():
            continue
        sample = _read_json(path)
        key = _read_json(folder / KEY) if (folder / KEY).is_file() else {}
        has_text = {item_id(folder.name, o): isinstance(o.get("evidence"), str) and bool(o["evidence"].strip())
                    for o in _rows_of_month(observations, folder.name)
                    if key.get(item_id(folder.name, o)) == fingerprint(folder.name, o)}
        gone = [i for i in sample["items"] if i["item"] not in has_text]
        faded = [i for i in sample["items"] if i["item"] in has_text and not has_text[i["item"]]
                 and i.get("excerpt") is not None]
        if gone or faded:
            for i in faded:
                i["excerpt"] = None
            sample["items"] = [i for i in sample["items"] if i["item"] in has_text]
            sample["removed"] = sorted(set(sample.get("removed", [])) | {i["item"] for i in gone})
            _write_json(path, sample)
            n += len(gone) + len(faded)
    return n


def read_answers(folder: Path) -> dict[str, str] | None:
    """The month's valid answers, or None without an answers file. Raises `AnswersRefused` (the month's name only)."""
    path = folder / ANSWERS
    if not path.is_file() or not (folder / SAMPLE).is_file():  # without the sample, nothing to compare
        return None
    try:
        answers = _read_json(path)
    except ValueError:
        raise AnswersRefused(INVALID_JSON, folder.name) from None
    if not isinstance(answers, dict):
        raise AnswersRefused(INVALID_JSON, folder.name)
    sample = _read_json(folder / SAMPLE)
    items = {i["item"] for i in sample["items"]}
    removed = set(sample.get("removed", []))
    for k, v in answers.items():
        if k not in items | removed or not isinstance(v, str) or v not in VERDICTS:
            raise AnswersRefused(REFUSED, folder.name)
    return {k: v for k, v in answers.items() if k in items}


class AnswersRefused(Exception):
    def __init__(self, template: str, month: str):
        super().__init__(template.format(months=month))
        self.template, self.month = template, month


def rows(restricted, observations: list[dict], k: int, written_at: str) -> list[dict]:
    """The `judge_audit` rows: one per month and behavior with an answered item still in the tables. Raises
    `AnswersRefused` when any month's answers file is invalid (with all the refused months in the message)."""
    out, refused = [], []
    for folder in month_folders(restricted):
        try:
            answers = read_answers(folder)
        except AnswersRefused as e:
            refused.append(e)
            continue
        if not answers:
            continue
        verdict = {item_id(folder.name, o): (o["behavior"], o["verdict"])
                   for o in _rows_of_month(observations, folder.name) if o.get("verdict") in VERDICTS}
        cells: dict[str, dict] = {}
        for item, human in sorted(answers.items()):
            if item not in verdict:
                continue
            behavior, judge = verdict[item]
            c = cells.setdefault(behavior, {"items_audited": 0, "agreements": 0,
                                            **{col: 0 for col in DISAGREEMENT.values()}})
            c["items_audited"] += 1
            if judge == human:
                c["agreements"] += 1
            else:
                c[DISAGREEMENT[(judge, human)]] += 1
        for behavior, c in sorted(cells.items()):
            few = c["items_audited"] < k
            out.append({"month": month_end(folder.name).isoformat(), "behavior": behavior, **c,
                        "agreement_pct": None if few else (200 * c["agreements"] + c["items_audited"])
                        // (2 * c["items_audited"]),
                        "suppression_reason": FEW_ITEMS if few else None, "written_at": written_at})
    if refused:
        months = ", ".join(e.month for e in refused)
        raise AnswersRefused(refused[0].template, months)
    return out


def expire(restricted, today: str, texts_days: int) -> int:
    """Deletes the month folders whose last day is more than `texts_days` days before `today`."""
    import shutil
    t, n = dt.date.fromisoformat(today), 0
    for folder in month_folders(restricted):
        if (t - month_end(folder.name)).days > texts_days:
            shutil.rmtree(folder)
            n += 1
    return n


def drop_samples(restricted) -> int:
    """`individual_texts` off: the sample files (which carry excerpts) are deleted; the answers stay."""
    n = 0
    for folder in month_folders(restricted):
        if (folder / SAMPLE).is_file():
            (folder / SAMPLE).unlink()
            n += 1
    return n
