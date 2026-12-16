select icd10, label from {{ source('raw', 'ref_diagnoses') }}
