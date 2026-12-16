-- Patient-specific drug dispenses with cost; the station is mapped to its ward.
select dispense_key, encounter_key, patient_key, unit, cost_centre, drug_code, quantity, dose_unit, route,
       dispense_date, unit_price, cost_eur, station_retired
from {{ ref('dispense') }}
