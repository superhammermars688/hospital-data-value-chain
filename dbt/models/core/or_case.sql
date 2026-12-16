-- Theatre and interventional cases from the nightly theatre file; staff pseudonymised.
with c as (select * from {{ ref('stg_file__or_case') }}
           qualify row_number() over (partition by or_case_id order by file_name desc) = 1)
select {{ pseudo('or-case', 'c.or_case_id') }} as or_case_key, ex.encounter_key, px.patient_key,
       c.suite, c.room, c.procedure_code, c.urgency, c.anaesthesia_type,
       c.patient_in_utc, c.incision_utc, c.closure_utc, c.patient_out_utc,
       {{ local_date('c.patient_in_utc') }} as case_date,
       round(datediff('second', c.patient_in_utc, c.patient_out_utc) / 60.0, 1) as room_minutes,
       round(datediff('second', c.incision_utc, c.closure_utc) / 60.0, 1) as procedure_minutes,
       c.incision_utc is null as incision_missing,
       s.employee_key as surgeon_key, a.employee_key as anaesthetist_key, n.employee_key as scrub_nurse_key
from c
left join {{ ref('encounter_xref') }} ex using (visit_no)
left join {{ ref('patient_xref') }} px using (mrn)
left join {{ ref('employee_xref') }} s on s.employee_id = c.surgeon_id
left join {{ ref('employee_xref') }} a on a.employee_id = c.anaesthetist_id
left join {{ ref('employee_xref') }} n on n.employee_id = c.scrub_nurse_id
