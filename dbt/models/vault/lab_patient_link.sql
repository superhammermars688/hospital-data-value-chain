-- Linkage of laboratory patients without an MRN (paper requests registered in the LIS
-- only) to the encounter during which the specimen was taken. Candidates: encounters of
-- persons (after the patient index) with a record of the same birth date and sex, whose
-- time window (start to end, or start plus 4 hours for an outpatient visit) contains the
-- collection time, give or take the link window. A person is compared with the birth date
-- of each of their records, so an encounter under a duplicate record with a mistyped birth
-- date is still found. The encounter that contains the collection time wins; a tie between
-- two persons is left for review. Restricted: holds MRNs and visit numbers.
with u as (
    select lis_patient_id, any_value(birth_date) as birth_date, any_value(sex) as sex,
           min(collected_utc) as collected_utc, count(distinct specimen_id) as specimens
    from {{ ref('stg_hl7__lab_result') }}
    where mrn is null and lis_patient_id is not null
    group by lis_patient_id
),
person as (
    select distinct p.survivor_mrn, r.birth_date, r.sex
    from {{ ref('int_patient_record') }} r
    join {{ ref('empi_person') }} p using (mrn)
),
enc as (
    select e.visit_no, e.mrn, p.survivor_mrn, e.admit_utc as start_utc,
           coalesce(e.discharge_event_utc,
                    case when e.encounter_class = 'outpatient' then e.admit_utc + interval 4 hour end,
                    {{ extract_utc() }}) as end_utc
    from {{ ref('int_encounter') }} e
    join {{ ref('empi_person') }} p using (mrn)
    where e.admit_utc is not null
),
c as (
    select distinct u.lis_patient_id, enc.visit_no, enc.mrn, enc.survivor_mrn, enc.start_utc,
           case when u.collected_utc between enc.start_utc and enc.end_utc then 0
                else least(abs(datediff('minute', u.collected_utc, enc.start_utc)),
                           abs(datediff('minute', u.collected_utc, enc.end_utc))) end as distance_min
    from u
    join person on u.birth_date = person.birth_date and u.sex = person.sex
    join enc on enc.survivor_mrn = person.survivor_mrn
     and u.collected_utc between enc.start_utc - interval {{ var('lab_link_window_hours') }} hour
                             and enc.end_utc + interval {{ var('lab_link_window_hours') }} hour
),
ranked as (
    select *, row_number() over (partition by lis_patient_id order by distance_min, start_utc desc, visit_no) as rk,
           min(distance_min) over (partition by lis_patient_id) as best_distance
    from c
),
stats as (
    select lis_patient_id, count(*) as candidates, count(distinct survivor_mrn) as persons,
           count(distinct survivor_mrn) filter (where distance_min = best_distance) as persons_at_best
    from ranked group by lis_patient_id
),
best as (
    select r.lis_patient_id, r.visit_no, r.mrn, r.distance_min, s.candidates, s.persons, s.persons_at_best
    from ranked r join stats s using (lis_patient_id) where r.rk = 1
)
select u.lis_patient_id, u.birth_date, u.sex, u.collected_utc, u.specimens,
       case when b.persons_at_best = 1 then b.visit_no end as visit_no,
       case when b.persons_at_best = 1 then b.mrn end as mrn,
       coalesce(b.candidates, 0) as candidates, coalesce(b.persons, 0) as persons, b.distance_min,
       case when b.lis_patient_id is null then 'not found'
            when b.persons_at_best > 1 then 'review'
            else 'linked' end as link_status
from u left join best b using (lis_patient_id)
