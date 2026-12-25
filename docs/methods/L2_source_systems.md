# L2 Source systems: the mini-HIS

**In one paragraph.** A hospital does not have one database. It has a dozen systems, bought at different times from different vendors, each with its own identifiers, code lists, clocks and habits. Layer L2 emulates thirteen of them. Each emulator reads the simulated truth (L1) and writes only what that system would really record, when it would record it, in its own format, including the errors that real systems contain. The output is the raw material for integration (L3) and the data platform (L4). Every planted error is logged, so later layers can be scored on how many they find.

Code: `src/hdvc/sources/`, one module per system. Output: `data/<scale>/sources/<system>/<table>.parquet` and `sources/systems.json` (a catalogue of systems, tables and record counts).

---

## 1. Design principles

1. **Systems see events, not the truth.** A system stores what its users enter or its devices send: the PAS knows a discharge when a clerk enters it, not when the patient left. The emulators never pass truth identifiers (`person_id`, `encounter_id`) to their output; a test checks this.
2. **Own identifiers.** Each system numbers its records sequentially in its own series (`docs/decisions.md`, D-010). The medical record number (MRN) carries a Luhn check digit. Systems link to each other only where a real interface would carry the link: the CPOE order number appears in the laboratory and radiology records (HL7 v2 `ORC-2`, placer order number), the visit number appears in most clinical systems, the MRN in some.
3. **Own codes.** The same ward is `W1A` in the PAS, `STN-1A` (or a retired `ST-101`) in the pharmacy, and `4011` in HR and the ERP. Mapping these is a core job of integration and master-data management.
4. **Own clocks.** Local time without offset in most systems; UTC in the laboratory (as analysers and laboratory middleware often use); ISO 8601 strings with the UTC offset in radiology; dates only in pharmacy, materials and coding; months in HR, finance and facilities. The simulation clock ignores summer time (L1); a source clock does not, so a simulated time in the hour skipped at the start of summer time is recorded as 03:00:00, the instant the UTC clocks give it (D-035).
5. **One extract.** All systems are extracted on the same day, 14 days after the end of the analysis year. Records that would exist only later (a letter not yet signed, a claim not yet sent) are not in the extract.
6. **Known errors.** Each planted defect is drawn at a configured rate, applied to the record and logged in `truth/defects.parquet` with the record key, the true reference and a description.

## 2. The thirteen systems

| System | Tables (records, full scale) | Identifiers | Clock | Real-world product type |
|---|---|---|---|---|
| **Patient administration (PAS / ADT)** | patients (137,929), visits (244,281), adt_events (318,630), waiting_list (10,285), appointments (165,691) | MRN `SGH` + 7 digits + Luhn digit; visit `E25…`; ADT event types A01 admit, A02 transfer, A03 discharge, A04 register | local | Core module of the HIS or EPR suite |
| **Electronic patient record (EPR)** | diagnoses (259,343), triage (48,555), discharge_letters (29,889), procedures (4,468) | visit number; letter `DL…` | local | EPR suite |
| **Order entry (CPOE)** | orders (232,895): laboratory and imaging, routine or STAT | placer order `ORD…` | local | EPR suite |
| **Laboratory (LIS)** | lab_patients (73,257), specimens (166,607), results (803,526) | own patient `LP…`; specimen `S25…`; result `R…`; LOINC codes; UCUM units | UTC | Stand-alone LIS |
| **Radiology (RIS / PACS)** | exams (74,930) | accession `ACC…`; DICOM study instance UID `2.25.<integer>`; DICOM modality | ISO 8601 with offset | RIS and PACS |
| **Pharmacy** | drug_catalogue (50), dispensing (472,265), ward_stock_issues (888), stations (27) | station `STN-…`; drug `SYN-D…` with INN | dates | Pharmacy system |
| **Operating theatre** | or_cases (13,384): OR, endoscopy and catheter laboratory | case `OR-2025-…`; urgency EL, E, DC; team by employee number | local | OR management module |
| **Nursing** | acuity (142,433): daily care level 1–4, ICU workload score | visit number, ward | local (end of late shift) | Nursing documentation |
| **Materials (SPD)** | item_master (50), issues (49,733), implants (2,618) | item `SYN-M…`; implant lot and serial number | dates | Supply-chain system |
| **Coding and billing** | coded_cases (29,707), claims (29,555) | visit number; claim `CL…`; SynDRG code and relative weight | dates (working days) | Coding and billing module |
| **HR, payroll, rostering** | employees (1,326), payroll (18,564), roster_hours (25,228) | employee `EMP…`; role code; numeric cost centre | months | HR and rostering systems |
| **Finance (ERP)** | gl_entries (2,789), cost_centres (32), accounts (30), fixed_assets (47), ap_invoices (70), budget (2,248), budget_activity (2,328) | document `GL…`; numeric cost centre; supplier `SUP-…` | posting dates | ERP |
| **Facilities and energy** | areas (32), meter_readings (56) | building zone `Z1`–`Z4` | months | Facility management |

## 3. How each system behaves

**PAS.** Registers a person once (or, by mistake, twice), opens a visit for every contact, and records admit, transfer and discharge events with the time they were *entered*, which may differ from the time they *happened*. Holds the elective waiting list with "to come in" dates and outpatient appointments with attendance status (attended or did not attend). Stores the full synthetic date of birth, as real systems do.

**EPR.** Holds diagnoses as documented by clinicians (principal and secondary), ED triage with Manchester-style colours, discharge letters and procedures done outside the theatre suites (births, day-care procedures, thrombolysis). Letters are created around discharge and signed by a physician in office hours (08:00 to 18:00 on working days), a median of about three days later. The letter text is a fixed template filled with coded facts; there is no free text.

**CPOE.** Issues the placer order number for every laboratory and imaging order. The laboratory and radiology systems echo it back, which is how results are joined to orders.

**LIS.** A stand-alone system with its own patient register. Normally the PAS MRN arrives with the electronic order; requests that arrive on paper are registered by hand under a new laboratory patient without the MRN. Each request (`request_no`) has one specimen per container and draw: the second troponin of a serial test, drawn three hours later, and a second blood-culture set are specimens of their own (D-028). Results carry a flag (normal, high, low, abnormal), a reference range and a final status. Blood cultures report after days of incubation, other tests within the turnaround time.

**RIS / PACS.** Records each exam with room, priority, contrast use, start and end, and the time the report was signed. ED images are reported at any hour (night teleradiology); inpatient reports are signed between 07:00 and 22:00; outpatient reports on working days between 08:00 and 18:00. No images are produced.

**Pharmacy.** Records patient-specific unit-dose dispensing per day and ward-stock issues by value per week. The pharmacy uses its own station codes; when the wards were renumbered, the old codes were retired but some records still carry them. The station table lists both, with the replacement.

**Theatre.** Records the standard time stamps of every case (patient in room, incision or start, closure or end, patient out of room), the suite and room, urgency, anaesthesia type and the team (surgeon, anaesthetist, scrub nurse) by employee number. These are the inputs to theatre utilisation and to activity-based costing.

**Nursing.** Records a care-dependency level per patient and day, in the spirit of patient classification systems used for nurse staffing, and a workload score in intensive care. It is documented at the end of the late shift.

**Materials (SPD).** Holds the item master and issues stock to cost centres. Ward and service stock is topped up on Mondays, Wednesdays and Fridays, so issues follow consumption with a delay and in whole units; procedure sets and implants are issued per patient, implants with lot and serial number.

**Coding and billing.** Coders work from what the other systems hold, not from the truth: diagnoses from the EPR, procedures from the theatre system and the EPR, ICU hours and length of stay from the PAS, age from the PAS date of birth. They group each case with the SynDRG grouper and bill the insurer at relative weight × base rate. Coding happens 2 to 20 days after discharge and claims 1 to 5 days later, on working days. Upstream errors reach the bill: a coder repairs a missing principal diagnosis in 70% of cases; otherwise the case falls into the error group and the claim is rejected.

**HR.** Holds employees (no names), monthly payroll by employee and cost centre, and hours worked by cost centre from the rostering system. HR uses the numeric finance cost-centre codes. Department physicians are paid from their department's first ward but roster their hours where they work (D-012).

**ERP.** Posts the general ledger monthly by account and numeric cost centre: payroll, material and pharmacy issues from the feeder systems, invoices for services and energy, depreciation from the asset register, and insurance premiums quarterly in advance, as they are invoiced. Personnel cost in the ledger equals HR payroll exactly; a test checks this.

**Facilities.** Holds the room book (floor area per cost centre and building zone) and monthly meter readings per zone. Energy is metered per zone, not per cost centre, so costing has to allocate it, typically by floor area.

## 4. Planted defects

The defects follow the data-quality categories of Kahn et al. (2016): *conformance* (values in the wrong format or code), *completeness* (values missing) and *plausibility* (values that are present and well-formed but wrong).

| Defect | System, table | Category | What happens | Rate | Count (full) |
|---|---|---|---|---:|---:|
| Duplicate patient | PAS, patients | plausibility | A returning patient is registered again under a new MRN: an exact copy, or with the insurance number missing, the birth date one day off, or day and month swapped | 1.2% | 1,311 |
| Late discharge entry | PAS, visits | plausibility | The discharge is entered 1 to 72 hours late, and the entry time is stored as the discharge time | 2.0% | 615 |
| Missing discharge time | PAS, visits | completeness | Discharge date without a time of day | 0.3% | 92 |
| Unlinked laboratory patient | LIS, lab_patients | conformance | A paper request is registered without the MRN | 3.0% | 4,701 |
| Unit error | LIS, results | plausibility | Glucose reported in mg/dL but labelled mmol/L | 0.4% of glucose | 98 |
| Duplicate result | LIS, results | plausibility | A result is transmitted twice | 0.2% | 1,695 |
| Missing principal diagnosis | EPR, diagnoses | completeness | No diagnosis of a stay is marked as principal | 1.0% | 201 |
| Missing incision time | Theatre, or_cases | completeness | Incision time not documented | 1.0% | 138 |
| Retired station code | Pharmacy, dispensing | conformance | A dispensing record on a ward carries a station code retired at renumbering | 0.5% of ward dispensing | 2,015 |
| Wrong cost centre | HR, roster_hours | plausibility | Hours booked to the wrong cost centre | 1.0% | 230 |

The validation report compares the achieved rate of each defect with its configured rate; all match within sampling error.

## 5. What the later layers must solve

| Problem | Example in the data | Layer |
|---|---|---|
| Patient identity | LIS patients without MRN; duplicate PAS patients | L4 (patient index by record linkage, Fellegi & Sunter, 1969) |
| Code mapping | `W1A` / `STN-1A` / `ST-101` / `4011` | L4 master data |
| Time zones | naive local, UTC, ISO strings with offset; summer time | L4 |
| Late and missing data | late discharge entries; letters not yet signed at the extract | L3, L4 |
| Errors in values | unit errors, duplicate results | L4 data-quality checks |
| Cost on the wrong object | physician hours, wrong cost centre, energy by zone | L5 costing |

## 6. Verification

Automated tests (`tests/test_sources.py`, `tests/test_syndrg.py`) check that:
- no source table carries a truth identifier;
- every MRN has a valid check digit;
- each system's clock follows its convention (UTC, offset strings, naive local time);
- every logged defect points to a record that exists and shows the defect;
- ERP personnel cost equals HR payroll;
- rejected claims are exactly the ungroupable cases, and every other claim has a positive amount;
- discharge letters are signed in office hours and coding and claims fall on working days.

## 7. Limitations

- Systems are emulated as tables in an extract, not as running applications with interfaces; message traffic between them is built in L3.
- Arrivals stop at the end of the analysis year; during the 14-day extract lag, stays only finish, so the hospital empties. Analyses should use the analysis year.
- Each defect type is independent; real errors cluster (by shift, user or interface outage).
- No free text beyond templates, no images, no device data.

## References

- Benson, T., & Grieve, G. (2021). *Principles of Health Interoperability: FHIR, HL7 and SNOMED CT* (4th ed.). Springer. https://doi.org/10.1007/978-3-030-56883-2
- Fellegi, I. P., & Sunter, A. B. (1969). A theory for record linkage. *Journal of the American Statistical Association*, 64(328), 1183–1210. https://doi.org/10.1080/01621459.1969.10501049
- HL7 International. *HL7 Version 2.5.1 Messaging Standard*: chapter 3 (patient administration) and chapter 4 (orders, `ORC-2` placer order number).
- Kahn, M. G., Callahan, T. J., Barnard, J., Bauck, A. E., Brown, J., Davidson, B. N., et al. (2016). A harmonized data quality assessment terminology and framework for the secondary use of electronic health record data. *eGEMs*, 4(1), 1244. https://doi.org/10.13063/2327-9214.1244
- Luhn, H. P. (1960). *Computer for verifying numbers*. US Patent 2,950,048.
- NEMA. *DICOM PS3.3: Information Object Definitions* (modality defined terms) and *PS3.5: Data Structures and Encoding*, Annex B (UIDs). https://www.dicomstandard.org
- Regenstrief Institute. *LOINC* and *The Unified Code for Units of Measure (UCUM)*. https://loinc.org; https://ucum.org
