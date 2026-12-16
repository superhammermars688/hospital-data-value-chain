-- Employees (HR database extract): role, staff group, home cost centre, FTE. No names.
select employee_id, role_code, staff_group, home_cost_centre, department, fte,
       cast(contract_start as date) as contract_start, status
from {{ source('raw', 'db_hr_employees') }}
