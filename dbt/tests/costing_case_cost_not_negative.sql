-- No case carries a negative cost (a pool emptied below zero by individual costs would show here).
{{ config(tags=['costing']) }}
select encounter_key, cost_full from {{ ref('fct_case_cost') }} where cost_full < -0.005
