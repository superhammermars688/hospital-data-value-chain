-- Procedures performed outside the theatre (ward, delivery suite, ...), from the EPR via
-- the FHIR export. Theatre cases are in or_case.
select ex.encounter_key, p.procedure_code, p.start_utc, p.end_utc, p.location as unit, u.cost_centre,
       round(datediff('second', p.start_utc, p.end_utc) / 60.0, 1) as minutes
from {{ ref('stg_fhir__procedure') }} p
join {{ ref('encounter_xref') }} ex using (visit_no)
left join {{ ref('stg_ref__unit') }} u on u.unit = p.location
where p.or_case_id is null
