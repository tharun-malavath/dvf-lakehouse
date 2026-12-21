-- Monthly market indicators per commune and property type. Groups with fewer than
-- var('min_group_size') sales are suppressed so individual sales can't be singled out.
select
    code_departement,
    code_commune,
    any_value(nom_commune)                                  as nom_commune,
    property_type,
    date_trunc('month', date_mutation)::date                 as month,
    count(*)                                                 as n_sales,
    round(quantile_cont(price_per_m2, 0.5))                  as median_price_m2,
    round(quantile_cont(price_per_m2, 0.25))                 as p25_price_m2,
    round(quantile_cont(price_per_m2, 0.75))                 as p75_price_m2,
    round(quantile_cont(price_eur, 0.5))                     as median_price_eur
from {{ ref('dvf_sales') }}
group by all
having count(*) >= {{ var('min_group_size') }}
