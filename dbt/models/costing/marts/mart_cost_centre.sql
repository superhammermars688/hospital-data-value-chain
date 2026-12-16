-- Every cost centre through the full-cost system: ledger, the moves of step 1
-- (personnel by hours worked, energy by meters), primary cost, what it passes on or
-- receives under each allocation method, its full cost, and the time-driven view of its
-- capacity (practical capacity, minutes used, rate per minute, unused capacity).
with ledger as (select cost_centre, {{ dsum("amount") }} as ledger_cost from {{ ref('cost_ledger') }} group by 1),
prim as (
    select cost_centre, {{ dsum("amount") }} as primary_cost,
           {{ dsum("amount", where="step = 'personnel'") }} as personnel_in,
           {{ dsum("amount", where="step = 'energy'") }} as energy_in
    from {{ ref('cost_centre_primary') }} group by 1
),
moved_out as (
    select booked_cost_centre as cost_centre,
           {{ dsum("amount", where="step = 'personnel'") }} as personnel_out,
           {{ dsum("amount", where="step = 'energy'") }} as energy_out
    from {{ ref('cost_centre_primary') }} group by 1
),
alloc as (
    select cost_centre,
           {{ dsum("amount", where="method = 'direct'") }} as direct,
           {{ dsum("amount", where="method = 'step_down'") }} as step_down,
           {{ dsum("amount", where="method = 'reciprocal'") }} as reciprocal
    from (select receiver as cost_centre, method, amount from {{ ref('cost_allocation') }}
          union all
          select sender, method, -amount from {{ ref('cost_allocation') }})
    group by 1
)
select c.cost_centre, c.units as cost_centre_code, c.cost_centre_name, c.cost_centre_kind, c.cost_centre_group,
       round(coalesce(l.ledger_cost, 0), 2) as ledger_cost,
       round(coalesce(p.personnel_in, 0) - coalesce(o.personnel_out, 0), 2) as personnel_moved,
       round(coalesce(p.energy_in, 0) - coalesce(o.energy_out, 0), 2) as energy_moved,
       round(coalesce(p.primary_cost, 0), 2) as primary_cost,
       round(coalesce(a.direct, 0), 2) as allocated_direct,
       round(coalesce(a.step_down, 0), 2) as allocated_step_down,
       round(coalesce(a.reciprocal, 0), 2) as allocated_reciprocal,
       round(coalesce(p.primary_cost, 0) + coalesce(a.direct, 0), 2) as full_cost_direct,
       round(coalesce(p.primary_cost, 0) + coalesce(a.step_down, 0), 2) as full_cost_step_down,
       round(coalesce(p.primary_cost, 0) + coalesce(a.reciprocal, 0), 2) as full_cost_reciprocal,
       k.capacity_kind, k.usage_driver, round(k.capacity_minutes, 1) as capacity_minutes,
       round(k.used_minutes, 1) as used_minutes, round(k.utilisation, 6) as utilisation,
       round(k.capacity_cost, 2) as capacity_cost, round(k.rate_per_minute, 4) as rate_per_minute,
       round(k.unused_cost, 2) as unused_capacity_cost
from {{ ref('dim_cost_centre') }} c
left join ledger l using (cost_centre)
left join prim p using (cost_centre)
left join moved_out o using (cost_centre)
left join alloc a using (cost_centre)
left join {{ ref('cost_capacity') }} k using (cost_centre)
where c.is_current
