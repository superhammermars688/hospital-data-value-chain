-- One row per visit number from the ADT events: class, type, times and place. Outpatient
-- visits have no discharge event; their end is not known.
with a as (select * from {{ ref('stg_hl7__adt') }} where visit_no is not null),
v as (
    select visit_no,
           arg_max(mrn, row(sent_utc, message_id)) as mrn,
           arg_max(patient_class, row(sent_utc, message_id)) filter (where event_code <> 'A08') as patient_class,
           arg_max(patient_type, row(sent_utc, message_id)) as patient_type,
           arg_max(admission_type, row(sent_utc, message_id)) as admission_type,
           arg_max(department, row(sent_utc, message_id)) as department,
           min(admit_utc) as admit_utc,
           max(discharge_utc) filter (where event_code = 'A03') as discharge_utc,
           bool_or(discharge_date_only) filter (where event_code = 'A03') as discharge_date_only,
           arg_max(discharge_disposition, row(sent_utc, message_id)) filter (where event_code = 'A03') as discharge_disposition,
           max(recorded_utc) filter (where event_code = 'A03') as discharge_recorded_utc,
           max(event_utc) filter (where event_code = 'A03') as discharge_event_utc,
           count(*) filter (where event_code = 'A02') as transfers,
           min(sent_utc) as first_message_utc
    from a group by visit_no
)
select *,
       case when patient_class = 'I' then 'inpatient'
            when patient_type = 'DC' then 'day case'
            when patient_class = 'E' then 'emergency'
            else 'outpatient' end as encounter_class,
       case when discharge_utc is not null then 'finished'
            when patient_type = 'OP' then 'finished'
            else 'in progress' end as status
from v
