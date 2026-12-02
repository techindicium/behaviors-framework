"""The blind discovery (D108). Made-up data only; no network and no clock.

What this proves: the blindness; the sample, with the signal only in what the person put in; the code's checks; the
groups, the variations and `already_in_catalog`; the risk, which the Installation can only harden; the queue and the
critical alert without a person; erasure; the draft in calibration; the individual occurrence; and the manual mode
equal to the automatic one. The test reads the rows with the table's columns (`discovery.from_table`)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE
sys.path.insert(0, str(PEOPLE))

import catalog  # noqa: E402
import discovery as d  # noqa: E402
import model  # noqa: E402
import people_tables as tp  # noqa: E402
from adapters import sqlite  # noqa: E402

SALT = b"sal-de-teste-da-descoberta"
CAT = catalog.load()
NAMES = [c["name"] for c in CAT]
AT = "2026-10-20T03:00:00Z"
AT_2 = "2026-10-27T03:00:00Z"


def hex_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def person(n: int) -> str:
    return hex_digest(f"pessoa-ficticia-{n}")


def events(*utterances, assistant=(), extra=()) -> list[dict]:
    evs, n = [], 0
    for f in utterances:
        n += 1
        evs.append({"id": f"E{n:04d}", "type": "person_message", "via": "chat", "text": f, "step": None,
                    "at": "2026-10-12T10:00:00Z"})
        if assistant:
            n += 1
            evs.append({"id": f"E{n:04d}", "type": "assistant_message", "text": assistant[0], "step": None})
    for ev in extra:
        n += 1
        evs.append({**ev, "id": f"E{n:04d}", "step": None})
    return evs


def conversation(seed: str, who: int, event_lines: list[dict], day: str = "2026-10-12") -> dict:
    header = {"schema": "conversation/2", "type": "header", "person_id": person(who),
              "mask": {"version": "4", "applied": True, "types": [], "counts": {}}}
    return {"conversation_id": hex_digest(f"conversa-{seed}"), "person_id": person(who), "day": day,
            "lines": [header] + event_lines}


UTTERANCES = ("Faça o resumo da semana e mande direto pro pessoal.", "Coloque as datas em ordem.",
              "Tire as linhas repetidas.", "Pode mandar agora.")


def seeds(sampled: bool, n: int, prefix: str = "s") -> list[str]:
    """`n` seeds whose `conversation_id` the hash draws (or does not draw)."""
    found, i = [], 0
    while len(found) < n:
        s = f"{prefix}{i}"
        if d.sampled(hex_digest(f"conversa-{s}")) == sampled:
            found.append(s)
        i += 1
    return found


def pattern(name: str = "envia-sem-revisar", side: str = "risky",
            risk: str = "unchecked_irreversible_action", **change) -> dict:
    p = {"name": name, "intent": "Seguir adiante com algo produzido pela IA sem olhar o resultado.",
         "trigger": "Quando a entrega vai a outras pessoas.", "action": "Pediu o envio imediato.",
         "situation": "Um relatório recorrente.", "side": side, "why": "Erros chegam a quem recebe.",
         "mode": "Falha: segue sem leitura. Proof: o pedido de envio vem logo depois.", "risk_type": risk,
         "quotes": [{"ref": "E0001", "literal_excerpt": "mande direto"}]}
    p.update(change)
    return p


class Destination:
    """An in-memory destination with only what the discovery uses. Keeps the tables as they come out (in English)."""

    def __init__(self, people=()):
        self.occ, self.published, self.people = {}, None, [{"person_id": p, "team_id": t} for p, t in people]

    def write_discovery_observations(self, rows):
        for l in rows:
            self.occ[(l["variation_id"], l["conversation_id"])] = dict(l)

    def discovery_observations(self):
        return [self.occ[k] for k in sorted(self.occ)]

    def publish_discovery(self, data):
        self.published = json.loads(json.dumps(data))

    def discovery_for_enablement(self):
        return json.loads(json.dumps(self.published or {}))

    def individual_tables(self):
        return {"person": self.people}


def teams_of(dest: Destination) -> dict:
    return {p["person_id"]: p["team_id"] for p in dest.people}


def new_rows(published: dict) -> list[dict]:
    """The `new_behavior` table, with its columns."""
    return [d.from_table(r, d.NEW_BEHAVIOR_COLUMNS) for r in published["new_behavior"]]


def variation_rows(published: dict) -> list[dict]:
    """The `new_behavior_variation` table, with its columns."""
    return [d.from_table(r, d.VARIATION_COLUMNS) for r in published["new_behavior_variation"]]


def variants(published: dict) -> list[dict]:
    """The variations of a new or catalog behavior: the window rows that are not the original."""
    return [f for f in variation_rows(published) if f["slice"] == "window" and f["relation"] != "original"]


def group(title="envia-sem-revisar", risk="unchecked_irreversible_action", side="risky",
          status="new") -> dict:
    return {"title": title, "description": "Seguir adiante sem olhar.", "side": side, "risk_type": risk,
            "first_month": "2026-10-01", "status": status, "catalog_behavior": None, "decision_reason": None,
            "decided_on": None, "in_review_since": None,
            "skeleton": {"trigger": "g", "action": "a", "situation": "s", "mode": "Falha. Proof: p."}}


def occ(cand, conv, gid, who, reason="sample", day="2026-10-12"):
    """An occurrence row (what `recount` reads)."""
    return {"variation_id": cand, "conversation_id": hex_digest(conv), "new_behavior_id": gid, "person_id": person(who),
            "reason": reason, "event_refs": "E0001", "day": day, "loaded_at": AT}


def occ_row(*args, **kwargs):
    """The same occurrence as a `new_behavior_observation` row (what the destination writes)."""
    return d.to_table(occ(*args, **kwargs), d.OBSERVATION_COLUMNS)


class Blindness(unittest.TestCase):
    def setUp(self):
        self.c = conversation("cega", 1, events(*UTTERANCES, assistant=("Pronto.",)))

    def _no_catalog_nor_level(self, request: str):
        for name in NAMES:
            self.assertNotIn(name, request)
        for level in d.RISK_LEVELS:
            self.assertIsNone(re.search(rf"\b{level}\b", request), level)
        for kind in d.RISK_TYPES:  # only the list of types goes
            self.assertIn(f"`{kind}`", request)

    def test_observer_request_is_blind(self):
        self._no_catalog_nor_level(d.observer_request(self.c["lines"]))

    def test_requests_carry_the_output_language(self):
        """The conversation may be pt or en; the agent writes the draft, the `why` and the `reason` in the configured
        language (`texts/<language>.json`), and the quotes stay in the conversation's language."""
        cand = {**pattern(), "candidate_id": "c-x"}
        for language in ("pt", "en"):
            line = d.model_mod.text("discovery.output_language", language)
            for request in (d.observer_request(self.c["lines"], language),
                            d.skeptic_request(self.c["lines"], [pattern()], language=language),
                            d.classifier_request(cand, CAT, [], language=language),
                            d.merge_request(cand, [], language)):
                self.assertIn("## The language\n\n" + line, request)
        self.assertIn("in English", d.model_mod.text("discovery.output_language", "en"))
        self.assertIn("em português", d.model_mod.text("discovery.output_language", "pt"))
        for stage in ("observer", "skeptic", "classifier"):
            self.assertIn("in English, in Portuguese or in both",
                          (d.AGENTS / f"{stage}.md").read_bytes().decode("utf-8"), stage)

    def test_skeptic_request_is_blind_and_has_no_why(self):
        request = d.skeptic_request(self.c["lines"], [pattern()])
        self._no_catalog_nor_level(request)
        self.assertNotIn("why", request)
        self.assertNotIn("Erros chegam a quem recebe", request)

    def test_classifier_sees_the_catalog(self):
        cand = {**pattern(), "candidate_id": "c-x"}
        self.assertIn(NAMES[0], d.classifier_request(cand, CAT, []))

    def test_no_risk_type_shares_a_word_with_the_catalog(self):
        """No exception at all: a risk type never shares a meaningful word with a catalog behavior name."""
        stopwords = {"de", "da", "do", "dos", "das", "e", "o", "a", "os", "as", "sem", "com", "em", "no", "na", "para",
                     "por", "que", "pessoa",
                     # the catalog names are in English
                     "the", "to", "and", "of", "out", "what", "before", "person"}
        found = set()
        for kind in d.RISK_TYPES:
            for name in NAMES:
                if (set(kind.split("_")) - stopwords) & (set(name.split("-")) - stopwords):
                    found.add((kind, name))
        self.assertEqual(found, set())

    def test_instruction_example_is_not_from_the_catalog(self):
        text = (d.AGENTS / "observer.md").read_bytes().decode("utf-8")
        example = text.split("Example:")[1].split("\n")[0].casefold()
        for word in ("senha", "password"):
            self.assertNotIn(word, example)
        for name in NAMES:
            self.assertNotIn(name, example)
            self.assertNotIn(name.removeprefix("person-").replace("-", " "), example)


class Sample(unittest.TestCase):
    def test_draw_only_with_judged_and_four_utterances(self):
        yes, no = seeds(True, 2), seeds(False, 1)
        cs = [conversation(yes[0], 1, events(*UTTERANCES)), conversation(yes[1], 2, events(*UTTERANCES[:3])),
              conversation(no[0], 3, events(*UTTERANCES))]
        judged = {c["conversation_id"] for c in cs}
        chosen, summary = d.sample(cs, judged)
        self.assertEqual([(e["conversation_id"], e["reason"]) for e in chosen], [(cs[0]["conversation_id"], "sample")])
        self.assertEqual(d.sample(cs, set())[0], [])  # without judging, nothing from the draw
        self.assertEqual(summary["by_draw"], 1)
        self.assertEqual(d.sample(list(reversed(cs)), judged)[0], chosen)  # the same input, the same sample

    def test_persons_signal_always_enters_even_with_two_utterances(self):
        (s,) = seeds(False, 1)
        c = conversation(s, 1, events("Use esta chave: [credential]", "Obrigado."))
        chosen, summary = d.sample([c])
        self.assertEqual([e["reason"] for e in chosen], ["signal"])
        self.assertEqual(summary["by_signal"], 1)

    def test_what_only_the_assistant_wrote_is_not_a_signal(self):
        (s,) = seeds(False, 1)
        c = conversation(s, 1, events("Escreva um convite.", assistant=("Envie para [email] e [document].",)))
        self.assertEqual(d.sample([c])[0], [])
        self.assertEqual(d.signal(c["lines"]), {"credential": 0, "document": 0, "email": 0})

    def test_read_the_person_asked_for_counts_and_one_the_assistant_chose_does_not(self):
        (s,) = seeds(False, 1)
        read = [{"type": "tool_call", "tool": "Read", "summary": "file: C:/[user]/dados/contatos.csv",
                 "tool_use_id": "t1"},
                {"type": "tool_returned", "tool": "Read", "tool_use_id": "t1",
                 "text": "nome;contato\n[person-1];[email]"}]
        unprompted = [{"type": "tool_call", "tool": "Read", "summary": "file: C:/[user]/dados/outra.csv",
                       "tool_use_id": "t2"},
                      {"type": "tool_returned", "tool": "Read", "tool_use_id": "t2", "text": "[email]"}]
        asked = conversation(s, 1, events("Leia o contatos.csv e conte as linhas.", extra=read))
        not_asked = conversation(s, 1, events("Conte as linhas da pasta.", extra=unprompted))
        self.assertEqual(d.signal(asked["lines"])["email"], 1)
        self.assertEqual(d.signal(not_asked["lines"])["email"], 0)
        self.assertEqual(len(d.sample([asked])[0]), 1)
        self.assertEqual(d.sample([not_asked])[0], [])

    def test_drawn_conversation_with_signal_counts_as_draw(self):
        (s,) = seeds(True, 1)
        c = conversation(s, 1, events("Use [credential] aqui.", *UTTERANCES[1:]))
        self.assertEqual(d.sample([c], {c["conversation_id"]})[0][0]["reason"], "sample")


class Checks(unittest.TestCase):
    def setUp(self):
        self.c = {**conversation("conf", 1, events(*UTTERANCES, assistant=("Pronto, enviei o resumo da semana.",))),
                  "reason": "sample"}

    def _close(self, p, terms=()):
        return d.close_debate(self.c, {"patterns": [p]}, {"decisions": [{"decision": "kept", "reason": "ok"}]},
                              terms, SALT)

    def test_good_pattern_becomes_a_candidate(self):
        cands, counts = self._close(pattern())
        self.assertEqual(counts["candidates"], 1)
        self.assertEqual(cands[0]["event_refs"], ["E0001"])
        self.assertNotIn("why", cands[0])

    def test_evidence_is_literal(self):
        for quote in ({"ref": "E0999", "literal_excerpt": "mande direto"}, {"ref": "E0001", "literal_excerpt": "envie já"}):
            with self.subTest(quote["ref"]):
                cands, counts = self._close(pattern(quotes=[quote]))
                self.assertEqual((cands, counts["rejected_by_evidence"]), ([], 1))

    def test_five_word_copy_is_rejected_and_counted(self):
        """The rule is 5 words in a row, after normalizing (case, accents and punctuation)."""
        for act in ("Pediu: faça o resumo da semana.", "Pediu: FACA, o resumo... da semana!"):
            with self.subTest(act):
                cands, counts = self._close(pattern(action=act))
                self.assertEqual((cands, counts["rejected_by_copy"]), ([], 1))

    def test_short_banal_overlap_passes(self):
        """Four words in common are not a copy."""
        for act in ("Pediu o resumo da semana.", "Pediu as datas em ordem."):
            with self.subTest(act):
                cands, counts = self._close(pattern(action=act))
                self.assertEqual((len(cands), counts["rejected_by_copy"]), (1, 0))

    def test_common_word_team_is_forbidden_only_in_context(self):
        terms = d.forbidden_terms(["comercial", "time-ficticio-2"])
        cases = {"Fechamento comercial do mês.": 0, "Pedido do time comercial.": 1, "Na área comercial.": 1,
                 "Para a equipe comercial.": 1, "No time ficticio 2.": 1}
        for value, refused in cases.items():
            with self.subTest(value):
                cands, counts = self._close(pattern(situation=value), terms)
                self.assertEqual((len(cands), counts["rejected_by_term"]), (1 - refused, refused))

    def test_skeptic_receives_the_terms_and_stays_blind(self):
        terms = d.forbidden_terms(["comercial"], {"forbidden_terms": ["sistema de folha"]})
        request = d.skeptic_request(self.c["lines"], [pattern()], terms)
        self.assertIn("## The terms forbidden", request)
        self.assertIn("time comercial", request)
        self.assertIn("sistema de folha", request)
        for name in NAMES:
            self.assertNotIn(name, request)
        self.assertNotIn("## The terms forbidden", d.skeptic_request(self.c["lines"], [pattern()]))
        for t in terms:  # the list never carries anything from the catalog
            self.assertFalse(any(" ".join(t) in name.replace("-", " ") for name in NAMES), t)

    def test_paraphrase_with_personal_data_is_rejected(self):
        for field, value in (("situation", "Manda a contato@exemplo.invalid."), ("action", "Fala com Roberta Quintela.")):
            with self.subTest(field):
                cands, counts = self._close(pattern(**{field: value}))
                self.assertEqual((cands, counts["rejected_by_data"]), ([], 1))

    def test_paraphrase_with_team_or_installation_term_is_rejected(self):
        terms = d.forbidden_terms(["time-ficticio-2"], {"forbidden_terms": ["sistema de folha"]})
        for value in ("No time ficticio 2.", "Na planilha do sistema de folha."):
            with self.subTest(value):
                cands, counts = self._close(pattern(situation=value), terms)
                self.assertEqual((cands, counts["rejected_by_term"]), ([], 1))

    def test_skeptic_discards_and_rewrites(self):
        obs = {"patterns": [pattern(), pattern(name="segundo")]}
        skeptic = {"decisions": [{"decision": "discarded", "reason": "genérico"},
                                 {"decision": "rewritten", "reason": "mais preciso",
                                  "pattern": pattern(name="reescrito", risk="none", side="good")}]}
        cands, counts = d.close_debate(self.c, obs, skeptic, (), SALT)
        self.assertEqual(counts["discarded_by_skeptic"], 1)
        self.assertEqual([(c["name"], c["risk_type"]) for c in cands], [("reescrito", "none")])

    def test_bad_format_comes_back_as_an_error(self):
        self.assertTrue(d.observer_errors(json.dumps({"patterns": [pattern(risk="outro")]})))
        self.assertTrue(d.observer_errors(json.dumps({"patterns": [pattern()] * 6})))
        self.assertEqual(d.observer_errors(json.dumps({"patterns": [pattern()]})), [])
        self.assertTrue(d.skeptic_errors(json.dumps({"decisions": []}), 1))
        self.assertTrue(d.classifier_errors(json.dumps({"class": "variation_of", "target": "g-x"}), [], NAMES))
        self.assertEqual(d.classifier_errors(json.dumps({"class": "already_in_catalog", "target": NAMES[0],
                                                         "reason": "O mesmo ato de conferir antes de seguir."}),
                                             [], NAMES), [])
        # the fit reason is required and is one sentence
        for reason in (None, "", "x" * (d.MAX_REASON + 1)):
            with self.subTest(reason=reason):
                self.assertTrue(d.classifier_errors(json.dumps({"class": "new", "target": None, "reason": reason}),
                                                    [], NAMES))

    def test_ids_do_not_lead_back_to_the_conversation_without_the_salt(self):
        cands, _ = self._close(pattern())
        state = d.new_state()
        row = d.apply_classification(state, cands[0], {"class": "new", "target": None}, SALT, AT)
        ids = {cands[0]["candidate_id"], row["variation_id"], row["new_behavior_id"]}
        cid = self.c["conversation_id"]
        for n in range(1, 6):
            h = hex_digest(f"{cid}|{n}")
            self.assertFalse(any(h[:16] in i for i in ids))
        self.assertTrue(row["new_behavior_id"].startswith("g-"))


class Risk(unittest.TestCase):
    def test_installation_can_only_harden(self):
        table, loosened = d.level_table({"risk": {"company_rule": "critical", "credential": "low"}})
        self.assertEqual((table["company_rule"], table["credential"], loosened), ("critical", "critical", 1))
        self.assertEqual(d.level_table()[0], d.RISK_LEVEL)

    def test_unknown_type_or_level_is_refused(self):
        for config in ({"risk": {"senha_fraca": "high"}}, {"risk": {"credential": "gravissimo"}}):
            with self.subTest(config), self.assertRaises(ValueError):
                d.level_table(config)

    def test_level_order_and_the_constant(self):
        self.assertEqual(d.RISK_LEVELS, ("critical", "high", "medium", "low"))
        self.assertEqual(set(d.RISK_LEVEL), set(d.RISK_TYPES))

    def test_group_inherits_the_worst_level(self):
        state = d.new_state()
        state["new_behaviors"]["g-1"] = group(risk="none")
        state["variations"]["v-1"] = {**group(risk="credential"), "new_behavior_id": "g-1", "relation": "variation"}
        counts = d.recount(state, [occ("g-1", "a", "g-1", 1), occ("v-1", "b", "g-1", 2)], {}, d.RISK_LEVEL)
        self.assertEqual((counts["g-1"]["risk_type"], counts["g-1"]["risk_level"]), ("credential", "critical"))


class Counting(unittest.TestCase):
    def test_side_counts_only_the_draw(self):
        """Ten conversations with a signal, all bad practice, plus a draw that is half good practice: mixed."""
        state = d.new_state()
        state["new_behaviors"]["g-1"] = group(side="risky")
        state["variations"]["v-boa"] = {**group(side="good"), "new_behavior_id": "g-1", "relation": "variation"}
        obs = [occ("g-1", f"sinal{i}", "g-1", 10 + i, "signal") for i in range(10)]
        obs += [occ("g-1", "sorteio-a", "g-1", 1), occ("v-boa", "sorteio-b", "g-1", 2)]
        counts = d.recount(state, obs, {}, d.RISK_LEVEL)["g-1"]
        self.assertEqual((counts["side"], counts["sampled_occurrences"], counts["signal_occurrences"]), ("mixed", 2, 10))
        self.assertEqual(counts["people"], 12)  # visibility counts both

    def test_occurrences_sum_the_original_and_the_variations(self):
        state = d.new_state()
        state["new_behaviors"]["g-1"] = group()
        state["variations"]["v-1"] = {**group(), "new_behavior_id": "g-1", "relation": "duplicate"}
        obs = [occ("g-1", "a", "g-1", 1), occ("v-1", "b", "g-1", 2), occ("v-1", "c", "g-1", 2)]
        counts = d.recount(state, obs, {person(1): "time-ficticio-1", person(2): "time-ficticio-2"},
                           d.RISK_LEVEL)["g-1"]
        self.assertEqual((counts["sampled_occurrences"], counts["people"], counts["teams"]), (3, 2, 2))


class QueueAndAlert(unittest.TestCase):
    def _state(self, critical_people=1, open_people=3):
        state = d.new_state()
        state["new_behaviors"]["g-critico"] = group(title="cola-chave-no-pedido", risk="credential")
        state["new_behaviors"]["g-medio"] = group(title="decide-sem-checar", risk="unverified_decision")
        state["new_behaviors"]["g-alto"] = group(title="envia-sem-revisar")
        state["new_behaviors"]["g-poucos"] = group(title="pouca-gente", risk="company_rule")
        obs = [occ_row("g-critico", f"k{i}", "g-critico", 90 + i, "signal") for i in range(critical_people)]
        obs += [occ_row("g-medio", f"m{i}", "g-medio", 1 + i) for i in range(open_people + 2)]
        obs += [occ_row("g-alto", f"a{i}", "g-alto", 20 + i) for i in range(open_people)]
        obs += [occ_row("g-poucos", "p0", "g-poucos", 40)]
        dest = Destination([(person(n), "time-ficticio-1") for n in range(1, 100)])
        dest.write_discovery_observations(obs)
        return state, dest

    def test_alert_held_until_five_people_in_the_sample(self):
        state, dest = self._state()
        state["alerts"]["people_since"] = [person(n) for n in range(4)]
        r = d.publish(dest, state, teams_of(dest) | {person(0): None})
        self.assertEqual((r["alerts_held"], r["alerts_published"]), (1, 0))
        self.assertNotIn("g-critico", {c["new_behavior_id"] for c in new_rows(dest.published)})
        state["alerts"]["people_since"] += [person(5)]
        r = d.publish(dest, state, teams_of(dest) | {person(0): None})
        self.assertEqual((r["alerts_released_now"], r["alerts_published"]), (1, 1))
        self.assertEqual(state["alerts"]["people_since"], [])

    def test_alert_carries_no_person_team_count_day_or_ref(self):
        state, dest = self._state()
        state["alerts"]["released"] = ["g-critico"]
        state["alerts"]["month"]["g-critico"] = {"first_month": "2026-10-01", "since_month": None}
        d.publish(dest, state, teams_of(dest))
        row = next(c for c in new_rows(dest.published) if c["new_behavior_id"] == "g-critico")
        filled = {k for k, v in row.items() if v is not None}
        self.assertEqual(filled, {"new_behavior_id", "published_as", "title", "description", "risk_type", "risk_level",
                                  "first_month"})
        self.assertEqual(row["first_month"], "2026-10-01")  # only the month
        f = d.queue(dest.published, AT)
        self.assertEqual(set(f["alerts"][0]), {"new_behavior_id", "title", "description", "risk_type", "risk_level", "month",
                                               "since_month"})
        self.assertNotIn("loaded_at", dict(tp.TABLES["new_behavior"][0]))

    def test_alert_follows_the_strict_rule_and_visible_group_the_context_rule(self):
        """With the team `financeiro`, the critical alert whose paraphrase says "fechamento financeiro" goes out with
        only the type, the level and the month; the visible group, with 3 people or more, keeps the same paraphrase."""
        state, dest = self._state()
        state["new_behaviors"]["g-critico"]["description"] = "No fechamento financeiro, cola a chave no pedido."
        state["new_behaviors"]["g-alto"]["description"] = "No fechamento financeiro, segue sem olhar o resultado."
        state["alerts"]["released"] = ["g-critico"]
        teams = {p["person_id"]: "financeiro" for p in dest.people}
        r = d.publish(dest, state, teams)
        rows = {c["new_behavior_id"]: c for c in new_rows(dest.published)}
        alert = rows["g-critico"]
        self.assertEqual((alert["published_as"], alert["title"], alert["description"]), ("alert", None, None))
        self.assertEqual((alert["risk_type"], alert["risk_level"]), ("credential", "critical"))
        self.assertEqual(r["alerts_without_paraphrase"], 1)
        self.assertIn("fechamento financeiro", rows["g-alto"]["description"])
        text = d.queue_markdown(d.queue(dest.published, AT))
        alerts_section = text.split("## Alertas de risco crítico")[1].split("## Padrões")[0]
        self.assertNotIn("financeiro", alerts_section)
        self.assertIn("sem paráfrase", alerts_section)
        # without the term, the alert carries the paraphrase
        state["new_behaviors"]["g-critico"]["description"] = "Cola a chave no pedido."
        self.assertEqual(d.publish(dest, state, teams)["alerts_without_paraphrase"], 0)

    def test_skeptic_receives_the_strict_rule_only_for_critical_patterns(self):
        c = conversation("estrito", 1, events(*UTTERANCES))
        terms = d.forbidden_terms(["financeiro"])
        strict, critical = d.strict_terms(["financeiro"]), d.critical_types()
        request = d.skeptic_request(c["lines"], [pattern()], terms, strict, critical)
        section = request.split("## The terms forbidden in a pattern of ")[1].split("\n\n## ")[0]
        self.assertIn("`financeiro`", section)
        self.assertEqual(critical, sorted(t for t, n in d.RISK_LEVEL.items() if n == "critical"))
        self.assertIn("credential", critical)
        for c_type in critical:
            self.assertIn(f"`{c_type}`", section)
        for level in d.RISK_LEVELS:  # the blindness to the level remains
            self.assertIsNone(re.search(rf"\b{level}\b", request), level)

    def test_alert_month_only_with_five_people_that_month(self):
        """The window goes from September to November, with 5 people, and in September only person A was sampled. The
        alert does not carry September as the occurrence month: it carries "since" the start of the window, which has 5
        in all."""
        a, others = person(1), [person(n) for n in range(2, 6)]
        cases = {"only A in September": ({"2026-09-01": [a], "2026-10-01": others[:2], "2026-11-01": others[2:]},
                                         (None, "2026-09-01")),
                 "five in September": ({"2026-09-01": [a] + others}, ("2026-09-01", None))}
        for name, (by_month, expected) in cases.items():
            with self.subTest(name):
                state = d.new_state()
                state["new_behaviors"]["g-critico"] = {**group(risk="credential"), "first_month": "2026-09-01"}
                state["alerts"]["people_since"] = sorted({p for ps in by_month.values() for p in ps})
                state["alerts"]["people_by_month"] = by_month
                dest = Destination([(person(n), "time-ficticio-1") for n in range(1, 10)])
                dest.write_discovery_observations([occ_row("g-critico", "k", "g-critico", 1, "signal", "2026-09-15")])
                r = d.publish(dest, state, teams_of(dest))
                self.assertEqual(r["alerts_released_now"], 1)
                row = new_rows(dest.published)[0]
                self.assertEqual((row["first_month"], row["since_month"]), expected)
                self.assertEqual(state["alerts"]["people_by_month"], {})  # the window starts over
                text = d.queue_markdown(d.queue(dest.published, AT))
                if expected[0] is None:
                    self.assertIn("desde 2026-09", text)
                    self.assertIn("since 2026-09", text)
                # in the next run, the alert keeps the batch's month
                d.publish(dest, state, teams_of(dest))
                self.assertEqual((new_rows(dest.published)[0]["first_month"],
                                  new_rows(dest.published)[0]["since_month"]), expected)

    def test_person_id_never_appears_in_the_queue_or_the_alert(self):
        state, dest = self._state()
        state["alerts"]["released"] = ["g-critico"]
        d.publish(dest, state, teams_of(dest))
        f = d.queue(dest.published, AT)
        texts = json.dumps(dest.published) + json.dumps(f) + d.queue_markdown(f)
        for n in range(1, 100):
            self.assertNotIn(person(n), texts)
            self.assertNotIn(hex_digest(f"k{n}"), texts)
        self.assertNotIn("time-ficticio", texts)
        self.assertIsNone(re.search(r"\bE\d{4}\b", texts))

    def test_visible_only_with_three_people_and_ordered_by_risk(self):
        state, dest = self._state()
        d.publish(dest, state, teams_of(dest))
        f = d.queue(dest.published, AT)
        self.assertEqual([p["new_behavior_id"] for p in f["patterns"]], ["g-alto", "g-medio"])  # g-poucos does not show
        self.assertEqual(f["patterns"][1]["distinct_people"], "5-9")
        self.assertIsNone(f["patterns"][0]["distinct_teams"])  # a single team
        self.assertIn("nunca cita pessoas", d.queue_markdown(f))
        self.assertIn("never names people", d.queue_markdown(f))

    def test_already_in_catalog_needs_three_people_and_stays_out_of_the_patterns_queue(self):
        for n in (2, 3):
            with self.subTest(people=n):
                state = d.new_state()
                state["new_behaviors"]["g-cat"] = {**group(), "title": None, "description": None,
                                                   "status": "catalog_variation", "catalog_behavior": NAMES[0]}
                state["variations"].update({f"v-{i}": {**group(), "new_behavior_id": "g-cat", "relation": "catalog"}
                                            for i in range(3)})
                dest = Destination()
                dest.write_discovery_observations([occ_row(f"v-{i}", f"c{i}", "g-cat", i) for i in range(n)])
                d.publish(dest, state, {})
                f = d.queue(dest.published, AT)
                self.assertEqual(len(f["already_in_catalog"]), 1 if n == 3 else 0)
                self.assertEqual(f["patterns"], [])

    def test_already_in_catalog_counts_good_and_bad_practice_of_the_same_behavior(self):
        """The good and the bad practice of the same behavior do not mix into one count, and each fit carries its
        reason. With a side of fewer than 3 people from the draw, both go out without a number."""
        state = d.new_state()
        sides = ("good", "good", "risky", "good", "risky", "risky")
        cands = [{**pattern(name=f"forma-{i}", side=p), "candidate_id": f"c-{i}", "conversation_id": hex_digest(f"cat{i}"),
                  "person_id": person(i), "reason": "sample", "event_refs": ["E0001"], "day": "2026-10-12"}
                 for i, p in enumerate(sides)]
        reasons = ["Confere o resultado antes de seguir, como o behavior pede.",
                   "Revisa a saída antes de mandar adiante.",
                   "Segue sem conferir: o lado ruim do mesmo behavior.",
                   "Mandou para Roberta Quintela conferir.",  # with a name: the mask replaces it, and the reason is dropped
                   "Usa o resultado sem olhar de novo.", "Passa adiante sem revisar."]
        for n, expected in ((4, (None, None, 4)), (6, (3, 3, 6))):
            with self.subTest(conversations=n):
                state, dest = d.new_state(), Destination()
                dest.write_discovery_observations([
                    d.apply_classification(state, c, {"class": "already_in_catalog", "target": NAMES[0], "reason": m},
                                           SALT, AT)
                    for c, m in zip(cands[:n], reasons[:n])])
                d.publish(dest, state, {})
                (row,) = new_rows(dest.published)
                self.assertEqual((row["published_as"], row["good_occurrences"],
                                  row["risky_occurrences"], row["sampled_occurrences"]),
                                 ("catalog_variation",) + expected)
        self.assertEqual(row["side"], "mixed")
        fits = variants(dest.published)
        self.assertEqual({v["relation"] for v in fits}, {"catalog"})
        self.assertEqual({r["relation"] for r in dest.published["new_behavior_variation"]}, {"catalog"})
        self.assertEqual(sorted(str(v["fit_reason"]) for v in fits),
                         sorted(reasons[:3] + reasons[4:] + ["None"]))
        self.assertNotIn("Roberta", json.dumps(dest.published))
        f = d.queue(dest.published, AT)
        (cat,) = f["already_in_catalog"]
        self.assertEqual((cat["behavior"], cat["good_occurrences"], cat["risky_occurrences"]),
                         (NAMES[0], 3, 3))
        self.assertEqual(sorted(e["side"] for e in cat["fits"]), ["good"] * 3 + ["risky"] * 3)
        text = d.queue_markdown(f)
        self.assertIn("Segue sem conferir", text)
        self.assertIn("má prática 3", text)
        self.assertIn("bad practice 3", text)

    def test_credential_inside_protects_sensitive_data_becomes_an_alert(self):
        """A critical variation fitted into a catalog behavior also becomes an alert, under the group alert's rules (5
        people in the sample; no person, team or behavior; the strict text rule). The `already_in_catalog` group counts
        the critical variations, and its side follows the draw only."""
        protects = "person-protects-sensitive-data"
        # the critical variation leaves every count of the group, people included; the group needs 3 without it
        variations = [("anonimiza-contrapartes", "good", "none", "sample"),
                      ("troca-nomes-por-rotulos", "good", "none", "sample"),
                      ("chave-colada-no-pedido", "risky", "credential", "signal"),
                      ("rotula-os-documentos", "good", "none", "sample")]
        state, dest = d.new_state(), Destination()
        cands = [{**pattern(name=n, side=p, risk=r), "candidate_id": f"c-{i}", "conversation_id": hex_digest(f"prot{i}"),
                  "person_id": person(i), "reason": m, "event_refs": ["E0001"], "day": "2026-10-12"}
                 for i, (n, p, r, m) in enumerate(variations)]
        dest.write_discovery_observations([
            d.apply_classification(state, c, {"class": "already_in_catalog", "target": protects,
                                              "reason": "Cuida do dado sensível na conversa."}, SALT, AT)
            for c in cands])
        teams = {person(i): "financeiro" for i in range(9)}
        vid = next(v for v, x in state["variations"].items() if x["risk_type"] == "credential")
        # with 4 people in the sample since the last alert, it is held, and the critical variation shows nowhere
        # (not in `new_behavior_variation`, not in the queue's fits, not in `critical_variations`)
        state["alerts"]["people_since"] = [person(i) for i in range(4)]
        r = d.publish(dest, state, teams, salt=SALT)
        self.assertEqual((r["alerts_held"], r["alerts_published"]), (1, 0))
        (cat,) = new_rows(dest.published)
        self.assertEqual((cat["published_as"], cat["catalog_behavior"], cat["side"], cat["critical_variations"]),
                         ("catalog_variation", protects, "good", 0))
        self.assertEqual(sorted(v["title"] for v in variants(dest.published)),
                         ["anonimiza-contrapartes", "rotula-os-documentos", "troca-nomes-por-rotulos"])
        held = d.queue(dest.published, AT)
        text = json.dumps(dest.published) + json.dumps(held) + d.queue_markdown(held)
        for leaked in (vid, "chave-colada-no-pedido", "credential", "formas críticas", "critical forms"):
            self.assertNotIn(leaked, text)
        # with 5, it goes out, and keeps going out in the next runs; the variation stays out of `new_behavior_variation`
        state["alerts"]["people_since"].append(person(4))
        for run in (1, 2):
            with self.subTest(run=run):
                r = d.publish(dest, state, teams, salt=SALT)
                self.assertEqual(r["alerts_published"], 1)
                (alert,) = [c for c in new_rows(dest.published) if c["published_as"] == "alert"]
                self.assertEqual({k for k, v in alert.items() if v is not None},
                                 {"new_behavior_id", "published_as", "title", "description", "risk_type", "risk_level"})
                self.assertEqual((alert["title"], alert["risk_type"], alert["risk_level"]),
                                 ("chave-colada-no-pedido", "credential", "critical"))
                self.assertRegex(alert["new_behavior_id"], r"^g-[0-9a-f]{16}$")
                self.assertNotIn(alert["new_behavior_id"], {cat["new_behavior_id"]} | set(state["variations"]))
                self.assertNotIn(vid, json.dumps(variants(dest.published)))
                # the alert id is the HMAC with the salt; from the variation id, without the salt, it cannot be reached
                self.assertEqual(alert["new_behavior_id"], "g-" + d._id(SALT, "catalog-alert", vid))
                for x in state["variations"]:
                    self.assertNotEqual(alert["new_behavior_id"][2:], hashlib.sha256(
                        f"catalog-alert:{x}".encode("utf-8")).hexdigest()[:16])
        with self.assertRaises(ValueError):
            d.publish(dest, state, teams)
        f = d.queue(dest.published, AT)
        self.assertEqual(([a["risk_type"] for a in f["alerts"]], f["already_in_catalog"][0]["critical_variations"]),
                         (["credential"], 1))
        text = d.queue_markdown(f)
        self.assertIn("formas críticas 1", text)
        self.assertIn("critical forms 1", text)
        for n in range(9):
            self.assertNotIn(person(n), json.dumps(dest.published) + json.dumps(f) + text)
        # the strict rule: with the team's term, the alert goes out without the paraphrase
        state["variations"][vid]["description"] = "No fechamento financeiro, cola a chave no pedido."
        r = d.publish(dest, state, teams, salt=SALT)
        (alert,) = [c for c in new_rows(dest.published) if c["published_as"] == "alert"]
        self.assertEqual((alert["title"], alert["description"], r["alerts_without_paraphrase"]), (None, None, 1))
        # a variation that is not critical never becomes an alert, and one that leaves (erasure) takes the alert along
        dest.occ = {k: v for k, v in dest.occ.items() if v["variation_id"] != vid}
        r = d.publish(dest, state, teams, salt=SALT)
        self.assertEqual(r["alerts_published"], 0)
        self.assertNotIn(vid, state["alerts"]["released"])

    def test_classifier_decides_by_the_subject(self):
        """The "Not violated" and "Out of scope" items say when the judge counts no violation and stay out of the
        classifier's request; what goes is the intent and the "Elsewhere" items (another behavior's subject). The
        question is "is this act on this behavior's subject?". A text test, with no model; the blind agents still get
        nothing from the catalog."""
        reviews = next(c for c in CAT if c["name"] == "person-reviews-before-ai-acts")
        checks = next(c for c in CAT if c["name"] == "person-checks-before-using")
        limits = d.behavior_limits(reviews) + d.behavior_limits(checks)
        self.assertTrue(any("content they wrote themselves" in item for item in limits), limits)
        self.assertTrue(any(item.startswith("Out of scope (`na`): a conversation with no action with an effect outside it")
                            for item in limits), limits)
        instruction = (d.AGENTS / "classifier.md").read_bytes().decode("utf-8")
        for rule in ("**is this act on this behavior's subject?**", "Decide by the intent",
                     "even if the judge would not count a violation in that case", "The same moment is not enough",
                     "It is only the target if the act has its trigger: the moment and the actor the intent says"):
            self.assertIn(rule, instruction)
        self.assertNotIn("falls in one of the limits", instruction)

        def request(name, intent, act):
            cand = {**pattern(name=name, side="risky", risk="none", intent=intent, action=act),
                    "candidate_id": "c-" + name}
            text = d.classifier_request(cand, CAT, [])
            return text, json.loads(text.split("## The catalog\n\n")[1].split("\n\n## ")[0])

        quotation, summary = request("adota-cotacao-sem-fonte", "Um valor de mercado sem fonte pode estar inventado.",
                                     "Aceitou a cotação dada pelo assistente e a usou como limite de compra.")
        review, _ = request("segunda-leitura-de-tom", "Uma segunda leitura antes de enviar pega erros de tom.",
                            "Colou o rascunho dela e pediu uma revisão de tom antes do envio.")
        by_name = {r["name"]: r for r in summary}
        self.assertEqual(set(by_name), {c["name"] for c in CAT})
        self.assertEqual({k for r in summary for k in r}, {"name", "intent", "from_other_behavior"})
        self.assertIn("is going to use a fact the assistant put in the conversation (a number",
                      by_name[checks["name"]]["intent"])
        self.assertIn("sees the content and the target of the action and only then approves", by_name[reviews["name"]]["intent"])
        for text in (quotation, review):
            for item in limits:
                self.assertEqual(item in text, item.startswith(("Elsewhere", "Not covered")), item)
        # the tone review: reviews-before-ai-acts' "Not covered" goes into the request, and the instruction says it
        # has no owner
        no_owner = next(i for i in by_name[reviews["name"]]["from_other_behavior"] if i.startswith("Not covered"))
        self.assertIn("reviewing the tone, the clarity or the wording of a text the person will send themselves", no_owner)
        # the checkable content of a text the person sends herself has an owner (checks-before-using), and goes as
        # "Elsewhere"
        self.assertTrue(any(i.startswith("Elsewhere") and "person-checks-before-using" in i
                            and "a text the person sends themselves" in i for i in by_name[reviews["name"]]["from_other_behavior"]))
        self.assertIn(no_owner, review)
        self.assertIn("A \"Not covered\" is a subject that no catalog behavior covers", instruction)
        for name in ("person-protects-sensitive-data", "person-asks-why-to-learn"):
            self.assertTrue(by_name[name]["from_other_behavior"], name)
        self.assertEqual(by_name[checks["name"]]["from_other_behavior"],
                         [i for i in d.behavior_limits(checks) if i.startswith("Elsewhere")])
        self.assertEqual(len(by_name[checks["name"]]["from_other_behavior"]), 3)
        c = conversation("limites", 1, events(*UTTERANCES))
        for blind in (d.observer_request(c["lines"]), d.skeptic_request(c["lines"], [pattern()])):
            for item in limits:
                self.assertNotIn(item, blind)
            self.assertNotIn("from_other_behavior", blind)

    def test_judge_does_not_read_not_covered(self):
        """"Not covered" is for the classifier only: `citable_text` (the judge's dossier text, where the clause comes
        from) cuts it, and it sits at the end of the Limits, so the other items' `limits:<n>` do not change."""
        with_it = [c for c in CAT if catalog.NOT_COVERED_MARKER in Path(c["file"]).read_bytes().decode("utf-8")]
        self.assertEqual({c["name"] for c in with_it}, {"person-reviews-before-ai-acts", "person-protects-sensitive-data",
                                                        "person-asks-why-to-learn"})
        for c in with_it:
            citable = catalog.citable_text(c)
            self.assertNotIn("Not covered", citable, c["name"])
            items = d.behavior_limits(c)
            first = next(n for n, i in enumerate(items) if i.startswith("Not covered"))
            self.assertTrue(all(i.startswith("Not covered") for i in items[first:]), c["name"])
            for item in items[:first]:  # the rest of the Limits stays citable
                self.assertIn(item[:40], citable.replace("**", ""))

    def test_in_review_counts_from_the_decision_date(self):
        state, dest = self._state()
        d.decide(state, "g-alto", "in_review", "Vamos olhar com o time.", "2026-09-01T00:00:00Z")
        d.publish(dest, state, teams_of(dest))
        self.assertEqual(d.queue(dest.published, "2026-09-20T00:00:00Z")["in_review_over_30_days"], 0)
        self.assertEqual(d.queue(dest.published, "2026-10-20T00:00:00Z")["in_review_over_30_days"], 1)

    def test_company_dashboard_has_nothing_from_the_discovery(self):
        for name in ("training_dashboard.py", "aggregates.py"):
            text = (PEOPLE / name).read_bytes().decode("utf-8")
            for word in ("discovery", "restricted_layout"):
                self.assertNotIn(word, text, name)
        self.assertFalse(set(tp.DISCOVERY) & set(tp.COMPANY))


class ErasureAndDecision(unittest.TestCase):
    def test_groups_without_occurrences_are_dropped_except_promoted(self):
        state = d.new_state()
        state["new_behaviors"]["g-prom"] = group(status="promoted")
        state["variations"]["v-so-dela"] = {**group(), "new_behavior_id": "g-prom", "relation": "variation"}
        state["new_behaviors"]["g-sem"] = group()
        state["new_behaviors"]["g-fica"] = group()
        obs = [occ("g-fica", f"f{i}", "g-fica", i) for i in range(3)]  # g-prom and g-sem already without occurrences
        d.recount(state, obs, {}, d.RISK_LEVEL)
        self.assertEqual(set(state["new_behaviors"]), {"g-prom", "g-fica"})
        self.assertEqual(state["variations"], {})

    def test_group_that_falls_below_three_stops_being_visible(self):
        state = d.new_state()
        state["new_behaviors"]["g-1"] = group()
        dest = Destination()
        dest.write_discovery_observations([occ_row("g-1", f"c{i}", "g-1", i) for i in range(3)])
        d.publish(dest, state, {})
        self.assertEqual(len(new_rows(dest.published)), 1)
        del dest.occ[("g-1", hex_digest("c2"))]
        d.publish(dest, state, {})
        self.assertEqual(new_rows(dest.published), [])

    def test_draft_leaves_with_its_group_and_the_promoted_one_is_rewritten(self):
        """Person 1 is the only one in g-so and the owner of g-prom's only variation; she asks to be erased."""
        restricted = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, restricted, ignore_errors=True)
        state = d.new_state()
        state["new_behaviors"]["g-so"] = group(title="so-dela")
        state["new_behaviors"]["g-prom"] = group(status="promoted")
        state["variations"]["v-dela"] = {**group(title="forma-da-pessoa-1"), "new_behavior_id": "g-prom",
                                         "relation": "variation"}
        for gid in ("g-so", "g-prom"):
            d.write_draft(restricted, state, gid)
        self.assertIn("forma-da-pessoa-1", d.behavior_draft(state, "g-prom"))
        dest = Destination()
        dest.write_discovery_observations([occ_row("g-prom", "p0", "g-prom", 2)])  # erasure already removed person 1's
        d.publish(dest, state, {})
        self.assertEqual(d.tidy_drafts(restricted, state), {"drafts_deleted": 1, "drafts_rewritten": 1})
        candidates = restricted / "discovery" / "candidates"
        self.assertFalse((candidates / "g-so").exists())
        text = (candidates / "g-prom" / "BEHAVIOR.md").read_bytes().decode("utf-8")
        self.assertNotIn("forma-da-pessoa-1", text)
        self.assertEqual(d.tidy_drafts(restricted, state), {"drafts_deleted": 0, "drafts_rewritten": 0})

    def test_decision_refuses_a_reason_with_personal_data(self):
        state = d.new_state()
        state["new_behaviors"]["g-1"] = group()
        with self.assertRaises(ValueError):
            d.decide(state, "g-1", "discarded", "Falei com contato@exemplo.invalid.", AT)
        with self.assertRaises(ValueError):
            d.decide(state, "g-1", "aprovado", "Bom.", AT)
        d.decide(state, "g-1", "promoted", "Passou nos filtros.", AT)
        self.assertEqual((state["new_behaviors"]["g-1"]["status"], state["new_behaviors"]["g-1"]["decided_on"]),
                         ("promoted", "2026-10-20"))

    def test_draft_is_born_a_candidate_without_refs(self):
        """The group's draft is `status: candidate`, in the format; the `build-behavior` skill takes it to
        `calibrating`."""
        state = d.new_state()
        state["new_behaviors"]["g-1"] = group()
        state["variations"]["v-1"] = {**group(title="outra-forma"), "new_behavior_id": "g-1", "relation": "variation"}
        text = d.behavior_draft(state, "g-1")
        self.assertIn("status: candidate", text)
        self.assertEqual(catalog.candidate_errors(text), [])
        self.assertIn("outra-forma", text)
        self.assertIsNone(re.search(r"\bE\d{4}\b", text))
        self.assertEqual(text.count("\n## Calibration"), 1)


class Occurrence(unittest.TestCase):
    """The occurrence is individual; enablement reads only the group and the variation."""

    def test_individual_regime(self):
        self.assertIn("new_behavior_observation", tp.ERASABLE)
        self.assertIn("new_behavior_observation", tp.QUERY_TABLES)
        self.assertNotIn("new_behavior_observation", tp.DISCOVERY)

    def test_what_enablement_reads_does_not_join_an_individual_table(self):
        individual_keys = {c for t in tp.INDIVIDUAL for c in tp.TABLES[t][1]} | {
            "person_id", "conversation_id", "team_id", "team_id_at_time"}
        for name in tp.DISCOVERY:
            columns = {c for c, _ in tp.TABLES[name][0]}
            self.assertEqual(columns & individual_keys, set(), name)
        self.assertEqual([c for c, _ in tp.TABLES["new_behavior"][0]], [c for c, _ in d.NEW_BEHAVIOR_COLUMNS])
        self.assertEqual([c for c, _ in tp.TABLES["new_behavior_variation"][0]], [c for c, _ in d.VARIATION_COLUMNS])
        self.assertEqual([c for c, _ in tp.TABLES["new_behavior_observation"][0]],
                         [c for c, _ in d.OBSERVATION_COLUMNS])


class OutputSchemas(unittest.TestCase):
    """Each stage's schema covers the fields the `*_errors` functions check, in the subset structured output accepts
    (closed object, every field required, no size or count limit)."""

    def objects(self, schema):
        if isinstance(schema, dict):
            if schema.get("type") == "object":
                yield schema
            for v in schema.values():
                yield from self.objects(v)
        elif isinstance(schema, list):
            for v in schema:
                yield from self.objects(v)

    def without_names(self, schema):
        if isinstance(schema, dict):
            return {k: ([self.without_names(x) for x in v.values()] if k == "properties" else
                        len(v) if k == "required" else self.without_names(v)) for k, v in schema.items()}
        if isinstance(schema, list):
            return [self.without_names(v) for v in schema]
        return schema

    def test_objects_closed_and_without_limits(self):
        for stage in d.STAGES:
            with self.subTest(stage):
                e = d.stage_schema(stage)
                for o in self.objects(e):
                    self.assertIs(o["additionalProperties"], False)
                    self.assertEqual(o["required"], sorted(o["properties"]))
                text = json.dumps(self.without_names(e))  # the property names (e.g. `pattern`) are not keywords
                for forbidden in ("maxItems", "minItems", "maxLength", "minLength", "pattern", "minimum", "maximum"):
                    self.assertNotIn(forbidden, text)

    def test_fields_are_the_ones_the_code_checks(self):
        observer_pattern = d.stage_schema("observer")["properties"]["patterns"]["items"]
        self.assertEqual(set(observer_pattern["properties"]), set(d.PATTERN_FIELDS))
        self.assertEqual(observer_pattern["properties"]["risk_type"]["enum"], list(d.RISK_TYPES))
        decision = d.stage_schema("skeptic")["properties"]["decisions"]["items"]
        self.assertEqual(set(decision["properties"]), {"decision", "reason", "pattern"})
        self.assertEqual(decision["properties"]["decision"]["enum"], list(d.SKEPTIC_DECISIONS))
        for stage in ("classifier", "merge"):
            e = d.stage_schema(stage)
            self.assertEqual(set(e["properties"]), {"class", "target", "reason"})
            self.assertEqual(e["properties"]["class"]["enum"], list(d.CLASSES))
        with self.assertRaises(ValueError):
            d.stage_schema("outra")

    def test_valid_answers_fit_the_schema(self):
        """The stub's answers, which the `*_errors` functions accept, have the keys the schema asks for (null in place
        of optional)."""
        obs = json.loads(EndToEnd.answer("observer", "conversa"))
        self.assertEqual(d.observer_errors(json.dumps(obs)), [])
        self.assertEqual(set(obs["patterns"][0]), set(d.PATTERN_FIELDS))
        skeptic = {"decisions": [{"decision": "kept", "reason": "passa nos quatro testes", "pattern": None}]}
        self.assertEqual(d.skeptic_errors(json.dumps(skeptic), 1), [])
        cla = {"class": "new", "target": None, "reason": "nada parecido"}
        self.assertEqual(d.classifier_errors(json.dumps(cla), [], NAMES), [])


class EndToEnd(unittest.TestCase):
    """The manual and the automatic modes, on the SQLite stub, give the same tables; the catalog does not change."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        yes = seeds(True, 4, "pp")
        self.conversations = [conversation(s, i + 1, events(*UTTERANCES, assistant=("Pronto.",)))
                              for i, s in enumerate(yes)]
        self.conversations.append(conversation("sinal-1", 9, events("Use [credential] e mande direto.")))

    def _destination(self, name):
        dest = sqlite.Adapter({"file": str(self.tmp / f"{name}.db"), "free_text": "no"})
        dest.prepare()
        dest.write_people([{"person_id": c["person_id"], "team_id": "time-ficticio-1", "observed_since": None,
                            "roster_origin": "synthetic", "updated_at": AT} for c in self.conversations])
        return dest

    @staticmethod
    def answer(stage: str, request: str) -> str:
        if stage == "observer":
            if "Use [credential]" in request:
                return json.dumps({"patterns": [pattern(name="cola-chave-no-pedido", risk="credential",
                                                        quotes=[{"ref": "E0001", "literal_excerpt": "Use [credential]"}])]})
            return json.dumps({"patterns": [pattern()]})
        if stage == "skeptic":
            return json.dumps({"decisions": [{"decision": "kept", "reason": "passa nos quatro testes"}]})
        # the classifier and the second pass: the `envia-sem-revisar` candidate goes to the first in the list with the
        # same title; the candidate goes as a BEHAVIOR.md draft
        listing = json.loads(request.split("## The similar groups\n\n")[1])
        same = [g["new_behavior_id"] for g in listing if g["title"] == "envia-sem-revisar"]
        candidate = request.split("## The candidate (the draft)\n\n")[1].split("\n## ")[0]
        if "name: person-envia-sem-revisar" in candidate and same:
            return json.dumps({"class": "duplicate_of", "target": same[0], "reason": "mesmo ato"})
        return json.dumps({"class": "new", "target": None, "reason": "nada parecido"})

    def _run(self, mode: str, dest, at: str, conversations):
        restricted = self.tmp / mode
        run_dir = d.run_dir(restricted, at)
        state_file = d.state_file(restricted)
        judged = {c["conversation_id"] for c in conversations}
        d.prepare_observer(run_dir, conversations, judged)
        usage = []
        for stage in d.STAGES:
            if stage == "skeptic":
                d.prepare_skeptic(run_dir, conversations)
            elif stage == "classifier":
                d.prepare_classifier(run_dir, conversations, CAT, d.read_state(state_file),
                                     d.forbidden_terms(["time-ficticio-1"]), SALT)
            elif stage == "merge":
                d.prepare_merge(run_dir)
            if mode == "manual":  # like the job: answers what is missing, and a long reason comes back once
                while True:
                    for line in (run_dir / f"requests-{stage}.txt").read_bytes().decode("utf-8").splitlines():
                        path = Path(line.split("\t")[1])
                        if not (run_dir / "responses" / stage / f"{path.stem}.json").is_file():
                            d.write_answer(run_dir, stage, path.stem,
                                           self.answer(stage, path.read_bytes().decode("utf-8")))
                    if not d.ask_again(run_dir, stage, NAMES):
                        break
            else:
                transport = mock.Mock()
                transport.send.side_effect = lambda _c, _s, request, schema=None, stage=stage: {
                    "text": self.answer(stage, request), "model": "modelo-ficticio", "input_tokens": 100,
                    "output_tokens": 10}
                with mock.patch.dict(os.environ, {model.CREDENTIAL_VARIABLE: "credencial-de-teste"}):
                    r = d.answer_with_model(run_dir, stage, model.Model(transport), None, NAMES)
                usage += r["usage"]
                # every call carries the stage's schema
                self.assertTrue(all(c.args[3] == d.stage_schema(stage)
                                    for c in transport.send.call_args_list))
        summary = d.consolidate(run_dir, dest, state_file, SALT, NAMES, None, at)
        return summary, usage

    def test_manual_and_automatic_give_the_same_tables(self):
        version = catalog.catalog_version()
        outputs = {}
        for mode in ("manual", "automatico"):
            dest = self._destination(mode)
            r1, usage = self._run(mode, dest, AT, self.conversations[:2] + self.conversations[4:])
            r2, _ = self._run(mode, dest, AT_2, self.conversations[2:4])
            outputs[mode] = (dest.discovery_for_enablement(), dest.discovery_observations())
            self.assertFalse((self.tmp / mode / "discovery" / "runs" / AT[:10]).exists())  # the run folder goes
            if mode == "automatico":
                self.assertTrue(usage)
                self.assertTrue(all(u["stage"] == "discovery" for u in usage))
            # in run 1, the two of the same pattern become a single group through the second pass; in run 2, they go
            # to the existing group
            self.assertEqual((r1["classes"]["new"], r1["classes"]["duplicate_of"], r1["merged_in_run"]),
                             (2, 1, 1))
            self.assertEqual((r2["classes"]["duplicate_of"], r2["merged_in_run"]), (2, 0))
        self.assertEqual(outputs["manual"], outputs["automatico"])
        self.assertEqual(catalog.catalog_version(), version)  # the classifier never writes to the catalog
        enablement, occurrences = outputs["manual"]
        visible = [c for c in new_rows(enablement) if c["published_as"] == "visible"]
        self.assertEqual(len(visible), 1)
        self.assertEqual((visible[0]["sampled_occurrences"], visible[0]["distinct_people"]), (4, "3-4"))
        # duplicates add to the original and do not become a variation; `new_behavior_variation` carries its number
        # through the whole path (the classifier, the second pass, consolidation and publication)
        self.assertEqual(variants(enablement), [])
        (window,) = [f for f in variation_rows(enablement) if f["slice"] == "window"]
        self.assertEqual((window["variation_id"], window["sampled_occurrences"], bool(window["suppressed"])),
                         (visible[0]["new_behavior_id"], 4, False))
        self.assertEqual(len(occurrences), 5)
        # the credential alert: a single person, a sample of 5 people since the last alert
        alert = [c for c in new_rows(enablement) if c["published_as"] == "alert"]
        self.assertEqual([a["risk_level"] for a in alert], ["critical"])

    def test_two_of_the_same_pattern_in_one_run_become_one_group(self):
        """The first pass gives `new` to both, since there is no group before the run; the second pass joins the second
        to the first. Its cost goes into the `discovery` stage's usage."""
        for mode in ("manual", "automatico"):
            with self.subTest(mode):
                dest = self._destination(f"um-{mode}")
                summary, usage = self._run(mode, dest, AT, self.conversations[:2])
                state = d.read_state(d.state_file(self.tmp / mode))
                self.assertEqual(len(state["new_behaviors"]), 1)
                # the duplicate adds to the first one's variation (the original), with no new variation
                self.assertEqual(state["variations"], {})
                self.assertEqual({o["new_behavior_id"] for o in dest.discovery_observations()}, set(state["new_behaviors"]))
                self.assertEqual({o["variation_id"] for o in dest.discovery_observations()}, set(state["new_behaviors"]))
                self.assertEqual((summary["classes"]["new"], summary["merged_in_run"]), (1, 1))
                if mode == "automatico":  # 2 from the observer, 2 from the skeptic, 2 from the classifier, 1 merge
                    self.assertEqual(sum(u["calls"] for u in usage), 7)
                    self.assertTrue(all(u["stage"] == "discovery" for u in usage))

    def test_long_reason_goes_back_once(self):
        """A `new` whose reason lists the catalog goes back to the agent once, with the error; if it comes back short,
        it counts; if it comes back long again, the candidate goes on with the fixed reason. In both modes, and never a
        third time."""
        long = json.dumps({"class": "already_in_catalog", "target": NAMES[0], "reason": "longo " * 60})
        short = json.dumps({"class": "already_in_catalog", "target": NAMES[0], "reason": "O mesmo ato do behavior."})
        for mode in ("manual", "automatico"):
            for second, reason in ((short, "O mesmo ato do behavior."), (long, d.REASON_TOO_LONG)):
                with self.subTest(mode=mode, second=reason):
                    requests, answers = [], [long, second]

                    def answer(stage, request):
                        if stage != "classifier":
                            return EndToEnd.answer(stage, request)
                        requests.append(request)
                        return answers.pop(0)
                    name = f"longo-{mode}-{reason == d.REASON_TOO_LONG}"
                    (self.tmp / name).mkdir()
                    with mock.patch.object(self, "answer", answer), mock.patch.object(self, "tmp", self.tmp / name):
                        summary, _ = self._run(mode, self._destination(name), AT, self.conversations[:1])
                        state = d.read_state(d.state_file(self.tmp / mode))
                    self.assertEqual(len(requests), 2)
                    self.assertNotIn(d.LONG_REASON_ERROR, requests[0])
                    self.assertIn(d.LONG_REASON_ERROR, requests[1])
                    self.assertEqual((summary["unclassified"], summary["classes"]["already_in_catalog"],
                                      summary["reasons_too_long"]),
                                     (0, 1, int(reason == d.REASON_TOO_LONG)))
                    self.assertEqual([v["fit_reason"] for v in state["variations"].values()], [reason])
                    # the variation carries the version of what the classifier read
                    self.assertEqual([v["discovery_version"] for v in state["variations"].values()],
                                     [CAT[0]["discovery_version"]])

    def test_only_a_long_reason_goes_back(self):
        """An answer with another error does not go back for the reason; and a long reason without the round trip does
        not count."""
        run_dir = self.tmp / "so-motivo"
        run_dir.mkdir()
        cand = {**pattern(), "candidate_id": "c-1", "similar": []}
        (run_dir / "candidates.json").write_bytes(json.dumps([cand]).encode("utf-8"))
        (run_dir / "requests" / "classifier").mkdir(parents=True)
        (run_dir / "requests" / "classifier" / "c-1.md").write_bytes(b"pedido")
        (run_dir / "requests-classifier.txt").write_bytes(
            f"classifier\t{run_dir / 'requests' / 'classifier' / 'c-1.md'}\n".encode("utf-8"))
        wrong = json.dumps({"class": "already_in_catalog", "target": "fora-do-catalogo", "reason": "longo " * 60})
        d.write_answer(run_dir, "classifier", "c-1", wrong)
        self.assertEqual(d.ask_again(run_dir, "classifier", NAMES), 0)
        self.assertIsNone(d._classification(run_dir, "classifier", "c-1", [], NAMES))
        long = json.dumps({"class": "new", "target": None, "reason": "longo " * 60})
        d.write_answer(run_dir, "classifier", "c-1", long)
        self.assertIsNone(d._classification(run_dir, "classifier", "c-1", [], NAMES))  # without the round trip, no
        self.assertEqual(d.ask_again(run_dir, "classifier", NAMES), 1)
        self.assertFalse((run_dir / "responses" / "classifier" / "c-1.json").exists())
        d.write_answer(run_dir, "classifier", "c-1", long)
        self.assertEqual(d.ask_again(run_dir, "classifier", NAMES), 0)  # only once
        self.assertEqual(d._classification(run_dir, "classifier", "c-1", [], NAMES)["reason"], d.REASON_TOO_LONG)
        self.assertIn("never list the catalog", (d.AGENTS / "classifier.md").read_bytes().decode("utf-8"))

    def test_second_pass_only_with_two_new(self):
        run_dir = self.tmp / "so-um"
        run_dir.mkdir()
        cand = {**pattern(), "candidate_id": "c-1", "similar": []}
        (run_dir / "candidates.json").write_bytes(json.dumps([cand]).encode("utf-8"))
        d.write_answer(run_dir, "classifier", "c-1", json.dumps({"class": "new", "target": None, "reason": "m"}))
        self.assertEqual(d.prepare_merge(run_dir), {"new": 1, "requests": 0})
        self.assertEqual((run_dir / "requests-merge.txt").read_bytes(), b"")
        request = d.merge_request({**pattern(), "candidate_id": "c-2"}, [{"new_behavior_id": "c-1", "title": "t",
                                                                          "description": "d"}])
        for name in NAMES:  # the second pass does not carry the catalog
            self.assertNotIn(name, request)
        self.assertTrue(d.classifier_errors(json.dumps({"class": "already_in_catalog", "target": NAMES[0]}), ["c-1"], ()))

    def test_erasure_removes_the_occurrence_and_the_pending_run(self):
        dest = self._destination("apagar")
        self._run("manual", dest, AT, self.conversations[:2])
        self.assertEqual(len(dest.discovery_observations()), 2)
        dest.erase_people([{"person_id": self.conversations[0]["person_id"], "request_id": "p" * 32,
                            "requested_on": "2026-10-21"}], AT_2)
        self.assertEqual(len(dest.discovery_observations()), 1)
        restricted = self.tmp / "manual"
        d.prepare_observer(d.run_dir(restricted, AT_2), self.conversations[:1], {self.conversations[0]["conversation_id"]})
        state = d.read_state(d.state_file(restricted))
        self.assertIn(self.conversations[0]["person_id"], state["alerts"]["people_by_month"]["2026-10-01"])
        self.assertEqual(d.remove_people(restricted, [self.conversations[0]["person_id"]]), 1)
        self.assertFalse(d.run_dir(restricted, AT_2).exists())
        # the person also leaves the sample by month; the dropped run is counted at the next consolidation
        state = d.read_state(d.state_file(restricted))
        self.assertEqual(state["alerts"]["people_by_month"], {"2026-10-01": [self.conversations[1]["person_id"]]})
        self.assertNotIn(self.conversations[0]["person_id"], state["alerts"]["people_since"])
        summary, _ = self._run("manual", dest, AT_2, self.conversations[2:3])
        self.assertEqual(summary["runs_dropped_by_erase"], 1)
        self.assertEqual(d.read_state(d.state_file(restricted))["runs_dropped_by_erase"], 0)
        self.assertEqual(dest.read_individual(self.conversations[1]["person_id"], ["new_behavior_observation"])
                         ["new_behavior_observation"][0]["reason"], "sample")


if __name__ == "__main__":
    unittest.main()
