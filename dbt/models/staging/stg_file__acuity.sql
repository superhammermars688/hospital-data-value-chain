-- Nursing acuity (IF-20, daily CSV): one row per patient, ward and care day.
select {{ csv('visit_no') }} as visit_no, {{ csv('ward') }} as ward,
       cast({{ csv('care_date', 'timestamp') }} as date) as care_date,
       {{ csv('care_level', 'double') }} as care_level, {{ csv('icu_score', 'double') }} as icu_score,
       {{ csv('care_minutes', 'double') }} as care_minutes,
       {{ local_to_utc(csv('documented_dt', 'timestamp')) }} as documented_utc,
       file_name
from {{ source('raw', 'file_nursing_acuity') }}
