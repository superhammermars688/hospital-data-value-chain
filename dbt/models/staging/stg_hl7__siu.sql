-- Outpatient scheduling (IF-02, SIU^S12 booked, SIU^S26 did not attend), one row per message.
with m as (
    select message_id, loaded_utc,
           {{ hl7_seg('payload', 'MSH') }} as msh, {{ hl7_seg('payload', 'SCH') }} as sch,
           {{ hl7_seg('payload', 'PID') }} as pid, {{ hl7_seg('payload', 'PV1') }} as pv1
    from {{ source('raw', 'hl7_message') }}
    where channel = 'IF-02'
),
f as (
    select message_id, loaded_utc,
           {{ hl7_f('msh', 7, true) }} as msh_7, {{ hl7_c(hl7_f('msh', 9, true), 2) }} as trigger_event,
           {{ hl7_c(hl7_f('sch', 1), 1) }} as appointment_id, {{ hl7_c(hl7_f('sch', 6), 1) }} as event_reason,
           {{ hl7_c(hl7_f('sch', 7), 1) }} as appointment_type, {{ hl7_f('sch', 11) }} as sch_11,
           {{ hl7_f('sch', 25) }} as filler_status,
           {{ hl7_f('pid', 3) }} as pid_3, {{ hl7_f('pid', 7) }} as pid_7, {{ hl7_f('pid', 8) }} as sex,
           {{ hl7_c(hl7_f('pid', 11), 8) }} as region,
           {{ hl7_f('pv1', 3) }} as pv1_3, {{ hl7_f('pv1', 10) }} as department
    from m
)
select message_id, loaded_utc,
       {{ hl7_ts('msh_7') }} as sent_utc, trigger_event, appointment_id, event_reason, appointment_type,
       cast({{ hl7_c('sch_11', 3) }} as integer) as duration_min,
       {{ hl7_ts(hl7_c('sch_11', 4)) }} as start_utc,
       {{ hl7_ts(hl7_c('sch_11', 5)) }} as end_utc,
       filler_status,
       {{ hl7_id('pid_3', 'MR') }} as mrn, cast(strptime(pid_7, '%Y%m%d') as date) as birth_date, sex, region,
       {{ hl7_c('pv1_3', 1) }} as clinic, {{ hl7_c('pv1_3', 2) }} as room, department
from f
