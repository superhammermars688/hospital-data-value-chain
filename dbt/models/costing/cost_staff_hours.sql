-- Hours worked per employee, month and cost centre in the costing year, as booked and
-- corrected (D-043). Hours the platform flagged as booked on an unusual cost centre
-- (check Q10) go to the employee's usual cost centres: those of the same month, in
-- proportion to the hours there; in a month with only flagged hours, those of the
-- whole year. An employee with no unflagged hours in the year keeps the booking. The
-- correction is switched by `personnel.correct_suspect_hours` in config/costing.yaml.
with h as (
    select month, employee_key, staff_group, home_cost_centre, cost_centre, hours,
           coalesce(cost_centre_suspect, false) and {{ var("correct_suspect_hours") }} as flagged,
           coalesce(cost_centre_suspect, false) as cost_centre_suspect
    from {{ ref('fct_staff_hours') }}
    where month >= date '{{ var("analysis_start") }}' and month < date '{{ var("analysis_end") }}' and hours > 0
),
m as (
    select month, employee_key, any_value(staff_group) as staff_group, any_value(home_cost_centre) as home_cost_centre,
           {{ dsum('hours') }} as hours, {{ dsum('case when flagged then 0 else hours end') }} as usual_hours
    from h group by all
),
yc as (
    select employee_key, cost_centre, sum(cast(hours as decimal(38, 9))) as usual_hours
    from h where not flagged group by employee_key, cost_centre
),
y as (
    select employee_key, cost_centre, cast(usual_hours as double) as usual_hours,
           cast(sum(usual_hours) over (partition by employee_key) as double) as year_usual_hours
    from yc
),
corrected as (
    select h.month, h.employee_key, h.staff_group, h.home_cost_centre, h.cost_centre, h.cost_centre_suspect,
           h.hours as hours_booked,
           case when not h.flagged and m.usual_hours > 0 then h.hours * m.hours / m.usual_hours
                when m.usual_hours > 0 then 0.0
                when h.employee_key in (select employee_key from y) then 0.0
                else h.hours end as hours
    from h join m using (month, employee_key)
),
moved as (
    select m.month, m.employee_key, m.staff_group, m.home_cost_centre, y.cost_centre, false as cost_centre_suspect,
           0.0 as hours_booked, m.hours * y.usual_hours / y.year_usual_hours as hours
    from m join y using (employee_key)
    where m.usual_hours = 0
)
select month, employee_key, staff_group, home_cost_centre, cost_centre, bool_or(cost_centre_suspect) as cost_centre_suspect,
       {{ dsum('hours_booked') }} as hours_booked, {{ dsum('hours') }} as hours
from (select * from corrected union all by name select * from moved)
group by month, employee_key, staff_group, home_cost_centre, cost_centre
