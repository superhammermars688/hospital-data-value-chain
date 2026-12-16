-- One row per medical record number (pseudonymised) and the person it belongs to.
select x.record_key, x.patient_key, x.mrn = x.survivor_mrn as is_survivor, r.registered,
       r.insurance_no is not null as has_insurance_no, r.first_seen_utc
from {{ ref('patient_xref') }} x join {{ ref('int_patient_record') }} r using (mrn)
