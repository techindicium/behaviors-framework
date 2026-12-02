-- query: 03_ranking
-- visual: the ranking of the behaviors, the least practiced first (of behaviors, never of teams)
-- access: aggregate
-- The rate is per conversation: of the conversations in which the situation appeared, in how many the person practiced; situation_rate says
-- in how many of the judged conversations the situation appeared. The hidden cell (protection) and the cell of a behavior in
-- calibration come without a number and go to the end of the list.
SELECT p.item AS behavior,
       p.group_code,
       p.month,
       p.catalog_version,
       p.measurement_status,
       p.practice_rate,
       p.situation_rate,
       p.suppressed,
       p.suppression_reason
FROM {catalog}.{schema}.company_behavior_practice AS p
WHERE p.item_type = 'behavior'
  AND p.group_code = '{{group_code}}'
  AND p.month = DATE '{{month}}'
ORDER BY CASE WHEN p.practice_rate IS NULL THEN 1 ELSE 0 END,
         p.practice_rate,
         p.item
