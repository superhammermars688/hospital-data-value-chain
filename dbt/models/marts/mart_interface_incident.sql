-- Interface incidents found by the rule monitor (R07 breaches grouped in time); local times.
select incident_no, scope, channel, destination, links, link_list,
       {{ utc_to_local('first_sent_utc') }} as first_sent_local, {{ utc_to_local('last_sent_utc') }} as last_sent_local,
       messages, deliveries, longest_wait_min
from {{ ref('interface_incident') }}
