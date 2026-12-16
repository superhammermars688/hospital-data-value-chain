-- Metered energy per building zone and month.
select cast(period || '-01' as date) as month, zone, electricity_kwh, heat_kwh from {{ ref('meter_reading') }}
