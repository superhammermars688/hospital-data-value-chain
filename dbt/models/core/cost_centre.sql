-- Cost centres of the ledger with the clinical units mapped to them, beds, floor area and
-- the cost-centre group (InEK-style) used for costing.
with unit as (
    select cost_centre, string_agg(unit, ',' order by unit) as units, any_value(department) as department,
           sum(beds) as beds, any_value(cost_centre_group) as cost_centre_group, any_value(kind) as unit_kind
    from {{ ref('stg_ref__unit') }} group by cost_centre
),
area as (select cost_centre, sum(area_m2) as area_m2, string_agg(distinct zone, ',' order by zone) as zones
         from {{ ref('stg_db__area') }} group by cost_centre)
select c.cost_centre, c.name, c.kind, unit.units, unit.department, unit.beds, unit.cost_centre_group,
       area.area_m2, area.zones
from {{ ref('stg_db__cost_centre') }} c
left join unit using (cost_centre)
left join area using (cost_centre)
