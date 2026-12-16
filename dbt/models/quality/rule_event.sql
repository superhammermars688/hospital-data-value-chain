-- Event log for the rule monitor: one row per event of an entity (visit, laboratory order
-- line, specimen and test, theatre case, bed, message delivery). Restricted: entity ids are source keys.
with adt as (select * from {{ ref('stg_hl7__adt') }} where visit_no is not null),
enc as (select visit_no, encounter_class from {{ ref('int_encounter') }}),
lab_first as (
    select * from {{ ref('stg_hl7__lab_result') }}
    where placer_line is not null
    qualify row_number() over (partition by specimen_id, loinc order by resulted_utc, message_id, group_no) = 1
),
lab_order as (
    select * from {{ ref('stg_hl7__lab_order') }}
    qualify row_number() over (partition by placer_line order by sent_utc desc) = 1
),
orc as (
    select * from {{ ref('stg_file__or_case') }}
    qualify row_number() over (partition by or_case_id order by file_name desc) = 1
),
stays as (select * from {{ ref('int_ward_stay') }} where bed is not null)
select 'encounter' as entity_type, visit_no as entity_id,
       case event_code when 'A01' then 'admit' when 'A04' then 'register' else 'discharge' end as event,
       event_utc as time_utc, message_id as ref_key, 0 as tie
from adt where event_code in ('A01', 'A03', 'A04')
union all
select 'encounter', a.visit_no, 'discharge_inpatient', a.event_utc, a.message_id, 0
from adt a join enc e using (visit_no) where a.event_code = 'A03' and e.encounter_class = 'inpatient'
union all
select 'encounter', visit_no, 'letter_signed', signed_utc, message_id, 0 from {{ ref('stg_hl7__document') }}
union all
select 'lab_line', placer_line, 'order', ordered_utc, message_id, 0 from lab_order
union all
select 'lab_line', placer_line, 'result', resulted_utc, message_id, 0 from lab_first
union all
select 'lab_specimen', r.specimen_id || '/' || r.loinc, e.event, e.t, r.message_id, e.k
from lab_first r join lab_order o using (placer_line),
     unnest([{'event': 'received', 't': r.lab_received_utc, 'k': 0}, {'event': 'result_stat', 't': r.resulted_utc, 'k': 1}]) as u(e)
where o.priority = 'S' and r.value_type = 'NM' and e.t is not null
union all
select 'or_case', or_case_id, e.event, e.t, file_name, e.k
from orc, unnest([{'event': 'patient_in', 't': patient_in_utc, 'k': 1}, {'event': 'incision', 't': incision_utc, 'k': 2},
                  {'event': 'closure', 't': closure_utc, 'k': 3}, {'event': 'patient_out', 't': patient_out_utc, 'k': 4}]) as u(e)
where e.t is not null
union all
select 'bed', ward || '/' || bed, 'occupy', start_utc, visit_no, 1 from stays
union all
select 'bed', ward || '/' || bed, 'release', end_utc, visit_no, 0 from stays where end_utc is not null
union all
select 'delivery', message_id || '|' || channel || '|' || destination, 'sent', sent_utc, message_id, 0
from {{ ref('stg_engine__delivery') }} where sent_utc is not null
union all
select 'delivery', message_id || '|' || channel || '|' || destination, 'acknowledged', ack_utc, message_id, 1
from {{ ref('stg_engine__delivery') }} where ack_utc is not null
