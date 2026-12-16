-- One row per person (patient index cluster), pseudonymised: birth year instead of birth
-- date (D-014), no identifiers. Attributes come from the surviving record.
with x as (select * from {{ ref('patient_xref') }}),
r as (select * from {{ ref('int_patient_record') }}),
agg as (
    select x.patient_key, min(r.first_seen_utc) as first_seen_utc, count(*) as n_records, bool_or(r.registered) as registered
    from x join r using (mrn) group by x.patient_key
)
select x.patient_key, year(r.birth_date) as birth_year, r.sex, r.region, r.insurer,
       a.n_records, a.registered, a.first_seen_utc
from x join r using (mrn) join agg a using (patient_key)
where x.mrn = x.survivor_mrn
