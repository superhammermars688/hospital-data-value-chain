-- Payroll (IF-24, monthly CSV): one row per employee and month, booked to one cost centre.
select {{ csv('period') }} as period, {{ csv('employee_id') }} as employee_id, {{ csv('cost_centre') }} as cost_centre,
       {{ csv('gross_pay', 'double') }} as gross_pay, {{ csv('employer_social', 'double') }} as employer_social,
       file_name
from {{ source('raw', 'file_hr_payroll') }}
