# behaviors-framework

*English · [Português](README.pt.md)*

**How a company can tell whether its people use AI well, without exposing anyone.**

The framework reads people's conversations with AI, assesses each one against 10 good practices (the *behaviors*), and shows, by area, how much of the company already follows each one. It also discovers what people do that the list does not cover yet: the *new behaviors*, good or risky. The result is a dashboard for the enablement team, with what to do next.

No one is exposed: the text is masked before any reading, people appear under a pseudonym, and numbers only show for groups of 3 people or more (an Installation may raise it).

## How it works

```mermaid
flowchart TB
  A["<b>People's conversations with AI</b><br/>only from those the company included in the program"]
  A --> B["<b>Data protection</b><br/>names, e-mails and values are erased<br/>before any reading"]
  B --> C
  B --> G

  subgraph P1["QUESTION 1 · Do people follow the good practices?"]
    direction TB
    C["<b>1. What can be assessed</b><br/>each conversation only shows some practices:<br/>someone who did not ask for numbers had<br/>no numbers to check"]
    C --> D["<b>2. AI assessment</b><br/>for each practice: followed or not,<br/>always with the excerpt that proves it"]
    D --> E["<b>3. Cross-check</b><br/>does the excerpt really exist in the conversation?<br/>every 'did not follow' is read twice"]
    E --> F["<b>Company dashboard</b><br/>% of people who follow each practice,<br/>by area and by month"]
  end

  subgraph P2["QUESTION 2 · What do they do that we do not know yet?"]
    direction TB
    G["<b>1. Sample</b><br/>1 in every 5 conversations, plus all those<br/>where someone pasted sensitive data"]
    G --> H["<b>2. Two AIs read without seeing the list</b><br/>one notes what the person did,<br/>the other challenges each note"]
    H --> I["<b>3. Comparison with the list</b><br/>already known or new?<br/>good or risky?"]
    I --> J["<b>Discoveries dashboard</b><br/>new behaviors seen in 3 people<br/>or more, with the risks highlighted"]
  end

  K[("<b>The list</b><br/>10 good practices in 4 themes")]
  K -.-> D
  K -.-> I
  J -.-> R["<b>Enablement team</b><br/>approves a new behavior<br/>and it joins the list"]
  R -.-> K
```

Two paths come out of the same conversations:
1. **Do people follow the good practices?** Every conversation is assessed against the 10 practices. The dashboard shows the percentage by area, the 3-month trend, and what to do now.
2. **What do they do that we do not know yet?** A sample is read by agents that do not see the list, so they do not look only for what is already known. What repeats across several people becomes a *new behavior*, and the enablement team decides whether it joins the list.

A presentation version, with the PT | EN button, is in [`docs/how-it-works.html`](docs/how-it-works.html) (download it and open it in the browser).

## The 10 good practices

| Theme | Behavior |
|---|---|
| **Asking well** | Explains clearly what they want · Says what to change when the result is not good |
| **Checking** | Points out when the AI is wrong · Checks numbers and facts before using them · Tests formulas and automations before adopting them |
| **Delegating with care** | Follows long tasks step by step · Does not expose sensitive data · Reuses what already worked |
| **Staying in control** | Uses AI to learn, not just to get the answer · Reviews before the AI sends or changes something |

The definition of each one, with the assessment rules, is in [`platform/people/catalog/CATALOG.md`](platform/people/catalog/CATALOG.md).

## Privacy

- **Mask before anything else:** names, e-mails, documents, values and secrets are removed from the text before any reading, human or AI.
- **Pseudonym:** in the tables, a person is a code; the name and e-mail are never stored.
- **Small groups stay hidden:** no number shows for fewer than 3 people (or the larger minimum the Installation sets), not even through the sum of other numbers.
- **Restricted access to individual data:** what each person did sits in a table that only an authorized group reads, and every read is logged.
- **Deletion on request:** the person asks, and their data is removed, including from the tables' history.
- **The company defines who is included,** in a roster; without a roster, nothing is collected.
- **What goes to the AI, and how to turn it off:** each place that calls a model, what it sends and what never goes, in [`docs/ai-data-flow.md`](docs/ai-data-flow.md). The model never writes a number in a table.

## Where it stands

| Phase | Status |
|---|---|
| 1 to 6. Extraction, telemetry, model, setup and dashboard | done |
| 7. Adversarial review by another session | done, with the fixes |
| 8. Test at a company, with real telemetry | waiting for access (below) |

**It has not yet been set up with real telemetry.** Everything passes the tests with fictitious data, but the first real setup will find rough edges. That is the idea: whoever sets it up reports what got stuck and opens a PR, and the framework gets smoother with each company (see [Contributing](#contributing)).

The details, with what is still to be decided, are in [`STATUS.md`](STATUS.md).

---

## For whoever will set it up

### What you need

| Access | What for | Who usually grants it |
|---|---|---|
| A data platform, with a schema | the tables and the daily job | the data team |
| The telemetry of the conversations with AI, with the text | the raw material | whoever administers AI at the company |
| An account for the company's model (optional at first) | the evaluator running on its own in the job | whoever administers AI at the company |
| A service identity and a secret store | the job running without someone's account | the data or security team |
| The roster of who is in scope | who is included in the observation | HR or the program leadership |

Without the model account, the evaluator runs in **session mode**: your AI assistant reads the dossiers and writes the assessments.

### 1. See it working, with no access at all

Requires Python 3.9 or newer; standard library only.

```
git clone https://github.com/techindicium/behaviors-framework.git
cd behaviors-framework
python -I skills/configure/scripts/verify.py verify
```

The demo uses a fictitious person, conversation and evaluator, and nothing leaves the machine. It shows the whole path: collection, masking, assessment and consolidation.

To run all the tests (about 6 minutes):

```
python -I -m unittest discover -s tests -t tests
```

### 2. Set it up at your company

Open your AI coding assistant in the repository folder and ask:

> Read `skills/configure/SKILL.md` and guide me through the setup.

The skill guides eight steps, one at a time: the language and the data platform; the identity and the secret store; the telemetry; the model; the roster; the mask; the job; and the dashboard. At the end, it runs an end-to-end check. The configuration lives in `installation/local/`, outside git. Secrets never go through the conversation: you store them in the secret store, in a separate terminal.

The admin guide, with deployment, deletion and retention, is in [`installation/GUIDE.md`](installation/GUIDE.md). The dashboard has its own step-by-step in [`dashboard/README.md`](dashboard/README.md).

### 3. Create a new behavior

When the enablement team approves a new behavior, or wants to propose one, the skill [`skills/build-behavior/SKILL.md`](skills/build-behavior/SKILL.md) takes it from proposal to catalog, with calibration.

### 4. When something gets stuck

Write down where it stopped, what you expected and what happened, without pasting real data (name, e-mail, value, conversation excerpt, secret). Then open a PR with the fix, or an issue if you do not know how to fix it. The path is in [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Contributing

Each setup at a new company is a test of the framework. What is worth a PR:
- a setup step that was unclear, or missing;
- telemetry the adapter did not read (a new adapter, or an adjustment to the generic one; see [`platform/monitoring/adapters/README.md`](platform/monitoring/adapters/README.md));
- an error in the checker or in the verification;
- a behavior rule that assessed wrongly (with a constructed example, never a real one).

The step-by-step, with what to run before the PR, is in [`CONTRIBUTING.md`](CONTRIBUTING.md).

## What is in the repository

| Folder | What |
|---|---|
| `platform/people/` | the core: the catalog (10 behaviors), the mask, the evaluator, the discovery of new behaviors, the tables with the semantic layer, suppression and the job. The table format is in `FORMAT.md` |
| `platform/monitoring/` | reading the telemetry, with one adapter per source (the file export, the generic one driven by a mapping, the model-tracing one); adding a tool: [`adapters/README.md`](platform/monitoring/adapters/README.md) |
| `dashboard/` | the company dashboard and the ready-made queries |
| `skills/` | `configure` and `build-behavior` |
| `installation/` | the admin guide and an example deployment on a data platform |
| `meter/` | measuring the evaluator against a constructed answer key |
| `references/agent-behavior/` | the specification of the behavior format and the validator |
| `docs/` | the diagram for presenting, and what goes to the AI |
| `tests/` | the test suite, with fictitious data only |

## The non-negotiable rules

- **No real data in git:** no names, no e-mails, no values, no conversations. The tests and the answer key are constructed.
- **No tools in the core:** a tool's name only appears in its adapter.
- **Every table is born with a semantic layer:** grain, key, relationships and the description of each column (`platform/people/semantics/`).
- **The salt and the secrets never appear:** not in logs, not in output, not in tests.

## Who uses it

It runs on its own. Another product can consume it **pinned to a commit**, without an edited copy. This repository does not ask each employee for consent: who is in scope is whoever the company puts in the roster. A consuming product may keep its own consent, on its side.

## License of what came from outside

The Agent Behavior specification, in `references/agent-behavior/specification/`, belongs to the `braintrustdata/agentbehavior` project, under Apache 2.0. The origin, the commit and the license are there.
