-- query: 10_behavior_excerpts
-- visual: the examples in the detailed view of a behavior (the excerpt and the judge's explanation)
-- access: individual
-- Requires the individual-read group: reads person_behavior_observation, which has the excerpt (evidence) and the explanation
-- (rationale), with restricted access (D117). Never share this query live with the enablement team: the
-- shared result runs with the access of whoever shared it.
-- What comes out: only the verdict (verdict), the failure mode (clause_id), the excerpt and the explanation. Never the person, the conversation,
-- the team, the day or the event id, and never the whole conversation (it is not in any table).
-- Only brings excerpts when the behavior has 5 or more distinct people with an excerpt in the window, so that an excerpt does not point to
-- someone by exclusion. A row without an excerpt is dropped before the count (in base), not after: the texts expire with retention
-- (180 days by default) or come out voided by the mask, and a person without an excerpt does not help hide another. Reading
-- a person's individual data is not done here: that is the module's
-- individual query, which logs the access before reading (installation/GUIDE.md).
-- The rows that come out are also from 5 people or more (phase 7 critique): each person gives at most 2 excerpts (their most
-- recent ones), and the cut is 40 rows, so a full output has 20 people or more, and one that does not fill up has all
-- the people in base (5 or more). The person only orders the rows; it does not come out.
-- The window is not a free filter: month is only the last day of a month (the filter's pattern), and the window start
-- (90 days earlier) is derived from it here, not from a parameter. Two runs do not differ by a single day.
-- Out of the access log: the log is of each read of a person's individual data, and this query does not cite
-- a person nor bring fewer than 5. Detail down to the excerpt stays in this framework (product decision of 2026-11-25, option c);
-- also logging this read is in TO_CONFIRM (dashboard/README.md).
WITH base AS (
  SELECT o.behavior,
         o.verdict,
         o.clause_id,
         o.evidence,
         o.rationale,
         o.day,
         o.person_id
  FROM {catalog}.{schema}.person_behavior_observation AS o
  WHERE o.behavior = '{{behavior}}'
    AND o.day > DATE '{{month}}' - INTERVAL '90' DAY
    AND o.day <= DATE '{{month}}'
    AND o.verdict IN ('practiced', 'missed')
    AND o.evidence IS NOT NULL
),
enough AS (
  SELECT b.behavior
  FROM base AS b
  GROUP BY b.behavior
  HAVING COUNT(DISTINCT b.person_id) >= 5
),
per_person AS (
  SELECT b.behavior,
         b.verdict,
         b.clause_id,
         b.evidence,
         b.rationale,
         b.day,
         ROW_NUMBER() OVER (PARTITION BY b.person_id ORDER BY b.day DESC, b.evidence) AS rank_in_person
  FROM base AS b
  JOIN enough AS s
    ON s.behavior = b.behavior
)
SELECT p.behavior,
       p.verdict,
       p.clause_id,
       p.evidence,
       p.rationale
FROM per_person AS p
WHERE p.rank_in_person <= 2
ORDER BY p.day DESC, p.rank_in_person
FETCH FIRST 40 ROWS ONLY
