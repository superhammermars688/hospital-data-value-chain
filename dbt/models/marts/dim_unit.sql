-- Organisational units (wards, intensive care, services, infrastructure) and the finance
-- cost centre each one books to.
select unit, name as unit_name, kind as unit_kind, department, cost_centre, beds, bed_class
from {{ ref('stg_ref__unit') }}
