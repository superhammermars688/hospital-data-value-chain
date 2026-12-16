-- Claims to insurers (FHIR Claim): one DRG item per claim.
with r as (select id, resource from {{ source('raw', 'fhir_resource') }} where resource_type = 'Claim')
select id as claim_id,
       replace(resource ->> '$.item[0].encounter[0].reference', 'Encounter/', '') as visit_no,
       replace(resource ->> '$.patient.reference', 'Patient/', '') as mrn,
       replace(resource ->> '$.insurer.reference', 'Organization/', '') as insurer_org,
       resource ->> '$.status' as status,
       cast(resource ->> '$.created' as date) as created_date,
       resource ->> '$.item[0].productOrService.coding[0].code' as drg,
       cast(resource ->> '$.item[0].unitPrice.value' as double) as base_rate,
       cast(resource ->> '$.item[0].factor' as double) as relative_weight,
       cast(resource ->> '$.total.value' as double) as amount,
       cast(json_array_length(resource -> '$.diagnosis') as integer) as n_diagnoses
from r
