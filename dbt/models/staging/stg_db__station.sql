-- Pharmacy delivery stations (pharmacy database extract), with retired codes and their successors.
select station, unit, active, replaced_by from {{ source('raw', 'db_pharmacy_stations') }}
