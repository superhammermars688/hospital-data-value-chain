-- The latest coding of each case (clinical coding file), with the grouped DRG.
with c as (select * from {{ ref('stg_file__coded_case') }}),
n as (select visit_no, count(*) as n_codings from c group by visit_no)
select ex.encounter_key, c.coded_utc, c.principal_dx, string_split(c.secondary_dx, ';') as secondary_dx,
       string_split(c.procedures, ';') as procedures, c.icu_hours, c.los_days, c.age_years,
       c.drg, cast(c.mdc as integer) as mdc, c.severity_level, c.relative_weight, n.n_codings
from c join n using (visit_no)
join {{ ref('encounter_xref') }} ex using (visit_no)
qualify row_number() over (partition by c.visit_no order by c.coded_utc desc, c.file_name desc) = 1
