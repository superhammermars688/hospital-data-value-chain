select department, name from {{ source('raw', 'ref_departments') }}
