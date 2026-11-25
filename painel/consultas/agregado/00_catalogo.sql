-- consulta: 00_catalogo
-- visual: os nomes e as dimensões dos behaviors em todos os visuais
-- acesso: agregado
-- Uma linha por behavior em cada versão do catálogo. O painel usa o título da versão de cada célula, ou o de
-- qualquer versão quando a célula é de uma janela mista.
SELECT k.comportamento,
       k.versao_catalogo,
       k.titulo_pt,
       k.titulo_en,
       k.dimensao,
       k.estado_medicao,
       k.gabarito
FROM {catalogo}.{schema}.comportamento_catalogo AS k
ORDER BY k.dimensao, k.comportamento, k.versao_catalogo
