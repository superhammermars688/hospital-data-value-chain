-- ICD-10 diagnoses used by the hospital, with the ICD-10 chapter letter.
select icd10, label as diagnosis_label, left(icd10, 1) as icd10_letter from {{ ref('stg_ref__diagnosis') }}
