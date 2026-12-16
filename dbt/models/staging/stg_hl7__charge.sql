-- Service capture (IF-09, DFT^P03 from theatre, radiology and laboratory), one row per FT1.
with s as ({{ hl7_segments('IF-09', 'FT1') }}),
hdr as (
    select message_id, any_value(loaded_utc) as loaded_utc, any_value(sending_system) as sending_system,
           any_value(f) filter (where seg_name = 'MSH') as msh,
           any_value(f) filter (where seg_name = 'PID') as pid,
           any_value(f) filter (where seg_name = 'PV1') as pv1
    from s group by message_id
),
ft1 as (select message_id, grp, f from s where seg_name = 'FT1')
select t.message_id, t.grp as line_no, h.loaded_utc,
       h.sending_system,
       {{ hl7_ts(hl7_f('h.msh', 7, true)) }} as sent_utc,
       {{ hl7_id(hl7_f('h.pid', 3), 'MR') }} as mrn,
       {{ hl7_id(hl7_f('h.pid', 3), 'PI') }} as lis_patient_id,
       {{ hl7_c(hl7_f('h.pv1', 19), 1) }} as visit_no,
       {{ hl7_f('h.pv1', 2) }} as patient_class,
       {{ hl7_ts(hl7_f('t.f', 4)) }} as service_utc,
       {{ hl7_f('t.f', 6) }} as transaction_type,
       {{ hl7_c(hl7_f('t.f', 7), 1) }} as service_code,
       {{ hl7_c(hl7_f('t.f', 7), 3) }} as code_system,
       cast({{ hl7_f('t.f', 10) }} as double) as quantity,
       {{ hl7_c(hl7_f('t.f', 13), 1) }} as performing_unit,
       {{ hl7_c(hl7_f('t.f', 20), 1) }} as performer_id
from ft1 t join hdr h using (message_id)
