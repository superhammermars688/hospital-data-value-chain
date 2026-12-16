-- Pharmacy dispensing (IF-07, RDS^O13), one row per ORC/RXD/RXR group. RXD-13 (dispense-to
-- location) holds the pharmacy's own station code of each item, PV1-3 that of the first
-- item (the platform link receives both untranslated).
with s as ({{ hl7_segments('IF-07', 'ORC') }}),
hdr as (
    select message_id, any_value(loaded_utc) as loaded_utc,
           any_value(f) filter (where seg_name = 'MSH') as msh,
           any_value(f) filter (where seg_name = 'PID') as pid,
           any_value(f) filter (where seg_name = 'PV1') as pv1
    from s group by message_id
),
grp as (
    select message_id, grp,
           any_value(f) filter (where seg_name = 'ORC') as orc,
           any_value(f) filter (where seg_name = 'RXD') as rxd,
           any_value(f) filter (where seg_name = 'RXR') as rxr
    from s where grp > 0 group by message_id, grp
)
select g.message_id, h.loaded_utc,
       {{ hl7_ts(hl7_f('h.msh', 7, true)) }} as sent_utc,
       {{ hl7_id(hl7_f('h.pid', 3), 'MR') }} as mrn,
       {{ hl7_c(hl7_f('h.pv1', 19), 1) }} as visit_no,
       {{ hl7_f('h.pv1', 2) }} as patient_class,
       coalesce(nullif({{ hl7_c(hl7_f('g.rxd', 13), 1) }}, ''), {{ hl7_c(hl7_f('h.pv1', 3), 1) }}) as station,
       {{ hl7_f('h.pv1', 10) }} as department,
       {{ hl7_c(hl7_f('g.orc', 2), 1) }} as dispense_id,
       {{ hl7_c(hl7_f('g.rxd', 2), 1) }} as drug_code,
       {{ hl7_ts(hl7_f('g.rxd', 3)) }} as dispensed_utc,
       cast({{ hl7_f('g.rxd', 4) }} as double) as quantity,
       {{ hl7_c(hl7_f('g.rxd', 5), 1) }} as dose_unit,
       {{ hl7_c(hl7_f('g.rxr', 1), 1) }} as route
from grp g join hdr h using (message_id)
