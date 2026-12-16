-- Imaging examinations: the order (IF-05) and, once reported, the report (IF-06).
with o as (select * from {{ ref('stg_hl7__imaging_order') }}
           qualify row_number() over (partition by placer_order_no order by sent_utc desc) = 1),
r as (select * from {{ ref('stg_hl7__imaging_report') }}
      qualify row_number() over (partition by accession_no order by sent_utc desc) = 1),
j as (
    select coalesce(o.placer_order_no, r.placer_order_no) as placer_order_no, r.accession_no,
           coalesce(o.visit_no, r.visit_no) as visit_no, coalesce(o.mrn, r.mrn) as mrn,
           coalesce(o.exam_code, r.exam_code) as exam_code, o.ordered_utc, o.priority, o.ordering_location,
           r.exam_start_utc, r.exam_end_utc, r.report_signed_utc
    from o full join r on r.placer_order_no = o.placer_order_no
)
select {{ pseudo('order', 'j.placer_order_no') }} as order_key, {{ pseudo('exam', 'j.accession_no') }} as exam_key,
       ex.encounter_key, px.patient_key, j.exam_code, ie.modality, j.priority,
       j.ordering_location as ordering_unit, u.cost_centre as ordering_cost_centre,
       j.ordered_utc, j.exam_start_utc, j.exam_end_utc, j.report_signed_utc,
       {{ local_date('coalesce(j.exam_start_utc, j.ordered_utc)') }} as exam_date,
       round(datediff('second', j.exam_start_utc, j.exam_end_utc) / 60.0, 1) as exam_minutes,
       round(datediff('second', j.exam_end_utc, j.report_signed_utc) / 60.0, 1) as report_minutes,
       round(datediff('second', j.ordered_utc, j.report_signed_utc) / 60.0, 1) as order_to_report_min,
       case when j.accession_no is null then 'ordered' else 'reported' end as status
from j
left join {{ ref('encounter_xref') }} ex using (visit_no)
left join {{ ref('patient_xref') }} px using (mrn)
left join {{ ref('stg_ref__imaging_exam') }} ie using (exam_code)
left join {{ ref('stg_ref__unit') }} u on u.unit = j.ordering_location
