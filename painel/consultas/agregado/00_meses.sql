-- consulta: 00_meses
-- visual: o seletor do mês de referência e a cobertura da empresa (quantas pessoas, quanto foi julgado)
-- acesso: agregado
-- Uma linha por mês de referência, só a da empresa inteira. As contagens já vêm em faixa, e a célula escondida vem
-- sem número: esta consulta só as lê, sem soma nem diferença.
SELECT c.mes_ref,
       c.janela_inicio,
       c.pessoas_no_cadastro,
       c.pessoas_observadas,
       c.cobertura_julgada,
       c.nao_confiaveis,
       c.fontes,
       c.suprimida
FROM {catalogo}.{schema}.capacitacao_cobertura AS c
WHERE c.recorte = 'empresa'
  AND c.grupo = 'empresa'
ORDER BY c.mes_ref
