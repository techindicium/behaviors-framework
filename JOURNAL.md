# Journal

The history of the framework: what changed, which decisions were taken and why. `STATUS.md` holds the current state; this file holds how it got there.

**How to add an entry.** Every pull request adds one entry at the top of this file, under the day it is opened. The entry says:
- what changed, for someone who uses the framework;
- the decisions taken and why;
- the pull request number.

Keep it short. Describe the product, not the way the work was organized. When the change touches something `CLAUDE.md` states (a rule, a command, the folder layout or the test count), the same pull request updates `CLAUDE.md`.

## 2026-12-02

- **Dashboard queries and restricted storage files have English names** (`00_months`, `04_map`, `12_agreement`; `dossier.json`, `judgment.json`, `retry.json`, `events.jsonl`…). The report's fixed labels come from the pt/en texts. A storage that still has a file under its earlier name stops the load before any write, and the message lists each rename. Decision: the judge's instructions changed only in those file names, so the judge version stays `people-2.0`. (#16)
- **A guide for writing a telemetry adapter** for another AI tool, in `platform/monitoring/adapters/README.md`. It states a known limit: the monitoring core still expects Claude's tool names and surfaces. Decision: make the monitoring core tool-neutral next. (#15)
- **A monthly blind human audit of the judge.** A person re-judges a sample of verdicts without seeing the judge's verdict. The new table `judge_audit` and a dashboard block show the agreement. Decisions:
  - every behavior gets the same quota in the sample, so the sample size does not reveal how many verdicts of each kind the judge gave;
  - only verdicts with an excerpt enter the sample, so a wrong `na` can still go unaudited.
  (#14)
- **Transparency about the AI.**
  - `docs/ai-data-flow.md` says, for every model call, what goes to the model, what never goes and how to turn it off.
  - The dashboards mark which numbers are code counts and which parts are AI judgment.
  - A test proves that a number written by the model never reaches a table.
  (#13)
- **A stronger bilingual mask:**
  - CPF and CNPJ checked by their check digit, the alphanumeric CNPJ and the RG in its common forms;
  - card numbers checked by issuer and Luhn;
  - more key formats and cut PEM blocks.

  The mask version is now 9. Decision: ordinary numbers (postal codes, amounts) stay `[number]`. (#12)
- **The configure skill asks the admin for the tool-use telemetry option.** STATUS lists the next pieces of work one by one. (#11)
- **The restricted storage folders have English names**, and an earlier folder name stops the load. The installation guide lists the telemetry options for tool use and points to the Compliance API as a richer source on an Enterprise plan. (#10)

## 2026-11-27

- **The framework measures telemetry of normal sessions only.** Guided practice, the project registry and the funnel are gone; guided occurrences count like any other. (#9)
- **The level is gone**: the observed level, `person_level`, `company_level`, `company_training_focus` and `expected_level`. (#9)
- **`company_behavior_practice` reports situation frequency and two practice rates.** (#9) Decisions:
  - the main rate is per conversation, with each conversation × behavior folded as missed > practiced > na;
  - the per-person rate counts as eligible whoever had the situation in 3 conversations or more, and as practicing whoever practiced in 2/3 or more of them; it is hidden below 3 eligible people;
  - `na` is split into no situation, not judgeable and judge unsure, so that "nobody asks why" reads as a finding and not as noise;
  - the column names match the views of the test Installation, so the Genie space can switch to these tables without changing its questions.
- **The aggregate window is configurable** with `aggregate_window_days` (default 90), and every load recomputes every month that has a judged conversation. (#9)
- **The minimum group is 3** for every company-level number. An Installation may raise it, never lower it. (#9)
- **Telemetry conversations get their language** from the person's messages. (#9)
- **The catalog was revised against real telemetry.** (#9)
  - `person-asks-why-to-learn` credits a question about the why or the how of a solution, or an attempt brought for feedback, even without a declared goal of learning.
  - `person-checks-before-using` and `person-describes-the-request` make their triggers explicit.
