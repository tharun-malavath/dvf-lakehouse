{{ config(materialized='view') }}
select * exclude (rejection_reason) from {{ ref('dvf_mutations') }} where rejection_reason is null
