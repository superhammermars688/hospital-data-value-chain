-- Every step keeps the ledger total: step 1 (personnel and energy moves), the allocation
-- of the indirect cost centres by each method, and the case costs.
{{ config(tags=['costing']) }}
with ledger as (select sum(amount) as total from {{ ref('cost_ledger') }}),
checks as (
    select 'step 1' as step, (select sum(amount) from {{ ref('cost_centre_primary') }}) as total
    union all
    select 'allocation ' || a.method,
           (select sum(amount) from {{ ref('cost_centre_primary') }} p
            where p.cost_centre_kind not in ('med_infra', 'nonmed_infra')) + sum(a.amount)
    from {{ ref('cost_allocation') }} a group by a.method
    union all
    select 'case costs', (select sum(amount) from {{ ref('cost_case') }})
)
select c.step, c.total, l.total as ledger from checks c cross join ledger l where abs(c.total - l.total) > 0.005
