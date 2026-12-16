-- Re-identification table for encounters (restricted): visit number and its pseudonym.
with v as (
    select visit_no from {{ ref('int_encounter') }}
    union select visit_no from {{ ref('stg_fhir__encounter') }}
)
select visit_no, {{ pseudo('encounter', 'visit_no') }} as encounter_key from v
