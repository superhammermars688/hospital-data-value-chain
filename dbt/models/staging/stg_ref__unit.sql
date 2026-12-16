-- Clinical units and service units with their finance cost centre (the controlling
-- department's mapping between the codes of the clinical systems and of the ledger).
select code as unit, finance_code as cost_centre, name, kind, department, cast(beds as integer) as beds,
       bed_class, inek_group as cost_centre_group
from {{ source('raw', 'ref_cost_centres') }}
