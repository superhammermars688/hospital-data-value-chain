-- Drugs issued to ward stock (not patient-specific), by ward and day.
select issue_id, issue_date, unit, cost_centre, drug_code, value_eur from {{ ref('ward_stock_issue') }}
