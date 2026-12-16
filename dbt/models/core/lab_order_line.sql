-- Laboratory order lines (one test each) from the order feed.
with o as (select * from {{ ref('stg_hl7__lab_order') }}
           qualify row_number() over (partition by placer_line order by sent_utc desc) = 1)
select {{ pseudo('order', 'o.placer_line') }} as order_line_key, {{ pseudo('order', 'o.placer_group') }} as order_key,
       ex.encounter_key, px.patient_key, o.loinc, o.ordered_utc, {{ local_date('o.ordered_utc') }} as order_date,
       o.priority, o.ordering_location as ordering_unit, u.cost_centre as ordering_cost_centre
from o
left join {{ ref('encounter_xref') }} ex using (visit_no)
left join {{ ref('patient_xref') }} px using (mrn)
left join {{ ref('stg_ref__unit') }} u on u.unit = o.ordering_location
