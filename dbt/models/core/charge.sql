-- Captured services (DFT^P03) from theatre, radiology and laboratory: the activity record
-- for costing. Laboratory charges of patients without an MRN follow the linkage.
with c as (select * from {{ ref('stg_hl7__charge') }}),
link as (select lis_patient_id, visit_no, mrn from {{ ref('lab_patient_link') }} where link_status = 'linked')
select {{ pseudo('charge', "c.message_id || '/' || c.line_no") }} as charge_key,
       ex.encounter_key, px.patient_key, c.sending_system, c.service_utc,
       {{ local_date('c.service_utc') }} as service_date, c.code_system, c.service_code, c.quantity,
       c.performing_unit, u.cost_centre, ek.employee_key as performer_key
from c
left join link on c.visit_no is null and link.lis_patient_id = c.lis_patient_id
left join {{ ref('encounter_xref') }} ex on ex.visit_no = coalesce(c.visit_no, link.visit_no)
left join {{ ref('patient_xref') }} px on px.mrn = coalesce(c.mrn, link.mrn)
left join {{ ref('stg_ref__unit') }} u on u.unit = c.performing_unit
left join {{ ref('employee_xref') }} ek on ek.employee_id = c.performer_id
