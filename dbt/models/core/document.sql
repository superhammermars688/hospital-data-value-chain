-- Signed discharge letters (metadata only; the text stays in the EPR).
with d as (select * from {{ ref('stg_hl7__document') }}
           qualify row_number() over (partition by document_id order by sent_utc desc) = 1)
select {{ pseudo('document', 'd.document_id') }} as document_key, ex.encounter_key, px.patient_key,
       d.document_type, d.created_utc, d.signed_utc,
       round(datediff('second', d.created_utc, d.signed_utc) / 3600.0, 2) as sign_delay_hours
from d
left join {{ ref('encounter_xref') }} ex using (visit_no)
left join {{ ref('patient_xref') }} px using (mrn)
