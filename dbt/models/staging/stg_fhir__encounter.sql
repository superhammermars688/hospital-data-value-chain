-- Encounters from the FHIR export: used for the diagnosis roles and the ED link (partOf).
with r as (select id, resource from {{ source('raw', 'fhir_resource') }} where resource_type = 'Encounter')
select id as visit_no,
       resource ->> '$.status' as status,
       resource ->> '$.class.code' as class_code,
       replace(resource ->> '$.subject.reference', 'Patient/', '') as mrn,
       resource ->> '$.serviceType.coding[0].code' as department,
       {{ fhir_ts("resource ->> '$.period.start'") }} as start_utc,
       {{ fhir_ts("resource ->> '$.period.end'") }} as end_utc,
       coalesce({{ fhir_date_only("resource ->> '$.period.end'") }}, false) as end_date_only,
       resource ->> '$.hospitalization.admitSource.coding[0].code' as admit_source,
       resource ->> '$.hospitalization.dischargeDisposition.coding[0].code' as discharge_disposition,
       replace(resource ->> '$.partOf.reference', 'Encounter/', '') as part_of_visit_no,
       cast(json_array_length(resource -> '$.diagnosis') as integer) as n_diagnoses
from r
