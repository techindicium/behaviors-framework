"""The model call of the people module (M26, front 3b; phase 4 of the repository). Agnostic: the model service only
appears in `adapters/model_<provider>.py`, one file per provider.

- **`Model.call(system, prompt, schema=None)`** returns {text, model, input_tokens, output_tokens,
  cache_read_tokens, cache_write_5m_tokens, cache_write_1h_tokens}. The transport is injected: an object with
  `send(credential, system, prompt[, schema])` that returns that dictionary (the provider's adapter, or the tests'
  double). The `schema` (the output's JSON Schema) only goes to the transport when it comes; the adapter that knows
  how to ask for structured output uses it, and the program checks the response either way. When the source does not
  split the written cache by duration, everything goes in the 5-minute one (D106);
- **the credential** comes from an environment variable, read on every call, never from a file or from the
  configuration. Without it, the failure has a fixed text. No error message carries the credential, the service's
  message or the request: only the exception type;
- **the configuration** (`check_config` and `connect`): `mode` (`session`, the default, or `api`), `provider` (the
  adapter's name), `credential_variable`, `judges` and `judge_token_budget`; the rest (`model`, `endpoint`,
  `max_tokens`, ...) goes to the adapter, which checks its own. In `session` mode, `connect` returns None: the session
  judges, by hand;
- **`judge_dossiers(dossier_lines, model, validate, budget, system)`**: one call per line of 1d's `dossiers.txt`
  (`<dimension>\\t<dossier path>`). With a validation error (the injected function), at most one more call, with
  the errors in the request (ceiling of two rounds). The budget is in tokens (all types added up) and is a ceiling: a
  call only goes when its estimate fits in what is left (`TokenBudget`, `estimate_tokens`); when the next call does
  not fit, it stops without error, and the summary says how many dossiers were left out. Usage goes out by
  dimension × model, without the person (D97), for the run's cost;
- **the output texts** (the configuration messages, the judge's language line) live in `texts/<language>.json`
  (`texts`); a language that lacks the text falls back to Portuguese.
"""

from __future__ import annotations

import importlib
import json
import math
import os
import re
import threading
from pathlib import Path

import texts as texts_mod  # noqa: E402

DEFAULT_LANGUAGE = texts_mod.DEFAULT
LANGUAGES = texts_mod.LANGUAGES


def text(key: str, language: str = DEFAULT_LANGUAGE) -> str:
    """The key's text in the language; without it (a language without a file, or without the key), the Portuguese one (`texts.py`)."""
    return texts_mod.text(key, language)


CREDENTIAL_VARIABLE = "BEHAVIORS_MODEL_CREDENTIAL"
TOKENS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_5m_tokens", "cache_write_1h_tokens")
ROUNDS = 2
NO_CREDENTIAL = text("model.no_credential")
SECOND_ROUND_NOTE = ("The previous answer did not pass the format check. Answer again, in full, fixing these "
                     "points:")

MODES = ("session", "api")
DEFAULT_MODE = "session"
JUDGES = (1, 4)
# the keys the core reads; the others go to the provider's adapter
# (phase 7 critique: `discovery_token_budget` lives here too, next to the judge's, to reach the job through the
# model file; it holds for the whole discovery load, and the one in the job's top-level configuration, when present, wins)
# `concurrency`: how many model calls run at the same time (conversations in the judge, requests in discovery). The
# work goes in batches of this size, in order, and the results are applied in order. The budget is one ceiling shared
# by the calls of all threads (`TokenBudget`): each call reserves its estimate before it goes. With 1 (the default), it
# is the sequential run
CORE_KEYS = ("mode", "provider", "credential_variable", "judges", "judge_token_budget", "discovery_token_budget",
             "concurrency")
DEFAULT_CONFIG = {"mode": DEFAULT_MODE, "provider": None, "credential_variable": CREDENTIAL_VARIABLE, "judges": 1,
                  "judge_token_budget": None, "discovery_token_budget": None, "concurrency": 1}
MAX_CONCURRENCY = 64
_PROVIDER = re.compile(r"[a-z][a-z0-9_]{0,31}")
_VARIABLE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
# phase 7 critique: the names the model credential cannot take (written over during the load, and erased
# afterwards): the system's and Python's. Each platform's job entry point also refuses its own and those that already
# exist in the environment (`is_free_name`)
RESERVED = frozenset({"PATH", "HOME", "USER", "SHELL", "PWD", "TMP", "TEMP", "TMPDIR", "LANG", "TZ", "PYTHONPATH",
                        "PYTHONHOME", "PYTHONSTARTUP", "PYTHONSAFEPATH"})
_RESERVED_PREFIXES = ("LC_", "PYTHON")


class ModelMissingCredential(Exception):
    """The credential variable is missing: nothing works without it, and the run stops."""


class ModelFailed(Exception):
    """A call failed. The message only has the transport's exception type. When the service responded and charged (the
    response cut at the token limit, or refused), `usage` carries the already normalized usage (the model and the tokens,
    no text) and `reason` says which of the two (`NO_END_REASONS`): the failure that repeats on every call (phase 7 critique)."""

    def __init__(self, message: str, usage: dict | None = None, reason: str | None = None):
        super().__init__(message)
        self.usage, self.reason = usage, reason


# the response the service charged for and that is of no use, and that comes back the same on every call: cut at the
# token limit, or refused by the model (or by the service's filter). The adapter raises it with `usage` and `reason` (one of these)
NO_END_REASONS = ("truncated", "refused")


def _usage_of_failure(e: Exception) -> tuple[dict | None, str | None]:
    """(normalized usage, reason) that the adapter put in the exception; (None, None) when there is none, or it is not in the format."""
    usage, reason = getattr(e, "usage", None), getattr(e, "reason", None)
    if reason not in NO_END_REASONS:
        reason = None
    if not isinstance(usage, dict):
        return None, reason
    try:
        n = normalize({**usage, "text": ""})
    except ModelFailed:
        return None, reason
    n.pop("text")  # only the model and the tokens: the response is of no use and does not go on
    return n, reason


class Model:
    def __init__(self, transport, variable: str = CREDENTIAL_VARIABLE):
        self.transport, self.variable = transport, variable

    @property
    def max_output(self) -> int | None:
        """The output cap of each call, as the provider's adapter declares it (`max_tokens`); None without one."""
        m = getattr(self.transport, "max_tokens", None)
        return m if isinstance(m, int) and not isinstance(m, bool) and m > 0 else None

    def call(self, system: str, prompt: str, schema: dict | None = None) -> dict:
        credential = os.environ.get(self.variable)
        if not credential:
            raise ModelMissingCredential(NO_CREDENTIAL)
        try:
            if schema is None:
                r = self.transport.send(credential, system, prompt)
            else:
                r = self.transport.send(credential, system, prompt, schema)
        except Exception as e:
            usage, reason = _usage_of_failure(e)
            raise ModelFailed(f"the model call failed ({type(e).__name__})", usage, reason) from None
        finally:
            credential = None
        return normalize(r)


# ------------------------------------------------------------------------------------------------ the configuration

def is_reserved(name: str, others=()) -> bool:
    """The name is one of `RESERVED` (or starts with a reserved prefix), or one of the `others` the caller adds."""
    return name in RESERVED or name in set(others) or name.startswith(_RESERVED_PREFIXES)


def is_free_name(name: str, others=(), prefixes=(), environ=None) -> bool:
    """The name works for the credential at the job's entry point: it is not reserved (the core's, `others` and the
    platform's `prefixes`) and does not already exist in `environ` (`os.environ`, by default)."""
    environ = os.environ if environ is None else environ
    return not (is_reserved(name, others) or name.startswith(tuple(prefixes)) or name in environ)


def check_config(config) -> dict:
    """The model configuration with the defaults. Error with a fixed text (from `texts/`), never with the value."""
    if config is None:
        config = {}
    if not isinstance(config, dict):
        raise ValueError(text("model.config.not_an_object"))
    c = {**DEFAULT_CONFIG, **config}
    if c["mode"] not in MODES:
        raise ValueError(text("model.config.mode"))
    if c["mode"] == "api" or c["provider"] is not None:
        if not isinstance(c["provider"], str) or not _PROVIDER.fullmatch(c["provider"]):
            raise ValueError(text("model.config.provider"))
    if not isinstance(c["credential_variable"], str) or not _VARIABLE.fullmatch(c["credential_variable"]):
        raise ValueError(text("model.config.credential_variable"))
    if is_reserved(c["credential_variable"]):
        raise ValueError(text("model.config.reserved_variable"))
    if c["judges"] not in JUDGES or isinstance(c["judges"], bool):
        raise ValueError(text("model.config.judges"))
    o = c["judge_token_budget"]
    if o is not None and (isinstance(o, bool) or not isinstance(o, int) or o < 1):
        raise ValueError(text("model.config.budget"))
    o = c["discovery_token_budget"]
    if o is not None and (isinstance(o, bool) or not isinstance(o, int) or o < 1):
        raise ValueError(text("model.config.discovery_budget"))
    o = c["concurrency"]
    if isinstance(o, bool) or not isinstance(o, int) or not 1 <= o <= MAX_CONCURRENCY:
        raise ValueError(text("model.config.concurrency"))
    return c


def batches(items: list, size: int):
    """The items in consecutive batches of `size`, in order."""
    for i in range(0, len(items), max(int(size), 1)):
        yield items[i:i + size]


def run_batch(work, batch: list, concurrency: int) -> list:
    """`work(item)` for each item of the batch, at most `concurrency` at the same time; the results in the batch's
    order, each `(True, value)` or `(False, exception)`. With 1, no thread: the sequential run."""
    def safe(item):
        try:
            return True, work(item)
        except Exception as e:  # the caller decides what each failure means, in order
            return False, e
    if concurrency <= 1 or len(batch) <= 1:
        return [safe(item) for item in batch]
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=min(concurrency, len(batch))) as pool:
        return list(pool.map(safe, batch))


class SharedUsage(list):
    """The usage list of one piece of work that also copies each entry, as it arrives, to the run's shared list (under
    a lock): the spending is not lost if the load stops, and each piece of work keeps its own to count."""

    def __init__(self, shared: list, lock):
        super().__init__()
        self._shared, self._lock = shared, lock

    def extend(self, items) -> None:
        items = list(items)
        super().extend(items)
        with self._lock:
            self._shared.extend(items)

    def append(self, item) -> None:
        self.extend([item])


# ------------------------------------------------------------------------------------------------ the budget

# the token budget is a ceiling: before each call, its estimate is reserved, and the call only goes if what was already
# spent, plus what the calls in flight reserved, plus this estimate, fits in the budget. When the call comes back, the
# reservation goes and the real usage (also that of a failure the service charged) is debited. The estimate is the
# request's characters (system, request and output schema) divided by `CHARS_PER_TOKEN`, rounded up, plus the output
# cap the provider's adapter declares (`max_tokens`). Two characters per token is about half the usual for text, code
# and JSON in English and Portuguese, so the estimate is above the real count; the ceiling only gives way when a
# call's real usage goes past its estimate (text with more than one token every two characters, such as emoji or
# Asian scripts, or an adapter without an output cap), and then by at most that difference, once per call in flight
CHARS_PER_TOKEN = 2


def estimate_tokens(system: str | None, prompt: str | None, schema: dict | None = None,
                    max_output: int | None = None) -> int:
    """The tokens a call may spend, on the safe side: the request's characters (system, request and output schema)
    divided by `CHARS_PER_TOKEN`, rounded up, plus the output cap (`max_output`), when there is one."""
    chars = len(system or "") + len(prompt or "")
    if schema is not None:
        chars += len(json.dumps(schema, ensure_ascii=False, sort_keys=True))
    return math.ceil(chars / CHARS_PER_TOKEN) + (max_output or 0)


class TokenBudget:
    """The token ceiling of a run, shared by its threads. `limit` None: no ceiling (every reservation passes).

    `reserve(estimate)` passes when spent + reserved + estimate fits in `limit`. When only the reservations of the
    calls in flight are in the way, it waits for them to come back (they free room or spend it), and it refuses when
    what was spent already leaves no room for the estimate. `settle(estimate, charged)` swaps the reservation for the
    real usage. A waiting thread holds no reservation, and every reservation is settled when its call returns, so the
    wait always ends."""

    def __init__(self, limit: int | None):
        if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 0):
            raise ValueError("budget: an integer of tokens, from 0 up, or null")
        self.limit, self.spent, self.reserved = limit, 0, 0
        self._cond = threading.Condition()

    def reserve(self, estimate: int) -> bool:
        with self._cond:
            if self.limit is None:
                self.reserved += estimate
                return True
            while True:
                if self.spent + estimate > self.limit:
                    return False
                if self.spent + self.reserved + estimate <= self.limit:
                    self.reserved += estimate
                    return True
                self._cond.wait()

    def settle(self, estimate: int, charged: int) -> None:
        with self._cond:
            self.reserved -= estimate
            self.spent += charged
            self._cond.notify_all()

    def account(self) -> "BudgetAccount":
        return BudgetAccount(self)


class BudgetAccount:
    """One piece of work's view of a run's `TokenBudget` (a conversation, a request), used by one thread at a time.
    `spent` is the piece's own spending; `alone_too_big` turns on when a call was refused and the piece's own spending
    plus that call's estimate passes the whole budget: the piece does not fit in it even with nothing else spent."""

    def __init__(self, budget: TokenBudget):
        self.budget, self.spent, self.alone_too_big = budget, 0, False

    def reserve(self, estimate: int) -> bool:
        if self.budget.reserve(estimate):
            return True
        if self.budget.limit is not None and self.spent + estimate > self.budget.limit:
            self.alone_too_big = True
        return False

    def settle(self, estimate: int, charged: int) -> None:
        self.spent += charged
        self.budget.settle(estimate, charged)


def as_account(budget) -> BudgetAccount:
    """The account a call is made through: of the run's `TokenBudget`, or a new one for an integer (or None, no
    ceiling). An account passes through as it is."""
    if isinstance(budget, BudgetAccount):
        return budget
    if isinstance(budget, TokenBudget):
        return budget.account()
    return TokenBudget(budget).account()


def load_adapter(provider: str, config: dict, **k):
    """The `adapters/model_<provider>.py` adapter, with the part of the configuration that is its own."""
    if not isinstance(provider, str) or not _PROVIDER.fullmatch(provider):
        raise ValueError(text("model.config.provider"))
    try:
        module = importlib.import_module(f"adapters.model_{provider}")
    except ImportError:
        raise ValueError(text("model.config.provider_without_adapter")) from None
    return module.Adapter({k2: v for k2, v in config.items() if k2 not in CORE_KEYS}, **k)


def connect(config, **k) -> Model | None:
    """The `Model` of `api` mode, with the provider's adapter; None in `session` mode. Nothing is called here."""
    c = check_config(config)
    if c["mode"] != "api":
        return None
    return Model(load_adapter(c["provider"], c, **k), c["credential_variable"])


# ------------------------------------------------------------------------------------------------ the response

def normalize(r) -> dict:
    """The transport's return in the fixed keys: text, model and the five tokens (integers from 0 up)."""
    if not isinstance(r, dict) or not isinstance(r.get("text"), str) or not isinstance(r.get("model"), str):
        raise ModelFailed("the model call failed (response out of format)")
    out = {"text": r["text"], "model": r["model"]}
    for t in TOKENS:
        if t in r:
            v = r[t]
        elif t == "cache_write_5m_tokens":  # no split by duration: everything in the 5-minute one
            v = r.get("cache_write_tokens")
        else:
            v = 0
        v = 0 if v is None else v
        if isinstance(v, bool) or not isinstance(v, int) or v < 0:
            raise ModelFailed("the model call failed (response out of format)")
        out[t] = v
    return out


def _spend(r: dict) -> int:
    return sum(r[t] for t in TOKENS)


def sum_usage(usages, stage: str) -> list[dict]:
    """The usage of several calls added up per model, in the cost `stage` (without dimension or person)."""
    totals: dict[str, dict] = {}
    for u in usages:
        s = totals.setdefault(u["model"], {"stage": stage, "model": u["model"], "calls": 0,
                                         **{t: 0 for t in TOKENS}})
        s["calls"] += int(u.get("calls") or 0)
        for t in TOKENS:
            s[t] += int(u.get(t) or 0)
    return [totals[m] for m in sorted(totals)]


def read_dossiers(text: str) -> tuple[list[tuple[str, str]], int]:
    """([(dimension, path)], lines out of format) from `dossiers.txt`. A blank line does not count."""
    good, bad = [], 0
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) == 2 and all(p.strip() for p in parts):
            good.append((parts[0].strip(), parts[1].strip()))
        else:
            bad += 1
    return good, bad


def _read(path: str) -> str:
    return Path(path).read_bytes().decode("utf-8")


def judge_dossiers(dossier_lines, model: Model, validate, budget, system: str,
                   read=_read, schema: dict | None = None) -> dict:
    """{judged: [{dimension, path, text, rounds}], summary, usage: [{dimension, model, the five tokens, calls}]}.
    `dossier_lines` is the text of `dossiers.txt` or the list of (dimension, path). `validate(text)` returns the list
    of errors (empty when it passes). `schema`, the output's JSON Schema, goes with each call. `budget`: an integer of
    tokens, None (no ceiling), the run's `TokenBudget` shared with other threads, or one piece's `BudgetAccount`. Each
    call reserves its estimate first (`estimate_tokens`, with the model's `max_output`) and does not go when it does not
    fit; a call that fails but was charged still counts."""
    if isinstance(dossier_lines, str):
        dossiers, malformed = read_dossiers(dossier_lines)
    else:
        dossiers, malformed = list(dossier_lines), 0
    account = as_account(budget)
    max_output = getattr(model, "max_output", None)
    max_output = max_output if isinstance(max_output, int) and not isinstance(max_output, bool) else None
    judged, usage = [], {}
    # `no_end`: the dossier whose call the service charged for and is of no use (cut or refused; `NO_END_REASONS`), which
    # comes back the same on every load: the caller marks it so as not to pay again (phase 7 critique). `failures` are the others
    summary = {"dossiers": len(dossiers), "malformed": malformed, "judged": 0, "second_round": 0,
               "rejected": 0, "failures": 0, "no_end": 0, "over_budget": 0, "tokens": 0}

    def add_usage(dimension: str, r: dict) -> None:
        summary["tokens"] += _spend(r)
        u = usage.setdefault((dimension, r["model"]), {"dimension": dimension, "model": r["model"],
                                                    "calls": 0, **{t: 0 for t in TOKENS}})
        u["calls"] += 1
        for t in TOKENS:
            u[t] += r[t]

    def call(round_prompt: str) -> dict | None:
        """The call, inside the budget: the estimate is reserved before it goes and swapped for the real usage when it
        comes back (also the usage of a failure the service charged). None when it does not fit: nothing is sent."""
        estimate = estimate_tokens(system, round_prompt, schema, max_output)
        if not account.reserve(estimate):
            return None
        charged = 0
        try:
            r = model.call(system, round_prompt, schema)
            charged = _spend(r)
            return r
        except ModelFailed as e:
            charged = _spend(e.usage) if e.usage is not None else 0
            raise
        finally:
            account.settle(estimate, charged)

    for i, (dimension, path) in enumerate(dossiers):
        prompt = read(path)
        text, rounds, errors = None, 0, []
        try:
            while rounds < ROUNDS:
                round_prompt = prompt if not errors else (
                    prompt + "\n\n" + SECOND_ROUND_NOTE + "\n" + "\n".join(f"- {e}" for e in errors))
                r = call(round_prompt)
                if r is None:  # the budget has no room for this call: it does not go
                    break
                rounds += 1
                add_usage(dimension, r)
                try:
                    errors = list(validate(r["text"]))
                except (TypeError, ValueError, KeyError, AttributeError, IndexError):
                    # phase 7 critique: the validator that trips over an unexpected type refuses the response (one more
                    # round, like the others) instead of bringing down the run and losing the usage already added up
                    errors = ["the answer is out of format: answer only the requested object, with the schema's types"]
                if not errors:
                    text = r["text"]
                    break
        except ModelFailed as e:
            if e.usage is not None:  # the service charged: the usage goes to the cost and is deducted from the budget
                add_usage(dimension, e.usage)
            summary["no_end" if e.reason else "failures"] += 1
            continue
        if text is not None:
            judged.append({"dimension": dimension, "path": path, "text": text, "rounds": rounds})
            summary["judged"] += 1
            summary["second_round"] += rounds > 1
        elif rounds == ROUNDS:
            summary["rejected"] += 1
        else:  # the budget had no room for the next call: this dossier and the ones after it are left out
            summary["over_budget"] += len(dossiers) - i
            break
    return {"judged": judged, "summary": summary,
            "usage": [usage[k] for k in sorted(usage)]}
