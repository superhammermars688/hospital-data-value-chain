-- Outpatient appointments with lead time and outcome (attended, no-show).
select appointment_key, patient_key, clinic, department, appointment_type, appointment_date,
       hour({{ utc_to_local('start_utc') }}) as start_hour, duration_min, lead_days, status
from {{ ref('appointment') }}
