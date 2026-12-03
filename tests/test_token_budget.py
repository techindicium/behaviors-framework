"""The model token budget is a ceiling (`model.TokenBudget`), also with calls running at the same time.

- the estimate: the request's characters over `CHARS_PER_TOKEN`, rounded up, plus the adapter's output cap;
- a reservation passes only when what was spent, what is in flight and the estimate fit; one that only the calls in
  flight are in the way of waits for them, and one that what was spent leaves no room for is refused;
- `judge_dossiers` does not send the call that does not fit (the last call no longer passes the cap by its own size),
  and threads sharing one budget never pass it together;
- in the job, with `concurrency` above 1 and many conversations, the judge stays under `judge_token_budget`, the
  conversations left out count `over_budget` and come back on the next load, and the usage reaches the cost;
- `larger_than_budget` only when a conversation alone does not fit in the run's whole budget, also in parallel;
- the discovery stays under `discovery_token_budget` with requests in parallel and continues in the next load.
The stubs report a usage at or under the estimate, as a real call does. The assertions do not depend on the order in
which the threads run. Made-up data only, no network and no clock."""

from __future__ import annotations

import json
import math
import os
import random
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
import test_discovery as td  # the answers of discovery's blind agents
from test_job import FIVE_PEOPLE, Base, Roster, person, session
from test_job_discovery import Base as DiscoveryBase
from test_job_judge import API, MODEL, TOKEN, ENV_VAR, FullSource, judgment
from test_job_judge import Transport as FixedTransport

import model as model_mod  # noqa: E402
import model_judge  # noqa: E402
from adapters import model_anthropic  # noqa: E402

OUTPUT_CAP = 200


def one_token_estimate():
    """Each call's estimate becomes one token plus the output cap: the stub's output cap then sets the reservation."""
    return mock.patch.object(model_mod, "CHARS_PER_TOKEN", 10 ** 12)


class HonestTransport:
    """Answers like the judge double with a usage under the estimate, as a real call: the input at one token every
    four characters (the estimate counts one every two) and the output at the cap it declares. Calls run together
    finish out of order (a seeded wait); the tokens depend only on the request."""

    max_tokens = OUTPUT_CAP

    def __init__(self, seed: int = 0):
        self.random, self.lock, self.calls, self.at_once, self.most_at_once = (random.Random(seed), threading.Lock(),
                                                                               0, 0, 0)

    def send(self, credential, system, prompt, schema=None):
        with self.lock:
            self.calls += 1
            self.at_once += 1
            self.most_at_once = max(self.most_at_once, self.at_once)
            wait = self.random.uniform(0, 0.01)
        time.sleep(wait)
        with self.lock:
            self.at_once -= 1
        return {"text": json.dumps(judgment(prompt), ensure_ascii=False), "model": MODEL,
                "input_tokens": math.ceil(len(system + prompt) / 4), "output_tokens": OUTPUT_CAP}


# ------------------------------------------------------------------------------------------------ the pieces

class Estimate(unittest.TestCase):
    def test_characters_over_two_rounded_up_plus_the_output_cap(self):
        self.assertEqual(model_mod.estimate_tokens("ab", "cde"), 3)
        schema = {"a": 1}  # '{"a": 1}', 8 characters
        self.assertEqual(model_mod.estimate_tokens("ab", "cde", schema), 7)
        self.assertEqual(model_mod.estimate_tokens("ab", "cde", schema, 100), 107)
        self.assertEqual(model_mod.estimate_tokens(None, "", None, None), 0)

    def test_the_model_reads_the_adapters_output_cap(self):
        self.assertEqual(model_mod.Model(model_anthropic.Adapter({"model": MODEL})).max_output,
                         model_anthropic.MAX_TOKENS)
        self.assertEqual(model_mod.Model(model_anthropic.Adapter({"model": MODEL, "max_tokens": 500})).max_output, 500)
        self.assertIsNone(model_mod.Model(object()).max_output)
        self.assertIsNone(model_mod.Model(mock.Mock()).max_output)


class Budget(unittest.TestCase):
    def test_reserve_and_settle(self):
        b = model_mod.TokenBudget(100)
        self.assertTrue(b.reserve(60))
        b.settle(60, 40)
        self.assertEqual((b.spent, b.reserved), (40, 0))
        self.assertTrue(b.reserve(60))  # 40 + 60 fits exactly
        b.settle(60, 60)
        self.assertFalse(b.reserve(1))
        self.assertEqual((b.spent, b.reserved), (100, 0))
        self.assertTrue(model_mod.TokenBudget(None).reserve(10 ** 12))
        for bad in (-1, True, "10", 1.5):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                model_mod.TokenBudget(bad)

    def test_a_call_in_flight_makes_the_next_wait_and_its_usage_decides(self):
        for charged, expected in ((30, True), (60, False)):
            with self.subTest(charged=charged):
                b = model_mod.TokenBudget(100)
                self.assertTrue(b.reserve(70))  # a call in flight
                out = []
                t = threading.Thread(target=lambda: out.append(b.reserve(50)))
                t.start()  # whether it waits or comes after the settle, the answer is the same
                b.settle(70, charged)
                t.join()
                self.assertEqual(out, [expected])
                self.assertLessEqual(b.spent + b.reserved, 100)

    def test_the_account_knows_when_the_piece_alone_does_not_fit(self):
        b = model_mod.TokenBudget(100)
        a = b.account()
        self.assertFalse(a.reserve(150))
        self.assertTrue(a.alone_too_big)
        other, a = b.account(), b.account()
        self.assertTrue(other.reserve(80))
        other.settle(80, 80)
        self.assertFalse(a.reserve(50))  # the others' spending is in the way, not its own size
        self.assertFalse(a.alone_too_big)
        self.assertTrue(a.reserve(20))
        a.settle(20, 20)
        self.assertEqual((a.spent, other.spent, b.spent), (20, 80, 100))


class Dossiers(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, {ENV_VAR: TOKEN})
        p.start()
        self.addCleanup(p.stop)

    class Exact:
        """Spends exactly the estimate of each call (the ceiling's worst case without passing it)."""
        max_tokens = 10

        def __init__(self):
            self.calls, self.lock = 0, threading.Lock()

        def send(self, credential, system, prompt, schema=None):
            with self.lock:
                self.calls += 1
            return {"text": "ok", "model": MODEL,
                    "input_tokens": model_mod.estimate_tokens(system, prompt, schema), "output_tokens": 10}

    def test_the_last_call_does_not_pass_the_ceiling(self):
        t = self.Exact()
        each = model_mod.estimate_tokens("s", "pedido", None, 10)
        budget = 2 * each + each // 2
        r = model_mod.judge_dossiers([(f"d{i}", "x") for i in range(5)], model_mod.Model(t, ENV_VAR),
                                     lambda _t: [], budget, "s", read=lambda _c: "pedido")
        self.assertEqual((t.calls, r["summary"]["judged"], r["summary"]["over_budget"]), (2, 2, 3))
        self.assertEqual(r["summary"]["tokens"], 2 * each)
        self.assertLessEqual(r["summary"]["tokens"], budget)

    def test_threads_sharing_one_budget_never_pass_it(self):
        t = self.Exact()
        each = model_mod.estimate_tokens("s", "pedido", None, 10)
        shared = model_mod.TokenBudget(7 * each + 3)
        m = model_mod.Model(t, ENV_VAR)

        def work(i):
            return model_mod.judge_dossiers([(f"d{i}", "x")], m, lambda _t: [], shared, "s",
                                            read=lambda _c: "pedido")
        out = model_mod.run_batch(work, list(range(40)), 8)
        self.assertTrue(all(ok for ok, _ in out))
        spent = sum(r["summary"]["tokens"] for _, r in out)
        self.assertEqual(spent, shared.spent)
        self.assertEqual(shared.reserved, 0)
        self.assertEqual((t.calls, spent), (7, 7 * each))  # exactly the calls that fit
        self.assertEqual(sum(r["summary"]["over_budget"] for _, r in out), 33)


# ------------------------------------------------------------------------------------------------ the judge in the job

FIFTEEN = [session(n, FIVE_PEOPLE[n % 5]) for n in range(15)]


class JudgeInParallel(Base):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {ENV_VAR: TOKEN})
        env.start()
        self.addCleanup(env.stop)

    def fresh(self):
        self.folder = Path(tempfile.mkdtemp())
        self.db_file, self.restricted = self.folder / "t.db", self.folder / "restrito"
        self.addCleanup(shutil.rmtree, self.folder, True)

    def run_with(self, transport, concurrency: int, budget=None, sessions=FIFTEEN, **k):
        config = {"model": {**API, "concurrency": concurrency, "judge_token_budget": budget}}
        return self.run_job(roster=Roster(*(person(p) for p in FIVE_PEOPLE)), sources=[FullSource(sessions)],
                            config=config, model=model_mod.Model(transport, ENV_VAR), **k)["judge"]

    def month_tokens(self) -> int:
        usage = json.loads((self.restricted / "cost" / "2026-11.json").read_bytes())["usage"][f"judge|{MODEL}"]
        return sum(usage[t] for t in model_mod.TOKENS)

    def judged(self) -> int:
        c = sqlite3.connect(str(self.db_file))
        try:
            return c.execute("SELECT COUNT(*) FROM judged_conversation").fetchone()[0]
        finally:
            c.close()

    def test_many_conversations_in_parallel_stay_under_the_budget_and_the_rest_come_back(self):
        whole = self.run_with(HonestTransport(), 1)
        self.assertEqual(whole["consolidated"], 15)
        budget = whole["tokens"] // 2
        for seed in (1, 2):
            with self.subTest(seed=seed):
                self.fresh()
                t = HonestTransport(seed)
                r = self.run_with(t, 8, budget)
                self.assertGreater(t.most_at_once, 1, "calls ran at the same time")
                self.assertLessEqual(r["tokens"], budget)
                self.assertGreater(r["over_budget"], 0)
                self.assertEqual(r["larger_than_budget"], 0, "each conversation alone fits in the budget")
                self.assertEqual(r["consolidated"] + r["over_budget"], 15)
                self.assertEqual(self.month_tokens(), r["tokens"], "the usage of every call reaches the cost")
                self.assertEqual(self.judged(), r["consolidated"])
                # the ones left out come back on the next load; the judged ones are not paid again
                again = self.run_with(HonestTransport(seed), 8, None, loaded_at="2026-11-30T10:00:00Z")
                self.assertEqual((again["consolidated"], again["already_judged"]),
                                 (r["over_budget"], r["consolidated"]))
                self.assertEqual(self.judged(), 15)

    def test_larger_than_budget_only_for_the_conversation_that_does_not_fit_alone(self):
        class Capped(FixedTransport):
            max_tokens = 1100  # with the one-token estimate, each call reserves 1101, above its usage of 1100

            def __init__(self):
                super().__init__()
                self.lock = threading.Lock()

            def send(self, *a, **k):
                with self.lock:
                    return super().send(*a, **k)
        budget = 1101  # one call fits: a conversation that needs a second reading does not fit alone
        five = [session(i, p) for i, p in enumerate(FIVE_PEOPLE)]
        with one_token_estimate():
            # which conversation gets the one call depends on the timing; per load, exactly one gets it and either
            # consolidates with it or is marked, and the others found the budget spent (`over_budget`, not marked)
            for load in range(5):
                with self.subTest(load=load):
                    t = Capped()
                    r = self.run_with(t, 4, budget, sessions=five, loaded_at=f"2026-11-29T1{load}:00:00Z")
                    self.assertEqual((t.calls, r["tokens"]), (1, 1100))
                    self.assertEqual(r["consolidated"] + r["larger_than_budget"], 1)
                    self.assertEqual(r["over_budget"], 4 - load)
                    marks = [json.loads(m.read_bytes()) for m in
                             sorted((self.restricted / "judgments").rglob(model_judge.UNFINISHED_MARK))]
                    self.assertEqual(r["marked"], len(marks) - r["larger_than_budget"])
                    self.assertEqual({(m["status"], m["budget"]) for m in marks} - {("larger_than_budget", budget)},
                                     set())
            self.assertTrue(marks, "the conversations that need a second reading were marked")
            self.assertEqual(self.judged() + len(marks), 5)


# ------------------------------------------------------------------------------------------------ the discovery

class DiscoveryInParallel(DiscoveryBase):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {ENV_VAR: TOKEN})
        env.start()
        self.addCleanup(env.stop)

    def run_with(self, budget=None, fresh=True, seed=0, **k):
        if fresh:
            super().setUp()  # a new restricted storage and destination, with the same made-up conversations
        rnd, lock, sent = random.Random(seed), threading.Lock(), []

        def http(url, headers, body):
            request = json.loads(body.decode("utf-8"))
            schema = request["output_config"]["format"]["schema"]
            kind = next(c for c in ("judgments", "patterns", "decisions", "class") if c in schema["properties"])
            text_in = request["messages"][0]["content"]
            with lock:
                wait = rnd.uniform(0, 0.01)
                if kind != "judgments":
                    sent.append(text_in)
            time.sleep(wait)
            if kind == "judgments":
                text = json.dumps(judgment(text_in), ensure_ascii=False)
            else:
                stage = {"patterns": "observer", "decisions": "skeptic", "class": "classifier"}[kind]
                text = td.EndToEnd.answer(stage, text_in)
            # under the estimate: one token every four characters, and the output at the cap
            return 200, json.dumps({"model": MODEL, "stop_reason": "end_turn",
                                    "content": [{"type": "text", "text": text}],
                                    "usage": {"input_tokens": math.ceil(len(text_in) / 4),
                                              "output_tokens": 100}}).encode("utf-8")

        config = {"model": {**API, "concurrency": 8, "max_tokens": 100}}
        if budget is not None:
            config["discovery_token_budget"] = budget
        with mock.patch.object(model_anthropic, "_send_urllib", http):
            r = self.run_job(config=config, **k)
        return r["discovery"], sent

    def spent(self) -> int:
        usage = json.loads((self.restricted / "cost" / "2026-11.json").read_bytes())["usage"]
        return sum(usage.get(f"discovery|{MODEL}", {}).get(t, 0) for t in model_mod.TOKENS)

    def test_requests_in_parallel_stay_under_the_budget_and_continue_next_load(self):
        whole, _ = self.run_with()
        self.assertEqual(whole["step"], "consolidated")
        budget = self.spent() // 2
        r, first = self.run_with(budget, seed=1)
        self.assertTrue(r["step"].startswith("budget "), r)
        self.assertGreater(r["pending_requests"], 0)
        self.assertTrue(first)
        self.assertLessEqual(self.spent(), budget)
        r, second = self.run_with(fresh=False, seed=2, loaded_at="2026-11-30T10:00:00Z")
        self.assertEqual(r["step"], "consolidated")
        self.assertFalse(set(first) & set(second), "a request that already has an answer is not paid again")


if __name__ == "__main__":
    unittest.main()
