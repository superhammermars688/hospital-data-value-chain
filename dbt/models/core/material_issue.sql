-- Material issues to units, patients and theatre cases, valued at item-master price.
with m as (select * from {{ ref('stg_file__material_issue') }}
           qualify row_number() over (partition by issue_id order by file_name desc) = 1)
select {{ pseudo('issue', 'm.issue_id') }} as issue_key, m.issue_date, m.unit, u.cost_centre,
       m.item_code, i.category, m.quantity, i.unit_price, round(m.quantity * i.unit_price, 2) as value_eur,
       m.issue_type, ex.encounter_key,
       case when m.or_case_id is not null then {{ pseudo('or-case', 'm.or_case_id') }} end as or_case_key
from m
left join {{ ref('stg_ref__unit') }} u on u.unit = m.unit
left join {{ ref('stg_db__item') }} i using (item_code)
left join {{ ref('encounter_xref') }} ex using (visit_no)
