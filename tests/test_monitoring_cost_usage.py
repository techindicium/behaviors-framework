"""3b-cost (D106, D107): the price calculation (`platform/monitoring/cost.py`) and the usage operations
(`platform/monitoring/usage.py`), with the fake source and no network. Made-up prices and tokens."""

from __future__ import annotations

import ast
import importlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import MONITORING, PLATFORM

sys.path.insert(0, str(PLATFORM))
from monitoring import cost  # noqa: E402
from monitoring.interface import MalformedResponse  # noqa: E402
CLAUDE = json.loads((PLATFORM / "people" / "profiles" / "assistant.json").read_text(encoding="utf-8"))  # the assistant profile (tool names)

usage_mod = importlib.import_module("monitoring.usage")  # the package exports the `usage` function under the module's name

S = "sessao-custo-01"
START, END = "2026-11-20T13:00:00Z", "2026-11-20T15:00:00Z"
M = "modelo-a"
TABLE = {"schema": "prices/1", "version": 3, "valid_from": "2026-11-01", "origem": "api", "currency": "USD",
         "exchange_rate_brl": 5.0,
         "models": {M: {"input": 3, "output": 15, "cache_read": 0.3, "cache_write_5m": 3.75,
                         "cache_write_1h": 6},
                     "modelo-b": {"input": 1, "output": 5, "cache_read": "TO_CONFIRM", "cache_write_5m": 1.25,
                                  "cache_write_1h": 2}}}
USAGE = {"model": M, "input_tokens": 1_000_000, "output_tokens": 100_000, "cache_read_tokens": 2_000_000,
         "cache_write_5m_tokens": 400_000, "cache_write_1h_tokens": 100_000}


class Source:
    name = "mentira"

    def __init__(self, records):
        self.records = records

    def fetch_records(self, session, start, end, surface):
        return list(self.records)


class Listable(Source):
    def list_records_by_event(self, event, start, end):
        return list(self.records)


def request(n, minute, **a):
    base = {"session.id": S, "model": M, "input_tokens": "100", "output_tokens": "20"}
    base.update(a)
    return {"event": "claude_code.api_request", "at": f"2026-11-20T14:{minute:02d}:00Z", "attributes": base,
            "ref": f"r{n}", "sequence": n}


def skill(n, name, session, user, month="11", success="true"):
    a = {"session.id": session, "tool_name": "Skill", "tool_parameters": f'{{"skill": "{name}"}}', "success": success}
    if user is not None:
        a["user.account_uuid"] = user
    return {"event": "claude_code.tool_result", "at": f"2026-{month}-20T14:00:00Z", "attributes": a, "ref": f"s{n}",
            "sequence": n}


class TestPrices(unittest.TestCase):
    def test_normalized_table_and_to_confirm(self):
        p = cost.check_prices(TABLE)
        self.assertEqual(p["version"], 3)
        self.assertEqual(p["exchange_rate"], 5.0)
        self.assertIsNone(p["models"]["modelo-b"]["cache_read"])
        self.assertIsNone(cost.check_prices(None))

    def test_table_out_of_format_fails_without_telling_the_value(self):
        for bad in ({**TABLE, "schema": "x"}, {**TABLE, "version": 0}, {**TABLE, "currency": "BRL"},
                    {**TABLE, "models": {M: {"input": 1}}},
                    {**TABLE, "models": {M: {**TABLE["models"][M], "output": -7}}}):
            with self.subTest(bad=bad.get("schema")), self.assertRaises(cost.PriceTableRejected) as e:
                cost.check_prices(bad)
            self.assertNotIn("-7", str(e.exception))

    def test_sum_of_the_parts_and_the_net_savings(self):
        line = cost.cost(USAGE, cost.check_prices(TABLE))
        # 1M*3 + 0.1M*15 + 2M*0.3 + 0.4M*3.75 + 0.1M*6 = 3 + 1.5 + 0.6 + 1.5 + 0.6
        self.assertAlmostEqual(line["cost_usd"], 7.2)
        self.assertAlmostEqual(line["cost_brl"], 36.0)
        self.assertAlmostEqual(sum(line[c] for c in cost.BRL_PARTS), line["cost_brl"])
        # saved 2M*(3-0.3) = 5.4; extra 0.4M*0.75 + 0.1M*3 = 0.6
        self.assertAlmostEqual(line["cache_savings_usd"], 4.8)
        self.assertAlmostEqual(line["cache_savings_brl"], 24.0)
        self.assertEqual((line["price_version"], line["exchange_rate"]), (3, 5.0))
        self.assertEqual(tuple(line), cost.COLUMNS)

    def test_negative_savings_with_cache_written_and_little_read(self):
        line = cost.cost({**USAGE, "cache_read_tokens": 0}, cost.check_prices(TABLE))
        self.assertLess(line["cache_savings_usd"], 0)

    def test_to_confirm_unknown_model_and_no_table_leave_the_cost_empty_and_the_tokens(self):
        p = cost.check_prices(TABLE)
        for u, table in (({**USAGE, "model": "modelo-b"}, p), ({**USAGE, "model": "outro"}, p), (USAGE, None),
                         ({**USAGE, "output_tokens": None}, p)):
            with self.subTest(model=u["model"], table=table is not None):
                line = cost.cost(u, table)
                self.assertIsNone(line["cost_usd"])
                self.assertIsNone(line["cost_brl"])
                self.assertEqual(line["input_tokens"], USAGE["input_tokens"])

    def test_exchange_rate_to_confirm_leaves_only_dollars(self):
        p = cost.check_prices({**TABLE, "exchange_rate_brl": "TO_CONFIRM"})
        line = cost.cost(USAGE, p)
        self.assertAlmostEqual(line["cost_usd"], 7.2)
        self.assertAlmostEqual(line["cache_savings_usd"], 4.8)
        self.assertIsNone(line["cost_brl"])
        self.assertTrue(all(line[c] is None for c in cost.BRL_PARTS))

    def test_diverges_with_threshold_and_floor(self):
        self.assertTrue(cost.diverges(1.0, 1.2))
        self.assertFalse(cost.diverges(1.0, 1.05))
        self.assertFalse(cost.diverges(1.0, 1.2, threshold=0.25))
        self.assertFalse(cost.diverges(0.001, 0.009))  # 800% above, but below US$ 0.01
        self.assertIsNone(cost.diverges(None, 1.0))
        line = cost.cost({**USAGE, "source_cost_usd": 9.0}, cost.check_prices(TABLE), threshold=0.5)
        self.assertFalse(line["differs_from_source"])
        line = cost.cost({**USAGE, "source_cost_usd": 9.0}, cost.check_prices(TABLE))
        self.assertTrue(line["differs_from_source"])

    def test_band_suppression_and_sum(self):
        self.assertEqual([cost.band(n) for n in (0, 2, 3, 9, 10, 19, 20)], ["<3", "<3", "3-9", "3-9", "10-19",
                                                                          "10-19", "20"])
        # an Installation with a larger minimum group
        self.assertEqual([cost.band(n, 5) for n in (4, 5, 9, 10)], ["<5", "5-9", "5-9", "10-19"])
        line = cost.suppress(cost.cost(USAGE, cost.check_prices(TABLE)))
        self.assertEqual(line["model"], M)
        self.assertIsNone(line["cost_usd"])
        self.assertIsNone(line["input_tokens"])
        total = cost.sum_usage([USAGE, USAGE])
        self.assertEqual(total["input_tokens"], 2_000_000)
        self.assertIsNone(cost.sum_usage([USAGE, {**USAGE, "output_tokens": None}])["output_tokens"])


class TestUsage(unittest.TestCase):
    def test_requests_and_the_sum_per_model_without_text(self):
        recs = [request(1, 10, cache_read_tokens="50", cache_creation_5m_tokens="7", cache_creation_1h_tokens="3",
                        cost_usd="0.002"),
                request(2, 11, model="modelo-b"),
                {"event": "claude_code.user_prompt", "at": "2026-11-20T14:09:00Z",
                 "attributes": {"session.id": S, "prompt": "texto da pessoa"}, "ref": "u1", "sequence": 0}]
        r = usage_mod.usage(Source(recs), S, START, END, profile=CLAUDE)
        self.assertEqual(r["status"], "has_usage")
        self.assertEqual(len(r["requests"]), 2)
        p = r["requests"][0]
        self.assertEqual((p["cache_read_tokens"], p["cache_write_5m_tokens"], p["cache_write_1h_tokens"]),
                         (50, 7, 3))
        self.assertEqual(p["source_cost_usd"], 0.002)
        self.assertEqual(r["by_model"][M]["input_tokens"], 100)
        self.assertEqual(r["flags"], [])
        self.assertNotIn("texto da pessoa", repr(r))

    def test_cache_without_split_goes_to_5_minutes_with_the_flag(self):
        r = usage_mod.usage(Source([request(1, 10, cache_creation_tokens="40")]), S, START, END, profile=CLAUDE)
        self.assertEqual((r["requests"][0]["cache_write_5m_tokens"], r["requests"][0]["cache_write_1h_tokens"]),
                         (40, 0))
        self.assertEqual(r["flags"], ["cache_not_split"])

    def test_without_api_request_there_is_no_usage(self):
        rec = {"event": "claude_code.user_prompt", "at": "2026-11-20T14:09:00Z", "attributes": {"session.id": S},
               "ref": "u1", "sequence": 0}
        r = usage_mod.usage(Source([rec]), S, START, END, profile=CLAUDE)
        self.assertEqual(r["status"], "no_usage")
        self.assertEqual(usage_mod.usage(Source([]), S, START, END, profile=CLAUDE)["status"], "no_usage")

    def test_received_at_and_agent_when_the_source_says(self):
        rec = request(1, 10, agent_type="team:judge")
        rec["received_at"] = "2026-12-03T10:00:00Z"
        r = usage_mod.usage(Source([rec, request(2, 11)]), S, START, END, profile=CLAUDE)
        self.assertEqual(r["requests"][0]["received_at"], "2026-12-03T10:00:00Z")
        self.assertEqual([p["agent"] for p in r["requests"]], ["team:judge", None])
        self.assertIsNone(r["requests"][1]["received_at"])

    def test_unconfirmed_session_fails_loudly_and_bad_tokens_too(self):
        other = request(1, 10, **{"session.id": "outra-sessao"})
        with self.assertRaises(MalformedResponse):
            usage_mod.usage(Source([other]), S, START, END, profile=CLAUDE)
        no_output = request(1, 10)
        del no_output["attributes"]["output_tokens"]
        with self.assertRaises(MalformedResponse):
            usage_mod.usage(Source([no_output]), S, START, END, profile=CLAUDE)
        with self.assertRaises(MalformedResponse):
            usage_mod.usage(Source([request(1, 10, input_tokens="-3")]), S, START, END, profile=CLAUDE)

    def test_outside_the_window_does_not_count(self):
        r = usage_mod.usage(Source([request(1, 10)]), S, START, "2026-11-20T14:05:00Z", profile=CLAUDE)
        self.assertEqual(r["status"], "no_usage")
        self.assertEqual(r["records"]["outside_window"], 1)


class TestSkillCalls(unittest.TestCase):
    WINDOW = ("2026-10-01T00:00:00Z", "2026-12-01T00:00:00Z")

    def test_without_the_listing_there_is_no_data(self):
        r = usage_mod.skill_calls(Source([]), *self.WINDOW, "team:", profile=CLAUDE)
        self.assertEqual(r["status"], "no_data")
        self.assertEqual(r["counts"], [])
        self.assertIn("list_records_by_event", r["reason"])

    def test_counts_sessions_per_skill_and_month_with_suppression_by_people(self):
        recs = [skill(i, "team:reader", f"sessao-{i}", f"pessoa-{i}") for i in range(6)]
        recs += [skill(10 + i, "team:writer", f"sessao-{i}", f"pessoa-{i}") for i in range(2)]
        recs += [skill(20, "outra:coisa", "sessao-x", "pessoa-x"), skill(21, "team:reader", "sessao-y", "pessoa-y",
                                                                         success="false")]
        recs += [skill(30, "team:reader", "sessao-0", "pessoa-0")]  # the same session counts once
        r = usage_mod.skill_calls(Listable(recs), *self.WINDOW, "team:", profile=CLAUDE)
        by = {(c["skill"], c["month"]): c for c in r["counts"]}
        self.assertEqual(set(by), {("team:reader", "2026-11"), ("team:writer", "2026-11")})
        self.assertEqual((by[("team:reader", "2026-11")]["sessions"],
                          by[("team:reader", "2026-11")]["distinct_users"]), (6, 6))
        e = by[("team:writer", "2026-11")]
        self.assertTrue(e["suppressed"])
        self.assertIsNone(e["sessions"])
        self.assertNotIn("pessoa-", repr(r))

    def test_y3_suppressed_cell_does_not_become_zero(self):
        """Y3 of 7a: the suppressed cell arrives as suppressed (None and the flag), never as 0 sessions."""
        recs = [skill(i, "team:reader", f"sessao-{i}", f"pessoa-{i}") for i in range(2)]
        (c,) = usage_mod.skill_calls(Listable(recs), *self.WINDOW, "team:", profile=CLAUDE)["counts"]
        self.assertTrue(c["suppressed"])
        self.assertIsNot(c["sessions"], 0)
        self.assertIsNone(c["sessions"])
        self.assertIsNone(c["distinct_users"])

    def test_cell_with_a_record_without_user_is_suppressed(self):
        recs = [skill(i, "team:reader", f"sessao-{i}", f"pessoa-{i}") for i in range(6)]
        recs.append(skill(9, "team:reader", "sessao-9", None))
        c = usage_mod.skill_calls(Listable(recs), *self.WINDOW, "team:", profile=CLAUDE)["counts"][0]
        self.assertTrue(c["suppressed"])
        self.assertIsNone(c["distinct_users"])

    def test_the_prefix_is_required(self):
        for prefix in ("", "  ", None):
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                usage_mod.skill_calls(Listable([]), *self.WINDOW, prefix, profile=CLAUDE)


class TestGuard(unittest.TestCase):
    def test_cost_and_usage_without_network_nor_file(self):
        for name in ("cost.py", "usage.py"):
            tree = ast.parse((MONITORING / name).read_text(encoding="utf-8"))
            imported = {(n.module or "") for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
            imported |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
            with self.subTest(name=name):
                self.assertFalse({"urllib", "socket", "http", "os"} & {i.split(".")[0] for i in imported})


if __name__ == "__main__":
    unittest.main()
