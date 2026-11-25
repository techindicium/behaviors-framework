-- consulta: 00_catalogo
-- visual: os nomes e as dimensões dos behaviors em todos os visuais
-- acesso: agregado
-- Uma linha por behavior em cada versão do catálogo. O painel usa o título da versão de cada célula, ou o de
-- qualquer versão quando a célula é de uma janela mista.
SELECT k.behavior,
       k.catalog_version,
       k.title_pt,
       k.title_en,
       k.dimension,
       k.measurement_status,
       k.gold_set
FROM {catalogo}.{schema}.behavior_catalog AS k
ORDER BY k.dimension, k.behavior, k.catalog_version
