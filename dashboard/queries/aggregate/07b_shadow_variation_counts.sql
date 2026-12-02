-- query: 07b_shadow_variation_counts
-- visual: the count of each variation of the new behaviors (the ranking arrow and the variations in the detail)
-- access: aggregate
-- D122: how many times each variation of a new behavior appeared in the sample, over the window total, and its share of the
-- new behavior. The hidden cell (fewer than k people, or the one hidden along with it so the sum does not reveal the hidden one) comes
-- without a number and with the mark, and the dashboard shows it like the other protected cells. The original has its own
-- new_behavior_id in variation_id; the other variations, the variation_id of 07_shadow_variations. No person, conversation,
-- area or day.
SELECT f.new_behavior_id,
       f.variation_id,
       f.relation,
       f.sampled_occurrences,
       f.pct_of_new_behavior,
       f.distinct_people,
       f.suppressed,
       f.suppression_reason
FROM {catalog}.{schema}.new_behavior_variation AS f
WHERE f.slice = 'window'
ORDER BY f.new_behavior_id, f.variation_id
