-- Key of the energy allocation (Anlage 9: consumption, then floor area): each zone
-- meter's monthly reading spread over the cost centres in the zone by floor area.
with area as (
    select cost_centre, zone, {{ dsum('area_m2') }} as area_m2 from {{ ref('stg_db__area') }} group by all
)
select m.month, a.cost_centre, a.zone,
       m.electricity_kwh * a.area_m2 / cast(sum(cast(a.area_m2 as decimal(38, 9))) over (partition by m.month, a.zone) as double)
           as electricity_kwh,
       m.heat_kwh * a.area_m2 / cast(sum(cast(a.area_m2 as decimal(38, 9))) over (partition by m.month, a.zone) as double)
           as heat_kwh
from {{ ref('fct_energy') }} m
join area a using (zone)
where m.month >= date '{{ var("analysis_start") }}' and m.month < date '{{ var("analysis_end") }}'
