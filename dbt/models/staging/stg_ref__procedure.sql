select code as procedure_code, label, resource, minutes as planned_minutes, turnover as changeover_minutes,
       or_class, anaesthesia, implant_item
from {{ source('raw', 'ref_procedures') }}
