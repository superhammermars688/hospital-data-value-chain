select cost_centre, zone, area_m2 from {{ source('raw', 'db_facilities_areas') }}
