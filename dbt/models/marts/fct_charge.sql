-- Charged services (activity feed to billing) per encounter.
select charge_key, encounter_key, patient_key, sending_system, service_date, code_system, service_code, quantity,
       performing_unit, cost_centre
from {{ ref('charge') }}
