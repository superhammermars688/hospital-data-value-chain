-- Full cost per disease group (a DRG without its complication split) of the costing year:
-- how much the group adds up to and what one case costs. Shares are of all DRG cases;
-- groups under the small-cell limit count in the total but have no row (D-059).
with c as (
    select d.base_drg, d.disease, d.mdc_label, f.los_days, f.cost_full
    from {{ ref('fct_case_cost') }} f join {{ ref('dim_drg') }} d using (drg)
    where f.in_drg_scope
),
g as (
    select base_drg, disease, mdc_label, count(*) as cases, {{ davg("los_days") }} as mean_los_days,
           {{ dsum("cost_full") }} as cost_full, {{ davg("cost_full") }} as mean_cost_full,
           quantile_cont(cost_full, 0.25) as cost_q1, quantile_cont(cost_full, 0.5) as cost_median,
           quantile_cont(cost_full, 0.75) as cost_q3
    from c group by all
),
ranked as (
    select *, row_number() over (order by cost_full desc, base_drg) as cost_rank,
           cost_full / cast(sum(cast(cost_full as decimal(38, 9))) over () as double) as cost_share
    from g
)
select base_drg, disease, mdc_label, cost_rank, cases, round(mean_los_days, 4) as mean_los_days,
       round(cost_full, 2) as cost_full, round(cost_share, 6) as cost_share,
       round(sum(cast(cost_share as decimal(38, 12))) over (order by cost_rank), 6)::double as cumulative_share,
       round(mean_cost_full, 2) as mean_cost_full, round(cost_q1, 2) as cost_q1, round(cost_median, 2) as cost_median,
       round(cost_q3, 2) as cost_q3
from ranked
qualify cases >= {{ var('small_cell') }}
order by cost_rank
