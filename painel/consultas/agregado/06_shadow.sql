-- consulta: 06_shadow
-- visual: os behaviors novos (o ranking, o mapa de presença e o alerta de risco)
-- acesso: agregado
-- A fila da descoberta cega, sem pessoa, conversa, área nem dia: só o behavior novo publicado (3 pessoas ou mais), a
-- variação de um behavior do catálogo e o alerta de risco crítico (só a paráfrase, o tipo, o nível e o mês). Não tem
-- área, então o filtro de área do painel não vale aqui. As contagens de pessoas e times vêm em faixa.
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
       d.closing_occurrences,
       d.distinct_people,
       d.distinct_teams,
       d.first_month,
       d.since_month,
       d.last_month
FROM {catalogo}.{schema}.new_behavior AS d
WHERE d.status IS NULL
   OR d.status <> 'discarded'
ORDER BY CASE WHEN d.sampled_occurrences IS NULL THEN 1 ELSE 0 END,
         d.sampled_occurrences DESC,
         d.new_behavior_id
