-- Employees, pseudonymised: staff group, home cost centre, FTE; no role codes or names.
select ek.employee_key, e.staff_group, e.home_cost_centre, e.department, e.fte,
       year(e.contract_start) as contract_start_year, e.status
from {{ ref('stg_db__employee') }} e join {{ ref('employee_xref') }} ek using (employee_id)
