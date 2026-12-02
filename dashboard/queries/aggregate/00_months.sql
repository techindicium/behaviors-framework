-- query: 00_months
-- visual: the reference month selector and the company coverage (how many people, how much was judged)
-- access: aggregate
-- One row per reference month, only the whole company's. The counts already come in bands, and the hidden cell comes
-- without a number: this query only reads them, with no sum or difference.
SELECT c.month,
       c.window_start,
       c.people_in_roster,
       c.people_observed,
       c.judged_coverage,
       c.unreliable,
       c.sources,
       c.suppressed
FROM {catalog}.{schema}.company_coverage AS c
WHERE c.group_type = 'company'
  AND c.group_code = 'company'
ORDER BY c.month
