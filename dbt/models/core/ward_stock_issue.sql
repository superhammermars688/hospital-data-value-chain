-- Ward (floor) stock issued by the pharmacy to a station, mapped to unit and cost centre.
select w.issue_id, w.issue_date, w.station, s.unit, u.cost_centre, w.drug_code, w.value_eur
from {{ ref('stg_db__ward_stock_issue') }} w
left join {{ ref('stg_db__station') }} s using (station)
left join {{ ref('stg_ref__unit') }} u on u.unit = s.unit
