-- query: 06_shadow
-- visual: the new behaviors (the ranking, the presence map and the risk alert)
-- access: aggregate
-- The blind discovery queue, with no person, conversation, area or day: only the published new behavior (3 people or more), the
-- variation of a catalog behavior and the critical risk alert (only the paraphrase, the type, the level and the month). It has no
-- area, so the dashboard's area filter does not apply here. The counts of people and teams come in bands.
SELECT d.new_behavior_id,
       d.published_as,
       d.title,
       d.description,
       d.side,
       d.status,
       d.catalog_behavior,
       d.risk_type,
       d.risk_level,
       d.sampled_occurrences,
       d.signal_occurrences,
       d.good_occurrences,
       d.risky_occurrences,
       d.distinct_people,
       d.distinct_teams,
       d.first_month,
       d.since_month,
       d.last_month
FROM {catalog}.{schema}.new_behavior AS d
WHERE d.status IS NULL
   OR d.status <> 'discarded'
ORDER BY CASE WHEN d.sampled_occurrences IS NULL THEN 1 ELSE 0 END,
         d.sampled_occurrences DESC,
         d.new_behavior_id
