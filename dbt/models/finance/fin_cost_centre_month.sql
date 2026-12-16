-- Finance view: ledger actuals per cost centre, account and month.
select g.month, g.cost_centre, c.cost_centre_name, c.cost_centre_group, g.account, a.account_label, a.account_type,
       round(sum(g.amount), 2) as amount
from {{ ref('fct_gl') }} g
left join {{ ref('dim_cost_centre') }} c using (cost_centre)
left join {{ ref('dim_account') }} a using (account)
group by all
