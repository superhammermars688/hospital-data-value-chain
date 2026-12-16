-- Approved budget by month, cost centre and account (cost plan of the analysis year).
select version, approved_on, month, cost_centre, account, amount
from {{ ref('stg_db__budget') }}
