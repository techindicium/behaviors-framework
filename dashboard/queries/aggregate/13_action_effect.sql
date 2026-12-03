-- query: 13_action_effect
-- visual: the enablement team's actions and their effect
-- access: aggregate
-- One row per action the enablement team recorded: the team's and the company's practice frequency (practiced over
-- judged, the main measure) in the calendar month before the action and in the month after, and the team's change minus
-- the company's. Every number is counted by the code; outside status = measured the numbers are null (waiting, or
-- too_little_to_conclude when a cell is suppressed). The effect is a comparison, not a proof that the action caused the
-- change.
SELECT e.group_code,
       e.item_type,
       e.item,
       e.action_date,
       e.description,
       e.month_before,
       e.month_after,
       e.team_frequency_before,
       e.team_frequency_after,
       e.company_frequency_before,
       e.company_frequency_after,
       e.team_change,
       e.company_change,
       e.effect,
       e.status
FROM {catalog}.{schema}.enablement_action_effect AS e
ORDER BY e.action_date, e.group_code, e.item_type, e.item
