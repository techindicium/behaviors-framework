-- query: 03_ranking
-- visual: the ranking of the behaviors, the least frequent first (of behaviors, never of teams)
-- access: aggregate
-- The frequency (practice_frequency) is per conversation: of the judged conversations, in how many the good practice showed up;
-- situation_rate says in how many of them the situation appeared. The hidden cell (protection) and the cell of a behavior in
-- calibration come without a number and go to the end of the list.
SELECT p.item AS behavior,
       p.group_code,
       p.month,
       p.catalog_version,
       p.measurement_status,
       p.practice_frequency,
       p.situation_rate,
       p.suppressed,
       p.suppression_reason
FROM {catalog}.{schema}.company_behavior_practice AS p
WHERE p.item_type = 'behavior'
  AND p.group_code = '{{group_code}}'
  AND p.month = DATE '{{month}}'
ORDER BY CASE WHEN p.practice_frequency IS NULL THEN 1 ELSE 0 END,
         p.practice_frequency,
         p.item
