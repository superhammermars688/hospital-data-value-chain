-- Success criterion S5: for every method, the ledger of the costing year equals the
-- cost of the cases plus unused capacity plus cost not attributable to a visit, to the
-- cent. Sums in exact decimal arithmetic.
{%- set methods = [('inek_direct', 'InEK, direct allocation'), ('inek_step_down', 'InEK, step-down allocation'),
                   ('inek_reciprocal', 'InEK, reciprocal allocation'), ('tdabc', 'Time-driven ABC')] %}
with ledger as (select sum(cast(amount as decimal(38, 9))) as amount from {{ ref('cost_ledger') }}),
visit as (
    select m.*, coalesce(e.encounter_class, 'not attributable') as visit_class,
           coalesce(i.encounter_class, e.encounter_class, 'not attributable') as case_type
    from {{ ref('cost_case_method') }} m
    left join {{ ref('fct_encounter') }} e using (encounter_key)
    left join {{ ref('fct_encounter') }} i on i.ed_encounter_key = m.encounter_key
),
unused as (select sum(cast(unused_cost as decimal(38, 9))) as amount from {{ ref('cost_capacity') }}),
lines as (
{%- for col, label in methods %}
    select '{{ col }}' as method, '{{ label }}' as method_label, 1 as line_no, 'Ledger of the costing year' as line,
           (select amount from ledger) as amount
    union all
    select '{{ col }}', '{{ label }}',
           case case_type when 'inpatient' then 2 when 'day case' then 3 when 'emergency' then 4
                          when 'outpatient' then 5 else 7 end,
           case case_type when 'inpatient' then 'Inpatient cases' when 'day case' then 'Day cases'
                          when 'emergency' then 'Emergency visits without admission'
                          when 'outpatient' then 'Outpatient clinic visits' else 'Not attributable to a visit' end,
           sum(cast({{ col }} as decimal(38, 9)))
    from visit group by all
    union all
    select '{{ col }}', '{{ label }}', 6, 'Unused capacity',
           {{ "(select amount from unused)" if col == 'tdabc' else "cast(0 as decimal(38, 9))" }}
    {{ "union all" if not loop.last }}
{%- endfor %}
)
select method, method_label, line_no, line, round(amount, 2)::decimal(18, 2) as amount from lines
union all
select method, any_value(method_label), 8, 'Difference (ledger - cases - unused - not attributable)',
       round(sum(case when line_no = 1 then amount else -amount end), 2)::decimal(18, 2)
from lines group by method
