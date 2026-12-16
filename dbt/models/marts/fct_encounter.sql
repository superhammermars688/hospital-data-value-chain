-- One row per encounter (inpatient stay, day case, emergency visit, outpatient visit):
-- dates, length of stay, coding, claim, readmission and the activity it consumed. The
-- grain of the indicators of length of stay, case mix and readmissions, and the case list
-- that the full-cost model (L5) costs. Sums are taken in decimal arithmetic, so they do not
-- depend on the order in which parallel threads add them up.
with e as (select * from {{ ref('encounter') }}),
ip as (  -- inpatient stays in time order per patient, for readmissions
    select encounter_key, patient_key, admit_utc, discharge_utc, admission_type,
           lag(discharge_utc) over (partition by patient_key order by admit_utc, encounter_key) as prev_discharge_utc,
           lead(admit_utc) over (partition by patient_key order by admit_utc, encounter_key) as next_admit_utc,
           lead(admission_type) over (partition by patient_key order by admit_utc, encounter_key) as next_admission_type
    from e where encounter_class = 'inpatient'
),
lab as (select encounter_key, count(*) as lab_tests from {{ ref('lab_result') }} where encounter_key is not null group by 1),
img as (select encounter_key, count(*) as imaging_exams from {{ ref('imaging_exam') }}
        where encounter_key is not null and status = 'reported' group by 1),
drug as (select encounter_key, cast(sum(cast(cost_eur as decimal(38, 6))) as double) as drug_cost_eur from {{ ref('dispense') }}
         where encounter_key is not null group by 1),
mat as (select encounter_key, cast(sum(cast(value_eur as decimal(38, 6))) as double) as material_cost_eur from {{ ref('material_issue') }}
        where encounter_key is not null group by 1),
imp as (select encounter_key, count(*) as implants, cast(sum(cast(unit_price as decimal(38, 6))) as double) as implant_cost_eur from {{ ref('implant') }}
        where encounter_key is not null group by 1),
orc as (select encounter_key, count(*) as or_cases, cast(sum(cast(room_minutes as decimal(38, 6))) as double) as or_room_minutes from {{ ref('or_case') }}
        where encounter_key is not null group by 1),
nur as (select encounter_key, cast(sum(cast(care_minutes as decimal(38, 6))) as double) as nursing_minutes, count(*) as nursing_days from {{ ref('nursing_day') }}
        group by 1),
clm as (select * from {{ ref('claim') }}
        qualify row_number() over (partition by encounter_key order by created_date desc, claim_key desc) = 1)
select e.encounter_key, e.patient_key, e.encounter_class, e.patient_type, e.admission_type,
       case e.admission_type when 'E' then 'emergency' when 'C' then 'elective' when 'L' then 'labour and delivery'
            when 'R' then 'routine' else e.admission_type end as admission_type_label,
       e.department,
       e.admit_date, e.discharge_date,
       hour({{ utc_to_local('e.admit_utc') }}) as admit_hour,
       hour({{ utc_to_local('e.discharge_utc') }}) as discharge_hour,
       e.discharge_utc is not null as is_discharged,
       e.los_days, e.los_hours,
       e.age_years,
       case when e.age_years < 18 then '0-17' when e.age_years < 40 then '18-39' when e.age_years < 65 then '40-64'
            when e.age_years < 80 then '65-79' else '80+' end as age_band,
       e.discharge_disposition,
       case e.discharge_disposition when '01' then 'home' when '05' then 'admitted to this hospital' when '07' then 'died'
            when '09' then 'left without being seen' when '10' then 'cancelled' else e.discharge_disposition end
           as discharge_disposition_label,
       e.transfers,
       e.ed_encounter_key, e.triage_level,
       e.drg, e.drg_relative_weight, e.mdc, e.severity_level, e.coded_principal_dx,
       e.drg is not null as is_coded, e.icu_hours,
       -- Readmission: an emergency inpatient admission within 30 days of the patient's
       -- previous inpatient discharge (the usual unplanned-readmission definition).
       ip.prev_discharge_utc is not null and e.admission_type = 'E'
           and datediff('day', ip.prev_discharge_utc, e.admit_utc) between 0 and 29 as is_readmission_30d,
       ip.next_admit_utc is not null and ip.next_admission_type = 'E'
           and datediff('day', e.discharge_utc, ip.next_admit_utc) between 0 and 29 as readmitted_within_30d,
       coalesce(lab.lab_tests, 0) as lab_tests, coalesce(img.imaging_exams, 0) as imaging_exams,
       coalesce(orc.or_cases, 0) as or_cases, coalesce(orc.or_room_minutes, 0) as or_room_minutes,
       coalesce(nur.nursing_minutes, 0) as nursing_minutes, coalesce(nur.nursing_days, 0) as nursing_days,
       round(coalesce(drug.drug_cost_eur, 0), 2) as drug_cost_eur,
       round(coalesce(mat.material_cost_eur, 0), 2) as material_cost_eur,
       coalesce(imp.implants, 0) as implants, round(coalesce(imp.implant_cost_eur, 0), 2) as implant_cost_eur,
       clm.claim_key, clm.amount as claim_amount, clm.status as claim_status, clm.paid_amount,
       e.discharge_time_repaired, e.discharge_time_suspect,
       e.discharge_date >= date '{{ var("analysis_start") }}' and e.discharge_date < date '{{ var("analysis_end") }}'
           as discharged_in_analysis_period
from e
left join ip using (encounter_key)
left join lab using (encounter_key)
left join img using (encounter_key)
left join drug using (encounter_key)
left join mat using (encounter_key)
left join imp using (encounter_key)
left join orc using (encounter_key)
left join nur using (encounter_key)
left join clm using (encounter_key)
