select drug_code, inn, dose_unit, route, unit_price from {{ source('raw', 'db_pharmacy_drug_catalogue') }}
