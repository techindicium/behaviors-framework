-- query: 05_insights
-- visual: the insights and the detailed view of an area (strengths, improvement, risks, attention)
-- access: aggregate
-- The behaviors of the chosen group and of the company, in the reference month and three months earlier (with the default window,
-- aggregate_window_days of 90, the two windows barely overlap; with a larger window, they overlap). The comparison is made in the dashboard, and only between cells with a number and with the same catalog version.
SELECT p.item AS behavior,
       p.group_code,
       p.month,
       p.catalog_version,
       p.measurement_status,
       p.practice_frequency,
       p.suppressed,
       p.suppression_reason
FROM {catalog}.{schema}.company_behavior_practice AS p
WHERE p.item_type = 'behavior'
  AND p.group_code IN ('{{group_code}}', 'company')
  AND p.month IN (DATE '{{month}}', DATE '{{month_before}}')
ORDER BY p.group_code, p.item, p.month
