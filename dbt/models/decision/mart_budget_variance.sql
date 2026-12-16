-- Budget against actual (layer L6, D2): approved budget, flexible budget and actual cost per
-- month, cost centre and account, with the variances of Horngren, Datar and Rajan (2015,
-- ch. 7 and 8). Every variance is actual minus plan, so a positive variance is unfavourable
-- (more cost than planned) and a negative one favourable.
--
--   flexible budget    variable lines: budget x actual / planned activity of the cost
--                      centre's driver; fixed lines: the budget itself
--   volume variance    flexible budget - budget    (more or less activity than planned)
--   spending variance  actual - flexible budget    (more or less cost per unit of activity)
--   usage variance     ward-stock items (account var('usage_account')): sum over the items of
--                      (actual quantity - planned quantity x activity ratio) x standard price
--   price and timing   spending - usage: price changes, and the cut-off between the stock
--   variance           top-ups the platform sees and the consumption the ledger posts (list
--                      prices are constant in the model, so this is mostly timing)
--
-- A line is variable when its account is in var('variable_accounts') and its cost centre
-- has a driver (var('budget_drivers'), by clinical code first, then by kind) with planned
-- activity in the month.
{%- set variable_accounts = "'" ~ var('variable_accounts') | join("', '") ~ "'" %}
with cc as (
    select cost_centre, units as code, cost_centre_kind as kind from {{ ref('dim_cost_centre') }} where is_current
),
driver_map as (
    select * from (values
    {%- for key, driver in var('budget_drivers').items() %}
        ('{{ key }}', '{{ driver }}'){{ "," if not loop.last }}
    {%- endfor %}
    ) as t(key, driver)
),
cc_driver as (
    select cc.cost_centre, coalesce(by_code.driver, by_kind.driver) as driver
    from cc
    left join driver_map by_code on by_code.key = cc.code
    left join driver_map by_kind on by_kind.key = cc.kind
),
months as (
    select distinct month from {{ ref('dim_date') }} where in_analysis_period
),
planned as (
    select month, cost_centre, driver, {{ dsum('quantity', scale=3) }} as quantity
    from {{ ref('fct_budget_activity') }} group by 1, 2, 3
),
achieved as (
    select month, cost_centre, driver, {{ dsum('quantity', scale=3) }} as quantity
    from {{ ref('mart_activity_month') }} group by 1, 2, 3
),
activity as (
    select m.month, d.cost_centre, d.driver, p.quantity as planned_activity,
           coalesce(a.quantity, 0) as actual_activity
    from cc_driver d
    cross join months m
    left join planned p on p.month = m.month and p.cost_centre = d.cost_centre and p.driver = d.driver
    left join achieved a on a.month = m.month and a.cost_centre = d.cost_centre and a.driver = d.driver
    where d.driver is not null
),
budget as (
    select month, cost_centre, account, sum(amount) as amount from {{ ref('fct_budget') }} group by 1, 2, 3
),
ledger as (
    select g.month, g.cost_centre, g.account, sum(cast(g.amount as decimal(18, 2))) as amount
    from {{ ref('fct_gl') }} g
    join {{ ref('dim_account') }} a on a.account = g.account
    join months m on m.month = g.month
    where a.account_type <> 'revenue'
    group by 1, 2, 3
),
lines as (
    select coalesce(b.month, l.month) as month, coalesce(b.cost_centre, l.cost_centre) as cost_centre,
           coalesce(b.account, l.account) as account,
           cast(coalesce(b.amount, 0) as decimal(18, 2)) as budget,
           cast(coalesce(l.amount, 0) as decimal(18, 2)) as actual
    from budget b
    full join ledger l on l.month = b.month and l.cost_centre = b.cost_centre and l.account = b.account
),
items as (
    select coalesce(p.month, a.month) as month, coalesce(p.cost_centre, a.cost_centre) as cost_centre,
           substr(coalesce(p.driver, a.driver), 6) as item_code,
           coalesce(p.quantity, 0) as planned_qty, coalesce(a.quantity, 0) as actual_qty
    from (select * from planned where driver like 'item:%') p
    full join (select * from achieved where driver like 'item:%') a
        on a.month = p.month and a.cost_centre = p.cost_centre and a.driver = p.driver
),
usage as (
    select i.month, i.cost_centre,
           {{ dsum('(i.actual_qty - i.planned_qty * v.actual_activity / v.planned_activity) * it.unit_price') }}
               as usage_variance
    from items i
    join activity v on v.month = i.month and v.cost_centre = i.cost_centre and v.planned_activity > 0
    join {{ ref('dim_item') }} it on it.item_code = i.item_code
    group by 1, 2
),
flexed as (
    select l.month, l.cost_centre, l.account, v.driver, v.planned_activity, v.actual_activity,
           coalesce(l.account in ({{ variable_accounts }}) and v.planned_activity > 0, false) as is_variable,
           l.budget, l.actual
    from lines l
    left join activity v on v.month = l.month and v.cost_centre = l.cost_centre
),
amounts as (
    select f.*,
           case when f.is_variable
                then cast(round(cast(f.budget as double) * f.actual_activity / f.planned_activity, 2) as decimal(18, 2))
                else f.budget end as flexible_budget,
           case when f.is_variable and f.account = '{{ var("usage_account") }}'
                then cast(round(u.usage_variance, 2) as decimal(18, 2)) end as usage_variance
    from flexed f
    left join usage u on u.month = f.month and u.cost_centre = f.cost_centre
)
select a.month, a.cost_centre, c.cost_centre_name, c.department, a.account, acc.account_label, acc.account_type,
       case when a.is_variable then 'variable' else 'fixed' end as cost_behaviour,
       a.driver, a.planned_activity, a.actual_activity,
       case when a.is_variable then a.actual_activity / a.planned_activity end as activity_ratio,
       a.budget, a.flexible_budget, a.actual,
       a.actual - a.budget as total_variance,
       a.flexible_budget - a.budget as volume_variance,
       a.actual - a.flexible_budget as spending_variance,
       a.usage_variance,
       a.actual - a.flexible_budget - a.usage_variance as price_timing_variance
from amounts a
left join {{ ref('dim_cost_centre') }} c on c.cost_centre = a.cost_centre and c.is_current
left join {{ ref('dim_account') }} acc on acc.account = a.account
