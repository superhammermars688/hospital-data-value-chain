-- Material issues (IF-22, daily CSV): stock issued to a cost centre, a patient or a theatre case.
select {{ csv('issue_id') }} as issue_id, cast({{ csv('issue_date', 'timestamp') }} as date) as issue_date,
       {{ csv('cost_centre') }} as unit, {{ csv('item_code') }} as item_code,
       {{ csv('quantity', 'integer') }} as quantity, {{ csv('issue_type') }} as issue_type,
       {{ csv('visit_no') }} as visit_no, {{ csv('or_case_id') }} as or_case_id,
       file_name
from {{ source('raw', 'file_materials_issues') }}
