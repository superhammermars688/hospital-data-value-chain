-- Imaging examinations with room time and reporting times.
select exam_key, order_key, encounter_key, patient_key, exam_code, modality, priority, ordering_unit,
       ordering_cost_centre, exam_date, hour({{ utc_to_local('exam_start_utc') }}) as exam_hour,
       exam_minutes, report_minutes, order_to_report_min, status
from {{ ref('imaging_exam') }}
