-- Quantities behind the keys of the indirect cost allocation (InEK Anlagen 8 and 9) per
-- cost centre in the costing year: floor area, hours worked (after the correction of
-- cost_staff_hours), ward and ICU days, procedure sets issued (sterile goods), and
-- inpatient and day cases by the cost centre they left from; and the booked clinic time
-- (the capacity the clinics supplied). The drug-cost key comes from the ledger (costing
-- model).
with last_stay as (
    select s.encounter_key, s.cost_centre
    from {{ ref('ward_stay') }} s
    join {{ ref('fct_encounter') }} e using (encounter_key)
    where e.encounter_class in ('inpatient', 'day case')
      and e.discharge_date >= date '{{ var("analysis_start") }}' and e.discharge_date < date '{{ var("analysis_end") }}'
    qualify row_number() over (partition by s.encounter_key order by s.seq desc) = 1
)
select 'area' as key, cost_centre, {{ dsum('area_m2') }} as quantity from {{ ref('stg_db__area') }} group by all
union all
select 'fte_hours', cost_centre, {{ dsum('hours') }} from {{ ref('cost_staff_hours') }} group by all
union all
select 'patient_days', cost_centre, {{ dsum('quantity') }} / 24 from {{ ref('cost_activity') }}
where measure = 'stay_hours' and item in ('ward', 'icu') group by all
union all
select 'sterile_units', cost_centre, count(*) from {{ ref('fct_material_issue') }}
where issue_type = 'patient' and category = 'procedure_set'
  and issue_date >= date '{{ var("analysis_start") }}' and issue_date < date '{{ var("analysis_end") }}'
group by all
union all
select 'cases', cost_centre, count(*) from last_stay group by all
union all
-- Booked clinic time (attended and missed appointments): the capacity the clinics supplied.
select 'booked_clinic_minutes', c.cost_centre, {{ dsum('a.duration_min') }}
from {{ ref('fct_appointment') }} a join {{ ref('dim_cost_centre') }} c on c.units = 'OPC' and c.is_current
where a.appointment_date >= date '{{ var("analysis_start") }}' and a.appointment_date < date '{{ var("analysis_end") }}'
group by all
