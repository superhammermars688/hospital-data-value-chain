-- One row per data-quality finding, with the key a data steward needs to find the record
-- in its source system. Restricted: contains source identifiers.
with
empi as (
    select p.*, ra.insurance_no is null as a_no_ins, rb.insurance_no is null as b_no_ins,
           ra.first_seen_utc as a_seen, rb.first_seen_utc as b_seen
    from {{ ref('empi_pair') }} p
    join {{ ref('int_patient_record') }} ra on ra.mrn = p.mrn_a
    join {{ ref('int_patient_record') }} rb on rb.mrn = p.mrn_b
    where p.decision in ('match', 'review')
),
q01 as (
    -- the record that would not survive is reported; the other is the related key
    select 'Q01' as check_id, 'pas' as source_system, 'patients' as source_table,
           case when (a_no_ins and not b_no_ins) or (a_no_ins = b_no_ins and a_seen > b_seen) then mrn_a else mrn_b end as source_key,
           case when (a_no_ins and not b_no_ins) or (a_no_ins = b_no_ins and a_seen > b_seen) then mrn_b else mrn_a end as related_key,
           greatest(a_seen, b_seen) as event_utc,
           decision || ', match probability ' || round(match_probability, 3) || ', weight ' || round(weight, 1) ||
           ' (insurance number ' || insurance_no_level ||
           ', birth date ' || birth_date_level || ')' as detail,
           case when decision = 'match' then 'auto-linked' else 'review' end as status
    from empi
),
a03 as (select * from {{ ref('stg_hl7__adt') }} where event_code = 'A03' and visit_no is not null),
q02 as (
    select 'Q02', 'pas', 'visits', visit_no, null, event_utc,
           'discharge time ' || strftime(event_utc, '%Y-%m-%d %H:%M:%S') || ' UTC equals entry time', 'open'
    from a03
    where patient_class = 'I' or patient_type = 'DC'
    qualify event_utc = recorded_utc and row_number() over (partition by visit_no order by recorded_utc desc) = 1
),
q03 as (
    -- the visit record (FHIR Encounter.period.end) holds a date only; the ADT discharge
    -- event has the time, which the platform uses instead
    select 'Q03', 'pas', 'visits', f.visit_no, null, f.end_utc,
           'visit record ends on a date without a time' ||
           case when a.visit_no is not null then '; time taken from the ADT discharge event' else '' end,
           case when a.visit_no is not null then 'repaired' else 'open' end
    from {{ ref('stg_fhir__encounter') }} f
    left join (select distinct visit_no from a03 where not discharge_date_only) a using (visit_no)
    where f.end_date_only
    union all
    select 'Q03', 'pas', 'visits', visit_no, null, event_utc, 'PV1-45 discharge date without time', 'open'
    from a03 where discharge_date_only
      and visit_no not in (select visit_no from {{ ref('stg_fhir__encounter') }} where end_date_only)
    qualify row_number() over (partition by visit_no order by recorded_utc desc) = 1
),
q04 as (
    select 'Q04', 'lis', 'lab_patients', l.lis_patient_id, l.visit_no, l.collected_utc,
           'no MRN; ' || l.link_status ||
           case when l.link_status = 'linked' then ' to a visit by birth date, sex and time' else '' end
           || ' (' || l.candidates || ' candidate encounters)',
           case when l.link_status = 'linked' then 'resolved' else 'open' end
    from {{ ref('lab_patient_link') }} l
),
lab as (
    select *, row_number() over (partition by specimen_id, loinc order by resulted_utc, message_id, group_no) as occurrence,
           first_value(resulted_utc) over (partition by specimen_id, loinc order by resulted_utc, message_id, group_no) as first_resulted
    from {{ ref('stg_hl7__lab_result') }}
),
q05 as (
    select 'Q05', 'lis', 'results', {{ lab_result_key('specimen_id', 'loinc', 'resulted_utc') }}, null, resulted_utc,
           'glucose ' || value_raw || ' ' || unit || ' (plausible maximum {{ var("glucose_mmol_l_max") }}); read as mg/dL: ' ||
           round(value_numeric / {{ var('glucose_mg_per_mmol') }}, 1) || ' mmol/L', 'corrected'
    from lab
    where loinc = '14749-6' and unit = 'mmol/L' and value_numeric > {{ var('glucose_mmol_l_max') }}
),
q06 as (
    select 'Q06', 'lis', 'results', {{ lab_result_key('specimen_id', 'loinc', 'resulted_utc') }},
           {{ lab_result_key('specimen_id', 'loinc', 'first_resulted') }}, resulted_utc,
           'report no. ' || occurrence || ' of the same test on the same specimen', 'removed'
    from lab where occurrence > 1
),
q07 as (
    select 'Q07', 'epr', 'diagnoses', e.visit_no, null, e.end_utc,
           e.n_diagnoses || ' diagnoses, none with role DD (discharge diagnosis)', 'open'
    from {{ ref('stg_fhir__encounter') }} e
    where e.class_code = 'IMP' and e.status = 'finished' and e.n_diagnoses > 0
      and not exists (select 1 from {{ ref('stg_fhir__encounter_diagnosis') }} d
                      where d.visit_no = e.visit_no and d.diagnosis_use = 'DD')
),
q08 as (
    select 'Q08', 'theatre', 'or_cases', or_case_id, visit_no, patient_in_utc, 'incision time missing (' || suite || ')', 'open'
    from {{ ref('stg_file__or_case') }}
    where incision_utc is null
    qualify row_number() over (partition by or_case_id order by file_name desc) = 1
),
q09 as (
    select 'Q09', 'pharmacy', 'dispensing', d.dispense_id, d.station, d.dispensed_utc,
           'station ' || d.station || ' retired' || coalesce(', replaced by ' || s.replaced_by, ''), 'mapped'
    from {{ ref('stg_hl7__dispense') }} d
    join {{ ref('stg_db__station') }} s on s.station = d.station
    where not s.active
),
ro as (
    select r.*, e.home_cost_centre,
           count(distinct r.period) over (partition by r.employee_id) as n_months,
           count(distinct r.period) over (partition by r.employee_id, r.cost_centre) as cc_months
    from {{ ref('stg_db__roster_hours') }} r
    left join {{ ref('stg_db__employee') }} e using (employee_id)
),
q10 as (
    select 'Q10', 'hr', 'roster_hours', period || '/' || employee_id, cost_centre, null::timestamp,
           round(hours, 2) || ' h on ' || cost_centre || ', used in ' || cc_months || ' of ' || n_months ||
           ' months; home cost centre ' || coalesce(home_cost_centre, 'unknown'), 'open'
    from ro
    where cost_centre <> coalesce(home_cost_centre, '') and n_months >= {{ var('roster_min_months') }}
      and cc_months < {{ var('roster_usual_share') }} * n_months
),
q11 as (
    select 'Q11', 'hr', 'roster_hours', period || '/' || employee_id, cost_centre, null::timestamp,
           count(*) || ' lines for cost centre ' || cost_centre, 'open'
    from {{ ref('stg_db__roster_hours') }}
    group by period, employee_id, cost_centre having count(*) > 1
),
codes as (
    select loinc as code, 'LN' as code_system from {{ ref('stg_ref__lab_test') }}
    union all select exam_code, 'SGH-RAD' from {{ ref('stg_ref__imaging_exam') }}
    union all select procedure_code, 'SGH-PRC' from {{ ref('stg_ref__procedure') }}
    union all select service_code, code_system from {{ ref('ref_service_code') }}
),
q12 as (
    select 'Q12', 'lis', 'results', {{ lab_result_key('specimen_id', 'loinc', 'resulted_utc') }}, null, resulted_utc,
           'LOINC ' || loinc || ' not in the test catalogue', 'open'
    from {{ ref('stg_hl7__lab_result') }} where loinc not in (select code from codes where code_system = 'LN')
    union all
    select 'Q12', sending_system, 'charges', message_id || '/' || line_no, null, service_utc,
           code_system || ' ' || service_code || ' not in its catalogue', 'open'
    from {{ ref('stg_hl7__charge') }} c
    where not exists (select 1 from codes k where k.code = c.service_code and k.code_system = c.code_system)
),
visits as (select visit_no from {{ ref('int_encounter') }}),
refs as (
    select 'lis' as system, 'results' as tbl, message_id as key, visit_no, sent_utc from {{ ref('stg_hl7__lab_result') }}
    union all select 'pharmacy', 'dispensing', dispense_id, visit_no, sent_utc from {{ ref('stg_hl7__dispense') }}
    union all select 'ris', 'exams', accession_no, visit_no, sent_utc from {{ ref('stg_hl7__imaging_report') }}
    union all select 'epr', 'discharge_letters', document_id, visit_no, sent_utc from {{ ref('stg_hl7__document') }}
    union all select sending_system, 'charges', message_id || '/' || line_no, visit_no, sent_utc from {{ ref('stg_hl7__charge') }}
),
q13 as (
    select distinct 'Q13', system, tbl, key, visit_no, sent_utc, 'visit ' || visit_no || ' unknown to the PAS feed', 'open'
    from refs where visit_no is not null and visit_no not in (select visit_no from visits)
),
q14 as (
    select 'Q14', 'pas', 'visits', visit_no, null, discharge_utc, 'discharge before admission', 'open'
    from {{ ref('int_encounter') }} where discharge_utc < admit_utc and not discharge_date_only
    union all
    select 'Q14', 'lis', 'results', {{ lab_result_key('specimen_id', 'loinc', 'resulted_utc') }}, null, resulted_utc,
           'result before collection or receipt', 'open'
    from {{ ref('stg_hl7__lab_result') }} where resulted_utc < collected_utc or lab_received_utc < collected_utc
    union all
    select 'Q14', 'theatre', 'or_cases', or_case_id, visit_no, patient_in_utc, 'theatre times out of order', 'open'
    from {{ ref('stg_file__or_case') }}
    where patient_out_utc < patient_in_utc or incision_utc < patient_in_utc or closure_utc < incision_utc
       or patient_out_utc < closure_utc
    union all
    select 'Q14', 'ris', 'exams', accession_no, visit_no, exam_start_utc, 'imaging times out of order', 'open'
    from {{ ref('stg_hl7__imaging_report') }} where exam_end_utc < exam_start_utc or report_signed_utc < exam_end_utc
),
pay as (select period, cost_centre, sum(gross_pay + employer_social) as amount from {{ ref('stg_file__payroll') }} group by all),
gl as (select period, cost_centre, sum(amount) as amount from {{ ref('stg_file__gl_entry') }} where doc_type = 'PAY' group by all),
q15 as (
    select 'Q15', 'erp', 'gl_entries', period || '/' || cost_centre, null, null::timestamp,
           'ledger ' || round(coalesce(gl.amount, 0), 2) || ' vs payroll ' || round(coalesce(pay.amount, 0), 2), 'open'
    from pay full join gl using (period, cost_centre)
    where abs(coalesce(gl.amount, 0) - coalesce(pay.amount, 0)) > 0.005 * greatest(abs(coalesce(pay.amount, 0)), 1)
),
q16 as (
    select 'Q16', 'hr', 'payroll', period || '/' || employee_id, null, null::timestamp, 'paid without rostered hours', 'open'
    from (select period, employee_id from {{ ref('stg_file__payroll') }}
          except select period, employee_id from {{ ref('stg_db__roster_hours') }})
    union all
    select 'Q16', 'hr', 'roster_hours', period || '/' || employee_id, null, null::timestamp, 'rostered without pay', 'open'
    from (select period, employee_id from {{ ref('stg_db__roster_hours') }}
          where period in (select period from {{ ref('stg_file__payroll') }})
          except select period, employee_id from {{ ref('stg_file__payroll') }})
),
q17 as (
    select 'Q17', 'coding', 'coded_cases', e.visit_no, null, e.discharge_event_utc,
           'discharged ' || strftime(e.discharge_event_utc, '%Y-%m-%d') || ', not coded at the extract', 'open'
    from {{ ref('int_encounter') }} e
    where e.encounter_class in ('inpatient', 'day case') and e.status = 'finished'
      and e.discharge_event_utc < {{ extract_utc() }} - interval 30 day
      and e.visit_no not in (select visit_no from {{ ref('stg_file__coded_case') }})
),
lf as (
    select *, lag(period_start) over (partition by interface_id order by period_start) as prev
    from {{ source('raw', 'landing_file') }}
),
q18 as (
    select 'Q18', 'engine', 'batch_files', interface_id || '/' || file_name, null, picked_up_utc, 'SHA-256 check failed or file missing', 'open'
    from lf where not sha256_ok
    union all
    select 'Q18', 'engine', 'batch_files', interface_id || '/' || strftime(period_start, '%Y-%m-%d'), null, picked_up_utc,
           'gap before this file: previous period ' || strftime(prev, '%Y-%m-%d'), 'open'
    from lf
    where prev is not null and ((period = 'day' and period_start > prev + interval 1 day)
                                or (period = 'month' and period_start > prev + interval 1 month))
),
all_findings as (
    select * from q01 union all select * from q02 union all select * from q03 union all select * from q04
    union all select * from q05 union all select * from q06 union all select * from q07 union all select * from q08
    union all select * from q09 union all select * from q10 union all select * from q11 union all select * from q12
    union all select * from q13 union all select * from q14 union all select * from q15 union all select * from q16
    union all select * from q17 union all select * from q18
)
select f.check_id, c.kahn_category, c.kahn_subcategory, f.source_system, f.source_table, f.source_key, f.related_key,
       f.event_utc, f.detail, f.status
from all_findings f join {{ ref('dq_check') }} c using (check_id)
order by f.check_id, f.source_key, f.related_key
