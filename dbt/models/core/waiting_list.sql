-- Elective waiting list (PAS extract), pseudonymised.
select {{ pseudo('waiting-list', 'w.wl_id') }} as waiting_list_key, px.patient_key, w.department, w.planned_procedure,
       w.referral_utc, w.tci_utc, ex.encounter_key, w.cancellations, w.status,
       datediff('day', {{ local_date('w.referral_utc') }}, {{ local_date('w.tci_utc') }}) as wait_days
from {{ ref('stg_db__waiting_list') }} w
left join {{ ref('patient_xref') }} px using (mrn)
left join {{ ref('encounter_xref') }} ex using (visit_no)
