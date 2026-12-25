-- Denominators of the data-quality scorecard: the records each check looked at, per
-- source system and month (local), so that findings can be read as rates.
{% set m %}date_trunc('month', {{ local_date('t') }}){% endset %}
with enc as (select * from {{ ref('int_encounter') }}),
lab as (select * from {{ ref('stg_hl7__lab_result') }}),
orc as (select * from {{ ref('stg_file__or_case') }}
        qualify row_number() over (partition by or_case_id order by file_name desc) = 1),
pop as (
    select 'Q01' as check_id, 'pas' as source_system, first_seen_utc as t from {{ ref('int_patient_record') }}
    union all select 'Q02', 'pas', discharge_event_utc from enc
        where encounter_class in ('inpatient', 'day case') and discharge_event_utc is not null
    union all select 'Q03', 'pas', discharge_event_utc from enc where discharge_event_utc is not null
    union all select 'Q04', 'lis', min(collected_utc) from lab group by lis_patient_id
    union all select 'Q05', 'lis', resulted_utc from lab where loinc = '14749-6'
    union all select 'Q06', 'lis', resulted_utc from lab
    union all select 'Q07', 'epr', discharge_event_utc from enc where encounter_class = 'inpatient' and status = 'finished'
    union all select 'Q08', 'theatre', patient_in_utc from orc
    union all select 'Q09', 'pharmacy', dispensed_utc from {{ ref('stg_hl7__dispense') }}
    union all select 'Q12', 'lis', resulted_utc from lab
    union all select 'Q12', sending_system, service_utc from {{ ref('stg_hl7__charge') }}
    union all select 'Q13', 'lis', sent_utc from lab
    union all select 'Q13', 'pharmacy', sent_utc from {{ ref('stg_hl7__dispense') }}
    union all select 'Q13', 'ris', sent_utc from {{ ref('stg_hl7__imaging_report') }}
    union all select 'Q13', 'epr', sent_utc from {{ ref('stg_hl7__document') }}
    union all select 'Q13', sending_system, sent_utc from {{ ref('stg_hl7__charge') }}
    union all select 'Q14', 'pas', discharge_event_utc from enc where discharge_event_utc is not null
    union all select 'Q14', 'lis', resulted_utc from lab
    union all select 'Q14', 'theatre', patient_in_utc from orc
    union all select 'Q14', 'ris', exam_start_utc from {{ ref('stg_hl7__imaging_report') }}
    union all select 'Q17', 'coding', discharge_event_utc from enc
        where encounter_class in ('inpatient', 'day case') and status = 'finished'
          and discharge_event_utc < {{ extract_utc() }} - interval 30 day
    union all select 'Q18', 'engine', picked_up_utc from {{ source('raw', 'landing_file') }}
),
monthly as (
    select 'Q10' as check_id, 'hr' as source_system, cast(period || '-01' as date) as month, count(*) as records
    from {{ ref('stg_db__roster_hours') }} group by all
    union all
    select 'Q11', 'hr', cast(period || '-01' as date), count(*) from {{ ref('stg_db__roster_hours') }} group by all
    union all
    select 'Q15', 'erp', cast(period || '-01' as date), count(*)
    from (select period, cost_centre from {{ ref('stg_file__payroll') }}
          union select period, cost_centre from {{ ref('stg_file__gl_entry') }} where doc_type = 'PAY')
    group by all
    union all
    select 'Q16', 'hr', cast(period || '-01' as date), count(*)
    from (select period, employee_id from {{ ref('stg_file__payroll') }}
          union select period, employee_id from {{ ref('stg_db__roster_hours') }})
    group by all
)
select check_id, source_system, cast({{ m }} as date) as month, count(*) as records
from pop where t is not null group by all
union all
select * from monthly
