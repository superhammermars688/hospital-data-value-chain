-- Activity plan behind the budget: planned quantity per month, cost centre and driver.
select version, cast(approved_on as date) as approved_on, cast(period || '-01' as date) as month,
       cost_centre, driver, cast(quantity as double) as quantity
from {{ source('raw', 'db_erp_budget_activity') }}
