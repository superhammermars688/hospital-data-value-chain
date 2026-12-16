-- Emergency department triage (EPR database extract, Manchester-type levels 1-5).
select visit_no, {{ local_to_utc('triage_dt') }} as triage_utc, triage_level, triage_colour
from {{ source('raw', 'db_epr_triage') }}
