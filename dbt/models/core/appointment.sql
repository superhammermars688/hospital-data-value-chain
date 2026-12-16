-- Outpatient appointments from the scheduling feed. An appointment counts as attended
-- when the PAS registered an outpatient visit for the same patient, department and day.
with s as (select * from {{ ref('stg_hl7__siu') }}),
a as (
    select appointment_id, arg_min(mrn, row(sent_utc, message_id)) as mrn,
           min(sent_utc) filter (where trigger_event = 'S12') as booked_utc,
           arg_max(start_utc, row(sent_utc, message_id)) as start_utc, arg_max(end_utc, row(sent_utc, message_id)) as end_utc,
           arg_max(duration_min, row(sent_utc, message_id)) as duration_min, arg_max(clinic, row(sent_utc, message_id)) as clinic,
           arg_max(room, row(sent_utc, message_id)) as room, arg_max(department, row(sent_utc, message_id)) as department,
           arg_max(appointment_type, row(sent_utc, message_id)) as appointment_type,
           bool_or(trigger_event = 'S26') as no_show
    from s group by appointment_id
),
att as (
    select distinct mrn, department, {{ local_date('admit_utc') }} as visit_date
    from {{ ref('int_encounter') }} where encounter_class = 'outpatient'
)
select {{ pseudo('appointment', 'a.appointment_id') }} as appointment_key, px.patient_key,
       a.clinic, a.room, a.department, a.appointment_type, a.booked_utc, a.start_utc, a.end_utc, a.duration_min,
       {{ local_date('a.start_utc') }} as appointment_date,
       datediff('day', {{ local_date('a.booked_utc') }}, {{ local_date('a.start_utc') }}) as lead_days,
       case when a.no_show then 'no-show'
            when att.mrn is not null then 'attended'
            when a.start_utc > {{ extract_utc() }} then 'scheduled'
            else 'not reported' end as status
from a
left join {{ ref('patient_xref') }} px using (mrn)
left join att on att.mrn = a.mrn and att.department = a.department and att.visit_date = {{ local_date('a.start_utc') }}
