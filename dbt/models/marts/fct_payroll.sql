-- Payroll cost per employee and month (gross pay and employer social charges).
select cast(period || '-01' as date) as month, employee_key, staff_group, cost_centre, gross_pay, employer_social,
       total_cost
from {{ ref('payroll') }}
