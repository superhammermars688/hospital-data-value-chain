-- Clinical departments (fictional), with their wards and beds, and the emergency
-- department, which is the department of emergency visits.
select d.department, d.name as department_name,
       count(u.unit) filter (where u.kind = 'ward') as wards,
       coalesce(sum(u.beds) filter (where u.kind = 'ward'), 0) as ward_beds
from {{ ref('stg_ref__department') }} d
left join {{ ref('stg_ref__unit') }} u using (department)
group by all
union all
select unit, name, 0, 0 from {{ ref('stg_ref__unit') }} where unit = 'ED'
