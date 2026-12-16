-- S5: for every method, ledger = cases + unused capacity + not attributable, to the cent.
{{ config(tags=['costing']) }}
select * from {{ ref('mart_cost_reconciliation') }} where line_no = 8 and amount <> 0
