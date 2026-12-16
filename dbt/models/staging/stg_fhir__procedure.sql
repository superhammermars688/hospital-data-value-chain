-- Procedures (FHIR Procedure): bedside and ward procedures from the EPR, and theatre
-- cases (identified by their case number, also delivered in the theatre file).
with r as (select id, resource from {{ source('raw', 'fhir_resource') }} where resource_type = 'Procedure')
select id as procedure_id,
       resource ->> '$.identifier[0].value' as or_case_id,
       replace(resource ->> '$.encounter.reference', 'Encounter/', '') as visit_no,
       replace(resource ->> '$.subject.reference', 'Patient/', '') as mrn,
       resource ->> '$.code.coding[0].code' as procedure_code,
       {{ fhir_ts("resource ->> '$.performedPeriod.start'") }} as start_utc,
       {{ fhir_ts("resource ->> '$.performedPeriod.end'") }} as end_utc,
       resource ->> '$.location.identifier.value' as location
from r
