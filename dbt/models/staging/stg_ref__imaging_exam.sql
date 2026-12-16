select exam_code, modality, label, minutes as planned_minutes, contrast from {{ source('raw', 'ref_imaging_exams') }}
