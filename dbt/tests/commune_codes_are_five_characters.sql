-- Fails if any commune code lost its leading zero (e.g. Nice 06088 parsed as 6088).
select code_commune from {{ ref('dvf_mutations') }} where length(code_commune) <> 5
