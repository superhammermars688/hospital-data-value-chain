-- Laboratory results, one per test and specimen: repeated reports are removed (Q06),
-- glucose values sent in mg/dL under mmol/L are converted (Q05) and their flag is
-- derived again, and results of laboratory patients without an MRN are attached to the
-- encounter found by the linkage (Q04).
with r as (
    select *, row_number() over (partition by specimen_id, loinc order by resulted_utc, message_id, group_no) as occurrence
    from {{ ref('stg_hl7__lab_result') }}
),
link as (select lis_patient_id, visit_no, mrn from {{ ref('lab_patient_link') }} where link_status = 'linked'),
x as (
    select r.*, coalesce(r.visit_no, link.visit_no) as visit_key_src, coalesce(r.mrn, link.mrn) as mrn_src,
           case when r.visit_no is not null then 'message' when link.visit_no is not null then 'platform linkage' end as encounter_link,
           (r.loinc = '14749-6' and r.unit = 'mmol/L' and r.value_numeric > {{ var('glucose_mmol_l_max') }}) as unit_error
    from r left join link using (lis_patient_id)
    where r.occurrence = 1
),
v as (
    select x.*,
           case when unit_error then round(value_numeric / {{ var('glucose_mg_per_mmol') }}, 1) else value_numeric end as value_clean
    from x
)
select {{ pseudo('specimen', 'v.specimen_id') }} as specimen_key, {{ pseudo('order', 'v.placer_line') }} as order_line_key,
       ex.encounter_key, px.patient_key, v.encounter_link,
       v.loinc, v.collected_utc, v.lab_received_utc, v.resulted_utc, {{ local_date('v.resulted_utc') }} as result_date,
       v.value_type, v.value_clean as value_numeric,
       case when v.value_type <> 'NM' then v.value_raw end as value_text,
       v.unit, t.ref_low, t.ref_high,
       case when not v.unit_error then v.abnormal_flag
            when v.value_clean < t.ref_low then 'L' when v.value_clean > t.ref_high then 'H' else 'N' end as abnormal_flag,
       v.unit_error as unit_corrected,
       round(datediff('second', v.collected_utc, v.resulted_utc) / 60.0, 1) as collect_to_result_min,
       round(datediff('second', o.ordered_utc, v.resulted_utc) / 60.0, 1) as order_to_result_min,
       o.priority
from v
left join {{ ref('encounter_xref') }} ex on ex.visit_no = v.visit_key_src
left join {{ ref('patient_xref') }} px on px.mrn = v.mrn_src
left join {{ ref('stg_ref__lab_test') }} t on t.loinc = v.loinc
left join (select placer_line, ordered_utc, priority from {{ ref('stg_hl7__lab_order') }}
           qualify row_number() over (partition by placer_line order by sent_utc desc) = 1) o
       on o.placer_line = v.placer_line
