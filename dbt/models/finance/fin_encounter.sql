-- Finance view of encounters: case, DRG, claim and resource use, without diagnoses or
-- age detail (role-based minimisation; GDPR Art. 5(1)(c) and 25).
select encounter_key, encounter_class, admission_type, department, admit_date, discharge_date, los_days,
       drg, drg_relative_weight, mdc, is_coded, lab_tests, imaging_exams, or_cases, or_room_minutes, nursing_minutes,
       drug_cost_eur, material_cost_eur, implant_cost_eur, claim_amount, claim_status, paid_amount,
       discharged_in_analysis_period
from {{ ref('fct_encounter') }}
