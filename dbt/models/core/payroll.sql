select p.period, ek.employee_key, e.staff_group, p.cost_centre, p.gross_pay, p.employer_social,
       round(p.gross_pay + p.employer_social, 2) as total_cost
from {{ ref('stg_file__payroll') }} p
join {{ ref('employee_xref') }} ek using (employee_id)
left join {{ ref('stg_db__employee') }} e using (employee_id)
