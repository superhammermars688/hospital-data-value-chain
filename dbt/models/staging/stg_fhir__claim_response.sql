-- Insurer adjudications (FHIR ClaimResponse).
with r as (select id, resource from {{ source('raw', 'fhir_resource') }} where resource_type = 'ClaimResponse')
select id as response_id,
       replace(resource ->> '$.request.reference', 'Claim/', '') as claim_id,
       resource ->> '$.outcome' as outcome,
       {{ fhir_ts("resource ->> '$.created'") }} as created_utc,
       cast(resource ->> '$.total[0].amount.value' as double) as paid_amount
from r
