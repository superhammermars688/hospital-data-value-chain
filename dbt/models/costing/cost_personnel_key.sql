-- Key of the personnel cost allocation (InEK Kap. 4.2): for each month, paying cost
-- centre and staff group, the payroll cost of its employees spread over the cost centres
-- where they worked, by their share of hours (corrected and as booked). An employee
-- without recorded hours in the month stays on the paying cost centre.
with share as (
    select month, employee_key, cost_centre,
           hours / cast(sum(cast(hours as decimal(38, 9))) over (partition by month, employee_key) as double) as share,
           hours_booked / cast(sum(cast(hours_booked as decimal(38, 9))) over (partition by month, employee_key) as double)
               as share_booked
    from {{ ref('cost_staff_hours') }}
),
pay as (
    select month, employee_key, cost_centre as home_cost_centre, staff_group, total_cost, employer_social
    from {{ ref('fct_payroll') }}
    where month >= date '{{ var("analysis_start") }}' and month < date '{{ var("analysis_end") }}'
)
select p.month, p.home_cost_centre, p.staff_group, coalesce(s.cost_centre, p.home_cost_centre) as cost_centre,
       {{ dsum('p.total_cost * coalesce(s.share, 1)') }} as payroll_cost,
       {{ dsum('p.total_cost * coalesce(s.share_booked, 1)') }} as payroll_cost_booked,
       {{ dsum('p.employer_social * coalesce(s.share, 1)') }} as employer_social
from pay p
left join share s on s.month = p.month and s.employee_key = p.employee_key
group by all
