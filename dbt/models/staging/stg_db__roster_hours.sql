-- Rostered hours per employee, month and cost centre (HR database extract).
select period, employee_id, cost_centre, hours from {{ source('raw', 'db_hr_roster_hours') }}
