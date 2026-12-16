-- Integration engine delivery log: one row per message and destination.
select message_id, channel, destination, message_type, sent_utc, engine_received_utc, first_attempt_utc, ack_utc,
       attempts, first_ack_code, ack_code, backlog, status, redelivered_utc, claim_id,
       datediff('millisecond', engine_received_utc, ack_utc) / 1000.0 as ack_latency_s
from {{ source('raw', 'engine_delivery') }}
