-- Documented use that can be costed to the visit directly (Einzelkosten, InEK Kap.
-- 6.2.1): drugs dispensed to a named patient, implants and procedure sets issued to a
-- named case, valued at the documented price, in the costing year. Whether a drug
-- counts as an individual cost depends on its cost per case (threshold in
-- config/costing.yaml); the costing model applies it.
select encounter_key, cost_centre, '6600' as account, 'drug' as kind, drug_code as item, {{ dsum('cost_eur') }} as amount
from {{ ref('fct_dispense') }}
where dispense_date >= date '{{ var("analysis_start") }}' and dispense_date < date '{{ var("analysis_end") }}'
group by all
union all
select encounter_key, cost_centre, case category when 'implant' then '6610' else '6630' end,
       case category when 'implant' then 'implant' else 'set' end, item_code, {{ dsum('value_eur') }}
from {{ ref('fct_material_issue') }}
where issue_type = 'patient' and category in ('implant', 'procedure_set')
  and issue_date >= date '{{ var("analysis_start") }}' and issue_date < date '{{ var("analysis_end") }}'
group by all
