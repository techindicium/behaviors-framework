-- query: 01_cost
-- visual: the three top numbers (analysis cost, tokens, dollars per million tokens)
-- access: aggregate
-- The month's cost, with no person or run. A month with fewer people than the minimum group (3 by default) already comes
-- fully suppressed in the table (tokens and costs empty), and the dashboard counts it as suppressed, without estimating. A month only appears after it closes, with the slack.
-- The dashboard sums, in the browser, the tokens and the cost of the rows of the same month; the people column (band) never
-- goes into a calculation.
SELECT c.month,
       c.stage,
       c.usage_origin,
       c.model,
       c.people,
       c.conversations,
       c.input_tokens,
       c.output_tokens,
       c.cache_read_tokens,
       c.cache_write_5m_tokens,
       c.cache_write_1h_tokens,
       c.cost_usd,
       c.late
FROM {catalog}.{schema}.load_cost AS c
WHERE c.month >= DATE '{{cost_month_start}}'
  AND c.month <= DATE '{{month}}'
ORDER BY c.month, c.stage, c.model
