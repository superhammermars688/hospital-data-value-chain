-- Imaging orders (IF-05, OMG^O19), one exam per message.
with m as (
    select message_id, loaded_utc,
           {{ hl7_seg('payload', 'MSH') }} as msh, {{ hl7_seg('payload', 'PID') }} as pid,
           {{ hl7_seg('payload', 'PV1') }} as pv1, {{ hl7_seg('payload', 'ORC') }} as orc,
           {{ hl7_seg('payload', 'TQ1') }} as tq1, {{ hl7_seg('payload', 'OBR') }} as obr
    from {{ source('raw', 'hl7_message') }}
    where channel = 'IF-05'
)
select message_id, loaded_utc,
       {{ hl7_ts(hl7_f('msh', 7, true)) }} as sent_utc,
       {{ hl7_id(hl7_f('pid', 3), 'MR') }} as mrn,
       {{ hl7_c(hl7_f('pv1', 19), 1) }} as visit_no,
       {{ hl7_f('pv1', 2) }} as patient_class,
       {{ hl7_f('pv1', 10) }} as department,
       {{ hl7_c(hl7_f('orc', 2), 1) }} as placer_order_no,
       {{ hl7_ts(hl7_f('orc', 9)) }} as ordered_utc,
       {{ hl7_c(hl7_f('orc', 13), 1) }} as ordering_location,
       {{ hl7_c(hl7_f('tq1', 9), 1) }} as priority,
       {{ hl7_c(hl7_f('obr', 4), 1) }} as exam_code
from m
