-- Nursing care per patient and day (care level, intensive-care score and minutes).
select encounter_key, unit, cost_centre, care_date, care_level, icu_score, care_minutes from {{ ref('nursing_day') }}
