-- The disease groups add up. Every cost-centre group of the matrix has an area; the areas
-- shown sum to the mean cost of a case, less only what is left out for small cells: never
-- more than the mean, and below it by no more than the cost in cost-centre groups that fewer
-- cases than the limit used. The groups shown plus those under the limit make the cost of all
-- DRG cases.
{{ config(tags=['costing']) }}
with a as (
    select base_drg, sum(mean_cost_full) as areas from {{ ref('mart_disease_cost_area') }} group by 1
),
used as (
    select d.base_drg, x.cost_centre_group, sum(x.amount) as amount,
           count(distinct x.encounter_key) filter (where x.amount > 0) as cases
    from {{ ref('fct_case_cost_matrix') }} x
    join {{ ref('fct_case_cost') }} f using (encounter_key)
    join {{ ref('dim_drg') }} d using (drg)
    group by 1, 2
),
left_out as (
    select base_drg, sum(amount) as amount from used where cases < {{ var('small_cell') }} group by 1
)
select 'areas above the mean cost' as problem, m.base_drg
from {{ ref('mart_disease_cost') }} m join a using (base_drg) where a.areas > m.mean_cost_full + 0.07
union all
select 'areas below the mean cost', m.base_drg
from {{ ref('mart_disease_cost') }} m left join a using (base_drg) left join left_out l using (base_drg)
where coalesce(a.areas, 0) < m.mean_cost_full - coalesce(l.amount, 0) / m.cases - 0.07
union all
select 'cost without an area', base_drg from {{ ref('mart_disease_cost_area') }} where area is null
union all
select 'groups do not add up', 'ALL'
from (select sum(f.cost_full) as total,
             (select sum(cost_full) from {{ ref('mart_disease_cost') }}) as shown,
             sum(f.cost_full) filter (where d.base_drg not in (select base_drg from {{ ref('mart_disease_cost') }})) as small
      from {{ ref('fct_case_cost') }} f join {{ ref('dim_drg') }} d using (drg) where f.in_drg_scope)
where abs(total - shown - coalesce(small, 0)) > 1
