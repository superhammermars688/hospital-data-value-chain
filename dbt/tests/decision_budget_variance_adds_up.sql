-- D2: one line per month, cost centre and account; the variances add up to the cent
-- (total = volume + spending; ward-stock spending = usage + price and timing); the budget
-- and the actual cost of the mart equal the approved budget and the ledger cost of the period.
{{ config(tags=['decision']) }}
with lines as (
    select 'duplicate line' as problem, month, cost_centre, account
    from {{ ref('mart_budget_variance') }} group by month, cost_centre, account having count(*) > 1
    union all
    select 'variances do not add up', month, cost_centre, account
    from {{ ref('mart_budget_variance') }}
    where total_variance <> volume_variance + spending_variance
       or (usage_variance is not null and spending_variance <> usage_variance + price_timing_variance)
       or (cost_behaviour = 'fixed' and volume_variance <> 0)
),
totals as (
    select 'budget differs from fct_budget' as problem
    from (select sum(budget) as a from {{ ref('mart_budget_variance') }}),
         (select sum(amount) as b from {{ ref('fct_budget') }})
    where a <> b
    union all
    select 'actual differs from the ledger'
    from (select sum(actual) as a from {{ ref('mart_budget_variance') }}),
         (select sum(cast(g.amount as decimal(18, 2))) as b
          from {{ ref('fct_gl') }} g join {{ ref('dim_account') }} acc on acc.account = g.account
          where acc.account_type <> 'revenue'
            and g.month >= date '{{ var("analysis_start") }}' and g.month < date '{{ var("analysis_end") }}')
    where a <> b
)
select problem, cast(month as varchar) as month, cost_centre, account from lines
union all
select problem, null, null, null from totals
