-- Patients (one row per person after the patient index), pseudonymised. Year of birth only.
select patient_key, birth_year, sex, region, insurer, n_records, registered,
       {{ local_date('first_seen_utc') }} as first_seen_date
from {{ ref('patient') }}
