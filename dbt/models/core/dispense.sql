-- Patient-specific dispenses from the pharmacy, valued at catalogue price. The station
-- code is mapped to its unit through the pharmacy's station table, retired codes included.
with d as (select * from {{ ref('stg_hl7__dispense') }}
           qualify row_number() over (partition by dispense_id order by sent_utc desc) = 1)
select {{ pseudo('dispense', 'd.dispense_id') }} as dispense_key, ex.encounter_key, px.patient_key,
       d.station, s.unit, u.cost_centre, not coalesce(s.active, true) as station_retired,
       d.drug_code, dr.inn, d.quantity, d.dose_unit, d.route, d.dispensed_utc,
       {{ local_date('d.dispensed_utc') }} as dispense_date,
       dr.unit_price, round(d.quantity * dr.unit_price, 2) as cost_eur
from d
left join {{ ref('stg_db__station') }} s using (station)
left join {{ ref('stg_ref__unit') }} u on u.unit = s.unit
left join {{ ref('stg_db__drug') }} dr using (drug_code)
left join {{ ref('encounter_xref') }} ex using (visit_no)
left join {{ ref('patient_xref') }} px using (mrn)
