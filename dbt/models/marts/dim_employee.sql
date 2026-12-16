-- Staff (pseudonymised) with staff group (role), home cost centre and contracted FTE.
select employee_key, staff_group, home_cost_centre, department, fte, contract_start_year, status
from {{ ref('employee') }}
