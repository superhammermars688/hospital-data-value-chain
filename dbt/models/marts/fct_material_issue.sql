-- Materials issued to cost centres; patient-related issues carry the encounter.
select issue_key, issue_date, unit, cost_centre, item_code, category, quantity, unit_price, value_eur, issue_type,
       encounter_key, or_case_key
from {{ ref('material_issue') }}
