-- Interface incidents. Breaches of R07 (acknowledged within 15 minutes of sending) on any
-- link that lie less than the gap apart form one incident; incidents with fewer delayed
-- messages than the minimum are left out. The links an incident touches say where the
-- fault lies: one link (that destination's listener on that channel), one destination
-- (the receiving system), one channel (the sending system or its connection), or several
-- channels (the engine or the network). Grouping per link instead would split an engine
-- outage into one small window per link, below the minimum on a quiet night.
with v as (
    select ref_key as message_id, split_part(entity_id, '|', 2) as channel,
           split_part(entity_id, '|', 3) as destination, time_utc as sent_utc, robustness_min
    from {{ ref('rule_instance') }}
    where rule_id = 'R07' and verdict = 'violated'
),
g as (
    select *, sum(case when prev is null or sent_utc > prev + to_minutes({{ var('incident_gap_minutes') }})
                       then 1 else 0 end) over (order by sent_utc, channel, destination, message_id) as cluster_no
    from (select *, lag(sent_utc) over (order by sent_utc, channel, destination, message_id) as prev from v)
),
s as (
    select cluster_no,
           count(distinct channel || '/' || destination) as links,
           count(distinct channel) as channels,
           count(distinct destination) as destinations,
           case when count(distinct channel) = 1 then min(channel) end as channel,
           case when count(distinct destination) = 1 then min(destination) end as destination,
           string_agg(distinct channel || '/' || destination, ', ' order by channel || '/' || destination) as link_list,
           min(sent_utc) as first_sent_utc, max(sent_utc) as last_sent_utc,
           count(distinct message_id) as messages, count(*) as deliveries,
           round(15 - min(robustness_min), 1) as longest_wait_min
    from g
    group by cluster_no
    having count(distinct message_id) >= {{ var('incident_min_messages') }}
)
select row_number() over (order by first_sent_utc) as incident_no,
       case when links = 1 then 'link' when destinations = 1 then 'destination'
            when channels = 1 then 'channel' else 'several channels' end as scope,
       channel, destination, links, link_list, first_sent_utc, last_sent_utc, messages, deliveries,
       longest_wait_min
from s
order by incident_no
