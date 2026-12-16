-- One row per medical record number with its latest demographics, as the PAS sends
-- them in PID and IN1 (ADT) and PID (SIU). Records seen only in scheduling messages carry
-- no insurance segment yet; they are not registered and do not enter the patient index
-- until the PAS sends their registration.
with pid as (
    select mrn, sent_utc, message_id, birth_date, sex, region, insurer, insurance_no, true as registered
    from {{ ref('stg_hl7__adt') }} where mrn is not null
    union all
    select mrn, sent_utc, message_id, birth_date, sex, region, null, null, false from {{ ref('stg_hl7__siu') }} where mrn is not null
)
select mrn,
       arg_max(birth_date, row(sent_utc, message_id)) as birth_date,
       arg_max(sex, row(sent_utc, message_id)) as sex,
       arg_max(region, row(sent_utc, message_id)) filter (where region is not null) as region,
       arg_max(insurer, row(sent_utc, message_id)) filter (where insurer is not null) as insurer,
       arg_max(insurance_no, row(sent_utc, message_id)) filter (where insurance_no is not null) as insurance_no,
       min(sent_utc) as first_seen_utc,
       count(*) as n_messages,
       bool_or(registered) as registered
from pid
group by mrn
