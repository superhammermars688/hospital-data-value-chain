# Calibration register

This register lists every parameter of the Synthetic General Hospital (SGH) and says where its value comes from. It covers layers L1 (simulation), L2 (source systems), L3 (integration), L4 (data platform), L5 (full-cost system) and L6 (decision platform).

Every value carries one tag:

| Tag | Meaning |
|---|---|
| **C-xx** | Set or checked against a public source listed in Section 1. |
| **A** | Assumption. No single public source gives this value for a hospital like SGH. The value is chosen to be plausible and, where marked *tuned*, adjusted so that the hospital as a whole meets the calibration targets. |
| **D** | Design choice of the model (for example a planted effect or a defect rate). It is not meant to describe a real hospital. |

The calibration targets themselves are bands, not point values, in `config/calibration.yaml`. The validation report (`data/<scale>/reports/validation.md`) checks the simulated year against them.

A source marked ✓ was looked up and compared with the figure or definition quoted here, between 14 and 16 December 2026.

No value in this register comes from a real hospital, an employer or any non-public document.

---

## 1. Public sources

### C-01 Hospital size and activity mix

| | |
|---|---|
| Supports | Annual inpatient cases, day cases, emergency visits and outpatient visits of a hospital with about 350 beds. |
| Sources | ✓ Destatis, press release of September 2024 on hospital treatments in 2023: 17.2 million inpatient cases in Germany, mean stay 7.2 days. ✓ NHS Digital, *Hospital Admitted Patient Care Activity 2023-24*: 37.1% of finished consultant episodes in England were day cases, 62.9% ordinary admissions. |
| How the band was set | **A**, checked for internal consistency with Little's law (Little, 1961): discharges per year ≈ beds × occupancy × 365 / mean stay. With 334 ward beds, 80% occupancy and 5.7 days this gives about 17,100, so a band of 16,000 to 18,500 inpatient cases fits the other targets. Day cases, emergency and outpatient volumes are set in proportion. |

### C-02 Average length of stay

| | |
|---|---|
| Supports | Mean length of stay of inpatient discharges. |
| Sources | ✓ Eurostat, *In-patient average length of stay (days)*, dataset `hlth_co_inpst`. ✓ Eurostat Statistics Explained, *Hospital discharges and length of stay statistics*: in 2023 the mean in-patient stay ranged from 5.2 days (Bulgaria) to 9.4 days (Hungary) in most EU countries; the Netherlands reported 4.4 days. ✓ Destatis (as C-01): 7.2 days in Germany in 2023. |
| How the band was set | **A**: 5.0 to 7.5 days. National averages include psychiatric and long-stay care, which SGH, a general acute hospital, does not have. |

### C-03 Bed occupancy

| | |
|---|---|
| Supports | Occupancy of ward beds. |
| Sources | ✓ Eurostat, *Inpatient curative care bed occupancy rate*, dataset `hlth_co_bedoc`. ✓ OECD/European Commission, *Health at a Glance: Europe 2024*: EU average curative-care occupancy 66% in 2022, 74% on average over 2012–2019; 80% or more in Ireland and Portugal. ✓ Bagust, Place and Posnett (1999): a risk of bed shortages for emergency admissions is discernible above about 85% occupancy, and regular shortages can be expected from 90%. |
| How the band was set | **A**: 0.70 to 0.88. A busy general hospital sits above the national mean, which includes small and rural hospitals, and below the range where bed crises become frequent. |

### C-04 Emergency care

| | |
|---|---|
| Supports | Time in the emergency department (ED), the share of ED visits that are admitted, and the share of inpatients admitted as emergencies. |
| Sources | ✓ Nuffield Trust, *A&E waiting times* (2024), from NHS England data: median time in A&E in March 2024 was 2 h 55 min for all patients, 2 h 37 min for patients sent home and 5 h 7 min for admitted patients. ✓ NHS England, *A&E Attendances and Emergency Admissions* (monthly statistics), for the definition: time from arrival to departure. |
| How the bands were set | ED median stay: 2 to 5 hours (C-04). Admission rate (0.18 to 0.32) and emergency share of inpatients (0.55 to 0.80): **A**. Births are a separate admission type and do not count as emergencies (see `docs/decisions.md`, D-011). |

### C-05 Operating-room utilisation

| | |
|---|---|
| Supports | Use of elective operating sessions. |
| Sources | ✓ NHS England / Getting It Right First Time (GIRFT): target of 85% capped "touch-time" utilisation for elective theatre lists. ✓ UK Parliament, written answer of 9 March 2026: theatre utilisation across all specialties reached 81% in August 2025, up from 79% a year before; national target 85%. ✓ Zhang, Dunstan and Pandit (2024), *Anesthesiology and Perioperative Science*: conclude that capped utilisation and the 85% target are not suitable measures of theatre performance and have not been reached in a sustainable way. |
| How the band was set | **A**: 0.65 to 0.90. The SGH measure counts room time including turnover (cleaning and set-up) within session hours, so it is a little higher than touch-time measures. |

### C-06 Outcomes

| | |
|---|---|
| Supports | 30-day emergency readmission rate and in-hospital mortality. |
| Sources | ✓ NHS Outcomes Framework, indicator 3b, *Emergency readmissions within 30 days of discharge from hospital* (definition and method). ✓ Destatis, hospital discharge table: 441,557 patients died in hospital in Germany in 2023. Against 17.2 million cases (C-01) this is about 2.6%; the ratio is our own calculation from two Destatis figures. |
| How the bands were set | Readmission: 0.06 to 0.13, **A**, with the NHS definition (all causes, emergency readmissions only, same person, within 30 days of a live discharge). Mortality: 0.015 to 0.035; SGH has no palliative or long-stay geriatric unit, so it sits near or below the German ratio. |

### C-07 Seasonality

| | |
|---|---|
| Supports | Winter peak of emergency admissions. |
| Sources | None that gives a ratio for a single hospital. |
| How the band was set | **A**: winter (December to February) daily admissions 8% to 35% above summer (June to August). The peak comes from respiratory infections, so the season amplitude is set per diagnosis group (pneumonia 0.45, COPD 0.35, hip fracture lower). |

### C-08 Cost structure

| | |
|---|---|
| Supports | Share of personnel cost in total cost; cost per inpatient case. |
| Sources | ✓ Destatis, press release 194 of 16 April 2021, from the *Kostennachweis der Krankenhäuser*: in 2019 German hospitals cost EUR 115.1 billion, of which EUR 70.3 billion for personnel (61%, our own division), and the adjusted cost per inpatient case was EUR 5,088, after 4,823 the year before. ✓ KBV, quoting the same series: personnel cost was again about 61% of the total in 2022. |
| How the bands were set | Personnel share: 0.56 to 0.68, around the German figure. Cost per inpatient case: EUR 5,000 to 7,500, **A**; the German figure of 2019 lies near its lower end. The SGH figure removes the cost of outpatient clinics, the day care unit and ED visits that end without admission, so it is lower than a cost per case that divides all cost by inpatient cases. |

### C-09 Costing rules

| | |
|---|---|
| Supports | The structure of the full-cost system: cost-type and cost-centre groups, allocation keys, reference variables, simultaneity factors, the threshold for individual drug costs. |
| Sources | ✓ InEK, DKG, GKV-Spitzenverband, PKV (2016), *Kalkulation von Behandlungskosten*, Version 4.0 (checked 15 December 2026): Kap. 3.4 (pp. 17–18), Kap. 4.2 (pp. 32–36), Kap. 5.2.1 (pp. 92–94), Anlagen 2, 4.1, 5, 6, 8, 9 and 10 (pp. 239–264). ✓ Kaplan & Anderson (2004), practical capacity about 80% to 85% of theoretical capacity. |
| How values were set | The rules are applied as written; where the model's sources lack the data a rule needs, a stand-in is used and tagged **A** in the `config/costing.yaml` table below (D-041). |

### C-10 Clinical time standards

| | |
|---|---|
| Supports | The targets the process mining (D7) checks: time from arrival to surgery for a hip fracture, and time from arrival in the emergency department to admission. |
| Sources | ✓ NICE (2011, updated 2023), *Hip fracture: management*, clinical guideline CG124, recommendation 1.2.1: surgery on the day of, or the day after, admission (checked 15 December 2026). ✓ NHS England, *2021/22 National Tariff*, Annex DtC (best-practice tariffs), section 10.2, fragility hip fracture: time from arrival in the emergency department to the start of anaesthesia within 36 hours; the National Hip Fracture Database collects the data (checked 15 December 2026). ✓ NHS four-hour standard for emergency departments: at least 95% of patients admitted, transferred or discharged within four hours of arrival (Handbook to the NHS Constitution, quoted by Nuffield Trust, 2024). |
| How values were set | The targets are applied as written: 36 hours and 4 hours. The event log has the patient's entry into the theatre rather than the start of anaesthesia; in the model anaesthesia starts in the theatre after this entry, so the hip-fracture measure is slightly strict. They are reference points for the synthetic hospital, not claims about its compliance with a real standard. |

---

## 2. Parameters by configuration file

### `config/hospital.yaml`

| Parameter | Value | Tag | Note |
|---|---|---|---|
| Ward beds | 334 in 11 wards | A, C-01, C-03 | Sized so that the case volume and occupancy targets hold together. |
| Intensive-care beds | 16 | A | About 4.6% of all beds. ICU occupancy in the full run: 0.69. |
| Departments and cost centres | 10 departments, 32 cost centres | A | Generic specialty names; cost-centre groups follow the InEK calculation handbook (InEK, 2016). Codes are fictional. |
| Floor areas | 300 to 3,500 m² per cost centre | A | Used for energy, cleaning and building depreciation. |
| ED cubicles | 22 | A, tuned (C-04) | |
| Operating rooms | 7 (6 elective, 1 kept open for emergencies) | A, tuned (C-05) | See `docs/decisions.md`, D-008. |
| Elective session | 08:00 to 16:30 on working days | A | |
| Other scarce resources | 1 catheter lab, 2 endoscopy rooms, 4 delivery rooms, 20 day-care places; 2 CT, 1 MRI, 3 radiography, 4 ultrasound | A | |
| Staffing | 1,099 FTE in total, by cost centre and staff group | A, tuned (C-08) | Nurse staffing per ward set at roughly one FTE per bed, more in intensive care. |
| Department physicians | 7 to 30 FTE per department | A | Booked by time split, see `finance.yaml`. |

### `config/simulation.yaml`

| Parameter | Value | Tag | Note |
|---|---|---|---|
| Master seed | 2025 | D | Every module draws from its own named stream (see `docs/methods/L1_simulation.md`). |
| Analysis window | 1 January to 31 December 2025 | D | |
| Warm-up | 2 months (full), 1 month (demo) | D | Wards are full on 1 January, as in a real hospital. |
| Extract lag | 14 days after the window | D | Patients still in hospital at the extract have no discharge, as in a real extract. |
| ED hour and weekday profiles | 24 and 7 relative factors | A | Night low, late-morning high, Monday peak: the usual shape of ED arrivals. |
| Winter peak | day 15 of the year | A, C-07 | |
| Emergency trend | +2% per year | A | Planted for the forecasting layer (L6). |
| ED visits ending at home | 29,000 per year | A, tuned (C-01, C-04) | |
| Triage shares | levels 1 to 5: 1%, 10%, 38%, 39%, 12% (all); 4%, 30%, 50%, 15%, 1% (admitted) | A | Five-level triage as in the Manchester Triage System and the Emergency Severity Index. |
| ED process times | triage 6 min, treatment before admission decision 170 min (medians) | A, tuned (C-04) | |
| Left without being seen | 1.5% configured, 1.2% achieved | A | |
| Laboratory turnaround | 55 min routine, 35 min urgent (medians) | A | |
| Imaging report times | 40 min (ED), 120 min (inpatient), 24 h (outpatient) | A | |
| Discharge hours | weights from 09:00 to 19:00, peak at 12:00 | A | |
| Coding lag | 2 to 20 days after discharge | A | |
| Outpatient no-show | 6% | A | Share of appointments missed without a reminder. |
| Nursing minutes per day | levels 1 to 4: 95, 155, 225, 330 | A | Shape of patient classification systems used for nurse staffing. |
| Regions and insurers | 14 regions, 4 insurers | D | Fictional codes (R01 to R14, INS-A to INS-D). |
| Public holidays | 10 dates in the window | A | Holidays shared by several EU member states. |
| Elective holiday factors | summer 0.75, Christmas 0.45 | A | |
| Process rules | ICU wait 120 min, elective bed wait 240 min, latest elective start 15:30, day-case conversion at 17:30, and others | A | Listed and explained in `docs/methods/L1_simulation.md`. |
| Booking fill | OR 0.88, endoscopy 0.80, catheter lab 0.70 | A, tuned (C-05) | Share of session capacity offered to the waiting list. |
| Minimum wait | 14 days (elective), 7 days (day case) | A | |
| Risk coefficients | length of stay 0.07, ICU 0.15, mortality 0.25, readmission 0.10 per CC point | A | Method from risk adjustment (Iezzoni, 2013); values chosen for visible but moderate effects. |
| Planted appointment reminders | clinics CAR, GAS, PAE, URO from 1 July 2025; multiplier 0.75 on the share of missed appointments (6.0% to 4.5%, −1.5 percentage points) | A | The true effect that the causal analysis (L6) must recover. Set below the trials: attendance 67.8% without and 78.6% with a text message, about a third fewer missed, evidence of low to moderate quality (Gurol-Urganci et al., 2013) (D-062). |
| Planted defect rates | 0.2% to 3% per record | D | See `docs/methods/L2_source_systems.md`. |

### `config/casemix.yaml`

| Parameter | Value | Tag | Note |
|---|---|---|---|
| Diagnosis groups | 52 inpatient, 9 day-case, 16 ED-only, 10 outpatient clinics | A | Common conditions of a general hospital, one WHO ICD-10 category each. |
| Annual volumes | 90 to 1,300 per inpatient group | A, tuned (C-01, C-05) | |
| Emergency shares, length of stay, ICU use | per group | A, tuned (C-02 to C-04) | Log-normal length of stay, as is usual for hospital stays. |
| Mortality and readmission | per group | A, tuned (C-06) | Higher for sepsis, heart failure, pneumonia; near zero for elective day surgery. |
| Season amplitude | 0 to 0.45 per group | A, tuned (C-07) | |
| Ages and sex | mean, spread and range per group | A | |
| Lab, drug and imaging profiles | per group | A | |

### `config/catalogues.yaml`

| Parameter | Value | Tag | Note |
|---|---|---|---|
| Laboratory tests | 22 tests with LOINC codes and UCUM units | A (values), D (codes) | Normal and abnormal value distributions and reference ranges are typical adult ranges, rounded. |
| Serial tests (`repeat_minutes`) | troponin I: second draw after 180 min; blood culture: second set at the same time | A | Serial troponin at 0 h and 3 h follows the usual rule-out pathway; two culture sets from separate sites are standard (D-028). |
| Procedures | 34 with fictional codes; durations and turnover times | A | |
| Imaging exams | 21; room minutes | A | |
| Drugs | 50 with INN names and fictional codes; cost per dose | A | Order-of-magnitude prices. |
| Materials | 50 with fictional codes; prices; ward-stock rates per bed-day | A | |
| Secondary diagnoses | 16 with CC levels 0 to 4 and prevalence by age band | A | |

### `config/finance.yaml`

| Parameter | Value | Tag | Note |
|---|---|---|---|
| Employer cost per FTE | physicians 128,000; nursing 68,000; functional 64,000; administration 58,000; service 47,000 (EUR per year) | A | Order of magnitude of public-sector collective agreements in western EU member states, including employer contributions. |
| Employer social share | 21% of employer cost | A | |
| Contract hours | 2,002 per FTE and year (38.5 h × 52); productive share 78% | A | |
| Physician time split | per department, across wards, clinics, OR, ED and other units | A | |
| Chart of accounts | 30 accounts | D | Grouping loosely follows Annex 4 of the German hospital accounting regulation (KHBV); numbers are our own. |
| Food and laundry | EUR 11.0 and 4.2 per patient-day | A | |
| Fixed annual costs | 34 entries, EUR 40,000 to 3,400,000 | A, tuned (C-08) | Facilities, cleaning, administration, IT, insurance, maintenance, purchased services, agency staff. |
| Energy | electricity 60 to 420 kWh/m² by kind of area; heating 140 kWh/m²; EUR 0.24 and 0.11 per kWh | A | |
| Buildings | EUR 4,200 per m², 40 years straight line | A | |
| Medical equipment | 16 asset classes with unit costs and lives of 4 to 10 years | A | |
| Budget | mean of 3 planning runs of the simulation (seeds: simulation seed + 1000 + run) | D | An expected year rather than one possible year (D-044). |
| Planned emergency trend | 0 (flat) | A | The planner expects the demand of the year before. |
| Programmes in the budget | none | D | The appointment reminders were decided during the year, so the budget does not contain the effect D6 must find (D-044). |
| Budget version | B2025, approved 12 December 2024 | D | |

### `config/syndrg.yaml`

| Parameter | Value | Tag | Note |
|---|---|---|---|
| Major diagnostic categories | 15 | D | Numbering in the style of DRG systems (Busse et al., 2011). |
| Severity score | decay 0.75 per position; age and ICU points; level thresholds 1.0, 2.0, 3.5, 5.0 | D | Same idea as the clinical complexity level of national groupers; values are our own. |
| Reference cases | 2,000 per group (500 for the "procedure not done" population) | D | Monte Carlo precision for the national weights. |
| Procedure not done | 1% of planned procedures | A | Fills the medical partition of surgical groups. |
| Base rate | EUR 3,900 per relative weight 1.0 | A | Order of magnitude of national base rates in DRG systems. |
| National unit costs | ward day EUR 470 to 640; ICU day 2,250; OR minute 24; and others | A | Deliberately a little different from SGH's own costs, as the costs of any single hospital differ from a national mean. |

### `config/interfaces.yaml`

Interface timings are of a plausible order of magnitude for a hospital LAN and an interface engine; no public source gives them for a hospital like SGH. They shape the engine's monitoring, not any calibration target.

| Parameter | Value | Tag | Note |
|---|---|---|---|
| Send delay at the source | medians 1 to 5 s for clinical messages, 30 s for charges, 600 s for claims (log-normal) | A | Time from storing a record to sending its message: polling intervals of outbound queues. |
| Network, processing, acknowledgement | medians 8 ms, 35 ms, 140 ms (log-normal) | A | The receiver stores the message before it acknowledges, so the acknowledgement dominates. |
| Retry interval | 5 minutes | A | Assumed; engines make it configurable per channel. |
| Transient refusals (ACK code AR) | 0.15% of deliveries, one resend | A | Locks or timeouts at the receiver that clear on the resend. |
| Error queue | 85% resolved; work time median 6 h (log-normal, σ 0.9) counted in office hours 08:00–18:00 on working days | A | Manual identity checks by laboratory or EPR staff. |
| Emergency registrations updated later (A08) | 15%, 1 to 48 hours after registration | A | Demographics or insurance completed after the emergency. |
| Unit-dose dispensing run | 06:00–08:00 | A | Morning run of the pharmacy. |
| Daily billing run | 19:00 on the claim date | A | |
| Insurer adjudication | median 5 days (log-normal, σ 0.5) | A | Time to a `ClaimResponse` for an accepted claim. |
| Batch schedules | nursing 23:30, theatre 02:00, materials 01:00, coding 21:00; HR, ERP and facilities monthly, 3, 8 and 2 days after month end | A | Night and evening extract windows; monthly closes. |
| Engine polling of the SFTP inbound folder | every 5 minutes | A | |
| Incidents INC-01 to INC-03 | EPR result listener down 5.5 h; pharmacy down 2 h; engine maintenance 45 min | D | Planted, so that monitoring and the data platform have something to find. |

### `config/platform.yaml`

The data platform's parameters are decision thresholds, not properties of the hospital. They are set from the literature where it gives one, and otherwise chosen and tested against the planted defects.

| Parameter | Value | Tag | Note |
|---|---|---|---|
| Pseudonym length | 16 hex digits (64 bits) of HMAC-SHA-256 | D | Collisions among a few million identifiers are negligible (birthday bound about 10⁻⁷). |
| Glucose plausibility | above 35 mmol/L read as mg/dL (÷ 18.016) | A | Severe hyperglycaemia rarely exceeds 35 mmol/L; a mg/dL value labelled mmol/L is 18 times larger. |
| Roster check Q10 | cost centre used in fewer than 25% of at least 6 months | D | Tuned on the full year: all 230 planted wrong bookings found, no false finding. |
| MinHash and LSH | 60 hash functions, 30 bands of 2 rows, seed 2025 | D | S-curve threshold (1/30)^(1/2) ≈ 0.18; pair completeness 0.997 at full scale (Leskovec et al., 2020). |
| Insurance-number agreement among duplicates (`insurance_no_m_agree`) | 0.999 when recorded on both records | A | Anchors the EM; a typing error in one of a thousand numbers. |
| Match and review thresholds | posterior P ≥ 0.99 links, 0.8 ≤ P < 0.99 review | D | D-030. |
| Laboratory linkage window | collection within the visit ± 2 h (outpatient: 4 h after arrival) | A | Paper requests are drawn during the visit or shortly after. |
| R03 STAT turnaround | 60 min, receipt to report | A | Common laboratory target for urgent tests, reported in the review by Hawkins (2007). |
| R06 discharge letter | signed within 7 days | A | Local standard; letters should reach the next provider within days (Kripalani et al., 2007). |
| R07 acknowledgement | within 15 min of sending | A | Interface service level; normal latency is below a second. |
| Incident grouping | R07 breaches less than 30 min apart on any link, at least 3 delayed messages; scope from the links touched | A | Separates outages from single slow messages; an engine outage touches several channels at once (D-035). |

### `config/costing.yaml`

The costing parameters are rules of the InEK handbook (C-09), stand-ins where the model's sources do not record what a rule needs, and choices of method. Page numbers are those printed in the handbook.

| Parameter | Value | Tag | Note |
|---|---|---|---|
| Costing year | analysis period of the run | C-09 | Kap. 3.4: costs and activity from the same year; stays crossing the year carry their days inside it. |
| Accounts to cost-type groups | as in the file; 6660 in the emergency department to group 7 | C-09 | Anlage 4.1 (pp. 243–247) maps the German chart of accounts; the model's accounts are mapped by content (for example 7200 maintenance of medical equipment like KHBV 7201, group 7). |
| Agency staff (6050) | group 2 | A | In this hospital agency staff are nurses on the wards and the ICU. |
| Depreciation | own group `dep`, outside the InEK cost | C-09 | Anlage 2 (p. 239): investment cost excluded. D-038. |
| Personnel moved by hours | physicians, nursing, functional service | C-09 | Kap. 4.2 (pp. 32–36). |
| Q10 correction of hours | on | D | D-043. |
| Energy | zone meters, then floor area | C-09 | Anlage 9 (p. 263): consumption or floor area. |
| Allocation keys | floor area, cleaned area, patient days, FTE, drug cost, sterile units, cases | C-09 | Anlagen 8 and 9 (pp. 262–263). |
| IT key | FTE | A | Anlage 9 names device inventory first; the model records none (D-041). |
| Allocation method for case costing | reciprocal | C-09 | Kap. 5.2.1 (pp. 92–94): step-down or reciprocal. D-040. |
| Step-down order | highest primary cost first | C-09 | Kap. 5.2.1 (p. 92). |
| Reference variables | as in the file | C-09 | Anlage 5 (p. 252). |
| Physiotherapy reference variable | ward days | A | No therapy sessions recorded (D-041). |
| Simultaneity factors in the theatre | physicians 1, functional service 2 | C-09 | Anlage 5, footnote 5: functional service "in der Regel 2"; one surgeon is documented per case. |
| Laboratory points | 1 to 6 per test | A | Relative values set for the model, not a real catalogue. |
| Individual drug cost | from 300 EUR per case | C-09 | Anlage 10 (p. 264). |
| Practical capacity of staff | 85% of hours worked | A | Upper end of the 80% to 85% of Kaplan & Anderson (2004), because hours worked already leave out holidays and sick leave. |
| Practical capacity of beds, cubicles, rooms | opening time × 1.0 | D | An empty bed-hour is unused capacity (D-042). |
| Day-care opening | 06:00 to 22:00 on working days | A | Consistent with the recorded day-case stays. |

### `config/decision.yaml`

The decision methods have few parameters that describe the hospital; most are choices of method, documented in `docs/methods/L6_decisions.md`.

| Parameter | Value | Tag | Note |
|---|---|---|---|
| Small-cell threshold | 10 cases | A | Common practice of statistical offices for counts (Hundepool et al., 2012); primary suppression only (D-047). |
| Activity drivers of the flexible budget | patient days (wards, ICU, catering, cleaning), visits (ED, clinics), day cases, theatre minutes (OR, anaesthesia), procedures (catheter lab, endoscopy), deliveries, tests, exams | D | Horngren, Datar & Rajan (2015), ch. 7: the driver that best explains a variable cost. |
| Variable accounts | 10 accounts: drugs, medical supplies, implants, ward stock, laboratory and other medical material, food, laundry | D | Personnel, energy, contracts and depreciation are fixed in the short run (D-045). |
| Appointment reminders as documented | clinics CAR, GAS, PAE, URO; from 1 July 2025 | D | What the hospital's documentation says; the evaluation reads nothing else about the reminders. |
| Older patients | 65 years or more | A | The usual statistical age limit; the effect is checked for this group on its own. |
| Data on each side of the start of the reminders | at least 90 days | D | Below this D6 reports that it cannot run. |
| Bootstrap | 9,999 replications, Webb weights, seed 20250701 | D | MacKinnon, Nielsen & Webb (2023) recommend 9,999 or more for p-values near 0.05. |
| Forecast horizon and origins | 28 days, 6 rolling origins, at least 240 training days | D | One staffing month ahead; Hyndman & Athanasopoulos (2021), section 5.10. |
| SARIMAX candidates | 5 orders on the weekly cycle, chosen by AIC on the first training window | D | |
| TCN | look-back 56 days, 16 channels, kernel 3, dilations 1, 2, 4, 8, 300 epochs, Adam (0.003), 3 seeds | D | Small network for one year of days; not tuned on the test blocks. |
| Booking allowance | 25 min for anaesthesia induction and emergence, 5 min otherwise | A | Theatre booking rule of the model hospital; with changeover it brings booked time to the load the waiting list actually puts on sessions (D-050). |
| Target session fill (D4) | 0.85 | C-05 | The GIRFT utilisation target. |
| Sessions per specialty and weekday | at most 3 | A | Surgeons available on one day. |
| Target ward occupancy (D4) | 0.85 | C-03 | Bagust, Place and Posnett (1999). |
| Current booking fill (D5) | 0.88 | A | Same value as the simulation's booking rule (Tuning log, Section 3). |
| Search ranges (D5) | fill 0.70 to 0.95; up to 1.2 times today's sessions; load at most 0.97 | D | |
| Overtime premium | 1.5 times the capacity cost of a theatre minute | A | Typical overtime premium of collective agreements. |
| NSGA-II | population 100, 200 generations, seed 7 | D | Deb et al. (2002); Blank & Deb (2020). |
| Complete cases (D7) | last event at least 30 days before the extract | D | Claims of December stays are still open at the extract. |
| Hip-fracture target | surgery within 36 hours of arrival | C-10 | NHS best-practice tariff. |
| Emergency-department target | admission within 4 hours of arrival | C-10 | The NHS four-hour standard. |
| Scenarios (D8) | 3 replications each, seeds of the baseline (common random numbers) | D | Law (2015), sections 10.2 and 11.2 (D-052). |

---

## 3. Tuning log

The first full runs missed several targets. Each fix changed the model's mechanics or an assumption; no target band was widened.

| Finding | Change | Effect |
|---|---|---|
| ICU occupancy 0.31 | ICU probabilities raised (×1.6, capped at 0.6, then ×1.15) and ICU medians ×1.5 | ICU occupancy 0.69 |
| Emergency share 0.80 | Births made a separate admission type (D-011) | 0.69 |
| Left without being seen 0.1% | Patients flagged as walk-outs leave after 20 to 150 minutes if not yet seen | 1.2% |
| OR utilisation 0.43 | Turnover counted as room time; elective volumes raised; 7 rooms instead of 8; waiting-list booking into session capacity (D-013) | 0.72 |
| Booked demand above capacity | Booking fill of 0.88 for the OR | Waiting time median 13 days, 90th percentile 20 days |
| Endoscopy and catheter-lab day cases cancelled | Booking extended to endoscopy and the catheter lab | Cancellations 1.5% of booked cases |
| Personnel share 0.735 | Missing cost types added: agency staff, purchased medical services, cleaning supplies, higher maintenance and IT | 0.636; cost per inpatient case EUR 6,753 |
| 99 readmissions grouped to DRGs without a weight | Readmissions and a "procedure not done" population added to the national reference sample; dead surgical bases removed (D-017) | All 169 SynDRG groups have a weight |

---

## 4. Current results

Full scale, seed 2025, model version 1.0.0, combined data hash `513ee03e9b32` (truth, source extracts, integration output, BI export, lineage and decision tables): **15 of 15 targets inside their bands**, **15 of 15 integration checks passed**, success criterion **S4 met** by the data platform (recall 0.994, precision 0.996 on 11,095 observable planted defects), **S5 met** by the full-cost system (difference 0.00 EUR for all four methods) and **S6 met** by the decision platform (estimate −1.77 percentage points, 95% interval −2.34 to −1.36, planted −1.50); all 159 dbt models are built and all 179 data tests pass. The full tables, with definitions, are in `data/full/reports/validation.md`, `integration.md`, `platform.md`, `costing.md`, `decision.md` and `scenarios.md`; the main values are repeated in `docs/results.md`. The interface parameters of `config/interfaces.yaml` have no external target: they are checked for plausibility (median latency below 1 second, 95th percentile below 5 seconds) and for their effects, such as the incidents being visible in the monitoring.

---

## References

- Bagust, A., Place, M., & Posnett, J. W. (1999). Dynamics of bed use in accommodating emergency admissions: Stochastic simulation model. *BMJ*, 319(7203), 155–158. https://doi.org/10.1136/bmj.319.7203.155
- Blank, J., & Deb, K. (2020). pymoo: Multi-objective optimization in Python. *IEEE Access*, 8, 89497–89509.
- Busse, R., Geissler, A., Quentin, W., & Wiley, M. (Eds.) (2011). *Diagnosis-Related Groups in Europe*. Open University Press.
- Deb, K., Pratap, A., Agarwal, S., & Meyarivan, T. (2002). A fast and elitist multiobjective genetic algorithm: NSGA-II. *IEEE Transactions on Evolutionary Computation*, 6(2), 182–197.
- Destatis (2024). Press release: number of hospital treatments in 2023 up 2.4%. https://www.destatis.de/DE/Presse/Pressemitteilungen/2024/09/PD24_372_231.html
- Destatis (2021). Press release 194: cost of hospitals in 2019. https://www.destatis.de/DE/Presse/Pressemitteilungen/2021/04/PD21_194_231.html
- Destatis. Hospital discharge tables. https://www.destatis.de
- Eurostat. Datasets `hlth_co_inpst` and `hlth_co_bedoc`; Statistics Explained, *Hospital discharges and length of stay statistics*. https://ec.europa.eu/eurostat
- Gurol-Urganci, I., de Jongh, T., Vodopivec-Jamsek, V., Atun, R., & Car, J. (2013). Mobile phone messaging reminders for attendance at healthcare appointments. *Cochrane Database of Systematic Reviews*, 2013(12), CD007458. https://doi.org/10.1002/14651858.CD007458.pub3
- Hawkins, R. C. (2007). Laboratory turnaround time. *Clinical Biochemist Reviews*, 28(4), 179–194.
- Horngren, C. T., Datar, S. M., & Rajan, M. V. (2015). *Cost Accounting: A Managerial Emphasis* (15th ed.). Pearson.
- Hundepool, A., Domingo-Ferrer, J., Franconi, L., Giessing, S., Schulte Nordholt, E., Spicer, K., & de Wolf, P.-P. (2012). *Statistical Disclosure Control*. Wiley.
- Hyndman, R. J., & Athanasopoulos, G. (2021). *Forecasting: Principles and Practice* (3rd ed.). OTexts. https://otexts.com/fpp3/
- Iezzoni, L. I. (Ed.) (2013). *Risk Adjustment for Measuring Health Care Outcomes* (4th ed.). Health Administration Press.
- InEK, DKG, GKV-Spitzenverband, PKV (2016). *Kalkulation von Behandlungskosten: Handbuch zur Anwendung in Krankenhäusern*, Version 4.0. Siegburg: InEK.
- Kaplan, R. S., & Anderson, S. R. (2004). Time-driven activity-based costing. *Harvard Business Review*, 82(11), 131–138.
- KBV (Kassenärztliche Bundesvereinigung). *Krankenhauskosten*. https://www.kbv.de/infothek/zahlen-und-fakten/gesundheitsdaten/krankenhauskosten
- Kripalani, S., et al. (2007). Deficits in communication and information transfer between hospital-based and primary care physicians. *JAMA*, 297(8), 831–841.
- Law, A. M. (2015). *Simulation Modeling and Analysis* (5th ed.). McGraw-Hill.
- Leskovec, J., Rajaraman, A., & Ullman, J. D. (2020). *Mining of Massive Datasets* (3rd ed.). Cambridge University Press.
- Little, J. D. C. (1961). A proof for the queuing formula L = λW. *Operations Research*, 9(3), 383–387. https://doi.org/10.1287/opre.9.3.383
- MacKinnon, J. G., Nielsen, M. Ø., & Webb, M. D. (2023). Cluster-robust inference: A guide to empirical practice. *Journal of Econometrics*, 232(2), 272–299.
- NHS Digital (2024). *Hospital Admitted Patient Care Activity 2023-24*. https://digital.nhs.uk
- NHS England. *A&E Attendances and Emergency Admissions*; NHS Outcomes Framework indicator 3b. https://www.england.nhs.uk/statistics
- NHS England. *Theatres, surgery and perioperative care* (Getting It Right First Time programme). https://www.england.nhs.uk/long-read/theatres-surgery-and-perioperative-care/
- NHS England (2021). *2021/22 National Tariff Payment System*, Annex DtC: Guidance on best practice tariffs, section 10.2 (fragility hip fracture).
- NICE (2011). *Hip fracture: management*. Clinical guideline CG124 (last updated 2023). https://www.nice.org.uk/guidance/cg124
- Nuffield Trust (2024). *A&E waiting times*. https://www.nuffieldtrust.org.uk/resource/a-e-waiting-times
- OECD/European Commission (2024). *Health at a Glance: Europe 2024*. OECD Publishing. https://doi.org/10.1787/b3704e14-en
- UK Parliament (2026). *Surgery: Standards*. Written answer of 9 March 2026 to question 116815. https://questions-statements.parliament.uk/written-questions/detail/2026-03-02/116815
- Zhang, C., Dunstan, C., & Pandit, J. J. (2024). A tutorial on ‘capped utilisation’ as a metric and key performance target in NHS England’s Model Hospital operating theatres database: caution for international healthcare systems. *Anesthesiology and Perioperative Science*, 2(4), 35. https://doi.org/10.1007/s44254-024-00073-3
