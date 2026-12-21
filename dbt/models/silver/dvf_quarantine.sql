{{ config(materialized='view') }}
select id_mutation, date_mutation, code_commune, nature_mutation, price_eur, surface_m2, n_dwellings,
       rejection_reason, source_file, _ingested_at
from {{ ref('dvf_mutations') }} where rejection_reason is not null
