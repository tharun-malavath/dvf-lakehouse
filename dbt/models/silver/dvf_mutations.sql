{{ config(materialized='incremental', unique_key='id_mutation', incremental_strategy='delete+insert',
          on_schema_change='fail') }}
-- One row per sale (id_mutation), latest delivered version, with a rejection_reason when it fails a rule.
-- Rejected sales stay here (and in dvf_quarantine) instead of being dropped, so a corrected
-- re-delivery can move a sale out of quarantine, or into it.
--
-- Real-data trap: a sale can list the SAME flat on several rows (one per parcel or lot it touches).
-- In 2025, 73% of "two-dwelling" sales were one dwelling listed twice. Counting rows would quarantine
-- them and double their surface, so dwellings are de-duplicated on (type, surface, rooms, lot) first.
with rows as (
    select * from {{ ref('stg_dvf__rows') }}
    {% if is_incremental() %}
    where id_mutation in (select id_mutation from {{ ref('stg_dvf__rows') }}
                          where _ingested_at > (select coalesce(max(_ingested_at), '1900-01-01') from {{ this }}))
    {% endif %}
    qualify _ingested_at = max(_ingested_at) over (partition by id_mutation)
),
sale as (
    select
        id_mutation,
        any_value(date_mutation)                                   as date_mutation,
        any_value(nature_mutation)                                 as nature_mutation,
        max(valeur_fonciere)                                       as price_eur,
        any_value(code_commune)                                    as code_commune,
        any_value(nom_commune)                                     as nom_commune,
        any_value(code_departement)                                as code_departement,
        count(distinct coalesce(lot1_numero, '-')) filter (where type_local = 'Dépendance') as n_outbuildings,
        count(*) filter (where type_local like 'Local industriel%') as n_commercial,
        any_value(lon_approx)                                      as lon_approx,
        any_value(lat_approx)                                      as lat_approx,
        any_value(address_key)                                     as address_key,
        any_value(_source_file)                                    as source_file,
        max(_ingested_at)                                          as _ingested_at,
        count(*)                                                   as n_rows
    from rows
    group by id_mutation
),
dwellings as (
    select id_mutation,
           count(*)                    as n_dwellings,
           any_value(type_local)       as property_type,
           sum(surface_reelle_bati)    as surface_m2,
           any_value(nombre_pieces)    as rooms
    from (select distinct id_mutation, type_local, surface_reelle_bati, nombre_pieces, lot1_numero
          from rows where type_local in ('Appartement', 'Maison'))
    group by id_mutation
)
select
    s.id_mutation, s.date_mutation, s.nature_mutation, s.price_eur, s.code_commune, s.nom_commune, s.code_departement,
    coalesce(d.n_dwellings, 0)                                    as n_dwellings,
    d.property_type, d.surface_m2, d.rooms, s.n_outbuildings, s.n_commercial, s.n_rows,
    s.nature_mutation = 'Vente en l''état futur d''achèvement'   as is_new_build,
    s.lon_approx, s.lat_approx, s.address_key, s.source_file, s._ingested_at,
    case when d.surface_m2 > 0 then s.price_eur / d.surface_m2 end as price_per_m2,
    case
        when s.nature_mutation not in ('Vente', 'Vente en l''état futur d''achèvement') then 'not_a_sale'
        when s.date_mutation is null                                  then 'invalid_date'
        when coalesce(d.n_dwellings, 0) = 0                           then 'no_dwelling'
        when d.n_dwellings > 1                                        then 'multiple_dwellings'
        when s.n_commercial > 0                                       then 'mixed_with_commercial'
        when s.price_eur is null or s.price_eur <= 0                  then 'missing_price'
        when d.surface_m2 is null or d.surface_m2 < 9                 then 'invalid_surface'
        when s.price_eur / d.surface_m2 not between 500 and 30000     then 'price_per_m2_out_of_range'
    end as rejection_reason
from sale s
left join dwellings d using (id_mutation)
