-- Cost per case in the costing year. A case is a stay (inpatient or day case) together
-- with the emergency-department visit that led to it, or an emergency visit without
-- admission, or an outpatient clinic visit. Costs by every method; the full cost is
-- InEK absorption after the allocation method of config/costing.yaml, the InEK cost
-- leaves out depreciation (investment cost, InEK Anlage 2). DRG cases (in_drg_scope) were
-- admitted and discharged inside the year, coded and claimed; the per-diem cost spreads
-- their total InEK cost evenly over their days (top-down, Tan et al., 2009).
with detail as (
    select encounter_key, {{ dsum("amount") }} as cost_full,
           coalesce({{ dsum("amount", where="cost_type_group = 'dep'") }}, 0) as depreciation,
           coalesce({{ dsum("amount", where="cost_type_group in ('4b', '5', '6b')") }}, 0) as individual_cost
    from {{ ref('cost_case') }} where encounter_key is not null group by 1
),
visit as (
    select d.*, m.inek_direct, m.inek_step_down, m.inek_reciprocal, m.tdabc,
           coalesce(l.encounter_key, d.encounter_key) as case_key
    from detail d
    join {{ ref('cost_case_method') }} m using (encounter_key)
    left join {{ ref('fct_encounter') }} l on l.ed_encounter_key = d.encounter_key
),
c as (
    select case_key, count(*) as visits, {{ dsum("cost_full") }} as cost_full, {{ dsum("depreciation") }} as depreciation,
           {{ dsum("individual_cost") }} as individual_cost, {{ dsum("inek_direct") }} as cost_direct,
           {{ dsum("inek_step_down") }} as cost_step_down, {{ dsum("inek_reciprocal") }} as cost_reciprocal, {{ dsum("tdabc") }} as cost_tdabc
    from visit group by 1
),
k as (
    select c.*, e.encounter_class as case_type, e.department, e.admit_date, e.discharge_date, e.los_days,
           e.drg, e.drg_relative_weight, e.mdc,
           coalesce(e.encounter_class in ('inpatient', 'day case')
                    and e.admit_date >= date '{{ var("analysis_start") }}'
                    and e.discharge_date < date '{{ var("analysis_end") }}'
                    and e.is_coded and e.claim_key is not null, false) as in_drg_scope,
           greatest(coalesce(e.los_days, 0), 1) as cost_days
    from c join {{ ref('fct_encounter') }} e on e.encounter_key = c.case_key
),
per_diem as (
    select {{ dsum("cost_full - depreciation") }} / {{ dsum("cost_days") }} as rate from k where in_drg_scope
)
select case_key as encounter_key, case_type, department, admit_date, discharge_date, los_days, cost_days, visits,
       in_drg_scope, drg, drg_relative_weight, mdc,
       cost_full, cost_full - depreciation as cost_inek, depreciation, individual_cost,
       cost_direct, cost_step_down, cost_reciprocal, cost_tdabc,
       case when in_drg_scope then per_diem.rate * cost_days end as cost_per_diem
from k cross join per_diem
