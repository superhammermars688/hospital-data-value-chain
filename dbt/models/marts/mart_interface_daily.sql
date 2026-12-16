-- Interface monitoring per link (channel and destination) and day (local day of sending):
-- messages, acknowledgement outcome, resends, latency from sending to acknowledgement, and
-- breaches of the 15-minute acknowledgement rule (R07).
with d as (
    select channel, destination, {{ local_date('sent_utc') }} as date, ack_code, attempts, backlog, status,
           datediff('millisecond', sent_utc, ack_utc) / 1000.0 as latency_s
    from {{ ref('stg_engine__delivery') }}
),
r as (
    select split_part(entity_id, '|', 2) as channel, split_part(entity_id, '|', 3) as destination,
           {{ local_date('time_utc') }} as date, count(*) as r07_breaches
    from {{ ref('rule_instance') }} where rule_id = 'R07' and verdict = 'violated'
    group by all
)
select d.channel, d.destination, d.date,
       count(*) as messages,
       count(*) filter (where d.ack_code in ('AA', '201')) as accepted,
       count(*) filter (where d.ack_code not in ('AA', '201')) as rejected,
       count(*) filter (where d.attempts > 1) as resent,
       count(*) filter (where d.status = 'delivered_after_resolution') as delivered_after_resolution,
       round(median(d.latency_s), 3) as latency_median_s,
       round(quantile_cont(d.latency_s, 0.95), 3) as latency_p95_s,
       round(max(d.latency_s), 1) as latency_max_s,
       max(d.backlog) as backlog_max,
       coalesce(any_value(r.r07_breaches), 0) as r07_breaches
from d left join r using (channel, destination, date)
group by d.channel, d.destination, d.date
