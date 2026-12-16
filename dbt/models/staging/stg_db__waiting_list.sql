-- Elective waiting list (PAS database extract). Local times.
select wl_id, mrn, department, planned_procedure,
       {{ local_to_utc('referral_dt') }} as referral_utc, {{ local_to_utc('tci_dt') }} as tci_utc,
       visit_no, cancellations, status
from {{ source('raw', 'db_pas_waiting_list') }}
