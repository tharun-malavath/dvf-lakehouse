select
    *,
    round(100 * (median_price_m2 / lag(median_price_m2) over (partition by code_departement, property_type order by year) - 1), 1)
        as yoy_change_pct
from (
    select code_departement, property_type, year(date_mutation) as year, count(*) as n_sales,
           round(quantile_cont(price_per_m2, 0.5)) as median_price_m2
    from {{ ref('dvf_sales') }}
    group by all
)
