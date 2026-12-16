-- Elective waiting list: referral, date to come in, cancellations and waiting days.
select waiting_list_key, patient_key, department, planned_procedure,
       {{ local_date('referral_utc') }} as referral_date, {{ local_date('tci_utc') }} as tci_date,
       wait_days, cancellations, status, encounter_key
from {{ ref('waiting_list') }}
