-- Imaging reports (IF-06, ORU^R01), one exam per message. The report text is not kept
-- (free text stays in the source system); the DICOM study UID is.
with m as (
    select message_id, loaded_utc,
           {{ hl7_seg('payload', 'MSH') }} as msh, {{ hl7_seg('payload', 'PID') }} as pid,
           {{ hl7_seg('payload', 'PV1') }} as pv1, {{ hl7_seg('payload', 'OBR') }} as obr,
           string_split(list_filter(string_split(payload, chr(13)), lambda s: starts_with(s, 'OBX|') and s like '%|110180^%')[1], '|') as obx_uid
    from {{ source('raw', 'hl7_message') }}
    where channel = 'IF-06'
)
select message_id, loaded_utc,
       {{ hl7_ts(hl7_f('msh', 7, true)) }} as sent_utc,
       {{ hl7_id(hl7_f('pid', 3), 'MR') }} as mrn,
       {{ hl7_c(hl7_f('pv1', 19), 1) }} as visit_no,
       {{ hl7_f('pv1', 2) }} as patient_class,
       {{ hl7_c(hl7_f('obr', 2), 1) }} as placer_order_no,
       {{ hl7_c(hl7_f('obr', 3), 1) }} as accession_no,
       {{ hl7_c(hl7_f('obr', 4), 1) }} as exam_code,
       {{ hl7_ts(hl7_f('obr', 7)) }} as exam_start_utc,
       {{ hl7_ts(hl7_f('obr', 8)) }} as exam_end_utc,
       {{ hl7_ts(hl7_f('obr', 22)) }} as report_signed_utc,
       {{ hl7_f('obr', 25) }} as result_status,
       {{ hl7_f('obx_uid', 5) }} as study_instance_uid
from m
