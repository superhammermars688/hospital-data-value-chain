-- Cost centres of the finance system with their cost-centre group (InEK-style grouping of
-- direct cost centres), beds and floor area. Kept as a slowly changing dimension (type 2):
-- valid_from from the ERP master data, valid_to open while the version is current.
select c.cost_centre, c.name as cost_centre_name, c.kind as cost_centre_kind, c.department, c.units,
       c.cost_centre_group, c.beds, c.area_m2, c.zones,
       m.valid_from, cast(null as date) as valid_to, true as is_current
from {{ ref('cost_centre') }} c
left join {{ ref('stg_db__cost_centre') }} m using (cost_centre)
