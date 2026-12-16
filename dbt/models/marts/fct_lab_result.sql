-- Laboratory results (one row per test on a specimen) with turnaround times. STAT target:
-- reported within 60 minutes of receipt in the laboratory (rule R03).
select r.specimen_key || '/' || r.loinc as result_key, r.specimen_key, r.order_line_key, r.encounter_key, r.patient_key, r.loinc, r.priority,
       o.ordering_unit, o.ordering_cost_centre, r.result_date,
       r.value_type, r.value_numeric, r.unit as result_unit, r.abnormal_flag, r.unit_corrected, r.encounter_link,
       r.order_to_result_min, r.collect_to_result_min,
       round(datediff('second', r.lab_received_utc, r.resulted_utc) / 60.0, 2) as receipt_to_result_min,
       case when r.priority = 'S' and r.value_type = 'NM'
            then datediff('second', r.lab_received_utc, r.resulted_utc) <= 3600 end as stat_within_target
from {{ ref('lab_result') }} r
left join {{ ref('lab_order_line') }} o using (order_line_key)
