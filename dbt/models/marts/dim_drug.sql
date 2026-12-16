-- Drugs of the pharmacy catalogue (INN) with price per unit.
select drug_code, inn, dose_unit, route, unit_price from {{ ref('stg_db__drug') }}
