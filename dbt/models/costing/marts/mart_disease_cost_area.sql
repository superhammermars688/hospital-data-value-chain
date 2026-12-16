-- What one case of a disease group is made of: mean full cost per case by area of the
-- hospital. The areas fold the cost-centre groups of the InEK matrix (Anlage 6). An area
-- fewer cases used than the small-cell limit has no row (D-059); these are small amounts.
with area as (
    select * from (values
        ('01', 1, 'Ward'), ('04', 2, 'Theatre and anaesthesia'), ('05', 2, 'Theatre and anaesthesia'),
        ('02', 3, 'Intensive care'), ('07', 4, 'Heart catheter lab'), ('06', 5, 'Delivery suite'),
        ('08', 6, 'Diagnostics and therapy'), ('09', 6, 'Diagnostics and therapy'),
        ('10', 6, 'Diagnostics and therapy'), ('11', 6, 'Diagnostics and therapy'),
        ('12', 6, 'Diagnostics and therapy'), ('13', 7, 'Emergency department')
    ) as t(cost_centre_group, area_order, area)
),
s as (
    select d.base_drg, a.area_order, a.area, {{ dsum("x.amount") }} as amount,
           count(distinct x.encounter_key) filter (where x.amount > 0) as cases_in_area
    from {{ ref('fct_case_cost_matrix') }} x
    join {{ ref('fct_case_cost') }} f using (encounter_key)
    join {{ ref('dim_drg') }} d using (drg)
    left join area a using (cost_centre_group)
    group by all
)
select m.base_drg, m.disease, m.cost_rank, s.area_order, s.area, m.cases, s.cases_in_area,
       round(s.amount / m.cases, 2) as mean_cost_full, round(s.amount / m.cost_full, 6) as share_of_case
from s join {{ ref('mart_disease_cost') }} m using (base_drg)
where s.cases_in_area >= {{ var('small_cell') }}
order by m.cost_rank, s.area_order
