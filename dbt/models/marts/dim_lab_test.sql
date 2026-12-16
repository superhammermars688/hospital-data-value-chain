-- Laboratory tests (LOINC) with unit and reference interval.
select loinc, label as test_label, unit, ref_low, ref_high from {{ ref('stg_ref__lab_test') }}
