"""The sessionless people judge (`platform/people/model_judge.py`), with a stub transport (no network).

- the request carries the dossier and the whole events, and the call carries the `person-judgment/1` schema;
- a right answer is written, the second reading runs, and the P folder consolidates and exports
  `person-consolidated/1`;
- an answer outside the schema is refused (nothing written, the P folder marked with the pair of versions);
- a quote that is not in the event is refused and comes back once with the error, without the excerpt;
- the token never shows up in the result, the error or the output;
- each call's usage is added up per model, and the cost comes out right through `prices/1`.
Made-up data only.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import FIXTURES, PEOPLE, PLATFORM

sys.path.insert(0, str(PEOPLE))
sys.path.insert(0, str(PLATFORM))

import catalog  # noqa: E402
import contract  # noqa: E402
import run_cost  # noqa: E402
import judge_common  # noqa: E402
import people_judge as jp  # noqa: E402
import mask  # noqa: E402
import model as model_mod  # noqa: E402
import model_judge as mj  # noqa: E402

COMPS = {c["name"]: c for c in catalog.load()}
ENV_VAR = "BEHAVIORS_TEST_JUDGE_CREDENTIAL"
TOKEN = "credencial-ficticia-do-teste-0123456789"
CID = "c" * 64  # the P folder's name is the conversation's HMAC
PERSON = "b" * 64
MODEL = "claude-sonnet-5-5"
ACT = "E0003"  # the person's utterance after the assistant's first message, in the fixture
USAGE_PER_CALL = {"input_tokens": 1000, "output_tokens": 200, "cache_read_tokens": 3000,
                  "cache_write_5m_tokens": 0, "cache_write_1h_tokens": 500}
PRICES = {"schema": "prices/1", "version": 1, "valid_from": "2026-11-01", "origem": "api", "currency": "USD",
          "exchange_rate_brl": 5.0, "models": {MODEL: {"input": 2, "output": 10, "cache_read": 0.2,
                                                     "cache_write_5m": 2.5, "cache_write_1h": 4}}}


def masked_conversation() -> list[dict]:
    c = contract.convert_1_to_2(contract.read_jsonl(FIXTURES / "conversation-with-project.jsonl"), {
        "bep": "yes", "rung": 2, "source": {"type": "telemetry", "adapter": "synthetic", "adapter_version": "1"}})
    return mask.mask_conversation(c, names=[])


def clause_of(comp: dict) -> str:
    return jp._clause_blocks(catalog.citable_text(comp))["failure-modes"][0][:50]


def read_prompt(prompt: str) -> tuple[dict, dict[str, dict]]:
    """(the dossier, {ref: event}) of the inline request, as the model would read it."""
    head, events = prompt.split("## The events file (eventos.jsonl), one line per event, in order\n\n", 1)
    dossier = json.loads(head.split("## The dossier\n\n", 1)[1])
    by_ref = {}
    for l in events.split("\n\n" + model_mod.SECOND_ROUND_NOTE)[0].splitlines():
        if l.strip():
            e = json.loads(l)
            by_ref[e["ref"]] = e
    return dossier, by_ref


class Transport:
    """The stub service: answers according to `mode`, keeps what it received, and the usage is fixed per call."""

    def __init__(self, mode: str = "right", false_behavior: str | None = "person-points-out-the-error"):
        self.mode, self.false_behavior = mode, false_behavior
        self.prompts, self.schemas, self.credentials = [], [], []

    def judgment(self, prompt: str, invent: bool = False) -> dict:
        dossier, events = read_prompt(prompt)

        def excerpt(ref):
            return "frase que não existe em evento nenhum" if invent else \
                judge_common.visible_text(events[ref]).strip()[:12]

        items = []
        for c in dossier["behaviors"]:
            if c["name"] == self.false_behavior:
                oc = {"responsible": "person", "verdict": "false", "ref": ACT, "act_ref": ACT,
                      "clause": clause_of(COMPS[c["name"]]), "na_reason": None,
                      "quotes": [{"ref": ACT, "literal_excerpt": excerpt(ACT)}]}
            else:
                oc = {"responsible": "person", "verdict": "na", "ref": "E0001", "act_ref": None, "clause": None,
                      "na_reason": "gap", "quotes": [{"ref": "E0001", "literal_excerpt": excerpt("E0001")}]}
            items.append({"behavior": c["name"], "finding": "A pessoa seguiu sem conferir o total.",
                          "occurrences": [oc]})
        return {"schema": jp.JUDGMENT_SCHEMA, "conversation": dossier["conversation"], "dimension": dossier["dimension"],
                "reading": dossier["reading"], "catalog_version": dossier["catalog_version"],
                "judge_version": jp.JUDGE_VERSION, "judgments": items}

    def send(self, credential, system, prompt, schema=None):
        self.credentials.append(credential)
        self.prompts.append(prompt)
        self.schemas.append(schema)
        if self.mode == "failure":
            raise RuntimeError(f"o serviço caiu com a credencial {credential}")
        if self.mode == "out_of_schema":
            text = json.dumps({"judgments": "nenhum", "credencial": "?"})
        elif self.mode == "invented_quote":
            text = json.dumps(self.judgment(prompt, invent=True), ensure_ascii=False)
        elif self.mode == "invented_quote_once":
            text = json.dumps(self.judgment(prompt, invent=model_mod.SECOND_ROUND_NOTE not in prompt),
                              ensure_ascii=False)
        else:
            text = "```json\n" + json.dumps(self.judgment(prompt), ensure_ascii=False) + "\n```"
        return {"text": text, "model": MODEL, **USAGE_PER_CALL}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="modelo-juiz-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.P = self.tmp / "julgamentos" / CID
        env = mock.patch.dict(os.environ, {ENV_VAR: TOKEN})
        env.start()
        self.addCleanup(env.stop)

    def judge(self, transport: Transport, **k) -> dict:
        self.out = io.StringIO()
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.out):
            return mj.judge_conversation(masked_conversation(), self.P, CID,
                                         model_mod.Model(transport, ENV_VAR), **k)

    def assert_no_token(self, *things):
        for c in things:
            self.assertNotIn(TOKEN, c if isinstance(c, str) else json.dumps(c, ensure_ascii=False, default=str))
        for p in self.tmp.rglob("*"):
            if p.is_file():
                self.assertNotIn(TOKEN.encode("utf-8"), p.read_bytes(), p.name)


class Request(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="modelo-juiz-pedido-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.P = self.tmp / "P"
        [self.dossier_file] = jp.prepare(masked_conversation(), self.P, 1, CID)
        self.dossier = jp._read_json(self.dossier_file)

    def test_request_carries_the_dossier_without_paths_and_the_whole_events(self):
        prompt = mj.dossier_prompt(self.P, self.dossier)
        dossier, events = read_prompt(prompt)
        self.assertFalse(set(dossier) & set(mj._NO_PATH_KEYS))
        self.assertEqual(dossier["conversation"], CID)
        whole = {e["id"]: e for e in jp.read_events(self.P)}
        self.assertEqual(set(events), set(whole))
        for ref, e in events.items():
            self.assertNotIn("continues", e)
            self.assertEqual(judge_common.visible_text(e), judge_common.visible_text(whole[ref]))

    def test_system_is_the_session_judge_with_the_preamble_and_the_language(self):
        s = mj.judge_system_prompt()
        self.assertTrue(s.startswith(mj.PREAMBLE))
        self.assertIn(model_mod.text("model.judge.finding_language"), s)
        # en changes only the finding's language line (en.json)
        self.assertEqual(mj.judge_system_prompt("en"),
                         s.replace(model_mod.text("model.judge.finding_language"),
                                   model_mod.text("model.judge.finding_language", "en")))
        self.assertNotEqual(mj.judge_system_prompt("en"), s)

    def test_schema_closes_the_names_and_the_verdicts(self):
        e = mj.judgment_json_schema(self.dossier)
        self.assertFalse(e["additionalProperties"])
        item = e["properties"]["judgments"]["items"]
        self.assertEqual(item["properties"]["behavior"]["enum"],
                         [c["name"] for c in self.dossier["behaviors"]])
        oc = item["properties"]["occurrences"]["items"]
        self.assertEqual(set(oc["required"]), set(jp.OCCURRENCE_FIELDS))
        self.assertEqual(oc["properties"]["verdict"]["enum"], list(contract.VERDICTS))
        self.assertEqual(e["properties"]["conversation"]["enum"], [CID])

    def test_read_response(self):
        self.assertEqual(mj.read_response('```json\n{"a": 1}\n```'), ({"a": 1}, []))
        self.assertEqual(mj.read_response("ok 1")[0], None)
        self.assertEqual(mj.read_response(None)[0], None)


class JudgeConversation(Base):
    def test_right_answer_consolidates_with_the_second_reading(self):
        t = Transport()
        r = self.judge(t)
        self.assertEqual(r["status"], "consolidated")
        self.assertEqual(r["calls"], 2, "the first reading and the second")
        self.assertEqual(r["second_round"], 0)
        self.assertTrue(all(e is not None for e in t.schemas), "every call carries the schema")
        self.assertTrue(all(c == TOKEN for c in t.credentials))
        res = jp._read_json(self.P / jp.RESULT_FILE)
        self.assertTrue(res["complete"])
        [o] = [o for o in res["occurrences"] if o["behavior"] == "person-points-out-the-error"]
        self.assertEqual((o["verdict"], o["ref"], o["confirmed"]), ("false", ACT, True))
        self.assertFalse((self.P / mj.UNFINISHED_MARK).exists())
        self.assert_no_token(r, self.out.getvalue())

    def test_folder_rows_are_the_consolidated_input(self):
        self.judge(Transport())
        rows = mj.rows_from_folder(self.P, PERSON, "2026-11-30T09:00:00Z")
        self.assertEqual(rows[0]["type"], "conversation")
        self.assertEqual(rows[0]["conversation_id"], CID)
        self.assertEqual(contract.validate_consolidated(rows), [])
        [o] = [l for l in rows if l.get("behavior") == "person-points-out-the-error"]
        self.assertEqual(o["rationale"], "A pessoa seguiu sem conferir o total.")
        self.assertTrue(o["evidence"])

    def test_answer_outside_the_schema_is_refused(self):
        t = Transport("out_of_schema")
        r = self.judge(t)
        self.assertEqual(r["status"], "rejected")
        self.assertEqual(r["calls"], model_mod.ROUNDS)
        self.assertFalse(list(self.P.rglob(jp.JUDGMENT_FILE)), "nothing written")
        version = catalog.catalog_version()
        self.assertEqual(json.loads((self.P / mj.UNFINISHED_MARK).read_bytes()),
                         {"status": "rejected", "judge_version": jp.JUDGE_VERSION, "catalog_version": version})
        self.assertTrue(mj.mark_is_valid(self.P, version))
        self.assertFalse(mj.mark_is_valid(self.P, "versao-de-outro-catalogo"))
        self.assertIn(model_mod.SECOND_ROUND_NOTE, t.prompts[1])
        self.assertEqual(mj.rows_from_folder(self.P, PERSON, "2026-11-30T09:00:00Z"), [])
        self.assert_no_token(r, self.out.getvalue())

    def test_quote_not_in_the_event_is_refused(self):
        t = Transport("invented_quote")
        r = self.judge(t)
        self.assertEqual(r["status"], "rejected")
        self.assertFalse(list(self.P.rglob(jp.JUDGMENT_FILE)))
        note = t.prompts[1].split(model_mod.SECOND_ROUND_NOTE, 1)[1]
        self.assertIn("(line 1 of eventos.jsonl)", note, "the error says where")
        self.assertNotIn("frase que não existe", note, "the error never carries the excerpt")

    def test_quote_fixed_in_the_second_round_passes(self):
        r = self.judge(Transport("invented_quote_once"))
        self.assertEqual(r["status"], "consolidated")
        self.assertEqual(r["second_round"], 2, "the first reading and the second came back once each")
        self.assertEqual(r["calls"], 4)

    def test_service_failure_does_not_show_the_token_and_retries_later(self):
        r = self.judge(Transport("failure"))
        self.assertEqual(r["status"], "failed")
        self.assertFalse(self.P.exists(), "the P folder is removed: the next load tries again")
        self.assert_no_token(r, self.out.getvalue())

    def test_without_credential_nothing_runs_and_the_error_is_the_fixed_text(self):
        t = Transport()
        with mock.patch.dict(os.environ, {ENV_VAR: ""}):
            with self.assertRaises(model_mod.ModelMissingCredential) as e:
                self.judge(t)
        self.assertEqual(str(e.exception), model_mod.NO_CREDENTIAL)
        self.assertEqual(t.prompts, [])

    def test_budget_stops_before_the_second_reading(self):
        spent = sum(USAGE_PER_CALL.values())
        r = self.judge(Transport(), budget=spent)
        self.assertEqual(r["status"], "over_budget")
        self.assertEqual(r["calls"], 1)
        self.assertFalse(self.P.exists())

    def test_previous_p_folder_is_removed_and_redone(self):
        self.P.mkdir(parents=True)
        (self.P / "sobra.txt").write_bytes(b"x")
        self.assertEqual(self.judge(Transport())["status"], "consolidated")
        self.assertFalse((self.P / "sobra.txt").exists())


class Cost(Base):
    def test_usage_is_added_up_per_model_in_the_judge_stage(self):
        r = self.judge(Transport("invented_quote_once"))
        [u] = r["usage"]
        self.assertEqual((u["stage"], u["model"], u["calls"]), ("judge", MODEL, 4))
        for t, v in USAGE_PER_CALL.items():
            self.assertEqual(u[t], 4 * v, t)
        self.assertEqual(r["tokens"], 4 * sum(USAGE_PER_CALL.values()))

    def test_month_cost_from_the_prices(self):
        r = self.judge(Transport())
        restricted = self.tmp / "restrito"
        people = [f"{i:064x}" for i in range(5)]
        run_cost.accumulate(restricted, "2026-11-30T09:00:00Z", people, {"conversas": 1}, r["usage"])
        rows = run_cost.publish(restricted, "2026-12-08T09:00:00Z", run_cost.pricing.check_prices(PRICES))
        [l] = [l for l in rows if l["usage_origin"] == run_cost.MODEL]
        self.assertEqual((l["stage"], l["model"]), ("judge", MODEL))
        # two calls: 2000 input, 400 output, 6000 cache read and 1000 written for 1 hour
        expected = (2000 * 2 + 400 * 10 + 6000 * 0.2 + 1000 * 4) / 1_000_000
        self.assertAlmostEqual(l["cost_usd"], expected, places=6)
        self.assertAlmostEqual(l["cost_brl"], expected * 5, places=5)
        self.assertEqual(l["input_tokens"], 2000)


if __name__ == "__main__":
    unittest.main()
