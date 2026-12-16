-- Actual activity per month, cost centre and driver in the analysis year, counted as the
-- activity plan counts it (src/hdvc/simulation/plan.py): midnight census for patient
-- days, visits by arrival date (clinic visits as the PAS registered them), room minutes
-- in the main theatres,
-- interventions, birth admissions, laboratory results, reported imaging exams, and
-- ward-stock items issued to the units.
with cc as (
    select cost_centre, units as code, cost_centre_kind as kind from {{ ref('dim_cost_centre') }} where is_current
),
beds as (
    select date_trunc('month', b.date) as month, b.cost_centre, {{ dsum('b.midnight_census') }} as quantity
    from {{ ref('fct_bed_census') }} b join cc using (cost_centre)
    where cc.kind in ('ward', 'icu') group by 1, 2
),
encounters as (
    select date_trunc('month', admit_date) as month,
           case when encounter_class = 'day case' then 'DCU' when encounter_class = 'emergency' then 'ED' end as code,
           case when encounter_class = 'day case' then 'day_cases' when encounter_class = 'emergency' then 'ed_visits' end
               as driver
    from {{ ref('fct_encounter') }} where encounter_class in ('day case', 'emergency')
    union all
    select date_trunc('month', admit_date), 'DEL', 'deliveries' from {{ ref('fct_encounter') }} where admission_type = 'L'
    union all
    select date_trunc('month', admit_date), 'OPC', 'clinic_visits' from {{ ref('fct_encounter') }}
    where encounter_class = 'outpatient'
    union all
    select date_trunc('month', case_date), suite, 'procedures' from {{ ref('fct_or_case') }} where suite in ('CATH', 'ENDO')
    union all
    select date_trunc('month', result_date), 'LAB', 'lab_tests' from {{ ref('fct_lab_result') }} where result_date is not null
    union all
    select date_trunc('month', exam_date), 'RAD', 'exams' from {{ ref('fct_imaging_exam') }} where status = 'reported'
),
counts as (
    select e.month, cc.cost_centre, e.driver, count(*) as quantity
    from encounters e join cc on cc.code = e.code group by 1, 2, 3
),
theatre as (
    select date_trunc('month', case_date) as month, {{ dsum('room_minutes') }} as quantity
    from {{ ref('fct_or_case') }} where suite = 'OR' group by 1
),
a as (
    select month, cost_centre, 'patient_days' as driver, quantity from beds
    union all
    select b.month, cc.cost_centre, 'hospital_patient_days', {{ dsum('b.quantity') }}
    from beds b cross join cc where cc.code in ('CAT', 'CLN') group by 1, 2
    union all
    select month, cost_centre, driver, quantity from counts
    union all
    select t.month, cc.cost_centre, 'or_minutes', t.quantity from theatre t cross join cc where cc.code in ('OR', 'ANA')
    union all
    select date_trunc('month', issue_date), cost_centre, 'item:' || item_code, {{ dsum('quantity') }}
    from {{ ref('fct_material_issue') }} where issue_type = 'replenishment' and category = 'ward_stock' group by 1, 2, 3
)
select cast(month as date) as month, cost_centre, driver, cast(quantity as double) as quantity
from a
where month >= date '{{ var("analysis_start") }}' and month < date '{{ var("analysis_end") }}'
