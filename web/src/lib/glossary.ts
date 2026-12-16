// Plain-language names for systems and HL7 v2 segments (HL7 v2.5.1 chapter definitions).

export const SYSTEM_SHORT: Record<string, string> = {
  pas: "Admissions (PAS)", epr: "Patient record", cpoe: "Order entry", lis: "Laboratory", ris: "Radiology",
  pharmacy: "Pharmacy", theatre: "Theatre", nursing: "Nursing", materials: "Materials", coding: "Coding",
  insurer: "Insurer", platform: "Data platform", engine: "Integration engine", referrer: "Referrer portal",
  hr: "HR and payroll", erp: "Finance (ERP)", facilities: "Facilities",
};

export const HL7_SEGMENTS: Record<string, string> = {
  MSH: "Message header: sender, receiver, time, message type, control id, version",
  EVN: "Event type: what happened and when it was recorded",
  PID: "Patient identification: record number, name (here SYNTHETIC), birth date, sex, region",
  PV1: "Patient visit: class, location, department, visit number, admit and discharge time",
  IN1: "Insurance: plan, insurer, insurance number",
  ORC: "Common order: order number, status, time, ordering unit",
  TQ1: "Timing and quantity: priority (stat or routine)",
  OBR: "Observation request: what was ordered, specimen times, result status",
  OBX: "Observation result: one value, its unit, reference range and flag",
  SPM: "Specimen: type and collection time",
  RXD: "Pharmacy dispense: drug, time, quantity, dispense id, location",
  RXR: "Route of administration",
  FT1: "Financial transaction: the service charged, quantity, cost centre",
  TXA: "Transcription document header: document type, status, author time",
  SCH: "Scheduling activity: appointment id, time, duration",
  AIL: "Location resource of an appointment",
  NTE: "Notes and comments",
  MSA: "Message acknowledgement",
  ERR: "Error",
};
