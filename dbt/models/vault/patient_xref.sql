-- Re-identification table for patients (restricted to key holders): MRN, its record
-- pseudonym and the person pseudonym (of the surviving MRN).
select mrn, survivor_mrn,
       {{ pseudo('patient-record', 'mrn') }} as record_key,
       {{ pseudo('patient', 'survivor_mrn') }} as patient_key,
       cluster_size
from {{ ref('empi_person') }}
