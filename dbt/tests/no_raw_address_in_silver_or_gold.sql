-- Governance: street names must not appear in any silver/gold table column.
select table_schema, table_name, column_name
from information_schema.columns
where table_schema in ('silver', 'gold')
  and column_name in ('adresse_nom_voie', 'adresse_numero', 'adresse_suffixe', 'id_parcelle')
