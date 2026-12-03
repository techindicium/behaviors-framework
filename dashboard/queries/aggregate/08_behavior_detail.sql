-- query: 08_behavior_detail
-- visual: the detailed view of a behavior (the frequency per area, the conversations with the situation and the comparison with 3 months earlier)
-- access: aggregate
-- One behavior in every group, in the reference month and three months earlier. The main measure (practice_frequency) is per
-- conversation: of the judged conversations, in how many the good practice showed up. The rate when the situation appears
-- (practice_rate) comes too, as a secondary line, with the conversations missed. The per-person rate (people_practice_rate,
-- with eligible_people and practicing_people) comes null with fewer eligible people than the minimum group
-- (people_rate_suppressed); the hidden cell comes with no number at all. The dashboard shows it as it is, without filling it in.
SELECT p.group_type,
       p.group_code,
       p.item AS behavior,
       p.month,
       p.catalog_version,
       p.measurement_status,
       p.practice_frequency,
       p.practice_rate,
       p.situation_rate,
       p.conversations_judged,
       p.conversations_with_situation,
       p.conversations_practiced,
       p.conversations_missed,
       p.eligible_people,
       p.practicing_people,
       p.people_practice_rate,
       p.people_rate_suppressed,
       p.suppressed,
       p.suppression_reason
FROM {catalog}.{schema}.company_behavior_practice AS p
WHERE p.item_type = 'behavior'
  AND p.item = '{{behavior}}'
  AND p.month IN (DATE '{{month}}', DATE '{{month_before}}')
ORDER BY p.group_type, p.group_code, p.month
