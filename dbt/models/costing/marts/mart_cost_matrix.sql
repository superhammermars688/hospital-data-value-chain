-- InEK cost matrix of the DRG cases: cost-centre groups (Anlage 6) x cost-type groups
-- (Anlage 4.1), total and per case. Depreciation (dep) is outside the InEK scope.
with n as (select count(*) as cases from {{ ref('fct_case_cost') }} where in_drg_scope)
select m.cost_centre_group, m.cost_type_group, m.cost_type_group <> 'dep' as in_inek_scope,
       round({{ dsum("m.amount") }}, 2) as amount, round({{ dsum("m.amount") }} / any_value(n.cases), 2) as per_case
from {{ ref('fct_case_cost_matrix') }} m cross join n
group by all
