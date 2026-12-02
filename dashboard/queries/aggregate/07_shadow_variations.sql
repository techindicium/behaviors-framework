-- query: 07_shadow_variations
-- visual: the detailed view of a new behavior (its variations)
-- access: aggregate
-- The variations the classifier joined to the new behavior, in paraphrase, with no person or conversation: the rows of the
-- window total (slice window) of new_behavior_variation, except the original's.
SELECT v.variation_id,
       v.new_behavior_id,
       v.relation,
       v.title,
       v.description,
       v.side,
       v.risk_type,
       v.first_month,
       v.fit_reason
FROM {catalog}.{schema}.new_behavior_variation AS v
WHERE v.new_behavior_id = '{{new_behavior_id}}'
  AND v.slice = 'window'
  AND v.relation <> 'original'
ORDER BY v.first_month, v.variation_id
