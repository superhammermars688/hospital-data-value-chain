-- Key figures (layer L6, D1) per department and for the hospital, for each month of the
-- analysis period and for the whole period, computed with the definitions of
-- bi/metrics.yaml. Long format: one row per period, department and indicator, so that a
-- dashboard switches indicators with one parameter, and the period figures come ready
-- (medians and ratios cannot be added up from the months).
--
-- Small cells: when fewer than var('small_cell') patients, cases, visits or patient days
-- stand behind a figure, its value, numerator, denominator and count are left empty and
-- is_suppressed is true (primary suppression, as statistical offices publish small counts).
with enc as (
    select *, date_trunc('month', discharge_date) as month
    from {{ ref('fct_encounter') }} where discharged_in_analysis_period
),
facts as (
    -- one row per case or day: indicator, month, department, numerator, denominator
    -- (empty for counts) and the patients, cases or patient days behind it
    select 'inpatient_discharges' as indicator, month, department, 1.0 as num, cast(null as double) as den,
           1.0 as cases
    from enc where encounter_class = 'inpatient'
    union all
    select 'average_length_of_stay', month, department, los_days, 1, 1 from enc where encounter_class = 'inpatient'
    union all
    select 'case_mix_index', month, department, drg_relative_weight, 1, 1 from enc
    where encounter_class in ('inpatient', 'day case') and is_coded
    union all
    select 'readmission_rate_30d', month, department, case when readmitted_within_30d then 1 else 0 end, 1, 1
    from enc where encounter_class = 'inpatient' and discharge_disposition_label <> 'died'
    union all
    select 'emergency_visits', date_trunc('month', admit_date), department, 1, null, 1
    from {{ ref('fct_encounter') }} where encounter_class = 'emergency'
    union all
    select 'bed_occupancy', date_trunc('month', b.date), u.department, b.midnight_census, b.beds, b.midnight_census
    from {{ ref('fct_bed_census') }} b left join {{ ref('dim_unit') }} u on u.unit = b.unit
    union all
    select 'outpatient_no_show_rate', date_trunc('month', appointment_date), department,
           case when status = 'no-show' then 1 else 0 end, 1, 1
    from {{ ref('fct_appointment') }} where status in ('attended', 'no-show')
    union all
    select 'theatre_minutes_per_case', date_trunc('month', o.case_date), e.department, o.room_minutes, 1, 1
    from {{ ref('fct_or_case') }} o left join {{ ref('fct_encounter') }} e on e.encounter_key = o.encounter_key
    union all
    -- elective session utilisation (hospital only): room minutes of planned theatre cases
    -- over the session minutes of the elective rooms on working days (not capped at the
    -- session end, so overruns count)
    select 'theatre_utilisation', date_trunc('month', case_date), cast(null as varchar), room_minutes, 0, 1
    from {{ ref('fct_or_case') }} where suite = 'OR' and urgency in ('EL', 'DC')
    union all
    select 'theatre_utilisation', date_trunc('month', date), null, 0,
           {{ var('or_elective_rooms') }} * {{ var('or_session_minutes') }}, 0
    from {{ ref('dim_date') }} where is_working_day
    union all
    select 'cost_per_drg_case', date_trunc('month', discharge_date), department, cost_inek, 1, 1
    from {{ ref('fct_case_cost') }} where in_drg_scope
),
waits as (
    select date_trunc('month', tci_date) as month, department, wait_days
    from {{ ref('fct_waiting_list') }} where encounter_key is not null
),
period_facts as (
    select * from facts
    where month >= date '{{ var("analysis_start") }}' and month < date '{{ var("analysis_end") }}'
),
period_waits as (
    select * from waits
    where month >= date '{{ var("analysis_start") }}' and month < date '{{ var("analysis_end") }}'
),
sums as (
    select indicator, month, department, grouping(month) as all_months, grouping(department) as all_departments,
           {{ dsum('num') }} as numerator, {{ dsum('den') }} as denominator, {{ dsum('cases') }} as cases
    from period_facts
    group by grouping sets ((indicator, month, department), (indicator, month), (indicator, department), (indicator))
),
medians as (
    select 'median_wait_days' as indicator, month, department, grouping(month) as all_months,
           grouping(department) as all_departments, cast(null as double) as numerator,
           cast(null as double) as denominator, cast(count(*) as double) as cases,
           cast(median(wait_days) as double) as value
    from period_waits
    group by grouping sets ((month, department), (month), (department), ())
),
figures as (
    select indicator, month, department, all_months, all_departments, numerator, denominator, cases,
           case when denominator is null then numerator else numerator / nullif(denominator, 0) end as value
    from sums
    union all
    select indicator, month, department, all_months, all_departments, numerator, denominator, cases, value
    from medians
),
indicators as (
    select * from (values
        ('inpatient_discharges', 'Inpatient discharges', 'stays', 1),
        ('average_length_of_stay', 'Average length of stay', 'days', 2),
        ('bed_occupancy', 'Bed occupancy (midnight census)', 'share', 3),
        ('emergency_visits', 'Emergency department visits', 'visits', 4),
        ('case_mix_index', 'Case-mix index', 'cost weight per case', 5),
        ('readmission_rate_30d', 'Emergency readmission within 30 days', 'share', 6),
        ('median_wait_days', 'Median wait for elective admission', 'days', 7),
        ('outpatient_no_show_rate', 'Outpatient no-show rate', 'share', 8),
        ('theatre_minutes_per_case', 'Theatre room minutes per case', 'minutes', 9),
        ('theatre_utilisation', 'Elective theatre session utilisation', 'share', 10),
        ('cost_per_drg_case', 'Cost per DRG case (InEK)', 'euro per case', 11)
    ) as t(indicator, indicator_name, unit, sort_order)
),
labelled as (
    select case when f.all_months = 1 then 'year' else 'month' end as period_type,
           case when f.all_months = 1 then date '{{ var("analysis_start") }}' else cast(f.month as date) end as period,
           case when f.all_months = 0 then strftime(f.month, '%Y-%m')
                when date '{{ var("analysis_start") }}' + interval 1 year = date '{{ var("analysis_end") }}'
                     and month(date '{{ var("analysis_start") }}') = 1
                     then strftime(date '{{ var("analysis_start") }}', '%Y')
                else strftime(date '{{ var("analysis_start") }}', '%Y-%m') || ' to '
                     || strftime(date '{{ var("analysis_end") }}' - interval 1 day, '%Y-%m') end as period_label,
           case when f.all_departments = 1 then 'ALL' else f.department end as department,
           case when f.all_departments = 1 then 'Hospital' else d.department_name end as department_name,
           f.indicator, i.indicator_name, i.unit, i.sort_order,
           f.cases < {{ var('small_cell') }} as is_suppressed,
           f.value, f.numerator, f.denominator, f.cases
    from figures f
    join indicators i on i.indicator = f.indicator
    left join {{ ref('dim_department') }} d on d.department = f.department
    where f.all_departments = 1 or f.department is not null
)
select period_type, period, period_label, department, department_name, indicator, indicator_name, unit, sort_order,
       case when is_suppressed then null else value end as value,
       case when is_suppressed then null else numerator end as numerator,
       case when is_suppressed then null else denominator end as denominator,
       case when is_suppressed then null else cases end as cases,
       is_suppressed
from labelled
