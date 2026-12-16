-- Clinical documents (IF-08, MDM^T02 discharge letters), one row per message. The letter
-- text is not kept.
with m as (
    select message_id, loaded_utc,
           {{ hl7_seg('payload', 'MSH') }} as msh, {{ hl7_seg('payload', 'EVN') }} as evn,
           {{ hl7_seg('payload', 'PID') }} as pid, {{ hl7_seg('payload', 'PV1') }} as pv1,
           {{ hl7_seg('payload', 'TXA') }} as txa
    from {{ source('raw', 'hl7_message') }}
    where channel = 'IF-08'
)
select message_id, loaded_utc,
       {{ hl7_ts(hl7_f('msh', 7, true)) }} as sent_utc,
       {{ hl7_id(hl7_f('pid', 3), 'MR') }} as mrn,
       {{ hl7_c(hl7_f('pv1', 19), 1) }} as visit_no,
       {{ hl7_f('pv1', 2) }} as patient_class,
       {{ hl7_f('pv1', 36) }} as discharge_disposition,
       {{ hl7_f('txa', 2) }} as document_type,
       {{ hl7_c(hl7_f('txa', 12), 1) }} as document_id,
       {{ hl7_ts(hl7_f('txa', 4)) }} as created_utc,
       {{ hl7_f('txa', 17) }} as completion_status,
       {{ hl7_ts(hl7_c(hl7_f('txa', 22), 15)) }} as signed_utc
from m
