-- Flows of the indirect cost allocation by method: what each indirect cost centre
-- passes to each final cost centre (InEK Kap. 5.2.1), by cost-type group on arrival.
select a.method, a.step_order, a.sender, s.units as sender_code, s.cost_centre_name as sender_name,
       a.receiver, r.units as receiver_code, r.cost_centre_name as receiver_name, a.cost_type_group,
       round({{ dsum("a.amount") }}, 2) as amount
from {{ ref('cost_allocation') }} a
join {{ ref('dim_cost_centre') }} s on s.cost_centre = a.sender and s.is_current
join {{ ref('dim_cost_centre') }} r on r.cost_centre = a.receiver and r.is_current
group by all
