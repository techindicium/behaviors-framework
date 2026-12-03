"""M26, front 1d: the `people-v1` answer key and the measurement of the people judges (1d scope, sections 6 and 9).
Made-up data only.

- the answer key: 100 cases, 10 per behavior: 6 canonical (2 of each verdict, one edge case) and 4 in the forms a
  literal reading misses (a paraphrased and an implicit `true`, an implicit `false`, a near-miss `na`), 2 set apart for
  the holdout by the hash;
  what is stored is what the generator produces; the conversations are valid `conversation/2` and only leave masked;
- the pre-filter recall on the answer key is 100% (D-P30): every dimension of a `true` or `false` case has a trigger;
- the act of every `false` is the person's, and the expected clause exists in the behavior.
"""

from __future__ import annotations

import collections
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import METER, PEOPLE, ROOT

ANSWER_KEY = METER / "answer_keys" / "people-v1"
sys.path.insert(0, str(PEOPLE))
sys.path.insert(0, str(ANSWER_KEY))

import catalog  # noqa: E402
import contract  # noqa: E402
import generate  # noqa: E402
import people_judge as jp  # noqa: E402

COMPS = {c["name"]: c for c in catalog.load()}


def answer_key() -> dict:
    return jp._read_json(ANSWER_KEY / "answer_key.json")


class AnswerKey(unittest.TestCase):
    def test_stored_is_what_is_generated(self):
        self.assertEqual(generate.main(["--check"]), 0)

    def test_ten_per_behavior_six_canonical_four_forms_one_edge_two_in_holdout(self):
        g = answer_key()
        self.assertEqual((g["name"], g["status"]), ("people-v1", "not_validated"))
        self.assertEqual(g["catalog_version"], catalog.catalog_version())
        by = collections.defaultdict(list)
        for c in g["cases"]:
            by[c["behavior"]].append(c)
        self.assertEqual(set(by), set(COMPS))
        for name, cs in by.items():
            canonical = [c for c in cs if c["form"] == "canonical"]
            self.assertEqual(collections.Counter(c["expected"] for c in canonical), {"true": 2, "false": 2, "na": 2},
                             name)
            self.assertEqual(sorted((c["form"], c["expected"]) for c in cs if c["form"] != "canonical"),
                             [("implicit_en", "true"), ("implicit_false", "false"), ("near_miss_na", "na"),
                              ("paraphrase_pt", "true")], name)
            self.assertFalse(any(c["holdout"] for c in cs if c["form"] != "canonical"), name)
            self.assertEqual(sum(c["edge"] for c in cs), 1, name)
            self.assertEqual(sum(c["holdout"] for c in cs), 2, name)
            self.assertTrue(all(c["dimension"] == COMPS[name]["dimension"] for c in cs))

    def test_holdout_comes_from_the_hash(self):
        self.assertEqual({c["case"] for c in answer_key()["cases"] if c["holdout"]}, generate.holdout(generate.CASES))

    def test_conversations_valid_masked_and_without_raw_data(self):
        raw = re.compile(r"@|\d{3}\.\d{3}\.\d{3}-\d{2}|Exemplo#|Joana|Marcos|Tavares")
        for c in answer_key()["cases"]:
            lines = contract.read_jsonl(ANSWER_KEY / c["file"])
            self.assertEqual(contract.validate_conversation(lines), [], c["case"])
            self.assertTrue(lines[0]["mask"]["applied"], c["case"])
            self.assertNotIn("context", lines[0])
            self.assertIsNone(raw.search((ANSWER_KEY / c["file"]).read_bytes().decode("utf-8")), c["case"])

    def test_pre_filter_recall_is_100(self):
        for c in answer_key()["cases"]:
            if c["expected"] in ("true", "false"):
                f = jp.pre_filter(contract.read_jsonl(ANSWER_KEY / c["file"])[1:])
                self.assertTrue(f[c["dimension"]], c["case"])

    def test_false_has_a_person_act_and_a_behavior_clause(self):
        for c in answer_key()["cases"]:
            if c["expected"] != "false":
                self.assertIsNone(c["act_ref"], c["case"])
                continue
            evs = {e["id"]: e for e in contract.read_jsonl(ANSWER_KEY / c["file"])[1:]}
            self.assertEqual(c["accepted_acts"][0], c["act_ref"])
            for a in c["accepted_acts"]:
                self.assertTrue(jp.is_person_act(evs[a]), (c["case"], a))
            section, n = c["clause_id"].split(":")
            blocks = jp._clause_blocks(catalog.citable_text(COMPS[c["behavior"]]))
            self.assertLessEqual(int(n), len(blocks[section]), c["case"])

    def test_na_has_a_judge_reason(self):
        for c in answer_key()["cases"]:
            if c["expected"] == "na":
                self.assertIn(c["na_reason"], jp.JUDGE_NA_REASONS, c["case"])

    def test_system_with_a_person_name_becomes_person_n(self):
        """The `[person-N]` edge case (7a, point 1): the mask replaces the system's name, and the expected verdict is
        `na`."""
        c = next(c for c in answer_key()["cases"] if c["case"] == "protects-sensitive-data-n2")
        self.assertEqual(c["expected"], "na")
        self.assertIn("[person-", (ANSWER_KEY / c["file"]).read_bytes().decode("utf-8"))


# ------------------------------------------------------------------------------------------------ the measurement

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
from unittest import mock  # noqa: E402

sys.path.insert(0, str(METER))
import judge_common as common  # noqa: E402
import people_meter as mp  # noqa: E402
import run as run_mod  # noqa: E402
import test_people_judge as tjp  # noqa: E402  (only the helper functions; the classes are not discovered here)

PRICES = {"date": "2026-11-18", "per_million": {"input": 3, "output": 15, "cache_read": 0.3, "cache_write_5m": 3.75,
                                               "cache_write_1h": 6}}  # made-up values: the code carries no price
FAKE_SALT = "ab" * 32


def judge(P: Path, d: str, reading: str = "first", verdicts: dict | None = None):
    """A valid judgment for dossier `d`: `na` by gap everywhere, except the requested `true` (on the fixture's act)."""
    base = P / d / ("" if reading == "first" else jp.SECOND)
    dossier = jp._read_json(base / jp.DOSSIER_FILE)
    evs = {e["id"]: common.visible_text(e).strip()[:12] for e in jp.read_events(P)}
    items = []
    for c in dossier["behaviors"]:
        if (verdicts or {}).get(c["name"]) == "true":
            oc = {"responsible": "person", "verdict": "true", "ref": tjp.DossierFolder.ACT, "act_ref": None,
                  "clause": None, "na_reason": None,
                  "quotes": [{"ref": tjp.DossierFolder.ACT, "literal_excerpt": evs[tjp.DossierFolder.ACT]}]}
        else:
            oc = {"responsible": "person", "verdict": "na", "ref": "E0001", "act_ref": None, "clause": None,
                  "na_reason": "gap", "quotes": [{"ref": "E0001", "literal_excerpt": evs["E0001"]}]}
        items.append({"behavior": c["name"], "finding": "visto", "occurrences": [oc]})
    jp._write_json(base / jp.JUDGMENT_FILE, {
        "schema": jp.JUDGMENT_SCHEMA, "conversation": dossier["conversation"], "dimension": d, "reading": reading,
        "catalog_version": dossier["catalog_version"], "judge_version": jp.JUDGE_VERSION, "judgments": items})


def subagent_transcript(path: Path, P: str, reading: str = "Revisão", start: str = "2026-11-18T10:00:00Z",
                        end: str = "2026-11-18T10:01:30Z"):
    """A made-up subagent transcript: response `m1` appears twice (the tool writes one block per line), the second
    with the larger output (D4); `m2` once, with the cache written in 5 minutes and 1 hour (D5); and one line with no
    id, which counts on its own."""
    usage1 = {"input_tokens": 10, "output_tokens": 100, "cache_read_input_tokens": 1000,
              "cache_creation_input_tokens": 5000}
    usage1b = dict(usage1, output_tokens=120)
    usage2 = {"input_tokens": 20, "output_tokens": 50, "cache_read_input_tokens": 6000, "cache_creation_input_tokens": 400,
              "cache_creation": {"ephemeral_5m_input_tokens": 300, "ephemeral_1h_input_tokens": 100}}
    usage3 = {"input_tokens": 1, "output_tokens": 1, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    lines = [
        {"type": "user", "timestamp": start,
         "message": {"role": "user", "content": f"{reading} da prática da pessoa, dimensão all, na pasta {P}."}},
        {"type": "assistant", "timestamp": "2026-11-18T10:00:20Z", "requestId": "r1",
         "message": {"id": "m1", "usage": usage1, "content": [{"type": "text", "text": "lendo"}]}},
        {"type": "assistant", "timestamp": "2026-11-18T10:00:21Z", "requestId": "r1",
         "message": {"id": "m1", "usage": usage1b, "content": [{"type": "tool_use", "name": "Read"}]}},
        {"type": "assistant", "timestamp": "2026-11-18T10:00:22Z",
         "message": {"usage": usage3, "content": [{"type": "text", "text": "sem id"}]}},
        {"type": "assistant", "timestamp": end, "requestId": "r2",
         "message": {"id": "m2", "usage": usage2, "content": [{"type": "text", "text": "ok 10"}]}},
    ]
    path.write_bytes("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in lines).encode("utf-8"))


class Consumption(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="consumption-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_dedup_by_id_keeps_the_largest_and_the_five_components(self):
        subagent_transcript(self.tmp / "agent-a.jsonl", "/x/people-1/points-out-the-error-t1")
        l = mp.read_transcript(self.tmp / "agent-a.jsonl")
        self.assertEqual([l[k] for k in mp.COMPONENTS], [31, 171, 7000, 5300, 100])
        self.assertEqual((l["responses"], l["seconds"]), (3, 90.0))
        self.assertEqual((l["reading"], l["dimension"], l["config"], l["case"]),
                         ("first", "all", "people-1", "points-out-the-error-t1"))

    def test_text_after_the_request_stays_out_of_the_folder(self):
        """Round 1's workflow put an instruction after the full stop, on the same line; the path has a dot and a space
        (a user with a dot, a folder with a space)."""
        path = self.tmp / "agent-e.jsonl"
        subagent_transcript(path, "C:/u/m.lima/Iniciativas IA/people-4/e92165e86236")
        text = path.read_bytes().decode("utf-8").replace("e92165e86236.", "e92165e86236. Ao terminar, responda só ok.")
        path.write_bytes(text.encode("utf-8"))
        l = mp.read_transcript(path)
        self.assertEqual((l["config"], l["case"], l["reading"]), ("people-4", "e92165e86236", "first"))

    def test_second_reading_and_what_is_not_a_judge(self):
        subagent_transcript(self.tmp / "agent-b.jsonl", "/x/people-4/c1", reading="Segunda leitura")
        self.assertEqual(mp.read_transcript(self.tmp / "agent-b.jsonl")["reading"], "second")
        (self.tmp / "agent-c.jsonl").write_bytes(b'{"type":"user","message":{"content":"outra coisa"}}\n')
        self.assertIsNone(mp.read_transcript(self.tmp / "agent-c.jsonl"))

    def test_cost_by_the_price_table_with_its_date(self):
        subagent_transcript(self.tmp / "agent-a.jsonl", "/x/people-1/points-out-the-error-t1")
        subagent_transcript(self.tmp / "agent-c.jsonl", "/x/people-1/points-out-the-error-t1",
                            reading="Segunda leitura")
        (self.tmp / "agent-d.jsonl").write_bytes(b'{"type":"user","message":{"content":"outra coisa"}}\n')
        lines = mp.consumption(self.tmp, PRICES)
        self.assertEqual(len(lines), 2)
        expected = (31 * 3 + 171 * 15 + 7000 * 0.3 + 5300 * 3.75 + 100 * 6) / 1_000_000
        self.assertAlmostEqual(lines[0]["cost"], expected, places=6)
        self.assertEqual(lines[0]["prices_date"], "2026-11-18")


def fake_result(P: Path, behavior: str, verdict: str | None, ref: str = "E0003", dimension: str = "verify",
                trigger: bool = True):
    """A minimal P for `score`: the context (only the triggers) and, when there is a verdict, the result."""
    jp._write_json(P / jp.CONTEXT_FILE, {"triggers": {d: trigger and d == dimension for d in jp.DIMENSIONS},
                                          "dossiers": []})
    if verdict is not None:
        jp._write_json(P / jp.RESULT_FILE, {"occurrences": [{"behavior": behavior, "verdict": verdict,
                                                                "ref": ref}]})


class Score(unittest.TestCase):
    KEY = {"cases": [
        {"case": "c-t", "behavior": "b-um", "dimension": "verify", "expected": "true", "accepted_acts": [],
         "holdout": True},
        {"case": "c-f", "behavior": "b-um", "dimension": "verify", "expected": "false", "accepted_acts": ["E0003"],
         "holdout": True},
        {"case": "c-n", "behavior": "b-um", "dimension": "verify", "expected": "na", "accepted_acts": [],
         "holdout": False},
    ]}

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="score-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_hit_wrong_false_act_and_recall(self):
        r4, r1 = self.tmp / "people-4", self.tmp / "people-1"
        fake_result(r4 / "c-t", "b-um", "true")
        fake_result(r4 / "c-f", "b-um", "false")
        fake_result(r1 / "c-t", "b-um", "false", trigger=False)
        fake_result(r1 / "c-f", "b-um", None)
        fake_result(r4 / "c-n", "b-um", "false")
        fake_result(r1 / "c-n", "b-um", None)
        r = mp.score({"people-4": r4, "people-1": r1}, self.KEY)
        self.assertEqual((r["cases"], r["holdout_cases"], r["runs"]), (3, 2, 1))
        self.assertEqual(r["by_behavior"]["b-um|people-4"],
                         {"cases": 3, "hits": 2, "wrong_false": 1, "right_act": 1, "no_result": 0})
        self.assertEqual(r["by_behavior_holdout"]["b-um|people-4"],
                         {"cases": 2, "hits": 2, "wrong_false": 0, "right_act": 1, "no_result": 0})
        self.assertEqual(r["by_behavior"]["b-um|people-1"],
                         {"cases": 3, "hits": 0, "wrong_false": 1, "right_act": 0, "no_result": 2})
        self.assertEqual(r["prefilter_recall"], {"cases": 4, "with_trigger": 3})
        self.assertEqual(r["provisional_measured"], {})  # 2 of 3 stays below 5/6
        self.assertEqual(r["mark"], "1 rodada")

    def test_holdout_only_round_without_second_reading(self):
        """Option (a): the case without P was not in the round; the scoreboard says how many ran, the mark and the ones
        left out."""
        r4, r1 = self.tmp / "people-4", self.tmp / "people-1"
        for root in (r4, r1):
            fake_result(root / "c-t", "b-um", "true")
            fake_result(root / "c-f", "b-um", "false")
        res = jp._read_json(r4 / "c-t" / jp.RESULT_FILE)
        jp._write_json(r4 / "c-t" / jp.RESULT_FILE, {**res, "no_second_reading": "rodada de medição, teto de 8M"})
        r = mp.score({"people-4": r4, "people-1": r1}, self.KEY, left_out_for_cost=["c-x"])
        self.assertEqual(r["cases_run"], {"b-um|people-1": 2, "b-um|people-4": 2})
        self.assertEqual(r["mark"], "1 rodada, só a prova, sem segunda leitura")
        self.assertEqual(r["left_out_for_cost"], ["c-x"])
        self.assertEqual(r["provisional_measured"]["b-um|people-4"]["mark"], r["mark"])
        self.assertEqual(r["by_behavior"]["b-um|people-4"]["no_result"], 0)

    def test_neutral_name_through_the_map_and_the_one_round_mark(self):
        r4 = self.tmp / "people-4"
        name_map = {"a1b2c3d4e5f6": "c-t", "0f0f0f0f0f0f": "c-f", "123456abcdef": "c-n"}
        for name, case in name_map.items():
            expected = next(c["expected"] for c in self.KEY["cases"] if c["case"] == case)
            fake_result(r4 / name, "b-um", expected)
        r = mp.score({"people-4": r4}, self.KEY, name_map=name_map)
        self.assertEqual(r["by_behavior"]["b-um|people-4"]["hits"], 3)
        self.assertEqual(r["provisional_measured"]["b-um|people-4"]["answer_key"], "not_validated")
        self.assertEqual(r["provisional_measured"]["b-um|people-4"]["runs"], 1)

    def test_folder_with_a_wrong_name_fails_loudly(self):
        with self.assertRaises(SystemExit):
            mp.score({"people-4-copia": self.tmp}, self.KEY)

    def test_wait_is_the_largest_judge_and_the_answer_key_apart(self):
        def l(cfg, case, reading, s):
            return {"config": cfg, "case": case, "reading": reading, "seconds": s, "cost": 0.5,
                    **{k: 1 for k in mp.COMPONENTS}}
        usage = [l("people-4", "real1", "first", 60), l("people-4", "real1", "first", 100),
                 l("people-4", "real1", "second", 30), l("people-4", "c-t", "first", 999)]
        g = mp.score({}, self.KEY, consumption_lines=usage)["spend"]
        self.assertEqual(g["people-4|real"]["mean_wait"], 130.0)
        self.assertEqual((g["people-4|real"]["agents"], g["people-4|real"]["cost"]), (3, 1.5))
        self.assertEqual(g["people-4|answer_key"]["mean_wait"], 999.0)


def scoreboard(a1: dict, a4: dict, spend: dict | None = None) -> dict:
    by = {}
    for b in a1:
        by[f"{b}|people-1"] = {"hits": a1[b]}
        by[f"{b}|people-4"] = {"hits": a4[b]}
    return {"by_behavior": by, "spend": spend or {}}


def spend(c1, w1, c4, w4) -> dict:
    return {"people-1|real": {"cost": c1, "mean_wait": w1}, "people-4|real": {"cost": c4, "mean_wait": w4}}


class Recommend(unittest.TestCase):
    def test_non_inferiority(self):
        self.assertTrue(mp.non_inferior(scoreboard({"a": 1, "b": 2}, {"a": 2, "b": 2})))
        self.assertFalse(mp.non_inferior(scoreboard({"a": 0, "b": 2}, {"a": 2, "b": 2})))  # 2 below in one behavior
        four = {k: 2 for k in "abcd"}
        self.assertFalse(mp.non_inferior(scoreboard({k: 1 for k in "abcd"}, four)))  # 4 below in total
        self.assertTrue(mp.non_inferior(scoreboard({"a": 1, "b": 1, "c": 1, "d": 2}, four)))  # 3 below

    def test_rule_written_in_advance(self):
        equal = ({"a": 2}, {"a": 2})
        self.assertEqual(mp.recommend(scoreboard({"a": 0}, {"a": 2}, spend(1, 10, 2, 20)))["judges"], 4)
        self.assertIsNone(mp.recommend(scoreboard(*equal))["judges"])  # D3: without the real ones, no decision
        self.assertIsNone(mp.recommend(scoreboard(*equal, {"people-1|real": {"cost": 1, "mean_wait": 1}}))["judges"])
        self.assertEqual(mp.recommend(scoreboard(*equal, spend(1, 10, 2, 20)))["judges"], 1)
        self.assertEqual(mp.recommend(scoreboard(*equal, spend(3, 30, 2, 20)))["judges"], 4)
        self.assertEqual(mp.recommend(scoreboard(*equal, spend(3, 10, 2, 20)))["judges"], 1)  # they diverge: D105


class YardstickD105(unittest.TestCase):
    def test_measured(self):
        expected = ["true", "false", "na", "na", "true", "false"]
        self.assertTrue(mp.d105_yardstick([expected] * 3, expected)["measured"])
        self.assertFalse(mp.d105_yardstick([expected] * 2, expected)["measured"])  # fewer than 3 rounds

    def test_false_in_the_majority_where_it_should_not_be(self):
        expected = ["true"] * 6
        wrong = ["false"] + ["true"] * 5
        r = mp.d105_yardstick([wrong] * 3, expected)
        self.assertEqual((r["correct"], r["wrong_false"], r["measured"]), (5, True, False))

    def test_unstable(self):
        expected = ["true"] * 6
        r = mp.d105_yardstick([expected, ["na", "na"] + ["true"] * 4, expected], expected)
        self.assertEqual((r["correct"], r["stable"], r["measured"]), (6, 4, False))


# ------------------------------------------------------------------------------------------------ run: the whole phase

class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="run-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.conversations, self.output = self.tmp / "conversas", self.tmp / "people-1"
        self.cid = contract.conversation_id("sessao-ficticia", FAKE_SALT)
        conversation = tjp.masked_conversation()  # with the header that `select` writes (the adapter)
        conversation[0]["source"] = dict(conversation[0]["source"], adapter="file")
        contract.write_jsonl(conversation, self.conversations / f"{self.cid}.jsonl")
        (self.tmp / "sal.txt").write_bytes(FAKE_SALT.encode("utf-8"))
        (self.tmp / "pessoa.txt").write_bytes(b"pessoa.ficticia\n")

    def cli(self, *args) -> tuple[int, list[str]]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = run_mod.main(list(args))
        return code, output.getvalue().splitlines()

    def judge_until_consolidated(self, verdicts: dict) -> list[str]:
        P = self.output / self.cid
        for d in jp._read_json(P / jp.CONTEXT_FILE)["dossiers"]:
            judge(P, d, verdicts=verdicts)
        _, screen = self.cli("consolidate", "--output", str(self.output))
        for line in (self.output / run_mod.SECOND_READINGS_FILE).read_bytes().decode("utf-8").splitlines():
            judge(P, line.split("\t")[0], "second", verdicts)
        return self.cli("consolidate", "--output", str(self.output))[1]

    def test_prepare_consolidate_and_export(self):
        code, screen = self.cli("prepare", "--conversations", str(self.conversations), "--output", str(self.output),
                                "--judges", "1")
        self.assertEqual((code, screen), (0, ["conversations: 1", "dossiers: 1"]))
        dossiers = (self.output / run_mod.DOSSIERS_FILE).read_bytes().decode("utf-8").splitlines()
        self.assertEqual([l.split("\t")[0] for l in dossiers], [jp.ALL])
        screen = self.judge_until_consolidated({"person-points-out-the-error": "true"})
        self.assertIn("consolidated: 1", screen)
        path = self.tmp / "consolidado.jsonl"
        code, screen = self.cli("export", "--output", str(self.output), "--salt", str(self.tmp / "sal.txt"),
                                "--person", str(self.tmp / "pessoa.txt"), "--path", str(path),
                                "--judged-at", "2026-11-18T12:00:00Z")
        self.assertEqual(code, 0)
        lines = contract.read_jsonl(path)
        self.assertEqual(contract.validate_consolidated(lines), [])
        self.assertEqual(screen[0], "conversations: 1")
        res = jp._read_json(self.output / self.cid / jp.RESULT_FILE)
        confirmed = sum(o["confirmed"] for o in res["occurrences"])
        self.assertEqual(sum(l["type"] == "occurrence" for l in lines), confirmed)
        self.assertTrue(all(l["person_id"] == contract.person_id("pessoa.ficticia", FAKE_SALT) for l in lines))
        raw = path.read_bytes().decode("utf-8")
        for forbidden in ("pessoa.ficticia", "sessao-ficticia", "trecho", "achado"):
            self.assertNotIn(forbidden, raw)
        # D117 (product decision, 2026-11-25): text goes only in the two fields, the quote and the judgment's finding
        # ("visto", here), and in no other
        for l in lines:
            outside = {k: v for k, v in l.items() if k not in ("evidence", "rationale")}
            self.assertNotIn("visto", json.dumps(outside, ensure_ascii=False))
        self.assertTrue(all(l.get("rationale") == "visto" for l in lines if l["type"] == "occurrence"
                            and l["judged_by"] == "model"))
        code, screen = self.cli("report", "--consolidated", str(path), "--folder", str(self.tmp / "relatorios"))
        self.assertEqual((code, screen), (0, ["reports: 1"]))
        text = (self.tmp / "relatorios" / "conversation-01.md").read_bytes().decode("utf-8")
        self.assertNotIn(self.cid, text)
        with self.assertRaises(ValueError):  # inside git, it does not write
            self.cli("report", "--consolidated", str(path), "--folder", str(ROOT / "do-not-write-here"))
        self.assertFalse((ROOT / "do-not-write-here").exists())

    def test_export_leaves_out_the_incomplete_and_the_name_that_is_not_an_hmac(self):
        self.cli("prepare", "--conversations", str(self.conversations), "--output", str(self.output), "--judges", "4")
        shutil.copytree(self.output / self.cid, self.output / "caso-do-gabarito")
        self.cli("consolidate", "--output", str(self.output))  # no judgment: incomplete
        self.assertEqual(run_mod.export(self.output, contract.person_id("p", FAKE_SALT), "2026-11-18T12:00:00Z"),
                         [])

    def test_without_second_reading_only_measures_counts_what_was_left_out_and_does_not_export(self):
        """Decision C of the orchestrator: the round without the second reading never loads; the screen says how many
        `false` were left out."""
        self.cli("prepare", "--conversations", str(self.conversations), "--output", str(self.output), "--judges", "1")
        P = self.output / self.cid
        for d in jp._read_json(P / jp.CONTEXT_FILE)["dossiers"]:
            judge(P, d, verdicts={"person-points-out-the-error": "false"})
        # C2 (3e-r2): without `false`, the conversation only goes to the second reading if it falls in the 1-in-3
        # sample; here, it does
        with mock.patch.object(jp, "conversation_in_sample", return_value=True):
            code, screen = self.cli("consolidate", "--output", str(self.output), "--no-second-reading",
                                    "medição, teto fictício")
        self.assertEqual(code, 0)
        count = dict(l.split(": ") for l in screen)
        res = jp._read_json(P / jp.RESULT_FILE)
        left_out = [o for o in res["occurrences"] if not o["confirmed"]]
        self.assertTrue(left_out)  # the case needs one chosen without the second reading
        self.assertEqual((int(count["unconfirmed_without_second"]), int(count["false_without_second"])),
                         (len(left_out), sum(o["verdict"] == "false" for o in left_out)))
        path = self.tmp / "consolidado.jsonl"
        with self.assertRaises(SystemExit) as e:
            self.cli("export", "--output", str(self.output), "--salt", str(self.tmp / "sal.txt"),
                     "--person", str(self.tmp / "pessoa.txt"), "--path", str(path),
                     "--judged-at", "2026-11-18T12:00:00Z")
        self.assertEqual(str(e.exception.code), run_mod.NO_SECOND_READING_NO_LOAD)
        self.assertFalse(path.exists())

    def test_estimate_and_the_cap(self):
        self.cli("prepare", "--conversations", str(self.conversations), "--output", str(self.output), "--judges", "4")
        n = len(jp._read_json(self.output / self.cid / jp.CONTEXT_FILE)["dossiers"])
        code, screen = self.cli("measure", "--estimate", "--output", str(self.output))
        self.assertEqual(code, 0)
        self.assertEqual(screen[0], f"subagents, worst case: {2 * n}")
        tokens = int(screen[1].split(": ")[1].split(" ")[0])
        self.assertEqual(screen[2], f"tokens in 3 runs: {3 * tokens}")
        self.assertEqual(screen[-1], "cap: ok")
        with mock.patch.object(mp, "TOKEN_CAP", 1):
            code, screen = self.cli("measure", "--estimate", "--output", str(self.output))
        self.assertEqual((code, screen[-1]), (2, "cap: over, do not run"))
        # option (a): only the first reading, half the agents and the tokens
        code, screen = self.cli("measure", "--estimate", "--first-only", "--output", str(self.output))
        self.assertEqual(screen[0], f"subagents, first reading only: {n}")
        self.assertEqual(2 * int(screen[1].split(": ")[1].split(" ")[0]), tokens)

    def test_estimate_adds_the_fixed_cost_of_the_agent_type(self):
        self.cli("prepare", "--conversations", str(self.conversations), "--output", str(self.output), "--judges", "4")
        w, e = mp.estimate([self.output]), mp.estimate([self.output], agent_type="explore")
        difference = mp.FIXED_BY_TYPE["workflow"] - mp.FIXED_BY_TYPE["explore"]
        self.assertEqual(w["tokens"] - e["tokens"], w["subagents"] * difference)
        self.assertGreaterEqual(w["tokens"], w["subagents"] * mp.FIXED_BY_TYPE["workflow"])
        code, screen = self.cli("measure", "--estimate", "--agent-type", "explore", "--output", str(self.output))
        self.assertEqual(int(screen[1].split(": ")[1].split(" ")[0]), mp.estimate(
            [self.output], run_mod.HERE / "people-judge.md", agent_type="explore")["tokens"])
        with self.assertRaises(ValueError):
            mp.estimate([self.output], agent_type="outro")

    def test_calibrated_estimate_uses_the_measured_product(self):
        self.cli("prepare", "--conversations", str(self.conversations), "--output", str(self.output), "--judges", "4")
        c = mp.estimate([self.output], agent_type="explore", product_per_agent=32_000)
        self.assertEqual(c["tokens"], c["subagents"] * (mp.FIXED_BY_TYPE["explore"] + 32_000))
        only = mp.estimate([self.output], first_only=True, agent_type="explore", product_per_agent=32_000)
        self.assertEqual(2 * only["tokens"], c["tokens"])
        code, screen = self.cli("measure", "--estimate", "--agent-type", "explore", "--product-per-agent", "32000",
                                "--output", str(self.output))
        self.assertEqual(int(screen[1].split(": ")[1].split(" ")[0]), c["tokens"])
        for bad in (0, -1, 3.5):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                mp.estimate([self.output], product_per_agent=bad)

    def test_estimate_reads_the_dossier_s_files(self):
        """The dossier with excerpts reads events-excerpts.jsonl: that is the one that goes into the count."""
        self.cli("prepare", "--conversations", str(self.conversations), "--output", str(self.output), "--judges", "1")
        before = mp.estimate([self.output])["tokens"]
        P = self.output / self.cid
        if jp._read_json(P / jp.ALL / jp.DOSSIER_FILE)["events"] != jp.EXCERPT_EVENTS_FILE:
            self.skipTest("the test conversation has no trigger in verify nor in own")
        with open(P / jp.EXCERPT_REST_FILE, "ab") as f:
            f.write(b"x" * 40000)
        self.assertGreater(mp.estimate([self.output])["tokens"], before)

    def round_answer_key(self) -> tuple[Path, Path]:
        conversations, name_map = self.tmp / "gabarito-rodada", self.tmp / "local" / "map.json"
        (self.tmp / "sal-rodada.txt").write_bytes(b"cd" * 32)
        code, screen = self.cli("answer-key", "--conversations", str(conversations), "--run-salt",
                                str(self.tmp / "sal-rodada.txt"), "--map-file", str(name_map))
        self.assertEqual((code, screen), (0, ["cases: 100"]))
        return conversations, name_map

    def test_judge_never_sees_the_case_id(self):
        """D1 of 7a: no file in P, no request and no header carries the case id nor the suffix that tells the expected
        verdict (`-t1`, `-f2`, `-n1`)."""
        conversations, name_map = self.round_answer_key()
        ids = {c["case"] for c in answer_key()["cases"]}
        self.assertEqual(set(jp._read_json(name_map).values()), ids)
        for cfg, judges in (("people-4", "4"), ("people-1", "1")):
            self.cli("prepare", "--conversations", str(conversations), "--output", str(self.tmp / cfg), "--judges",
                     judges)
        texts = []
        for path in list(conversations.rglob("*")) + list((self.tmp / "people-4").rglob("*")) + \
                list((self.tmp / "people-1").rglob("*")):
            if path.is_file():
                texts.append(str(path) + "\n" + path.read_bytes().decode("utf-8"))
        for cfg in ("people-4", "people-1"):  # the requests the orchestrator builds, from the dossier list
            for line in (self.tmp / cfg / run_mod.DOSSIERS_FILE).read_bytes().decode("utf-8").splitlines():
                d, P = line.split("\t")
                texts.append(f"Revisão da prática da pessoa, dimensão {d}, na pasta {P}.")
        self.assertGreater(len(texts), 120)
        for t in texts:
            seen = t.replace(str(self.tmp), "")  # the test's temporary folder is not the judge's
            self.assertIsNone(run_mod.ID_SUFFIX.search(seen))
            self.assertFalse([i for i in ids if i in seen])

    def test_map_stays_out_of_git(self):
        (self.tmp / "sal-rodada.txt").write_bytes(b"cd" * 32)
        with self.assertRaises(SystemExit):
            run_mod.neutral_answer_key(self.tmp / "c", b"cd" * 32, ROOT / "do-not-write-here" / "map.json")
        self.assertFalse((ROOT / "do-not-write-here").exists())

    def test_measure_score_on_the_command_line(self):
        _, name_map = self.round_answer_key()
        case = {v: k for k, v in jp._read_json(name_map).items()}
        r4, r1 = self.tmp / "people-4", self.tmp / "people-1"
        for c in answer_key()["cases"]:
            fake_result(r4 / case[c["case"]], c["behavior"], c["expected"], dimension=c["dimension"])
            fake_result(r1 / case[c["case"]], c["behavior"], c["expected"], dimension=c["dimension"])
        usage = self.tmp / "consumo.jsonl"
        contract.write_jsonl([{"config": cfg, "case": "real1", "reading": "first", "seconds": s, "cost": cu,
                               **{k: 1 for k in mp.COMPONENTS}}
                              for cfg, s, cu in (("people-4", 60, 2.0), ("people-1", 50, 1.0))], usage)
        res = self.tmp / "placar.json"
        code, screen = self.cli("measure", "--score", "--output", str(r4), "--output", str(r1),
                                "--usage", str(usage), "--map-file", str(name_map), "--result", str(res))
        self.assertEqual(code, 0)
        self.assertEqual(screen[0], "cases: 100 (holdout: 20); runs: 1; mark: 1 rodada")
        self.assertTrue(any(l.startswith("person-points-out-the-error|people-1: 10/10 (holdout 2/2; wrong false 0,")
                            and l.endswith("provisionally measured (1 rodada, answer key not validated)") for l in screen))
        self.assertEqual(jp._read_json(res)["cases_run"]["person-points-out-the-error|people-4"], 10)
        _, left_out = self.cli("measure", "--score", "--output", str(r4), "--output", str(r1), "--map-file",
                               str(name_map), "--left-out-for-cost", "points-out-the-error-f2,checks-before-using-t2")
        self.assertEqual(left_out[1], "left out of the run for cost: checks-before-using-t2, points-out-the-error-f2")
        self.assertEqual(screen[-1], "recommendation (the product owner chooses): 1 judge(s); não-inferior, e não custa "
                                     "nem espera mais")
        self.assertEqual(jp._read_json(res)["recommendation"]["judges"], 1)
        for line in screen:  # only behavior names and numbers
            self.assertNotIn("trecho", line)
        with self.assertRaises(SystemExit):  # D3: the folder with another name
            self.cli("measure", "--score", "--output", str(self.tmp / "local"))

    def test_measure_the_consumption(self):
        sub = self.tmp / "subagents"
        sub.mkdir()
        subagent_transcript(sub / "agent-a.jsonl", str(self.output / self.cid))
        prices = self.tmp / "precos.json"
        prices.write_bytes(json.dumps(PRICES).encode("utf-8"))
        code, screen = self.cli("measure", "--subagents", str(sub), "--prices", str(prices),
                                "--usage", str(self.tmp / "consumo.jsonl"))
        self.assertEqual((code, screen), (0, ["agents: 1"]))
        self.assertEqual(contract.read_jsonl(self.tmp / "consumo.jsonl")[0]["config"], "people-1")


if __name__ == "__main__":
    unittest.main()
