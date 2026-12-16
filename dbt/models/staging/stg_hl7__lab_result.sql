-- Laboratory results (IF-04, ORU^R01), one row per OBR/OBX group (one test result).
-- OBR-3 is the filler number "<specimen>-<n>", n the position in the transmission.
with s as ({{ hl7_segments('IF-04', 'OBR') }}),
hdr as (
    select message_id, any_value(loaded_utc) as loaded_utc,
           any_value(f) filter (where seg_name = 'MSH') as msh,
           any_value(f) filter (where seg_name = 'PID') as pid,
           any_value(f) filter (where seg_name = 'PV1') as pv1
    from s group by message_id
),
grp as (
    select message_id, grp,
           any_value(f) filter (where seg_name = 'OBR') as obr,
           any_value(f) filter (where seg_name = 'OBX') as obx
    from s where grp > 0 group by message_id, grp
),
f as (
    select g.message_id, g.grp, h.loaded_utc,
           {{ hl7_f('h.msh', 7, true) }} as msh_7,
           {{ hl7_f('h.pid', 3) }} as pid_3, {{ hl7_f('h.pid', 7) }} as pid_7, {{ hl7_f('h.pid', 8) }} as sex,
           {{ hl7_c(hl7_f('h.pid', 11), 8) }} as region,
           {{ hl7_f('h.pv1', 2) }} as patient_class, {{ hl7_c(hl7_f('h.pv1', 19), 1) }} as visit_no,
           {{ hl7_c(hl7_f('g.obr', 2), 1) }} as placer_line, {{ hl7_c(hl7_f('g.obr', 3), 1) }} as filler_no,
           {{ hl7_c(hl7_f('g.obr', 4), 1) }} as loinc,
           {{ hl7_f('g.obr', 7) }} as obr_7, {{ hl7_f('g.obr', 14) }} as obr_14, {{ hl7_f('g.obr', 22) }} as obr_22,
           {{ hl7_f('g.obr', 25) }} as result_status,
           {{ hl7_f('g.obx', 2) }} as value_type, {{ hl7_text(hl7_f('g.obx', 5)) }} as value_raw,
           {{ hl7_c(hl7_f('g.obx', 6), 1) }} as unit, {{ hl7_f('g.obx', 7) }} as reference_range,
           {{ hl7_f('g.obx', 8) }} as abnormal_flag, {{ hl7_f('g.obx', 11) }} as observation_status
    from grp g join hdr h using (message_id)
)
select message_id, grp as group_no, loaded_utc,
       {{ hl7_ts('msh_7') }} as sent_utc,
       {{ hl7_id('pid_3', 'MR') }} as mrn,
       {{ hl7_id('pid_3', 'PI') }} as lis_patient_id,
       cast(strptime(pid_7, '%Y%m%d') as date) as birth_date, sex, region, patient_class, visit_no,
       placer_line, filler_no, regexp_replace(filler_no, '-[0-9]+$', '') as specimen_id, loinc,
       {{ hl7_ts('obr_7') }} as collected_utc,
       {{ hl7_ts('obr_14') }} as lab_received_utc,
       {{ hl7_ts('obr_22') }} as resulted_utc,
       result_status, value_type, value_raw,
       case when value_type = 'NM' then try_cast(value_raw as double) end as value_numeric,
       unit, reference_range, abnormal_flag, observation_status
from f
