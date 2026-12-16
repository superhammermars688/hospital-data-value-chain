-- Cost matrix of every DRG case (InEK Anlage 5): cost per cost-centre group and
-- cost-type group, with the case's emergency-department visit folded in. For drilling
-- into one case; mart_cost_matrix holds the totals.
select coalesce(l.encounter_key, x.encounter_key) as encounter_key, c.cost_centre_group, x.cost_type_group,
       {{ dsum("x.amount") }} as amount
from {{ ref('cost_case') }} x
join {{ ref('dim_cost_centre') }} c on c.cost_centre = x.cost_centre and c.is_current
left join {{ ref('fct_encounter') }} l on l.ed_encounter_key = x.encounter_key
where coalesce(l.encounter_key, x.encounter_key) in (select encounter_key from {{ ref('fct_case_cost') }} where in_drg_scope)
group by all
