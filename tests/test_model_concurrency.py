"""Model calls at the same time (`model.concurrency`): the judge and discovery run in batches, and what is written does
not depend on the timing.

- the same rows in every table with 1 call at a time and with 8, with the calls finishing out of order;
- with the budget, every run stays under it and accounts for every conversation (the ceiling is shared by the threads);
- `run_batch` keeps the order and returns each failure in its place;
- `SharedUsage` copies each entry to the shared list;
- the configuration accepts 1 to 64.
Only made-up data, no network."""

from __future__ import annotations

import json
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

import model as model_mod  # noqa: E402
from adapters import model_anthropic  # noqa: E402

TABLES = ("judged_conversation", "person_behavior_observation", "person", "company_behavior_practice",
          "company_coverage", "load_rejected")


class ShuffledTransport:
    """Answers like the judge double, after a random wait, so calls running together finish out of order. The tokens
    depend only on the request, so the budget adds up the same way whatever the order."""

    def __init__(self, seed: int):
        self.random, self.lock, self.calls, self.at_once, self.most_at_once = random.Random(seed), threading.Lock(), 0, 0, 0

    def send(self, credential, system, prompt, schema=None):
        with self.lock:
            self.calls += 1
            self.at_once += 1
            self.most_at_once = max(self.most_at_once, self.at_once)
            wait = self.random.uniform(0, 0.03)
        time.sleep(wait)
        with self.lock:
            self.at_once -= 1
        return {"text": json.dumps(judgment(prompt), ensure_ascii=False), "model": MODEL,
                "input_tokens": len(prompt), "output_tokens": 100, "cache_read_tokens": 0,
                "cache_write_5m_tokens": 0, "cache_write_1h_tokens": 0}


class SameRowsWithAnyConcurrency(Base):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {ENV_VAR: TOKEN})
        env.start()
        self.addCleanup(env.stop)

    def fresh(self):
        """A new destination and restricted storage, for a run that starts from nothing."""
        self.folder = Path(tempfile.mkdtemp())
        self.db_file, self.restricted = self.folder / "t.db", self.folder / "restrito"
        self.addCleanup(shutil.rmtree, self.folder, True)

    def snapshot(self) -> dict:
        c = sqlite3.connect(str(self.db_file))
        try:
            return {t: sorted(map(repr, c.execute(f"SELECT * FROM {t}").fetchall())) for t in TABLES}
        finally:
            c.close()

    def run_with(self, concurrency: int, seed: int, budget=None):
        self.fresh()
        t = ShuffledTransport(seed)
        config = {"model": {**API, "concurrency": concurrency, "judge_token_budget": budget}}
        f = FullSource([session(i, p) for i, p in enumerate(FIVE_PEOPLE)])
        r = self.run_job(roster=Roster(*(person(p) for p in FIVE_PEOPLE)), sources=[f], config=config,
                       model=model_mod.Model(t, ENV_VAR))
        return r, self.snapshot(), t

    def test_the_same_rows_with_one_and_with_eight(self):
        r1, rows1, t1 = self.run_with(1, seed=1)
        r8, rows8, t8 = self.run_with(8, seed=2)
        self.assertEqual(r1["judge"]["consolidated"], 5)
        self.assertEqual(r8["judge"], r1["judge"])
        self.assertEqual(rows8, rows1)
        self.assertTrue(rows1["person_behavior_observation"])
        self.assertEqual(t1.most_at_once, 1)
        self.assertGreater(t8.most_at_once, 1, "with 8, calls ran at the same time")
        self.assertNotIn(TOKEN, json.dumps(r8, ensure_ascii=False))

    def test_with_the_budget_every_run_stays_under_it_and_accounts_for_every_conversation(self):
        """Which conversations of a batch finish before the budget runs out may depend on the timing; that the run
        stays under the budget and every conversation is judged or left for the next load does not."""
        whole, _, _ = self.run_with(1, seed=3)
        budget = whole["judge"]["tokens"] // 2  # runs out in the middle of the queue
        for seed in (4, 5):
            with self.subTest(seed=seed):
                r = self.run_with(2, seed=seed, budget=budget)[0]["judge"]
                self.assertGreater(r["over_budget"], 0)
                self.assertLessEqual(r["tokens"], budget)
                self.assertEqual(r["consolidated"] + r["over_budget"], 5)


class DiscoveryWithAnyConcurrency(DiscoveryBase):
    """The discovery steps through the configured adapter (the double of `_send_urllib`, answering out of order):
    the same round result and the same discovery tables with 1 request at a time and with 8."""

    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {ENV_VAR: TOKEN})
        env.start()
        self.addCleanup(env.stop)

    def run_with(self, concurrency: int, seed: int):
        super().setUp()  # a new restricted storage and destination, with the same made-up conversations
        rnd, lock, seen = random.Random(seed), threading.Lock(), {"now": 0, "most": 0}

        def http(url, headers, body):
            request = json.loads(body.decode("utf-8"))
            schema = request["output_config"]["format"]["schema"]
            kind = next(c for c in ("judgments", "patterns", "decisions", "class") if c in schema["properties"])
            text_in = request["messages"][0]["content"]
            with lock:
                wait = rnd.uniform(0, 0.03)
                if kind != "judgments":
                    seen["now"] += 1
                    seen["most"] = max(seen["most"], seen["now"])
            time.sleep(wait)
            if kind != "judgments":
                with lock:
                    seen["now"] -= 1
            if kind == "judgments":
                text = json.dumps(judgment(text_in), ensure_ascii=False)
            else:
                stage = {"patterns": "observer", "decisions": "skeptic", "class": "classifier"}[kind]
                text = td.EndToEnd.answer(stage, text_in)
            return 200, json.dumps({"model": MODEL, "stop_reason": "end_turn",
                                    "content": [{"type": "text", "text": text}],
                                    "usage": {"input_tokens": 1000, "output_tokens": 100}}).encode("utf-8")

        with mock.patch.object(model_anthropic, "_send_urllib", http):
            r = self.run_job(config={"model": {**API, "concurrency": concurrency}})
        c = sqlite3.connect(str(self.folder / "t.db"))
        try:
            rows = {t: sorted(map(repr, c.execute(f"SELECT * FROM {t}").fetchall()))
                    for t in ("new_behavior", "new_behavior_variation", "new_behavior_observation")}
        finally:
            c.close()
        return r["discovery"], rows, seen["most"]

    def test_the_same_discovery_with_one_and_with_eight(self):
        d1, rows1, most1 = self.run_with(1, seed=6)
        d8, rows8, most8 = self.run_with(8, seed=7)
        self.assertEqual(d1["step"], "consolidated")
        self.assertEqual(most1, 1)
        self.assertGreater(most8, 1, "with 8, discovery requests ran at the same time")
        self.assertEqual(d8, d1)
        self.assertEqual(rows8, rows1)


class RunBatch(unittest.TestCase):
    def test_the_order_and_the_failures_in_their_place(self):
        def work(n):
            time.sleep((5 - n) * 0.005)  # the first ones finish last
            if n == 2:
                raise ValueError("two")
            return n * 10
        for concurrency in (1, 3, 8):
            with self.subTest(concurrency=concurrency):
                out = model_mod.run_batch(work, [0, 1, 2, 3, 4], concurrency)
                self.assertEqual([ok for ok, _ in out], [True, True, False, True, True])
                self.assertEqual([v for ok, v in out if ok], [0, 10, 30, 40])
                self.assertIsInstance(out[2][1], ValueError)

    def test_batches_keep_the_order(self):
        self.assertEqual(list(model_mod.batches([1, 2, 3, 4, 5], 2)), [[1, 2], [3, 4], [5]])

    def test_shared_usage_copies_each_entry(self):
        shared = []
        own = model_mod.SharedUsage(shared, threading.Lock())
        own.extend([{"a": 1}])
        own.append({"b": 2})
        self.assertEqual((own, shared), ([{"a": 1}, {"b": 2}], [{"a": 1}, {"b": 2}]))

    def test_the_configuration(self):
        base = {"mode": "api", "provider": "anthropic"}
        self.assertEqual(model_mod.check_config(base)["concurrency"], 1)
        self.assertEqual(model_mod.check_config({**base, "concurrency": 8})["concurrency"], 8)
        for bad in (0, 65, True, "8", 2.0):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                model_mod.check_config({**base, "concurrency": bad})


if __name__ == "__main__":
    unittest.main()
