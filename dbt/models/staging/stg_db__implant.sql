-- Implant register (materials database extract): lot and serial number per implant.
select implant_id, item_code, visit_no, mrn, or_case_id, {{ local_to_utc('implanted_dt') }} as implanted_utc
from {{ source('raw', 'db_materials_implants') }}
