-- Planned activity by month, cost centre and driver (activity plan behind the budget).
select version, approved_on, month, cost_centre, driver, quantity
from {{ ref('stg_db__budget_activity') }}
