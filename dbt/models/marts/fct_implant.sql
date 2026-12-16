-- Implants used in theatre cases (individually tracked items).
select implant_key, item_code, unit_price, encounter_key, patient_key, or_case_key,
       {{ local_date('implanted_utc') }} as implant_date
from {{ ref('implant') }}
