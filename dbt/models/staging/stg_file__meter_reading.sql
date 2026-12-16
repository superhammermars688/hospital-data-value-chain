-- Meter readings (IF-26, monthly CSV): electricity and heat per building zone.
select {{ csv('period') }} as period, {{ csv('zone') }} as zone,
       {{ csv('electricity_kwh', 'double') }} as electricity_kwh, {{ csv('heat_kwh', 'double') }} as heat_kwh,
       cast({{ csv('read_date', 'timestamp') }} as date) as read_date,
       file_name
from {{ source('raw', 'file_facilities_meter_readings') }}
