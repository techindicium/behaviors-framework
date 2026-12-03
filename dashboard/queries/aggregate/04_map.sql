-- query: 04_map
-- visual: the heat map (behaviors and dimensions × month) and the month-by-month evolution in the detail
-- access: aggregate
-- Each month is the window that ends in it (the Installation's aggregate_window_days, 90 days by default): neighboring months
-- overlap. The frequency is per conversation (of the judged conversations, in how many the good practice showed up). The dashboard only compares two months
-- when both have the same catalog version (and neither is "mixed"), and never derives a number for a hidden
-- cell from other cells.
SELECT p.group_code,
       p.item_type,
       p.item,
       p.month,
       p.catalog_version,
       p.measurement_status,
       p.practice_frequency,
       p.suppressed,
       p.suppression_reason
FROM {catalog}.{schema}.company_behavior_practice AS p
WHERE p.group_code = '{{group_code}}'
  AND p.month >= DATE '{{month_start}}'
  AND p.month <= DATE '{{month}}'
ORDER BY p.item_type, p.item, p.month
