-- Coded cases (IF-23, daily CSV from clinical coding). A case coded again appears again.
select {{ csv('visit_no') }} as visit_no, {{ csv('mrn') }} as mrn,
       {{ local_to_utc(csv('coded_dt', 'timestamp')) }} as coded_utc,
       {{ csv('principal_dx') }} as principal_dx, {{ csv('secondary_dx') }} as secondary_dx,
       {{ csv('procedures') }} as procedures, {{ csv('icu_hours', 'double') }} as icu_hours,
       {{ csv('los_days', 'integer') }} as los_days, {{ csv('age_years', 'integer') }} as age_years,
       {{ csv('drg') }} as drg, {{ csv('mdc', 'double') }} as mdc,
       {{ csv('severity_level', 'integer') }} as severity_level, {{ csv('relative_weight', 'double') }} as relative_weight,
       file_name
from {{ source('raw', 'file_coding_coded_cases') }}
