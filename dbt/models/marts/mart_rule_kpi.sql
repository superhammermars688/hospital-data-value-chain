-- Rule monitor per rule and month (local month of the triggering event): instances,
-- verdicts, compliance and the robustness distribution (minutes to spare; negative =
-- minutes late). Quantiles are over decided instances; an unbounded margin counts as
-- +inf, a missing witness as -inf, and a quantile on an infinite value is NULL.
with i as (
    select *, coalesce(robustness_min, case when no_witness then -'inf'::double else 'inf'::double end) as rho
    from {{ ref('rule_instance') }}
),
k as (
    select i.rule_id, c.entity_type, c.rule,
           cast(date_trunc('month', {{ local_date('i.time_utc') }}) as date) as month,
           count(*) as instances,
           count(*) filter (where i.verdict = 'satisfied') as satisfied,
           count(*) filter (where i.verdict = 'violated') as violated,
           count(*) filter (where i.verdict = 'inconclusive') as inconclusive,
           round(count(*) filter (where i.verdict = 'satisfied')
                 / nullif(count(*) filter (where i.verdict <> 'inconclusive'), 0), 6) as compliance_rate,
           quantile_disc(i.rho, 0.1) filter (where i.verdict <> 'inconclusive') as p10,
           quantile_disc(i.rho, 0.5) filter (where i.verdict <> 'inconclusive') as p50
    from i
    join {{ ref('rule_catalogue') }} c using (rule_id)
    group by all
)
select rule_id, entity_type, rule, month, instances, satisfied, violated, inconclusive, compliance_rate,
       case when isfinite(p10) then p10 end as robustness_p10_min,
       case when isfinite(p50) then p50 end as robustness_median_min
from k
