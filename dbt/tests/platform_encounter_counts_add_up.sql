-- The activity counts of fct_encounter add up to the detail they come from. Each count
-- is checked against its source with a criterion of its own (an imaging exam counts once
-- its report is signed), so a filter on a value that does not exist shows up as a gap.
{{ config(tags=['platform']) }}
with e as (select * from {{ ref('fct_encounter') }}),
pairs as (
    select 'lab_tests' as measure, (select sum(lab_tests) from e) as in_encounter,
           (select count(*) from {{ ref('lab_result') }} where encounter_key in (select encounter_key from e)) as in_detail
    union all
    select 'imaging_exams', (select sum(imaging_exams) from e),
           (select count(*) from {{ ref('imaging_exam') }}
            where report_signed_utc is not null and encounter_key in (select encounter_key from e))
    union all
    select 'or_cases', (select sum(or_cases) from e),
           (select count(*) from {{ ref('or_case') }} where encounter_key in (select encounter_key from e))
    union all
    select 'implants', (select sum(implants) from e),
           (select count(*) from {{ ref('implant') }} where encounter_key in (select encounter_key from e))
    union all
    select 'nursing_days', (select sum(nursing_days) from e),
           (select count(*) from {{ ref('nursing_day') }} where encounter_key in (select encounter_key from e))
)
select * from pairs where coalesce(in_encounter, 0) <> in_detail or in_detail = 0
