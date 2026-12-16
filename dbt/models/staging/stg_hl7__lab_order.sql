-- Laboratory orders (IF-03, OML^O21), one row per ORC/TQ1/OBR group (order line).
with s as ({{ hl7_segments('IF-03', 'ORC') }}),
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
           any_value(f) filter (where seg_name = 'TQ1') as tq1,
           any_value(f) filter (where seg_name = 'OBR') as obr
    from s where grp > 0 group by message_id, grp
)
select g.message_id, h.loaded_utc,
       {{ hl7_ts(hl7_f('h.msh', 7, true)) }} as sent_utc,
       {{ hl7_id(hl7_f('h.pid', 3), 'MR') }} as mrn,
       {{ hl7_c(hl7_f('h.pv1', 19), 1) }} as visit_no,
       {{ hl7_f('h.pv1', 2) }} as patient_class,
       {{ hl7_c(hl7_f('h.pv1', 3), 1) }} as ward,
       {{ hl7_f('h.pv1', 10) }} as department,
       {{ hl7_f('h.pv1', 18) }} as patient_type,
       cast({{ hl7_f('g.obr', 1) }} as integer) as line_no,
       {{ hl7_f('g.orc', 1) }} as order_control,
       {{ hl7_c(hl7_f('g.orc', 2), 1) }} as placer_line,
       {{ hl7_c(hl7_f('g.orc', 4), 1) }} as placer_group,
       {{ hl7_f('g.orc', 5) }} as order_status,
       {{ hl7_ts(hl7_f('g.orc', 9)) }} as ordered_utc,
       {{ hl7_c(hl7_f('g.orc', 13), 1) }} as ordering_location,
       {{ hl7_c(hl7_f('g.tq1', 9), 1) }} as priority,
       {{ hl7_c(hl7_f('g.obr', 4), 1) }} as loinc,
       {{ hl7_text(hl7_c(hl7_f('g.obr', 4), 2)) }} as test_label
from grp g join hdr h using (message_id)
