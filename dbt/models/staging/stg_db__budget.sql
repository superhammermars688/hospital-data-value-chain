-- Approved budget (cost plan) of the analysis year, from the planning module of the ERP.
select version, cast(approved_on as date) as approved_on, cast(period || '-01' as date) as month,
       cost_centre, account, cast(amount as decimal(18, 2)) as amount
from {{ source('raw', 'db_erp_budget') }}
