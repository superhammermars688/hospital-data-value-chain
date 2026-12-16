-- Re-identification table for employees (restricted): staff data are personal data too.
with e as (
    select employee_id from {{ ref('stg_db__employee') }}
    union select employee_id from {{ ref('stg_file__payroll') }}
    union select employee_id from {{ ref('stg_db__roster_hours') }}
)
select employee_id, {{ pseudo('employee', 'employee_id') }} as employee_key from e
