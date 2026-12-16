-- Diagnosis roles of each encounter (Encounter.diagnosis): DD discharge (principal)
-- diagnosis, CM comorbidity (secondary).
with r as (select id, resource from {{ source('raw', 'fhir_resource') }} where resource_type = 'Encounter'),
d as (select id, unnest(cast(resource -> '$.diagnosis' as json[])) as dx from r)
select id as visit_no,
       replace(dx ->> '$.condition.reference', 'Condition/', '') as condition_id,
       dx ->> '$.use.coding[0].code' as diagnosis_use,
       cast(dx ->> '$.rank' as integer) as diagnosis_rank
from d
