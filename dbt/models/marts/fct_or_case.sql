-- Theatre cases with room and procedure times and the team (pseudonymised staff keys).
select or_case_key, encounter_key, patient_key, suite, room, procedure_code, urgency, anaesthesia_type, case_date,
       hour({{ utc_to_local('patient_in_utc') }}) as start_hour,
       room_minutes, procedure_minutes, incision_missing,
       datediff('second', patient_in_utc, incision_utc) / 60.0 as in_to_incision_min,
       surgeon_key, anaesthetist_key, scrub_nurse_key
from {{ ref('or_case') }}
