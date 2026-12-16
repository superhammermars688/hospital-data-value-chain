-- Imaging examinations of the radiology catalogue.
select exam_code, label as exam_label, modality, planned_minutes, contrast from {{ ref('stg_ref__imaging_exam') }}
