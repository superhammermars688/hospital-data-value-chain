-- Cost per DRG of the costing year (DRG cases only): cost by method and the top-down
-- per-diem cost for comparison.
select c.drg, d.drg_label, d.mdc, d.partition, d.relative_weight, count(*) as cases,
       round({{ davg("c.los_days") }}, 4) as mean_los_days,
       round({{ dsum("c.cost_inek") }}, 2) as cost_inek, round({{ dsum("c.cost_full") }}, 2) as cost_full,
       round({{ davg("c.cost_inek") }}, 2) as mean_cost_inek, round({{ davg("c.cost_full") }}, 2) as mean_cost_full,
       round({{ davg("c.cost_direct") }}, 2) as mean_cost_direct, round({{ davg("c.cost_step_down") }}, 2) as mean_cost_step_down,
       round({{ davg("c.cost_reciprocal") }}, 2) as mean_cost_reciprocal, round({{ davg("c.cost_tdabc") }}, 2) as mean_cost_tdabc,
       round({{ davg("c.cost_per_diem") }}, 2) as mean_cost_per_diem, round({{ davg("c.individual_cost") }}, 2) as mean_individual_cost,
       round(stddev_samp(c.cost_inek) / nullif({{ davg("c.cost_inek") }}, 0), 3) as cost_cv
from {{ ref('fct_case_cost') }} c
left join {{ ref('dim_drg') }} d using (drg)
where c.in_drg_scope
group by all
