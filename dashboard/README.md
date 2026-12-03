# The behaviors dashboard in Claude Data

The c1 dashboard shows the enablement team how people practice the catalog's behaviors and which new behaviors the discovery found. It goes to **Claude Data**, Claude's data assistant connected to the company's data platform, and reads only the tables the module's job writes.

This folder holds the pre-built dashboard:

| File | What |
|---|---|
| `c1-behaviors.html` | the dashboard, in the c1 prototype design, with embedded fictitious data for the demo. It opens straight in the browser, with no network |
| `queries/aggregate/*.sql` | the queries the enablement team reads, one per visual, only over the tables without a person |
| `queries/individual/*.sql` | the excerpt queries, which require the individual-read group |
| `queries.json` | the list of queries, each one's access and each filter's pattern |
| `build.py` | generates the HTML blocks (texts and fictitious data) and the queries with the Installation's names |

The dashboard labels and each query's title and description live in the texts files, `platform/people/texts/pt.json` and `en.json` (the same keys), in the `dashboard` and `dashboard_queries` sections.

## The queries

The SQL is standard. The catalog and the schema appear as `{catalog}.{schema}`, and the filters as `{{name}}`, which Claude Data fills in. What changes from one platform to another lives in a dialect file of the example deployment, in `installation/`. Today, that file only swaps `FETCH FIRST n ROWS ONLY` for `LIMIT n`.

| Id | Visual | Tables | Access |
|---|---|---|---|
| `00_months` | the month selector and the company coverage | `company_coverage` | aggregate |
| `00_catalog` | the names and dimensions of the behaviors | `behavior_catalog` | aggregate |
| `01_cost` | the top numbers: cost, tokens, dollars per million | `load_cost` | aggregate |
| `02_areas` | the areas side by side | `company_behavior_practice`, `company_coverage` | aggregate |
| `03_ranking` | the behaviors ranking | `company_behavior_practice` | aggregate |
| `04_map` | the heat map and the month-by-month evolution | `company_behavior_practice` | aggregate |
| `05_insights` | the insights and the detailed view of an area | `company_behavior_practice` | aggregate |
| `06_shadow` | the new behaviors and the risk alert | `new_behavior` | aggregate |
| `07_shadow_variations` | the variations of a new behavior | `new_behavior_variation` (slice `window`, excluding the original) | aggregate |
| `07b_shadow_variation_counts` | the count and % of each variation (the ranking arrow and the variations in the detail) | `new_behavior_variation` (slice `window`) | aggregate |
| `08_behavior_detail` | the detailed view of a behavior | `company_behavior_practice` | aggregate |
| `12_agreement` | the human × AI agreement, per behavior, in the last audited month up to the chosen one | `judge_audit` | aggregate |
| `13_action_effect` | the enablement team's actions up to the chosen month and their effect (team change minus company change) | `enablement_action_effect` | aggregate |
| `10_behavior_excerpts` | the examples of a behavior (the excerpt and the judge's reason) | `person_behavior_observation` | **individual** |
| `11_shadow_excerpts` | the example of a new behavior | `new_behavior_observation` | **individual** |

**The rules the tests check** (`tests/test_claude_data_dashboard.py`):
- Each query only cites tables and columns that exist in the semantic layer (`platform/people/semantics/`).
- **No aggregate query reads an individual table,** and none has an aggregation function or a calculation. It reads the cells as the table publishes them, and the dashboard's few calculations (the sum of a month's cost, the average of the dimensions with a number, the difference between two comparable months) only use cells with a number.
- **Nothing reopens a hidden group:**
  - no query sums bands or uses the suppressed cell to arrive at a count;
  - none reads an old version of the table (the platform's version history);
  - the dashboard only compares two months when both have a number and the same catalog version.
- **The individual queries** read only the individual tables with an excerpt and state, in the header, that they require the individual-read group. They never return the person, the conversation, the team, the day or the event id, and they only bring excerpts of a behavior or a new behavior with 5 or more distinct people **with an excerpt**: a row without an excerpt (expired, voided or of critical risk) is dropped before the count. The rows that come out are also from 5 people or more: each person gives at most 2 excerpts, and a full cut (40 or 20 rows) brings 20 or 10 people.
- Each filter has a pattern that pins the value, with no quote, slash or space. The `month` accepts only the last day of a month, and the start of the excerpts window (90 days earlier) is derived from it in the query, with no filter of its own: two runs never differ by a single day.
- The HTML uses no network and no `innerHTML`.
- The HTML blocks are the ones `build.py` generates.

## What the dashboard shows, compared with the prototype

The c1 prototype was designed with made-up data shaped like `person_behavior_observation`: exact counts, one score per occurrence and 12 free months. The dashboard shows only what the tables have.

| Visual | In the prototype | In the dashboard, from the tables |
|---|---|---|
| The period | from one month to another, summing the occurrences | the reference month. Each number is the window ending in it (`month`; `aggregate_window_days`, 90 by default), and neighboring months overlap. The map shows 6 or 12 of these windows |
| The score | practiced over practiced plus opportunity, per occurrence | the `practice_frequency`, per conversation: practiced over the conversations judged, how often the good practice shows up. The rate when the situation appears (`practice_rate`, practiced over practiced plus missed) sits near 100% for most behaviors, because a miss needs a visible contrary act, so it does not separate anyone; it stays as a secondary line in the behavior detail, with the count of misses and how often the situation appears (`situation_rate`). With 3 eligible people or more, the detail also shows the per-person rate: of the people with the situation in 3 conversations or more, how many practice in 2/3 or more |
| The overall score | all occurrences summed | the simple average of the frequencies of the dimensions with a number, labeled "average of the dimensions" (it is not a team score) |
| Good and bad | absolute cut-offs (below 50% "could improve", 60% "strength") | only against the company: in an area, a behavior 8 points or more below the company (both cells with a number and the same catalog version) is a point to improve, and 8 or more above is a strength. The heat map uses a neutral sequential scale of five blues (more frequent, darker), with no level that is good or bad by itself. In "Areas side by side", the amber bar marks a dimension 8 points or more below the company, and the legend says so. The company view has nothing to compare with: its insights say which behavior is the most and the least frequent, and its recommendations only cover alerts, drops and new behaviors |
| The cost | an estimate per conversation | `load_cost`, from the closed months of the window, summed per month in the dashboard. A month with fewer people than the minimum group (3 by default) is hidden and counted separately |
| People per area | the exact count | the band (`people_observed`: up to 2, 3 to 9, 10 to 19, the number from 20 on, with the default minimum group of 3) |
| The hidden area | a whole hatched card | a team with fewer people than the minimum group does not exist as a group: it goes to "other teams". The hidden cell (`protection`) is hatched, without saying whether it is the small group's or the one that was dropped along with it |
| The areas side by side | the "doing well" or "could improve" pill and the line for the areas' average | no pill, because the dashboard does not assess teams. The line is the company, and the order is fixed, with no team ranking |
| The trend | the difference between any two months | only between months with a number and the same catalog version, never "mixed". Otherwise, "not comparable". A version change is marked in the map header |
| The insight "driven by" an area | the area with the worst drop | removed: it would be a team ranking |
| The "by area" detail | the areas ordered by score | the areas in fixed order |
| The map of new behaviors | conversations per month and per area | the presence between `first_month` and `last_month`, and the sample total (`sampled_occurrences`; times 5 is the estimate). No area: the discovery does not keep the team |
| The type of new behavior | "new" or "variant of" a behavior | the same: "new" (`visible`) or "variation of <behavior>" when it matches a catalog behavior (`catalog_variation`, `catalog_behavior`). The text keeps the relationship visible, by the product owner's choice (2026-11-25); in the table, it remains `catalog_variation`, apart from the new behaviors (D108). The critical risk alert appears separately |
| The variations of a new behavior | the arrow in the ranking and the section in the detail, with the count and % of each variation, the example and the filter of occurrences by variation | the arrow and the section, with the original and the variations from `new_behavior_variation` (the relationship and "since") and, since D122, the sample count and the % of each variation within the new behavior, from the same table, over the window total (in the detail, also the people in bands). A variation with fewer than *k* people (and the one dropped along with it, so the sum does not reveal it) appears hidden, like the other protected cells. A conversation with two variations counts in both, and the % can exceed 100. In a variation of a catalog behavior, the new behavior's row has no number of its own (there is no original). Clicking a variation opens the detail with it highlighted; the excerpts are not filtered by variation (see TO_CONFIRM) |
| The order of "Areas side by side" | by score, the best first (prototype only) | fixed (D92) |
| The list of occurrences | each one with the day, the area and the person's code, opening the conversation | there is no per-person list. The excerpts come without person, conversation, team or day, only with 5 people or more, and only for those with individual read access |
| "See in the conversation" | the conversation with the excerpt highlighted | removed: the full conversation is not in any table. The excerpt and the reason remain |
| "Agree" and "Disagree" | buttons that did not save | removed: there is no table for this (TO_CONFIRM) |
| The PT and EN button | both languages on the page | the language comes from the configuration (`--language`, the texts file for that language). A key missing in `en.json` falls back to Portuguese |
| The font | loaded from outside | the system font: the page uses no network |
| The behavior in calibration | did not exist | the "cal." cell, without a number |

**Today, all 10 catalog behaviors are in calibration.** With real data, the dashboard shows "cal." in every practice cell until a behavior becomes measured. In the demo, nine pretend to be measured, so the design shows.

## How to take it to Claude Data

**Before:**
- the module's job has already written the tables at least once;
- the restricted access is in place, as in `installation/GUIDE.md` (§3):
  - the enablement team reads only the company tables, the discovery tables without a person and the catalog;
  - only the individual-read group reads the three individual tables and `new_behavior_observation`.

### 1. Generate the Installation's queries

```
python -I dashboard/build.py queries --catalog <catalog> --schema <schema> --output <folder outside git> --dialect <the example's dialect file, in installation/>
```

The folder receives:
- one `.sql` per query, already with the Installation's names;
- `queries-to-certify.json`, with each query's title, description, SQL, access and filter pattern.

### 2. Connect

Whoever administers the organization's Claude turns on the data platform connector in Claude Data. The account that will share the dashboard must read **only** what the enablement team may read: the company tables, the discovery tables without a person and the catalog. Check by running `00_months` in a conversation with the connector.

### 3. Load the queries

- **Certify the aggregate ones** (`00_months` to `08_behavior_detail`, plus `07b_shadow_variation_counts`), each with the title and description from `queries-to-certify.json`.
  - Each `{{name}}` becomes a filter with the pattern's rule. The rule pins the value; without it, the filter would accept any text.
  - Certification applies to the whole organization: certify only what someone asked for, and only these.
- **Do not certify the individual ones** (`10_behavior_excerpts` and `11_shadow_excerpts`). Those with individual read access run them in their own session, with their own access.
  - This read does not go into the access log (`individual_access_log`): the log is of each read of a person's individual data, and these queries do not cite a person nor bring fewer than 5. Detail down to the excerpt stays in this framework by the product decision of 2026-11-25 (option c); the semantics of `person_behavior_observation` and `new_behavior_observation` describes both reads.

### 4. Build the dashboard

In a conversation with the connector, attach `c1-behaviors.html` and ask for a dashboard with the same design, linking each visual to the certified query with the same id. In the HTML:
- only the `query()` function changes: it now returns the result of the certified query, run with the same parameters;
- the `data` block is removed, and with it the "fictitious data" label;
- a query the account cannot read returns `null`, and its visual shows the notice instead of the excerpts;
- the team names come from the `team_names` block, with the team code and a name, never a person.

**Check before sharing:**
- the hidden cells appear hatched, without a number;
- the trend says "not comparable" where the catalog changed;
- the examples section shows the individual-read notice.

### 5. Share with the enablement team

- Share the dashboard and the live results **of the aggregate queries only**, with the filter rules.
- Whoever opens the dashboard sees the results with the access of whoever shared it. That is why the sharer must be the account from step 2, which only reads the company tables.

### 6. What never to share

- **The individual queries** (`10_behavior_excerpts`, `11_shadow_excerpts`) as live results. They would run with the sharer's access, and the team would read the excerpts without individual read access.
- **Any query over the individual tables** (`person`, `judged_conversation`, `person_behavior_observation`, `new_behavior_observation`) or over the control table with a person (`individual_access_log`).
- **Reading a person's individual data.** That is the module's individual query, which logs the access before reading, only at the request of the person who disputes (`installation/GUIDE.md`); never a dashboard visual.
- **A calculation that reopens what is hidden:**
  - the sum of bands;
  - the company minus the teams;
  - the difference between versions of the same table (the platform's history);
  - the comparison between windows of different catalog versions.
- **A copy of the excerpts** (export, screenshot, pasting into a channel).
- **A team ranking** or any use of the dashboard to assess people.

### 7. The language

The labels come from the texts file of the configuration's language (`"language": "pt"` by default). To generate the dashboard in another language, run `python -I dashboard/build.py html --language en`. Whatever is missing from the language file comes out in Portuguese.

## TO_CONFIRM

- **The live connection:** the connector's name, the shape of each call (the tool and the arguments) and each filter's rule, in the test Installation (phase 8). The HTML isolates this in the `query()` function.
- **The dialect:** the example file covers `LIMIT`. Not yet proven on the platform: `DATE '...'` and the three-part name.
- **The dashboard gaps:** the 8 points against the company for "strength" and "point to improve" (`GAP_PP`), the 8-point drop over 3 months (`DROP_PP`), the 5-point "slight drop" and the heat map's five bands (below 10, 10–19, 20–34, 35–49 and 50% or more). The rule of comparing with the company is the product owner's decision; these numbers were chosen without data.
- **The minimum of 5 people** to show excerpts in the individual queries: it was chosen here, stricter than the discovery's published group (3).
- **Who reads the excerpts and whether the read is logged.** The product decision of 2026-11-25 (option c, on D93 versus D117 and D118) puts detail down to the excerpt in this framework; an Installation may turn the individual texts off. Still to confirm:
  - whether the individual-read group is enough, or whether each run of 10 and 11 also goes into the access log. A SQL query does not write; logging requires a module component that writes first and then runs the query, and a new column in the log (without a person), with the semantic layer;
  - with the individual texts off (`individual_texts`), `evidence` comes back null and both queries return nothing.
- **The *k* of the per-variation count** (`discovery.k_variations`, default 3, the same as the new behavior; D122): recommended by the orchestrator, to be confirmed by the product owner. With 5, almost every variation of a new behavior with 3 to 4 people comes out hidden.
- **The filter of excerpts by variation** (D122 proposal, not built): it is cheap, because `new_behavior_observation` already stores the variation in `variation_id` (the `new_behavior_id` for the original, the variation's id for the others) and needs no new column. It would be only on the restricted path (`11_shadow_excerpts`, with a `variation_id = '{{variation_id}}'` filter and the same 5 people with an excerpt, counted within the variation) and only for a published variation, with a number in `new_behavior_variation`. It awaits the product owner.
- **"Agree" and "Disagree"** on the analysis of an excerpt: there is no destination table.
- **The team names:** where they come from in the Installation (the company dashboard configuration uses `times`).
- **The `language` configuration key:** `build.py` receives the language via `--language`; reading the key from the module's configuration waits until it exists in the core. `build.py html --language en` writes the page in English (`en.json`); the committed HTML is the Portuguese one.
- **The real data:** today all 10 behaviors are in calibration, and the dashboard with the real tables shows "cal." in every practice cell.
