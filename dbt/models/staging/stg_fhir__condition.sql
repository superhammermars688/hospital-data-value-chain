-- Diagnoses (FHIR Condition), coded in ICD-10 categories.
with r as (select id, resource from {{ source('raw', 'fhir_resource') }} where resource_type = 'Condition')
select id as condition_id,
       replace(resource ->> '$.encounter.reference', 'Encounter/', '') as visit_no,
       replace(resource ->> '$.subject.reference', 'Patient/', '') as mrn,
       resource ->> '$.code.coding[0].code' as icd10,
       {{ fhir_ts("resource ->> '$.recordedDate'") }} as recorded_utc
from r
