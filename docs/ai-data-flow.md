# What goes to the AI

This page lists every place where the framework hands something to an AI model: what goes, what comes back, where it
is kept, what never goes, and how to turn it off. Each statement names the file where the code does it.

**In short:** only two parts of the framework use a model, the **judge** and the **discovery**. Both read
conversations that were **masked first**. The model only reads and answers; **every number in the tables is counted by
the program**, never written by the model (a test proves it: `tests/test_model_writes_no_number.py`). By default the
load job calls **no model at all**.

## Before any AI reads anything: the mask

- The conversation is masked when it is collected, before it is stored: names, e-mails, documents, numbers and
  credentials are replaced by tags such as `[person-1]` or `[credential]`, in English and Portuguese, and checked
  against the Installation's local list; a conversation with a leftover is not stored (`platform/people/mask.py`,
  `installation/GUIDE.md` §3).
- The mask applies the same way whatever adapter collected the conversation. With the `compliance_api` adapter, the
  collected conversations also include the assistant's chats (surface `chat`) and the tool results the API returns,
  cut by the API when long; they pass through the same mask and the same judge input as any other
  (`platform/monitoring/adapters/compliance_api.py`).
- With the `compliance_api` adapter, some text on the person's side that the person did not type is kept from the
  judge: context the client added, a message another user sent in a shared remote session, text beside a tool's
  result (a skill's text comes that way; text the person typed in the same turn goes too), and the reminders the
  client wraps in its own tags, which carry the instruction files. It is left out before the mask, and only its count
  stays, in the conversation's `missing` (`text_not_from_person`). An instruction file or a skill's text that the
  client sends untagged, in a message of its own, cannot be told apart, and still reaches the judge as the person's
  (`platform/monitoring/adapters/compliance_api.py`, `platform/monitoring/telemetry.py`).
- The judge refuses a conversation that was not masked: `people_judge.prepare` stops with an error when the
  conversation's header does not say the mask was applied (`platform/people/people_judge.py`).
- The discovery only reads the masked conversations kept in the restricted storage
  (`job.restricted_conversations`, `platform/people/job.py`).

## How a model is reached

- **Two modes** (`platform/people/model.py`, the `model` key of the job configuration):
  - `session`, the default: the job itself calls no model (`model.connect` returns nothing). The judging and the
    discovery answers are done by the operator's own AI session, which reads the same request files described below.
    Whatever service that session uses receives the same content. The judge's files for the session are built by
    `platform/people/run.py` (`prepare`, from masked conversations) and by the setup check with `--judge session`; the
    discovery's requests wait in the round's folder.
  - `api`: the job calls the company's model account during the load, through one adapter per provider
    (`platform/people/adapters/model_<provider>.py`).
- **What a call carries** (`model.Model.call` and the provider adapters): a system text, one message, the expected
  answer format (a JSON schema) and the provider's settings (the model or endpoint, a token limit, the cache). The credential goes only in the request header,
  never in the text sent (`tests/test_job_judge.py` checks it). Nothing else about the company, the person or the
  Installation goes with the call.
- **The spending** of each call (token counts only, no text, no person) goes to the `load_cost` table, by stage
  (`judge` or `discovery`) and model (`model.sum_usage`).

## 1. The judge

Reads one masked conversation and says, for each behavior of the catalog, whether the person practiced it, missed it,
or the situation did not come up, quoting the conversation.

- **Where:** `platform/people/model_judge.py` (`judge_conversation`, `dossier_prompt`, `judge_system_prompt`), called by
  the load job in `api` mode (`job._judge_part`, `platform/people/job.py`). The files it reads are prepared by
  `people_judge.prepare` (`platform/people/people_judge.py`).
- **What goes to the model:**
  - the judge's instructions, `platform/people/people-judge.md`, the same on every call;
  - the text of the catalog behaviors whose situation may have come up (`catalog.citable_text`);
  - an opaque code for the conversation (a salted hash), the dimension, the catalog and judge versions, and the code's
    warnings (for example, how many credentials the mask replaced);
  - **the whole masked conversation**, event by event, in order: the person's and the assistant's messages, the
    questions and permission decisions, whole; each tool use only with the tool's name, its kind of
    effect, the file name without its folder and whether it worked; for three behaviors, also the first or last 200
    characters of what the tool wrote or returned, already masked; a skill only by its name; a sub-agent by its name
    when it starts and a one-line summary of up to 200 characters when it ends; and the time of each event when it was
    recorded (`people_judge.slim_events`). Internal reasoning, notifications and the steps a sub-agent took inside are
    left out;
  - in the second reading, the same, only for the behaviors read again; on a format error, the same request again with
    the list of errors.
- **What comes back:** the judgment, in JSON: for each behavior, the verdict, the cited event, a literal excerpt and a
  short rationale (`finding`, cut to 1,000 characters when stored). The program checks it before keeping it: the excerpt must be literally in the cited
  event, a miss needs the person's act and the rule it breaks; an answer outside the format gets one second try and is
  then dropped (`people_judge.validate_file`, `model_judge.make_validator`, `model.judge_dossiers`).
- **Where it is kept:**
  - the answer, in the judge's folder in the restricted storage (`judgments/`), deleted with the conversations
    (`retention.conversations_days`, 30 days by default; `platform/people/job.py`);
  - the program turns the verdicts into the person's rows (codes only) and counts them into the company tables
    (`model_judge.rows_from_folder`, `platform/people/aggregates.py`);
  - the excerpt (`evidence`, up to 200 characters) and the rationale go to `person_behavior_observation`, masked again on
    load, readable only by the individual read group, and erased after `retention.texts_days` (180 days by default)
    (`installation/GUIDE.md` §3).
- **Also uses this same judge:**
  - the meter, which measures the judge against the constructed answer key: only made-up conversations, and the
    discovery stays off (`meter/table_meter.py`, `meter/adapters/`);
  - the setup check (`skills/configure/scripts/verify.py`): by default its judge is made up and calls no model; with
    `--judge api` it sends one masked conversation to the model, and with `--judge session` it prepares the same files
    for the operator's AI session to judge. The conversation is made up, or a real person's masked one with `--real`.

## 2. The discovery

Looks for good or risky habits that are not in the catalog yet. Four steps, each one a call per request
(`platform/people/discovery.py`, `answer_with_model`; the agents' instructions are in `platform/people/agents/`).
It runs over a sample of the masked conversations (`discovery.sample`).

| Step | What goes to the model | What it does **not** get |
|---|---|---|
| **Observer** (`observer_request`) | its instructions, the output language, the empty behavior template, the list of risk types, and **the whole masked conversation**, each event with only its id, type, tool, summary and text (`CONVERSATION_KEYS`) | the catalog, the conversation's header (no person code, no conversation code) |
| **Skeptic** (`skeptic_request`) | the same conversation, the observer's patterns with their quotes, and **the forbidden terms**: the team identifiers of the roster and the Installation's own list (`discovery.forbidden_terms`, `discovery.strict_terms`), so that no team name ends up in a description; and the risk types that make a critical alert, for the stricter rule (`discovery.critical_types`) | the catalog, the header |
| **Classifier** (`classifier_request`) | only the candidate's description (its draft), a summary of the catalog (name, intent, what belongs to another behavior) the most similar new behaviors already found, and their known variations | the conversation, the quotes, any person |
| **Merge** (`merge_request`) | the candidate's draft and the other new candidates of the same round | the conversation, the catalog, any person |

- **What comes back:** the patterns (a description in the behavior template and literal quotes), the skeptic's decision
  on each pattern (kept, rewritten or discarded), and the classifier's class (new, duplicate, variation, already in the catalog) with a short reason.
- **What the program checks:** each quote must be literally in the conversation; the description must survive the mask
  unchanged (a text with a name, a number or other data is refused whole), have no forbidden term and not copy the
  conversation (`discovery.check_pattern`); every answer must match its format (`observer_errors`, `skeptic_errors`,
  `classifier_errors`).
- **Where it is kept:** the requests and answers stay in the round's folder in the restricted storage (`discovery/`),
  which is deleted when the round is consolidated (`discovery.consolidate`). What remains: the new behaviors with their
  title, description and draft, and the counts the program makes of them (`new_behavior`, `new_behavior_variation`);
  the excerpt and the reason of each occurrence in `new_behavior_observation`, restricted, with the same retention and
  switch as the judge's texts.

## 3. The human audit of the judge (no model)

The audit checks the judge with a person, not with another model; no AI call is made in it (`platform/people/audit.py`).
- **What the person receives:** after a month ends and `month_freeze_days` pass, the load writes a blind sample to the
  restricted storage (`audit/<YYYY-MM>/sample.json`), drawn by hash, without clock or salt, a few items from each
  behavior and verdict (`audit.draw`). Each item has an opaque id, the behavior, its title and definition, and the
  masked excerpt the judge quoted; never the judge's verdict or reason, the pseudonym, the team, the day or the
  conversation (`audit.sample_items`). The admin hands it to the authorized auditor.
- **What comes back:** the auditor writes `answers.json` next to it, item id to `practiced`, `missed` or `na`. The next
  load refuses the whole file with a fixed message if an item or a value is unknown (`audit.read_answers`), and
  otherwise counts agreements and each kind of disagreement into `judge_audit`, with no person (`audit.rows`).
- **Who sees it:** the sample only by the auditor and whoever reads the restricted storage; `judge_audit` like the
  company tables. It only runs with `individual_texts` on, and the folder goes with `retention.texts_days`
  (`installation/GUIDE.md` §3).

## 4. The effect of an enablement action (no model)

The effect is plain arithmetic over the company computation; no AI call is made in it (`platform/people/enablement.py`).
The enablement team's actions file (a team, a behavior or dimension, a day and a short description, no person) is
read by the load and never goes to a model. The frequencies come from the same counting as `company_behavior_practice`, and
the effect is the team's change minus the company's (`installation/GUIDE.md` §3).

## What never goes to a model

- The person's name, e-mail or any identity from the roster, and the person's pseudonym (`person_id`): the judge's
  request has no conversation header, and the discovery sends events only (`model_judge.dossier_prompt`,
  `discovery._conversation_section`).
- The pseudonym salt, the local list of names, the roster file and the Installation's configuration, except its list
  of forbidden terms, which goes to the skeptic (see above).
- The person's team. The only team words that go are the roster's team identifiers, as a list of terms the skeptic must
  **not** write (see above).
- The model credential inside the text: it travels only in the request header, to the provider.
- Any number from the tables, and the conversation before the mask.

## How to turn it off

| What | How, today |
|---|---|
| No AI call from the load job | `model.mode` `"session"` (the default), or no `model` key at all (`platform/people/model.py`, `connect`). In the deployment example, leave the `model` variable empty (`installation/example-databricks/databricks.yml`). |
| Keep the judge, no discovery | `discovery_enabled: false` in the job configuration (`platform/people/job.py`). The deployment example does not expose it as a variable today. |
| Keep the discovery, no judge | There is no switch for this: in `api` mode both run. |
| Limit how much is sent | `judge_token_budget` and `discovery_token_budget` in the `model` configuration: each is a ceiling, also with calls in parallel. A call goes only when its estimate (the request's characters divided by 2, plus the adapter's `max_tokens`) fits in what is left; the rest waits for the next load. Only a call that spends more than its estimate (text with more than one token every two characters) can pass it, by that difference (`platform/people/model.py`, `TokenBudget`). |
| Keep the AI's excerpts and rationales out of the tables | `individual_texts: false` (in the example, `--var individual_texts=no`): both come out empty, and what was stored is emptied on the next run. This does not stop the call; it only keeps the texts out of the tables (`installation/GUIDE.md` §3). |
| No human audit sample | `audit_sample_size: 0` in the job configuration (answers already given keep being compared), or `individual_texts: false`, which also deletes the samples and empties `judge_audit` (`platform/people/job.py`, `_audit_part`). The audit itself calls no model. |
| No action effect | Leave `enablement_actions` empty in the job configuration: the table is emptied (`platform/people/job.py`, `_action_effect_part`). It calls no model either way. |
| Session mode | The job sends nothing; the operator's session reads the files only when someone runs it. Not running it is the switch. |
| The meter and the setup check | They reach a model only when someone runs them on purpose (`meter/table_meter.py`; `verify.py verify --judge api` or `--judge session`). |

## How the dashboards show it

Both dashboards mark each part with where it comes from: **▦ code count** (rates, counts and people, computed by the
program) or **✦ AI judgment** (verdicts, the judge's excerpts and rationales, and the new behaviors)
(`dashboard/c1-behaviors.html`, `platform/people/training_dashboard.py`).
