-- Diagnoses per encounter with their role from Encounter.diagnosis (DD = principal).
select ex.encounter_key, d.diagnosis_rank, c.icd10, r.label as icd10_label,
       case d.diagnosis_use when 'DD' then 'principal' else 'secondary' end as role, c.recorded_utc
from {{ ref('stg_fhir__encounter_diagnosis') }} d
join {{ ref('stg_fhir__condition') }} c using (condition_id)
join {{ ref('encounter_xref') }} ex on ex.visit_no = d.visit_no
left join {{ ref('stg_ref__diagnosis') }} r on r.icd10 = c.icd10
