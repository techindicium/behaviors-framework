-- query: 11_shadow_excerpts
-- visual: the example in the detailed view of a new behavior (the excerpt and the explanation of the observer or the skeptic)
-- access: individual
-- Requires the individual-read group: reads new_behavior_observation, which has the excerpt (evidence) and the explanation
-- (rationale), with restricted access (D118). Never share this query live with the enablement team: the
-- shared result runs with the access of whoever shared it.
-- What comes out: only the sample reason (reason), the excerpt and the explanation. Never the person, the conversation, the team, the day, the
-- variation or the event ids, and never the whole conversation. Only brings excerpts when the new behavior has 5 or more
-- distinct people with an excerpt. A row without an excerpt is dropped before the count (in base), not after: the critical
-- risk pattern does not have the two texts (they come null), and the texts expire with retention. A person without an excerpt does not help
-- hide another.
-- The rows that come out are also from 5 people or more (phase 7 critique): each person gives at most 2 excerpts (their most
-- recent ones), and the cut is 20 rows, so a full output has 10 people or more, and one that does not fill up has all
-- the people in base (5 or more). The person only orders the rows; it does not come out.
-- Out of the access log: the log is of each read of a person's individual data, and this query does not cite
-- a person nor bring fewer than 5. Detail down to the excerpt stays in this framework (product decision of 2026-11-25, option c);
-- also logging this read is in TO_CONFIRM (dashboard/README.md).
WITH base AS (
  SELECT o.new_behavior_id,
         o.reason,
         o.evidence,
         o.rationale,
         o.day,
         o.person_id
  FROM {catalog}.{schema}.new_behavior_observation AS o
  WHERE o.new_behavior_id = '{{new_behavior_id}}'
    AND o.evidence IS NOT NULL
),
enough AS (
  SELECT b.new_behavior_id
  FROM base AS b
  GROUP BY b.new_behavior_id
  HAVING COUNT(DISTINCT b.person_id) >= 5
),
per_person AS (
  SELECT b.new_behavior_id,
         b.reason,
         b.evidence,
         b.rationale,
         b.day,
         ROW_NUMBER() OVER (PARTITION BY b.person_id ORDER BY b.day DESC, b.evidence) AS rank_in_person
  FROM base AS b
  JOIN enough AS s
    ON s.new_behavior_id = b.new_behavior_id
)
SELECT p.new_behavior_id,
       p.reason,
       p.evidence,
       p.rationale
FROM per_person AS p
WHERE p.rank_in_person <= 2
ORDER BY p.day DESC, p.rank_in_person
FETCH FIRST 20 ROWS ONLY
