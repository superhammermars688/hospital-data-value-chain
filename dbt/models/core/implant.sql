-- Implants per patient and case (lot and serial numbers stay in the materials system).
select {{ pseudo('implant', 'i.implant_id') }} as implant_key, i.item_code, it.unit_price,
       ex.encounter_key, px.patient_key,
       case when i.or_case_id is not null then {{ pseudo('or-case', 'i.or_case_id') }} end as or_case_key,
       i.implanted_utc
from {{ ref('stg_db__implant') }} i
left join {{ ref('stg_db__item') }} it using (item_code)
left join {{ ref('encounter_xref') }} ex using (visit_no)
left join {{ ref('patient_xref') }} px using (mrn)
