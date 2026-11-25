-- consulta: 00_meses
-- visual: o seletor do mês de referência e a cobertura da empresa (quantas pessoas, quanto foi julgado)
-- acesso: agregado
-- Uma linha por mês de referência, só a da empresa inteira. As contagens já vêm em faixa, e a célula escondida vem
-- sem número: esta consulta só as lê, sem soma nem diferença.
SELECT c.month,
       c.window_start,
       c.people_in_roster,
       c.people_observed,
       c.judged_coverage,
       c.unreliable,
       c.sources,
       c.suppressed
FROM {catalogo}.{schema}.company_coverage AS c
WHERE c.group_type = 'empresa'
  AND c.group_code = 'empresa'
ORDER BY c.month
