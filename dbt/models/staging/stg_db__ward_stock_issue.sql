-- Ward stock (floor stock) issued by the pharmacy to a station, valued in EUR.
select issue_id, cast(issue_date as date) as issue_date, station, drug_code, value_eur
from {{ source('raw', 'db_pharmacy_ward_stock_issues') }}
