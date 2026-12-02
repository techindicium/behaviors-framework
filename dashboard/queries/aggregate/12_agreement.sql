-- query: 12_agreement
-- visual: the human × AI agreement, per behavior, in the last audited month
-- access: aggregate
-- One row per month and behavior with audited items: an authorized person judged again, blind, a sample of the
-- judge's verdicts. Every number is counted by the code; with fewer items than the minimum group, agreement_pct comes null
-- (suppression_reason = few_items). The dashboard shows the last month up to the chosen month.
SELECT a.month,
       a.behavior,
       a.items_audited,
       a.agreements,
       a.agreement_pct,
       a.judge_practiced_human_missed,
       a.judge_practiced_human_na,
       a.judge_missed_human_practiced,
       a.judge_missed_human_na,
       a.judge_na_human_practiced,
       a.judge_na_human_missed,
       a.suppression_reason
FROM {catalog}.{schema}.judge_audit AS a
ORDER BY a.month, a.behavior
