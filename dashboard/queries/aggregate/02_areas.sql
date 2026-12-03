-- query: 02_areas
-- visual: the areas side by side (the frequency of each dimension per team, with the company line)
-- access: aggregate
-- The frequency (practice_frequency) is per conversation: of the conversation × behavior pairs of the dimension that were judged, in
-- how many the good practice showed up. Small teams already come together in other_teams, and the hidden cell comes without a number (suppressed, reason
-- protection or calibrating). This query only reads; no sum of bands and no difference between cells.
SELECT p.group_type,
       p.group_code,
       p.item AS dimension,
       p.month,
       p.catalog_version,
       p.measurement_status,
       p.practice_frequency,
       p.situation_rate,
       p.suppressed,
       p.suppression_reason,
       c.people_observed,
       c.judged_coverage,
       c.suppressed AS coverage_suppressed
FROM {catalog}.{schema}.company_behavior_practice AS p
LEFT JOIN {catalog}.{schema}.company_coverage AS c
  ON c.group_type = p.group_type
 AND c.group_code = p.group_code
 AND c.month = p.month
WHERE p.item_type = 'dimension'
  AND p.month = DATE '{{month}}'
ORDER BY p.group_type, p.group_code, p.item
