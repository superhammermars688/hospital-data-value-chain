-- Claims to insurers (DRG case payments) and their outcome.
select claim_key, encounter_key, patient_key, insurer, drg, relative_weight, base_rate, amount, created_date,
       status, paid_amount, {{ local_date('adjudicated_utc') }} as adjudicated_date, days_to_payment
from {{ ref('claim') }}
