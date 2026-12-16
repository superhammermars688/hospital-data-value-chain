-- Why the same disease varies: full cost and length of stay by level of complications,
-- for the disease groups the grouper splits (level A major, B some, C none). Levels under
-- the small-cell limit have no row (D-059).
select m.base_drg, m.disease, m.cost_rank, d.level_order, d.complications, count(*) as cases,
       round({{ davg("f.los_days") }}, 4) as mean_los_days, round({{ davg("f.cost_full") }}, 2) as mean_cost_full,
       round(quantile_cont(f.cost_full, 0.25), 2) as cost_q1, round(quantile_cont(f.cost_full, 0.75), 2) as cost_q3
from {{ ref('fct_case_cost') }} f
join {{ ref('dim_drg') }} d using (drg)
join {{ ref('mart_disease_cost') }} m using (base_drg)
where f.in_drg_scope and d.level_order is not null
group by all
having count(*) >= {{ var('small_cell') }}
order by m.cost_rank, d.level_order
