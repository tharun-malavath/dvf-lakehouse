-- Typed, privacy-reduced view of bronze rows. Raw street addresses never leave this model:
-- they become a salted hash (address_key) and coordinates are rounded to ~100 m.
select
    id_mutation,
    try_cast(date_mutation as date)                               as date_mutation,
    nature_mutation,
    try_cast(replace(valeur_fonciere, ',', '.') as double)         as valeur_fonciere,
    lpad(code_commune, 5, '0')                                     as code_commune,
    nom_commune,
    lpad(code_departement, 2, '0')                                 as code_departement,
    nullif(type_local, '')                                         as type_local,
    try_cast(surface_reelle_bati as double)                        as surface_reelle_bati,
    try_cast(try_cast(nombre_pieces_principales as double) as integer) as nombre_pieces,
    nullif(lot1_numero, '')                                        as lot1_numero,
    round(try_cast(longitude as double), 3)                        as lon_approx,
    round(try_cast(latitude as double), 3)                         as lat_approx,
    sha256(concat_ws('|', '{{ var("address_salt") }}', adresse_numero, adresse_nom_voie, code_commune)) as address_key,
    _source_file,
    _file_hash,
    _run_id,
    _ingested_at
from {{ source('bronze', 'dvf_raw') }}
