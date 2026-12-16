select error_id, message_id, channel, destination, error_code, queued_utc, reason, status, resolved_utc, redelivered_utc
from {{ source('raw', 'engine_error_queue') }}
