-- D1: one figure per period, department and indicator; suppressed cells show nothing and
-- shown cells have at least `small_cell` behind them; the hospital figures of the period
-- equal the metric definitions of bi/metrics.yaml computed directly on the marts.
{{ config(tags=['decision']) }}
with k as (select * from {{ ref('mart_kpi_month') }}),
hospital as (
    select indicator, value from k where period_type = 'year' and department = 'ALL'
),
direct as (
    select 'inpatient_discharges' as indicator, cast(count(*) as double) as value
    from {{ ref('fct_encounter') }} where encounter_class = 'inpatient' and discharged_in_analysis_period
    union all
    select 'average_length_of_stay', sum(los_days) / count(*)
    from {{ ref('fct_encounter') }} where encounter_class = 'inpatient' and discharged_in_analysis_period
    union all
    select 'cost_per_drg_case', sum(cost_inek) / count(*) from {{ ref('fct_case_cost') }} where in_drg_scope
)
select 'duplicate figure' as problem, indicator from k
group by period_type, period, department, indicator having count(*) > 1
union all
select 'suppressed cell shows a value', indicator from k
where is_suppressed and (value is not null or numerator is not null or cases is not null)
union all
select 'small cell shown', indicator from k where not is_suppressed and cases < {{ var('small_cell') }}
union all
select 'differs from the metric definition', d.indicator
from direct d left join hospital h on h.indicator = d.indicator
where h.value is null or abs(h.value - d.value) > 1e-9 * greatest(1, abs(d.value))
