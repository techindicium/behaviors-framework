-- query: 00_catalog
-- visual: the names and dimensions of the behaviors in every visual
-- access: aggregate
-- One row per behavior in each catalog version. The dashboard uses the title of each cell's version, or that of
-- any version when the cell is from a mixed window.
SELECT k.behavior,
       k.catalog_version,
       k.title_pt,
       k.title_en,
       k.dimension,
       k.measurement_status,
       k.answer_key
FROM {catalog}.{schema}.behavior_catalog AS k
ORDER BY k.dimension, k.behavior, k.catalog_version
