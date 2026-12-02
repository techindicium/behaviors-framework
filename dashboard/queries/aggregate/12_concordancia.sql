-- query: 12_concordancia
-- visual: a concordância humano × IA, por behavior, no último mês auditado
-- access: aggregate
-- Uma linha por mês e behavior com itens auditados: uma pessoa autorizada julgou de novo, às cegas, uma amostra dos
-- veredictos do juiz. Todo número é contado pelo código; com menos itens que o grupo mínimo, agreement_pct vem nulo
-- (suppression_reason = few_items). O painel mostra o último mês até o mês escolhido.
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
