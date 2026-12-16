select period, zone, electricity_kwh, heat_kwh, read_date from {{ ref('stg_file__meter_reading') }}
qualify row_number() over (partition by period, zone order by file_name desc) = 1
