-- Laboratory test catalogue (LOINC, UCUM unit, reference range).
select loinc, label, unit, ref_low, ref_high from {{ source('raw', 'ref_lab_tests') }}
