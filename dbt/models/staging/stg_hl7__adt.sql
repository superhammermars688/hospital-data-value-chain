-- Patient administration events (IF-01, ADT^A01/A02/A03/A04/A08), one row per message.
with m as (
    select message_id, loaded_utc,
           {{ hl7_seg('payload', 'MSH') }} as msh, {{ hl7_seg('payload', 'EVN') }} as evn,
           {{ hl7_seg('payload', 'PID') }} as pid, {{ hl7_seg('payload', 'PV1') }} as pv1,
           {{ hl7_seg('payload', 'IN1') }} as in1
    from {{ source('raw', 'hl7_message') }}
    where channel = 'IF-01'
),
f as (
    select message_id, loaded_utc,
           {{ hl7_f('msh', 7, true) }} as msh_7, {{ hl7_f('evn', 1) }} as event_code,
           {{ hl7_f('evn', 2) }} as evn_2, {{ hl7_f('evn', 6) }} as evn_6,
           {{ hl7_f('pid', 3) }} as pid_3, {{ hl7_f('pid', 7) }} as pid_7, {{ hl7_f('pid', 8) }} as sex,
           {{ hl7_c(hl7_f('pid', 11), 8) }} as region,
           {{ hl7_f('pv1', 2) }} as patient_class, {{ hl7_f('pv1', 3) }} as pv1_3, {{ hl7_f('pv1', 4) }} as admission_type,
           {{ hl7_c(hl7_f('pv1', 6), 1) }} as prior_ward, {{ hl7_f('pv1', 10) }} as department,
           {{ hl7_f('pv1', 18) }} as patient_type, {{ hl7_c(hl7_f('pv1', 19), 1) }} as visit_no,
           {{ hl7_f('pv1', 36) }} as discharge_disposition, {{ hl7_f('pv1', 44) }} as pv1_44, {{ hl7_f('pv1', 45) }} as pv1_45,
           {{ hl7_c(hl7_f('in1', 2), 1) }} as plan, {{ hl7_c(hl7_f('in1', 3), 1) }} as insurer,
           {{ hl7_f('in1', 36) }} as insurance_no
    from m
)
select message_id, loaded_utc,
       {{ hl7_ts('msh_7') }} as sent_utc,
       event_code,
       {{ hl7_ts('evn_2') }} as recorded_utc,
       {{ hl7_ts('evn_6') }} as event_utc,
       {{ hl7_id('pid_3', 'MR') }} as mrn,
       cast(strptime(pid_7, '%Y%m%d') as date) as birth_date,
       sex, region, patient_class,
       {{ hl7_c('pv1_3', 1) }} as ward, {{ hl7_c('pv1_3', 3) }} as bed,
       admission_type, prior_ward, department, patient_type, visit_no, discharge_disposition,
       {{ hl7_ts('pv1_44') }} as admit_utc,
       {{ hl7_ts('pv1_45') }} as discharge_utc,
       coalesce({{ hl7_date_only('pv1_45') }}, false) as discharge_date_only,
       plan, insurer, insurance_no
from f
