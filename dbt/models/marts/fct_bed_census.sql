-- Bed census per ward or intensive care unit and day: patients present at the midnight
-- that ends the day, admissions to and departures from the unit during the day, occupied
-- bed-hours and the beds set up. Bed occupancy = midnight census / beds (the usual
-- definition; OECD Health Statistics) or occupied hours / (beds x 24).
with units as (select unit, cost_centre, beds from {{ ref('stg_ref__unit') }} where kind in ('ward', 'icu')),
days as (select date from {{ ref('dim_date') }}),
grid as (select u.*, d.date, cast(d.date as timestamp) as day_start, cast(d.date + 1 as timestamp) as day_end
         from units u cross join days d),
s as (
    select unit, {{ utc_to_local('start_utc') }} as s_local,
           coalesce({{ utc_to_local('end_utc') }}, cast({{ utc_to_local(extract_utc()) }} as timestamp)) as e_local
    from {{ ref('ward_stay') }}
)
select g.unit, g.cost_centre, g.date, g.beds,
       count(*) filter (where s.s_local < g.day_end and s.e_local >= g.day_end) as midnight_census,
       count(*) filter (where s.s_local >= g.day_start and s.s_local < g.day_end) as arrivals,
       count(*) filter (where s.e_local >= g.day_start and s.e_local < g.day_end) as departures,
       round(coalesce(sum(datediff('second', greatest(s.s_local, g.day_start), least(s.e_local, g.day_end)))
             filter (where s.s_local < g.day_end and s.e_local > g.day_start), 0) / 3600.0, 2) as occupied_hours,
       round(count(*) filter (where s.s_local < g.day_end and s.e_local >= g.day_end) / g.beds, 4) as occupancy_midnight,
       round(coalesce(sum(datediff('second', greatest(s.s_local, g.day_start), least(s.e_local, g.day_end)))
             filter (where s.s_local < g.day_end and s.e_local > g.day_start), 0) / 3600.0 / (g.beds * 24), 4) as occupancy_hours
from grid g
left join s on s.unit = g.unit and s.s_local < g.day_end and s.e_local >= g.day_start
group by g.unit, g.cost_centre, g.date, g.beds
