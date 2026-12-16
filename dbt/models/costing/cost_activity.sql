-- Activity of the costing year per cost object (visit) and cost centre: the quantities
-- the reference variables are built from (InEK Anlage 5) and the times of time-driven
-- costing. One row per visit, cost centre, measure and item. A stay that crosses the
-- start or the end of the year counts only inside it; a stay still open at the extract
-- ends there. Activity the platform could not link to a visit keeps an empty key.
{%- set y0 = local_to_utc("date '" ~ var('analysis_start') ~ "'") %}
{%- set y1 = local_to_utc("date '" ~ var('analysis_end') ~ "'") %}
with cc as (
    select units as code, cost_centre from {{ ref('dim_cost_centre') }} where is_current
),
stay as (
    select encounter_key, cost_centre, unit_kind,
           greatest(start_utc, {{ y0 }}) as s, least(coalesce(end_utc, {{ extract_utc() }}), {{ y1 }}) as e
    from {{ ref('ward_stay') }}
    where start_utc < {{ y1 }} and coalesce(end_utc, {{ extract_utc() }}) > {{ y0 }}
),
nursing as (
    select * from {{ ref('fct_nursing_day') }}
    where care_date >= date '{{ var("analysis_start") }}' and care_date < date '{{ var("analysis_end") }}'
),
theatre as (
    select o.encounter_key, cc.cost_centre, o.suite, o.procedure_code, o.anaesthesia_type,
           coalesce(o.room_minutes, p.planned_minutes) as room_minutes,
           -- incision or closure not recorded (check Q08): the procedure's usual share of room time
           coalesce(o.procedure_minutes,
                    coalesce(o.room_minutes, p.planned_minutes)
                    * cast(avg(cast(o.procedure_minutes / nullif(o.room_minutes, 0) as decimal(38, 12)))
                           over (partition by o.procedure_code) as double)) as procedure_minutes
    from {{ ref('fct_or_case') }} o
    join cc on cc.code = o.suite
    left join {{ ref('dim_procedure') }} p using (procedure_code)
    where o.case_date >= date '{{ var("analysis_start") }}' and o.case_date < date '{{ var("analysis_end") }}'
),
clinic as (
    select patient_key, appointment_date as visit_date, department, {{ dsum('duration_min') }} as minutes, count(*) as n
    from {{ ref('fct_appointment') }}
    where status = 'attended'
      and appointment_date >= date '{{ var("analysis_start") }}' and appointment_date < date '{{ var("analysis_end") }}'
    group by all
),
visit as (
    select patient_key, admit_date as visit_date, department, min(encounter_key) as encounter_key
    from {{ ref('fct_encounter') }} where encounter_class = 'outpatient' group by all
)
select encounter_key, cost_centre, 'stay_hours' as measure, unit_kind as item,
       sum(date_diff('second', s, e)) / 3600.0 as quantity
from stay group by all
union all
select encounter_key, cost_centre, 'nursing_minutes', null, {{ dsum('care_minutes') }} from nursing group by all
union all
select encounter_key, cost_centre, 'icu_score', null, {{ dsum('icu_score') }} from nursing where icu_score is not null group by all
union all
select encounter_key, cost_centre, 'icu_days', null, count(*) from nursing where icu_score is not null group by all
union all
select encounter_key, cost_centre, 'room_minutes', procedure_code, {{ dsum('room_minutes') }} from theatre group by all
union all
select encounter_key, cost_centre, 'procedure_minutes', procedure_code, {{ dsum('procedure_minutes') }} from theatre group by all
union all
select encounter_key, cost_centre, 'theatre_cases', procedure_code, count(*) from theatre group by all
union all
select t.encounter_key, cc.cost_centre, 'anaesthesia_room_minutes', t.anaesthesia_type, {{ dsum('t.room_minutes') }}
from theatre t join cc on cc.code = 'ANA' where t.anaesthesia_type is not null group by all
union all
select x.encounter_key, cc.cost_centre, 'exam_minutes', x.exam_code, {{ dsum('x.exam_minutes') }}
from {{ ref('fct_imaging_exam') }} x join cc on cc.code = 'RAD'
where x.status = 'reported' and x.exam_date >= date '{{ var("analysis_start") }}' and x.exam_date < date '{{ var("analysis_end") }}'
group by all
union all
select x.encounter_key, cc.cost_centre, 'imaging_points', x.exam_code, {{ dsum('d.planned_minutes') }}
from {{ ref('fct_imaging_exam') }} x join cc on cc.code = 'RAD' join {{ ref('dim_imaging_exam') }} d using (exam_code)
where x.status = 'reported' and x.exam_date >= date '{{ var("analysis_start") }}' and x.exam_date < date '{{ var("analysis_end") }}'
group by all
union all
select r.encounter_key, cc.cost_centre, 'lab_tests', r.loinc, count(*)
from {{ ref('fct_lab_result') }} r join cc on cc.code = 'LAB'
where r.result_date >= date '{{ var("analysis_start") }}' and r.result_date < date '{{ var("analysis_end") }}'
group by all
union all
select v.encounter_key, cc.cost_centre, 'clinic_minutes', null, {{ dsum('c.minutes') }}
from clinic c left join visit v using (patient_key, visit_date, department) join cc on cc.code = 'OPC'
group by all
