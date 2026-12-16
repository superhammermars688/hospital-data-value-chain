-- One row per encounter (visit), pseudonymised. The discharge time comes from the ADT
-- discharge event; where the visit record holds only a date (Q03) the flag
-- discharge_time_repaired says so. A discharge entered late keeps its time but is flagged
-- (Q02). Length of stay counts midnights (local).
with e as (select * from {{ ref('int_encounter') }}),
fe as (select visit_no, part_of_visit_no, end_date_only from {{ ref('stg_fhir__encounter') }}),
tri as (select visit_no, min(triage_utc) as triage_utc, min(triage_level) as triage_level
        from {{ ref('stg_db__triage') }} group by visit_no),
cc as (select * from {{ ref('stg_file__coded_case') }}
       qualify row_number() over (partition by visit_no order by coded_utc desc, file_name desc) = 1),
ncod as (select visit_no, count(*) as n_codings from {{ ref('stg_file__coded_case') }} group by visit_no),
late as (select distinct source_key as visit_no from {{ ref('dq_finding') }} where check_id = 'Q02'),
t as (
    select e.*, case when e.discharge_date_only then e.discharge_event_utc else e.discharge_utc end as discharge_at
    from e
)
select ex.encounter_key, px.patient_key, px.record_key,
       t.encounter_class, t.patient_class, t.patient_type, t.admission_type, t.department,
       t.admit_utc, t.discharge_at as discharge_utc,
       coalesce(t.discharge_date_only, false) or coalesce(fe.end_date_only, false) as discharge_time_repaired,
       late.visit_no is not null as discharge_time_suspect,
       {{ local_date('t.admit_utc') }} as admit_date,
       {{ local_date('t.discharge_at') }} as discharge_date,
       datediff('day', {{ local_date('t.admit_utc') }}, {{ local_date('t.discharge_at') }}) as los_days,
       round(datediff('second', t.admit_utc, t.discharge_at) / 3600.0, 2) as los_hours,
       t.discharge_disposition, t.status, t.transfers,
       year({{ local_date('t.admit_utc') }}) - p.birth_year as age_years,
       edx.encounter_key as ed_encounter_key,
       tri.triage_level, tri.triage_utc,
       cc.drg, cc.relative_weight as drg_relative_weight, cc.mdc, cc.severity_level,
       cc.principal_dx as coded_principal_dx, cc.icu_hours, cc.coded_utc, coalesce(ncod.n_codings, 0) as n_codings
from t
join {{ ref('encounter_xref') }} ex using (visit_no)
left join {{ ref('patient_xref') }} px using (mrn)
left join {{ ref('patient') }} p on p.patient_key = px.patient_key
left join fe using (visit_no)
left join {{ ref('encounter_xref') }} edx on edx.visit_no = fe.part_of_visit_no
left join tri using (visit_no)
left join cc using (visit_no)
left join ncod using (visit_no)
left join late using (visit_no)
