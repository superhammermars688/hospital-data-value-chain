-- Procedures of the hospital catalogue with planned minutes, changeover time and resource.
select procedure_code, label as procedure_label, resource, planned_minutes, changeover_minutes, or_class, anaesthesia,
       implant_item
from {{ ref('stg_ref__procedure') }}
