-- Claims to insurers and their outcome: paid (ClaimResponse), refused by the insurer
-- gateway (HTTP 422, engine error queue) or still open at the extract.
with c as (select * from {{ ref('stg_fhir__claim') }}),
resp as (select claim_id, created_utc as adjudicated_utc, paid_amount from {{ ref('stg_fhir__claim_response') }}),
rej as (
    select distinct d.claim_id, e.queued_utc as refused_utc
    from {{ ref('stg_engine__error') }} e
    join {{ ref('stg_engine__delivery') }} d using (message_id, channel, destination)
    where e.channel = 'IF-10'
)
select {{ pseudo('claim', 'c.claim_id') }} as claim_key, ex.encounter_key, px.patient_key,
       upper(c.insurer_org) as insurer, c.drg, c.base_rate, c.relative_weight, c.amount, c.created_date,
       case when resp.claim_id is not null then 'paid' when rej.claim_id is not null then 'refused' else 'open' end as status,
       resp.paid_amount, resp.adjudicated_utc, rej.refused_utc,
       datediff('day', c.created_date, cast({{ utc_to_local('resp.adjudicated_utc') }} as date)) as days_to_payment
from c
left join resp using (claim_id)
left join rej using (claim_id)
left join {{ ref('encounter_xref') }} ex using (visit_no)
left join {{ ref('patient_xref') }} px using (mrn)
