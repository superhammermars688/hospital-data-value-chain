-- Stays of a patient in one place (see staging int_ward_stay), pseudonymised and mapped
-- to the finance cost centre.
select ex.encounter_key, s.seq, s.ward as unit, u.cost_centre, u.kind as unit_kind, s.bed,
       s.start_utc, s.end_utc,
       case when s.end_utc is null then 'open' else 'closed' end as status,
       round(datediff('second', s.start_utc, s.end_utc) / 3600.0, 2) as hours
from {{ ref('int_ward_stay') }} s
join {{ ref('encounter_xref') }} ex using (visit_no)
left join {{ ref('stg_ref__unit') }} u on u.unit = s.ward
