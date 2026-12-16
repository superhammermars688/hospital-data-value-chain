// Display names for codes that appear in the exported data.

export const DEFECTS: Record<string, { label: string; plain: string; system: string; category: string }> = {
  pas_duplicate_patient: { label: "Patient registered twice under two record numbers", plain: "Patient registered twice", system: "Admissions", category: "plausibility" },
  pas_late_discharge_entry: { label: "Discharge entered late, entry time stored as discharge time", plain: "Discharge typed in late", system: "Admissions", category: "plausibility" },
  pas_missing_discharge_time: { label: "Discharge date without a time", plain: "Discharge without a time", system: "Admissions", category: "completeness" },
  lis_unlinked_patient: { label: "Laboratory patient without a record number", plain: "Laboratory patient without a number", system: "Laboratory", category: "conformance" },
  lis_unit_error: { label: "Glucose in mg/dL labelled mmol/L", plain: "Blood sugar in the wrong unit", system: "Laboratory", category: "plausibility" },
  lis_duplicate_result: { label: "Result transmitted twice", plain: "Laboratory result sent twice", system: "Laboratory", category: "plausibility" },
  epr_missing_principal_dx: { label: "No principal diagnosis marked", plain: "Main diagnosis not marked", system: "Patient record", category: "completeness" },
  theatre_missing_incision: { label: "Incision time not documented", plain: "Start of an operation not noted", system: "Theatre", category: "completeness" },
  pharmacy_retired_ward_code: { label: "Retired ward station code", plain: "Old ward code still in use", system: "Pharmacy", category: "conformance" },
  hr_wrong_cost_centre: { label: "Hours booked to the wrong cost centre", plain: "Hours booked to the wrong department", system: "HR and payroll", category: "plausibility" },
};

// Category: the Kahn et al. (2016) category of the data-quality check that finds the defect (Q01 to Q11).

// The defect log of L2 names a defect by type; the configured rates (config/simulation.yaml)
// by system and type. This maps the first to the second (src/hdvc/sources/*.py).
export const DEFECT_TYPE_KEY: Record<string, string> = {
  duplicate_patient: "pas_duplicate_patient", late_discharge_entry: "pas_late_discharge_entry",
  missing_discharge_time: "pas_missing_discharge_time", unlinked_patient: "lis_unlinked_patient",
  unit_error: "lis_unit_error", duplicate_result: "lis_duplicate_result", missing_principal_dx: "epr_missing_principal_dx",
  missing_incision_time: "theatre_missing_incision", retired_station_code: "pharmacy_retired_ward_code",
  wrong_cost_centre: "hr_wrong_cost_centre",
};

export const DEPARTMENTS: Record<string, string> = {
  INT: "Internal Medicine", CAR: "Cardiology", GAS: "Gastroenterology", NEU: "Neurology", GER: "Geriatrics",
  SUR: "General Surgery", ORT: "Orthopaedics and Trauma", URO: "Urology", OBG: "Obstetrics and Gynaecology",
  PAE: "Paediatrics", ED: "Emergency department", ALL: "Hospital",
};

export const SPECIALTIES: Record<string, string> = {
  OBG: "Obstetrics and gynaecology", ORT: "Orthopaedics", SUR: "General surgery", URO: "Urology",
};
