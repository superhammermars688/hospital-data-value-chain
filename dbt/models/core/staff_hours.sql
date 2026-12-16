-- Rostered hours per employee, month and cost centre, with the findings of checks Q10
-- (unusual cost centre) and Q11 (duplicate line). The booked cost centre is kept; the
-- home cost centre is offered for review.
with r as (select * from {{ ref('stg_db__roster_hours') }}),
f as (select source_key, related_key as cost_centre, check_id from {{ ref('dq_finding') }} where check_id in ('Q10', 'Q11'))
select r.period, ek.employee_key, e.staff_group, r.cost_centre, r.hours, e.home_cost_centre,
       exists (select 1 from f where f.source_key = r.period || '/' || r.employee_id and f.cost_centre = r.cost_centre) as cost_centre_suspect
from r
join {{ ref('employee_xref') }} ek using (employee_id)
left join {{ ref('stg_db__employee') }} e using (employee_id)
