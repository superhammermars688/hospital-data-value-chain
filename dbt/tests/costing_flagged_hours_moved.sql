-- With the roster correction on (D-043), flagged hours (check Q10) keep no hours on their
-- cost centre unless the employee has no unflagged hours in the whole costing year, and
-- every employee-month keeps its total hours.
{{ config(tags=['costing']) }}
{% if var('correct_suspect_hours') %}
with usual as (
    select distinct employee_key from {{ ref('cost_staff_hours') }} where not cost_centre_suspect and hours_booked > 0
),
left_over as (
    select month, employee_key, cost_centre, hours from {{ ref('cost_staff_hours') }}
    where cost_centre_suspect and hours > 0.000001 and employee_key in (select employee_key from usual)
),
totals as (
    select month, employee_key, {{ dsum('hours') }} as hours, {{ dsum('hours_booked') }} as hours_booked
    from {{ ref('cost_staff_hours') }} group by all
    having abs({{ dsum('hours') }} - {{ dsum('hours_booked') }}) > 0.0001
)
select month, employee_key, cost_centre, hours, 'flagged hours left' as problem from left_over
union all
select month, employee_key, null, hours, 'hours not kept' from totals
{% else %}
select 1 where false
{% endif %}
