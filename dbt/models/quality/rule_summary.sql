-- Rule monitor results per rule: instances, verdicts and the distribution of robustness.
-- Robustness quantiles are taken over decided instances (not inconclusive ones), with an
-- unbounded margin (no deadline, satisfied) as +inf and a missing witness as -inf; a
-- quantile that falls on an infinite value is NULL (no finite margin to report).
with i as (
    select *, coalesce(robustness_min, case when no_witness then -'inf'::double else 'inf'::double end) as rho
    from {{ ref('rule_instance') }}
),
s as (
    select c.rule_id, c.entity_type, c.rule, c.formula,
           count(i.rule_id) as instances,
           count(*) filter (where i.verdict = 'violated') as violated,
           count(*) filter (where i.verdict = 'inconclusive') as inconclusive,
           round(count(*) filter (where i.verdict = 'violated') / nullif(count(i.rule_id), 0), 6) as violation_rate,
           count(*) filter (where i.no_witness) as without_witness,
           min(i.rho) filter (where i.verdict <> 'inconclusive') as worst,
           quantile_disc(i.rho, 0.01) filter (where i.verdict <> 'inconclusive') as p01,
           quantile_disc(i.rho, 0.5) filter (where i.verdict <> 'inconclusive') as p50
    from {{ ref('rule_catalogue') }} c
    left join i using (rule_id)
    group by all
)
select rule_id, entity_type, rule, formula, instances, violated, inconclusive, violation_rate, without_witness,
       case when isfinite(worst) then worst end as worst_robustness_min,
       case when isfinite(p01) then p01 end as robustness_p01_min,
       case when isfinite(p50) then p50 end as robustness_median_min
from s
order by rule_id
