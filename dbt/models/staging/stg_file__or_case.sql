-- Theatre cases (IF-21, daily CSV of the cases that ended that day). Local times.
select {{ csv('or_case_id') }} as or_case_id, {{ csv('visit_no') }} as visit_no, {{ csv('mrn') }} as mrn,
       {{ csv('suite') }} as suite, {{ csv('room') }} as room, {{ csv('procedure_code') }} as procedure_code,
       {{ csv('urgency') }} as urgency, {{ csv('anaesthesia_type') }} as anaesthesia_type,
       {{ local_to_utc(csv('patient_in_dt', 'timestamp')) }} as patient_in_utc,
       {{ local_to_utc(csv('incision_dt', 'timestamp')) }} as incision_utc,
       {{ local_to_utc(csv('closure_dt', 'timestamp')) }} as closure_utc,
       {{ local_to_utc(csv('patient_out_dt', 'timestamp')) }} as patient_out_utc,
       {{ csv('surgeon_id') }} as surgeon_id, {{ csv('anaesthetist_id') }} as anaesthetist_id,
       {{ csv('scrub_nurse_id') }} as scrub_nurse_id,
       file_name
from {{ source('raw', 'file_theatre_or_cases') }}
