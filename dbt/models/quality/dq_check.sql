-- Catalogue of the data-quality checks, classified by the harmonized framework of Kahn
-- et al. (2016): conformance (value, relational, computational), completeness and
-- plausibility (uniqueness, atemporal, temporal). Each check states the rule; none uses
-- knowledge of how the defects were planted beyond what a data steward could see.
select * from (values
    ('Q01', 'plausibility', 'uniqueness', 'patient', 'Two medical record numbers belong to one person (patient index: auto-linked or clerical review)'),
    ('Q02', 'plausibility', 'temporal', 'encounter', 'Discharge event time equals the time it was entered (EVN-6 = EVN-2) for a bed stay: the discharge was entered late and its time is not the real one'),
    ('Q03', 'completeness', 'completeness', 'encounter', 'Discharge recorded without a time of day (visit record or PV1-45 holds a date only)'),
    ('Q04', 'conformance', 'relational', 'lab result', 'Laboratory patient without a medical record number (PID-3 carries only the LIS number)'),
    ('Q05', 'plausibility', 'atemporal', 'lab result', 'Glucose above the plausible maximum for mmol/L: value in mg/dL labelled mmol/L'),
    ('Q06', 'plausibility', 'uniqueness', 'lab result', 'Same test on the same specimen reported more than once'),
    ('Q07', 'completeness', 'completeness', 'encounter', 'Finished inpatient stay with diagnoses but no principal (discharge) diagnosis'),
    ('Q08', 'completeness', 'completeness', 'theatre case', 'Theatre, endoscopy or catheter-laboratory case without an incision or procedure start time'),
    ('Q09', 'conformance', 'value', 'dispense', 'Pharmacy dispense to a station code that is retired in the station table'),
    ('Q10', 'plausibility', 'atemporal', 'roster', 'Hours booked to a cost centre that is neither the home cost centre nor one the employee usually works in'),
    ('Q11', 'plausibility', 'uniqueness', 'roster', 'Two roster lines for the same employee, month and cost centre'),
    ('Q12', 'conformance', 'value', 'lab result / charge', 'Code not in the catalogue of its code system (LOINC tests, imaging exams, procedures, services)'),
    ('Q13', 'conformance', 'relational', 'clinical event', 'Record refers to a visit number the patient administration never sent'),
    ('Q14', 'plausibility', 'temporal', 'clinical event', 'Times within one record out of order (admission after discharge, result before collection, incision before entering theatre, ...)'),
    ('Q15', 'conformance', 'computational', 'ledger', 'Personnel cost in the ledger differs from payroll for a cost centre and month by more than 0.5%'),
    ('Q16', 'completeness', 'completeness', 'roster', 'Employee paid in a month without rostered hours, or rostered without pay'),
    ('Q17', 'completeness', 'completeness', 'encounter', 'Inpatient stay or day case discharged more than 30 days before the extract and not yet coded'),
    ('Q18', 'completeness', 'completeness', 'batch file', 'Batch file missing for a period, or failing its SHA-256 check')
) as t(check_id, kahn_category, kahn_subcategory, entity, rule)
