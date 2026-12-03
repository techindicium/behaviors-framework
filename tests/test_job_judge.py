"""The sessionless judge inside the job (`job._judge_part`), on the SQLite stub, with the stub model (no network).

- in `api` mode, the conversations collection stored are judged in the load and enter as the `judge` source;
- the next run does not judge again what is already in the table;
- the usage goes to the month's cost, in the `judge` stage, by `prices/1`;
- without a credential, nothing is judged, and the failure is only the type; the token never goes to the summary;
- in `session` mode (the default), the judge does not run, even with a `model` given (the automatic discovery);
- the Anthropic adapter, wired by the configuration, carries the token only in the header;
- a wrong model or language configuration fails before writing;
- the refused conversation's mark only holds with the same pair of versions and outside `rejudge`;
- only with the configuration in `api` mode does the discovery run in the load, with each stage's schema, and its usage
  goes to the cost in the `discovery` stage.
Made-up data only.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
import test_discovery as td  # the blind discovery agents' answers
from test_job import FIVE_PEOPLE, NOW, PRICES, SALT, Base, Roster, Source, person, session
from test_job_discovery import Base as DiscoveryBase

import contract  # noqa: E402
import restricted_layout as layout  # noqa: E402
import run_cost  # noqa: E402
import discovery as d  # noqa: E402
import judge_common  # noqa: E402
import people_judge as jp  # noqa: E402
import model as model_mod  # noqa: E402
import model_judge  # noqa: E402
from adapters import model_anthropic  # noqa: E402

ENV_VAR = "BEHAVIORS_TEST_JOB_CREDENTIAL"
TOKEN = "credencial-ficticia-do-job-9876543210"
MODEL = "modelo-a"
USAGE = {"input_tokens": 1000, "output_tokens": 100, "cache_read_tokens": 0, "cache_write_5m_tokens": 0,
         "cache_write_1h_tokens": 0}
API = {"mode": "api", "provider": "anthropic", "credential_variable": ENV_VAR, "model": MODEL}


def judgment(request: str) -> dict:
    """All `na` (gap), quoting the whole first event: what the judge answers to a one-utterance conversation."""
    head, events = request.split("## The events file (events.jsonl), one line per event, in order\n\n", 1)
    dossier = json.loads(head.split("## The dossier\n\n", 1)[1])
    e = json.loads(events.splitlines()[0])
    oc = {"responsible": "person", "verdict": "na", "ref": e["ref"], "act_ref": None, "clause": None,
          "na_reason": "gap", "quotes": [{"ref": e["ref"], "literal_excerpt": judge_common.visible_text(e).strip()}]}
    return {"schema": jp.JUDGMENT_SCHEMA, "conversation": dossier["conversation"], "dimension": dossier["dimension"],
            "reading": dossier["reading"], "catalog_version": dossier["catalog_version"], "judge_version": jp.JUDGE_VERSION,
            "judgments": [{"behavior": c["name"], "finding": "Sem prova na conversa.", "occurrences": [oc]}
                          for c in dossier["behaviors"]]}


class FullSource(Source):
    """The conversation with the header monitoring builds (the surface, the source level, the session, the reader)."""

    def fetch_conversation(self, session):
        header, *events = super().fetch_conversation(session)
        header["key"].update({"claude_session": session, "surface": "code", "source_level": "N2"})
        header["origin"] = {"reader": "monitoring:ficticio", "reader_version": "1"}
        return [header] + events


class Transport:
    def __init__(self, malformed: bool = False):
        self.calls = 0
        self.malformed = malformed

    def send(self, credential, system, request, schema=None):
        self.calls += 1
        text = "{}" if self.malformed else json.dumps(judgment(request), ensure_ascii=False)
        return {"text": text, "model": MODEL, **USAGE}


class JudgeInTheJob(Base):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {ENV_VAR: TOKEN})
        env.start()
        self.addCleanup(env.stop)

    def run_five(self, config=None, source=FullSource, **k):
        f = source([session(i, p) for i, p in enumerate(FIVE_PEOPLE)])
        return self.run_job(roster=Roster(*(person(p) for p in FIVE_PEOPLE)), sources=[f], config=config, **k)

    def judged(self):
        return self.query("SELECT load_source, judge_version FROM judged_conversation ORDER BY conversation_id")

    def test_api_mode_judges_in_the_load_and_loads_the_judge_source(self):
        t = Transport()
        r = self.run_five({"model": API}, model=model_mod.Model(t, ENV_VAR))
        self.assertNotIn("failures", r)
        self.assertEqual(r["judge"]["consolidated"], 5)
        self.assertEqual(r["judge"]["calls"], t.calls)
        self.assertEqual(self.judged(), [("judge", jp.JUDGE_VERSION)] * 5)
        self.assertEqual(r["sources"]["judge"]["rejected"], 0)
        self.assertNotIn(TOKEN, json.dumps(r, ensure_ascii=False))
        # the next run does not call the model for what is already in the table
        before = t.calls
        r2 = self.run_five({"model": API}, model=model_mod.Model(t, ENV_VAR),
                           loaded_at="2026-11-30T10:00:00Z")
        self.assertEqual(r2["judge"]["already_judged"], 5)
        self.assertEqual(t.calls, before)
        self.assertEqual(len(self.judged()), 5)

    def marks(self) -> list:
        return sorted((self.restricted / "judgments").rglob(model_judge.UNFINISHED_MARK))

    def test_mark_only_holds_with_the_same_pair_of_versions(self):
        """A refused conversation is marked with the pair of versions; with the same versions, it does not go back to
        the judge; with another catalog's mark, or a legacy one (without the pair), it goes back and is judged."""
        r = self.run_five({"model": API}, model=model_mod.Model(Transport(malformed=True), ENV_VAR))
        self.assertEqual((r["judge"]["rejected"], len(self.marks())), (5, 5))
        t = Transport()
        r = self.run_five({"model": API}, model=model_mod.Model(t, ENV_VAR),
                          loaded_at="2026-11-30T10:00:00Z")
        self.assertEqual((r["judge"]["marked"], t.calls, self.judged()), (5, 0, []))
        legacy, *others = self.marks()
        legacy.write_bytes(b"rejected")  # a legacy mark, without the pair
        for m in others:
            m.write_bytes(json.dumps({"status": "rejected", "judge_version": jp.JUDGE_VERSION,
                                      "catalog_version": "catalogo-antigo"}).encode("utf-8"))
        r = self.run_five({"model": API}, model=model_mod.Model(t, ENV_VAR),
                          loaded_at="2026-11-30T11:00:00Z")
        self.assertEqual((r["judge"]["marked"], r["judge"]["consolidated"]), (0, 5))
        self.assertGreater(t.calls, 0)
        self.assertEqual(self.judged(), [("judge", jp.JUDGE_VERSION)] * 5)
        self.assertEqual(self.marks(), [])

    def test_rejudge_ignores_the_mark(self):
        self.run_five({"model": API}, model=model_mod.Model(Transport(malformed=True), ENV_VAR))
        self.assertEqual(len(self.marks()), 5)
        t = Transport()
        r = self.run_five({"model": API}, model=model_mod.Model(t, ENV_VAR),
                          loaded_at="2026-11-30T10:00:00Z", rejudge=True)
        self.assertEqual((r["judge"]["marked"], r["judge"]["consolidated"]), (0, 5))
        self.assertEqual(self.judged(), [("judge", jp.JUDGE_VERSION)] * 5)
        self.assertEqual(self.marks(), [])

    def test_judge_usage_goes_to_the_months_cost(self):
        t = Transport()
        prices = run_cost.pricing.check_prices(PRICES)
        self.run_five({"model": API}, model=model_mod.Model(t, ENV_VAR), prices=prices)
        self.run_job(loaded_at="2026-12-08T09:00:00Z", prices=prices)
        [l] = self.query("SELECT stage, model, input_tokens, output_tokens, cost_usd FROM load_cost"
                         " WHERE usage_origin = 'model'")
        self.assertEqual(l[:4], ("judge", MODEL, 1000 * t.calls, 100 * t.calls))
        self.assertAlmostEqual(l[4], (1000 * 3 + 100 * 15) * t.calls / 1_000_000, places=6)

    def test_without_credential_nothing_is_judged_and_the_failure_is_only_the_type(self):
        t = Transport()
        with mock.patch.dict(os.environ, {ENV_VAR: ""}):
            r = self.run_five({"model": API}, model=model_mod.Model(t, ENV_VAR))
        self.assertEqual(r["failures"], {"judge": "ModelMissingCredential"})
        self.assertEqual((t.calls, self.judged()), (0, []))
        self.assertFalse(list((self.restricted / "judgments").rglob("*.json")), "no P is left over")

    def test_conversation_missing_what_conversation_2_needs_is_left_out_without_a_call(self):
        t = Transport()
        r = self.run_five({"model": API}, source=Source, model=model_mod.Model(t, ENV_VAR))
        self.assertEqual((r["judge"]["outside_conversation_2"], t.calls), (5, 0))
        self.assertEqual(self.judged(), [])

    def test_conversation_becomes_conversation_2_with_the_mask_and_the_source(self):
        self.run_five()
        file = sorted((self.restricted / "conversations").glob("*/*/*.jsonl"))[0]
        import contract
        c = model_judge.to_conversation_2(contract.read_jsonl(file), file.parent.name)
        self.assertEqual(contract.validate_conversation(c), [])
        self.assertTrue(c[0]["mask"]["applied"])
        self.assertEqual((c[0]["person_id"], c[0]["source"]["type"]), (file.parent.name, "telemetry"))
        self.assertNotIn("context", c[0])

    def test_in_session_mode_the_judge_does_not_run(self):
        t = Transport()
        r = self.run_five(model=model_mod.Model(t, ENV_VAR))
        self.assertNotIn("judge", r)
        self.assertEqual(self.judged(), [])

    def test_without_roster_api_mode_warns_and_does_not_judge(self):
        r = self.run_job(config={"model": API}, model=model_mod.Model(Transport(), ENV_VAR))
        self.assertEqual(r["failures"]["judge"], model_mod.text("job.judge.no_restricted"))

    def test_configured_adapter_carries_the_token_only_in_the_header(self):
        seen = []

        def http(url, headers, body):
            request = json.loads(body.decode("utf-8"))
            seen.append((headers, body))
            text = json.dumps(judgment(request["messages"][0]["content"]), ensure_ascii=False)
            return 200, json.dumps({"model": MODEL, "stop_reason": "end_turn",
                                    "content": [{"type": "text", "text": text}],
                                    "usage": {"input_tokens": 1000, "output_tokens": 100}}).encode("utf-8")

        with mock.patch.object(model_anthropic, "_send_urllib", http):
            r = self.run_five({"model": API})
        self.assertEqual(r["judge"]["consolidated"], 5)
        self.assertTrue(seen)
        for headers, body in seen:
            self.assertEqual(headers["x-api-key"], TOKEN)
            self.assertNotIn(TOKEN.encode("utf-8"), body)
            self.assertIn("output_config", json.loads(body.decode("utf-8")))
        self.assertNotIn(TOKEN, json.dumps(r, ensure_ascii=False))

    def test_bad_configuration_fails_before_writing(self):
        for config in ({"model": {"mode": "nuvem"}}, {"model": {"mode": "api"}},
                       {"model": {"mode": "api", "provider": "inexistente"}}, {"language": "fr"}):
            with self.subTest(config=config):
                with self.assertRaises(ValueError):
                    self.run_five(config)
                self.assertFalse(self.db_file.exists())


class Failing(Transport):
    def send(self, credential, system, request, schema=None):
        self.calls += 1
        raise RuntimeError("o serviço caiu")


class EarlierJudgmentKept(Base):
    """A failed judgment never erases the judgment already stored in the restricted storage: the new one is swapped in
    only when complete. The tables keep what they had (the judge source is incremental)."""

    run_five, judged, marks = JudgeInTheJob.run_five, JudgeInTheJob.judged, JudgeInTheJob.marks

    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {ENV_VAR: TOKEN})
        env.start()
        self.addCleanup(env.stop)

    def next_load(self) -> str:
        self.loads = getattr(self, "loads", 0) + 1
        return f"2026-11-30T{10 + self.loads}:00:00Z"

    def again(self, transport=None, **k):
        k.setdefault("loaded_at", self.next_load())
        return self.run_five({"model": API}, model=model_mod.Model(transport or Transport(), ENV_VAR), **k)

    def tree(self) -> dict:
        root = self.restricted / "judgments"
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}

    def leftovers(self) -> list:
        return [p for p in (self.restricted / "judgments").rglob("*")
                if p.name.endswith((layout.STAGING_SUFFIX, layout.SWAP_SUFFIX))]

    def test_no_model_call_and_failed_calls_keep_every_judgment(self):
        """The failure of the reload: no credential (zero calls), then the service failing on every call."""
        self.again()
        before = self.tree()
        self.assertEqual(len([k for k in before if k.endswith(jp.RESULT_FILE)]), 5)
        with mock.patch.dict(os.environ, {ENV_VAR: ""}):
            r = self.again(rejudge=True)
        self.assertEqual(r["failures"], {"judge": "ModelMissingCredential"})
        self.assertEqual(self.tree(), before)
        r = self.again(Failing(), rejudge=True)
        self.assertEqual(r["judge"]["failed"], 5)
        self.assertEqual(self.tree(), before)
        self.assertEqual((self.leftovers(), self.judged()), ([], [("judge", jp.JUDGE_VERSION)] * 5))

    def test_a_stale_version_stays_shown_until_the_new_judgment_is_complete(self):
        """With a new catalog version, the conversation goes back to the judge. Meanwhile the tables keep its earlier
        rows, so the aggregates count it under the earlier version, and its P stays; a complete judgment replaces
        both."""
        self.again()
        with sqlite3.connect(str(self.db_file)) as c:
            c.execute("UPDATE judged_conversation SET catalog_version = 'catalogo-antigo'")
        c.close()
        for f in (self.restricted / "judgments").rglob(jp.RESULT_FILE):
            r = json.loads(f.read_bytes())
            f.write_bytes(json.dumps({**r, "catalog_version": "catalogo-antigo"}).encode("utf-8"))
        before = self.tree()
        with mock.patch.dict(os.environ, {ENV_VAR: ""}):
            r = self.again()
        self.assertEqual((r["judge"]["already_judged"], r["judge"]["reexported"]), (0, 0))
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.query("SELECT DISTINCT catalog_version FROM judged_conversation"),
                         [("catalogo-antigo",)])
        self.assertIn(("catalogo-antigo",), self.query(
            "SELECT DISTINCT catalog_version FROM company_behavior_practice WHERE month = '2026-11-30'"))
        r = self.again()
        self.assertEqual(r["judge"]["consolidated"], 5)
        self.assertNotIn(("catalogo-antigo",), self.query("SELECT DISTINCT catalog_version FROM judged_conversation"))
        self.assertNotEqual(self.tree(), before)
        self.assertEqual(self.leftovers(), [])

    def test_a_marked_attempt_keeps_the_judgment_and_the_mark_holds(self):
        self.again()
        before = self.tree()
        r = self.again(Transport(malformed=True), rejudge=True)
        self.assertEqual(r["judge"]["rejected"], 5)
        after = self.tree()
        self.assertEqual(len(self.marks()), 5)
        self.assertEqual({k: v for k, v in after.items() if not k.endswith(model_judge.UNFINISHED_MARK)}, before)
        t = Transport()
        r = self.again(t)  # the table has the conversations: nothing goes back to the judge
        self.assertEqual((r["judge"]["already_judged"], t.calls), (5, 0))
        self.assertEqual(self.judged(), [("judge", jp.JUDGE_VERSION)] * 5)
        # with the table lost, the judgment kept under the mark still goes to the table, without a call
        with sqlite3.connect(str(self.db_file)) as c:
            c.execute("DELETE FROM judged_conversation")
        c.close()
        r = self.again(t)
        self.assertEqual((r["judge"]["reexported"], r["judge"]["marked"], t.calls), (5, 0, 0))
        self.assertEqual(self.judged(), [("judge", jp.JUDGE_VERSION)] * 5)

    def test_a_stopped_run_is_put_back_before_the_load_reads_it(self):
        """Left by stopped runs, even for conversations already in the table: an unfinished attempt (no swap mark) goes
        and the earlier judgment stays; a complete one (with the mark) finishes going in."""
        self.again()
        before = self.tree()
        first, second = sorted((self.restricted / "judgments").glob("*/*/*"))[:2]
        model_judge.staging_of(first).mkdir()
        (model_judge.staging_of(first) / "metade.txt").write_bytes(b"x")
        shutil.copytree(second, model_judge.staging_of(second))
        (model_judge.staging_of(second) / "novo.txt").write_bytes(b"y")
        model_judge.swap_mark_of(second).write_bytes(b"")
        r = self.again()
        self.assertEqual(r["judge"]["already_judged"], 5)
        after = self.tree()
        new = f"{second.relative_to(self.restricted / 'judgments').as_posix()}/novo.txt"
        self.assertEqual(after.pop(new), b"y")
        self.assertEqual((after, self.leftovers()), (before, []))

    def test_a_swap_the_storage_cannot_finish_holds_only_its_conversation(self):
        self.again()
        stuck = sorted((self.restricted / "judgments").glob("*/*/*"))[0]
        recover = model_judge.recover

        def failing(P):
            if P == stuck:
                raise OSError("volume full")
            return recover(P)
        with mock.patch.object(model_judge, "recover", failing):
            r = self.again(rejudge=True)
        self.assertEqual((r["judge"]["errors"], r["judge"]["consolidated"]), (1, 4))
        self.assertNotIn("failures", r)

    def test_deletion_reaches_the_staging_and_the_swap_mark(self):
        self.again()
        P = sorted((self.restricted / "judgments").glob("*/*/*"))[0]
        pid = P.parent.name
        shutil.copytree(P, model_judge.staging_of(P))
        model_judge.swap_mark_of(P).write_bytes(b"")
        who = next(p for p in FIVE_PEOPLE if contract.person_id(p, SALT) == pid)
        roster = Roster(*(person(p, erase="2026-11-29" if p == who else None) for p in FIVE_PEOPLE))
        f = FullSource([session(i, p) for i, p in enumerate(FIVE_PEOPLE)])
        r = self.run_job(roster=roster, sources=[f], loaded_at=self.next_load())
        self.assertEqual(r["roster"]["erase_requests_done"], 1)
        self.assertEqual([p for p in self.restricted.rglob("*") if pid in p.as_posix()], [])
        self.assertEqual(len(list((self.restricted / "judgments").glob("*/*/*"))), 4)


class DiscoveryByConfiguration(DiscoveryBase):
    """Only with the configuration in `api` mode (no `model` given), the discovery runs in the load through the
    configured adapter, each blind agent request carries the stage's schema, and the usage falls in the `discovery`
    stage. The transport is the `_send_urllib` stub, with no network."""

    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {ENV_VAR: TOKEN})
        env.start()
        self.addCleanup(env.stop)

    def test_automatic_discovery_asks_for_each_stages_schema(self):
        seen = []  # (the output kind by the schema's key, the body)

        def http(url, headers, body):
            request = json.loads(body.decode("utf-8"))
            schema = request["output_config"]["format"]["schema"]
            kind = next(c for c in ("judgments", "patterns", "decisions", "class") if c in schema["properties"])
            seen.append((kind, request, headers))
            request_text = request["messages"][0]["content"]
            if kind == "judgments":
                text = json.dumps(judgment(request_text), ensure_ascii=False)
            else:
                stage = {"patterns": "observer", "decisions": "skeptic", "class": "classifier"}[kind]
                text = td.EndToEnd.answer(stage, request_text)
            return 200, json.dumps({"model": MODEL, "stop_reason": "end_turn",
                                    "content": [{"type": "text", "text": text}],
                                    "usage": {"input_tokens": 1000, "output_tokens": 100}}).encode("utf-8")

        with mock.patch.object(model_anthropic, "_send_urllib", http):
            r = self.run_job(config={"model": API})
        self.assertEqual(r["discovery"]["step"], "consolidated")
        self.assertGreater(sum(r["discovery"]["consolidated"]["classes"].values()), 0)  # the answers counted
        kinds = {t for t, _, _ in seen}
        self.assertLessEqual({"patterns", "decisions", "class"}, kinds)
        stage_of_kind = {"patterns": "observer", "decisions": "skeptic", "class": "classifier"}
        for kind, request, headers in seen:
            self.assertEqual(headers["x-api-key"], TOKEN)
            if kind in stage_of_kind:
                self.assertEqual(request["output_config"]["format"],
                                 {"type": "json_schema", "schema": d.stage_schema(stage_of_kind[kind])})
                self.assertNotIn("system", request)  # the instruction goes in the request; no empty block
        total = json.loads((self.restricted / "cost" / "2026-11.json").read_bytes())
        discovery = total["usage"][f"discovery|{MODEL}"]
        n = sum(1 for t, _, _ in seen if t in stage_of_kind)
        self.assertEqual((discovery["input_tokens"], discovery["output_tokens"]), (1000 * n, 100 * n))
        self.assertNotIn(TOKEN, json.dumps(r, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
