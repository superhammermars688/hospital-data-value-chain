select asset_id, asset, cost_centre, acquisition_cost, life_years, account,
       cast(acquisition_date as date) as acquisition_date
from {{ source('raw', 'db_erp_fixed_assets') }}
