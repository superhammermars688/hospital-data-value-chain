-- Fixed assets with straight-line depreciation per year and month.
select asset_id, asset, cost_centre, account, acquisition_date, acquisition_cost, life_years,
       round(acquisition_cost / life_years, 2) as depreciation_per_year,
       round(acquisition_cost / life_years / 12, 2) as depreciation_per_month
from {{ ref('stg_db__fixed_asset') }}
