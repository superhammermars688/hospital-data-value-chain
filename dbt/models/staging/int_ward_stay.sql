-- Stays in one place (ward, ICU, emergency department, delivery suite, day unit) from the
-- ADT events: an admission or registration opens a stay, a transfer closes it and opens
-- the next, the discharge closes the last. Stays still open at the extract have no end.
with ev as (
    select visit_no, event_code, event_utc, sent_utc, ward, bed
    from {{ ref('stg_hl7__adt') }}
    where visit_no is not null and event_code in ('A01', 'A02', 'A04')
),
s as (
    select visit_no, ward, bed, event_utc as start_utc,
           lead(event_utc) over w as next_start,
           row_number() over w as seq
    from ev window w as (partition by visit_no order by event_utc, sent_utc)
)
select s.visit_no, s.seq, s.ward, s.bed, s.start_utc,
       coalesce(s.next_start, e.discharge_event_utc) as end_utc, e.encounter_class
from s join {{ ref('int_encounter') }} e using (visit_no)
where e.encounter_class in ('inpatient', 'day case', 'emergency')
