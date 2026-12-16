-- General ledger of the costing year (the analysis period) by month, cost centre and
-- account: the cost the full-cost system has to explain, to the cent.
select g.month, g.cost_centre, c.units as cost_centre_code, c.cost_centre_kind, g.account, a.account_type,
       {{ dsum('g.amount') }} as amount
from {{ ref('fct_gl') }} g
join {{ ref('dim_account') }} a using (account)
join {{ ref('dim_cost_centre') }} c on c.cost_centre = g.cost_centre and c.is_current
where g.month >= date '{{ var("analysis_start") }}' and g.month < date '{{ var("analysis_end") }}'
  and a.account_type in ('personnel', 'material', 'other', 'depreciation')
group by all
