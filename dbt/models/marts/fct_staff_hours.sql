-- Hours worked per employee, month and cost centre (roster). Two roster lines for the same
-- employee, month and cost centre (Q11) are added up; suspect bookings are flagged (Q10, Q11).
select cast(period || '-01' as date) as month, employee_key, cost_centre, any_value(staff_group) as staff_group,
       any_value(home_cost_centre) as home_cost_centre, round(sum(hours), 2) as hours, count(*) as roster_lines,
       bool_or(cost_centre_suspect) as cost_centre_suspect
from {{ ref('staff_hours') }}
group by all
