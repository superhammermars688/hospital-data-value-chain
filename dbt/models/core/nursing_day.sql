-- Nursing acuity per patient, unit and care day (PPR-type care minutes; ICU score in ICU).
with a as (select * from {{ ref('stg_file__acuity') }}
           qualify row_number() over (partition by visit_no, ward, care_date order by documented_utc desc, file_name desc) = 1)
select ex.encounter_key, a.ward as unit, u.cost_centre, a.care_date, a.care_level, a.icu_score, a.care_minutes, a.documented_utc
from a
left join {{ ref('encounter_xref') }} ex using (visit_no)
left join {{ ref('stg_ref__unit') }} u on u.unit = a.ward
