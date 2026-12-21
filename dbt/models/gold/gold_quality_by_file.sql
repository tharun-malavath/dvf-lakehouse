-- Data quality scorecard per delivered file: what share of sales passed, and why the rest failed.
select
    source_file,
    count(*)                                                     as mutations,
    count(*) filter (where rejection_reason is null)             as valid,
    round(100.0 * count(*) filter (where rejection_reason is null) / count(*), 2) as valid_pct,
    count(*) filter (where rejection_reason = 'not_a_sale')       as not_a_sale,
    count(*) filter (where rejection_reason = 'no_dwelling')      as no_dwelling,
    count(*) filter (where rejection_reason = 'multiple_dwellings') as multiple_dwellings,
    count(*) filter (where rejection_reason = 'missing_price')    as missing_price,
    count(*) filter (where rejection_reason = 'invalid_surface')  as invalid_surface,
    count(*) filter (where rejection_reason = 'mixed_with_commercial') as mixed_with_commercial,
    count(*) filter (where rejection_reason = 'price_per_m2_out_of_range') as price_out_of_range
from {{ ref('dvf_mutations') }}
group by source_file
