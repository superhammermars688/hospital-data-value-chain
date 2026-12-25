# L1 Patient-journey simulation

**In one paragraph.** Layer L1 creates one year of activity in the Synthetic General Hospital. A discrete-event simulation draws patients from arrival processes, moves each through a care pathway and makes them compete for ED cubicles, beds, intensive-care beds and operating rooms. The result is the *truth*: what really happened, to the minute, with no data errors. Clinical detail (tests, images, drugs, nursing, materials) and the true finances (payroll, ledger, energy, depreciation) are derived from that truth. Later layers never read the truth directly. They see only what the source systems (L2) record, and the truth is used to check their results.

Code: `src/hdvc/world/` (hospital, population, risk, case model, grouper) and `src/hdvc/simulation/`. Parameters: `config/`, with sources in `docs/calibration_register.md`.

---

## 1. Why discrete-event simulation

A hospital is a queueing network: patients wait for scarce resources, and the waits, the occupancy and the cancellations come from the interaction of random arrivals and random service times. Discrete-event simulation (DES) is the standard method for such systems (Law, 2015) and the most common simulation method in health-care operations research (Günal & Pidd, 2010). A simpler generator that draws each record independently would give tables that look right one by one but would miss the links between them: a winter peak that fills the wards, outlier placements, cancelled operations, bed blocking from intensive care. Those links are what the later layers must find, so they have to be there.

The simulation uses SimPy, a process-based DES library for Python. Each patient is a process; beds, rooms and cubicles are resources. The clock runs in minutes from the start of the warm-up.

```mermaid
flowchart LR
  A[Arrival processes] --> ED[Emergency department<br/>22 cubicles, triage 1-5]
  A --> WL[Waiting list<br/>booking into sessions]
  A --> LAB[Labour]
  ED -->|admitted| BED[Ward bed<br/>334 in 11 wards]
  ED -->|PCI| CATH[Catheter lab]
  ED -->|critical| ICU[ICU<br/>16 beds]
  ED -->|home| OUT((Discharge))
  WL --> BED
  WL --> DCU[Day care<br/>20 places]
  LAB --> DEL[Delivery suite] --> BED
  BED --> OR[Operating rooms<br/>6 elective + 1 emergency]
  OR --> ICU
  ICU --> BED
  BED --> OUT
  DCU --> OUT
  OUT -.->|30-day readmission| ED
```

## 2. The world

| Element | Model |
|---|---|
| Hospital | 10 departments, 32 cost centres, 334 ward beds in 11 wards, 16 ICU beds (`config/hospital.yaml`). |
| Patients | A person registry draws sex and age per diagnosis group; a person keeps the same identity across visits and readmissions. No names, no addresses. |
| Case mix | 52 inpatient groups, 9 day-case groups, 16 ED-only groups and 10 outpatient clinics, each tied to one ICD-10 category (`config/casemix.yaml`). |
| Staff | 1,326 employees (1,099 FTE) by cost centre and staff group; employee numbers and role codes only. |

## 3. Arrivals

**Emergencies** arrive as a non-homogeneous Poisson process per diagnosis group, with rate

λ(t) = λ₀ · h(hour) · w(weekday) · [1 + a · cos(2π (d − d₀) / 365.25)] · [1 + τ · (t − t_mid) / year]

where λ₀ is the group's mean rate, h and w are hour and weekday profiles (normalised to mean 1), a is the group's season amplitude, d is the day of the year, d₀ = 15 is the winter peak and τ = 2% is the yearly trend. Arrivals are drawn by thinning (Lewis & Shedler, 1979): candidate times come from a homogeneous process at the maximum rate λ_max, and each is kept with probability λ(t) / λ_max. Women in labour follow a flatter, slightly night-weighted hour profile.

**ED visits that end at home** (29,000 a year) come from one more process with a weaker season.

**Planned care** comes from referrals that arrive evenly over the year and join a waiting list. For the operating rooms, the endoscopy unit and the catheter laboratory, each working day offers session capacity = rooms × session minutes × fill share (0.88, 0.80 and 0.70) × the calendar factor (0.75 in summer, 0.45 around Christmas). A referral is booked into the first day, at least 14 days ahead (7 for day cases), that still has room for its expected in-room time. Waiting times therefore rise when capacity drops and fall afterwards. The median wait in the full run is 13 days, the 90th percentile 20 days.

**Chemotherapy** day cases come in series, every 21 days per patient.

**Outpatient visits** are booked into clinic slot templates on working days: pre-operative assessments (85% of elective surgical patients, 3 to 21 days before admission), follow-ups (35% of discharged inpatients, 3 to 8 weeks later) and outpatient-only patients. 6% of appointments are missed.

## 4. Pathways

**Emergency admission.** Triage (levels 1 to 5), ED treatment (median 170 minutes before the admission decision), then one of:
- *Acute myocardial infarction with PCI*: straight from the ED to the catheter laboratory (door to balloon), then ICU or ward.
- *Critical illness*: an ICU bed; if none is free within 120 minutes, the patient goes to a ward and a cancellation record is written. A patient who is ready to leave the ICU but finds no ward bed stays there (bed blocking); one who dies while waiting dies in the ICU.
- *Other*: a bed on the department's ward. If none is free within 240 minutes, the patient is placed on another ward of the same bed class (an *outlier*). In the full run 10.5% of ward placements are outliers.
- *Stroke with thrombolysis*: given in the ED before the transfer.

Emergency operations wait for an operating room after a group-specific delay (for example 5 hours for appendicectomy, 20 hours for a hip fracture).

**Elective admission.** Arrival at 07:00 to 09:00 on the booked day; operation in the session; ICU afterwards if planned. If no bed is free within 240 minutes, the admission is cancelled and rebooked 7 days later (at most twice). An elective case that has not started by 15:30 moves to the next working day.

**Day case.** Arrival 07:00 to 12:00, procedure, recovery (median 120 minutes). A patient still in the unit at 17:30 stays overnight on a ward and goes home the next morning; the stay is still recorded as a day case.

**Birth.** Labour in the delivery suite (median 7 hours); some women need an emergency caesarean section; mother and baby then stay on the maternity ward.

**Operating rooms.** Seven rooms form a priority resource. A blocker process holds six of them outside elective sessions (08:00 to 16:30 on working days), so only one emergency room is open at night, at weekends and on public holidays. Turnover time (cleaning and set-up) follows each case.

**Discharge.** The planned length of stay is drawn from a log-normal distribution per group. The discharge hour follows a profile with a peak around noon. Weekend discharges happen less often: a planned Saturday discharge goes ahead with probability 0.75, a Sunday discharge with 0.55, otherwise it moves to the next day. Some patients move to geriatrics before discharge. Deaths happen during the stay, with the group's mortality rate adjusted for risk.

**Readmission.** A live discharge leads to an emergency readmission with the group's 30-day rate (adjusted for risk). The gap is drawn from an exponential distribution with mean 10 days, truncated to 0.5 to 30 days:

gap = 0.5 − μ · ln(1 − u · (1 − e^(−29.5/μ))), with u uniform on (0, 1) and μ = 10.

A readmission has a shorter stay (× 0.8) and seldom repeats the operation (procedure probability × 0.2). There are no readmissions after births.

## 5. Patient risk

Each patient receives secondary diagnoses, drawn from age-banded prevalences (<50, 50–69, 70+) and scaled by the group's comorbidity factor. Each secondary diagnosis has a complication-and-comorbidity (CC) level from 0 to 4; their sum r drives length of stay, ICU use, mortality and readmission through multipliers

m_k(r) = exp(β_k · r) / E_g[exp(β_k · r)],

with β = 0.07 (length of stay), 0.15 (ICU), 0.25 (mortality) and 0.10 (readmission). The denominator is the expected value within the group g, estimated once by Monte Carlo, so that each group keeps its configured mean while sicker patients stay longer and die more often. This is the structure of standard risk-adjustment models (Iezzoni, 2013). It gives the later layers something real to adjust for: a ward with older, sicker patients looks worse on raw indicators than it is.

## 6. SynDRG: grouping and the national catalogue

**Grouper.** SynDRG is a fictional DRG system that follows the logic shared by published DRG systems (Fetter et al., 1980; Busse et al., 2011):
1. the principal diagnosis (and, where a code is shared, the age) selects the base group and its major diagnostic category (MDC);
2. a major procedure moves the case into the surgical partition;
3. a severity level splits the base group into A, B and C.

The severity score is S = Σᵢ ccᵢ · 0.75^(i−1) over the CC levels sorted from highest to lowest, plus points for age (75+, 85+) and ICU hours (24+, 96+). Levels 0 to 4 follow from fixed thresholds; A = level 3 or 4, B = level 1 or 2, C = level 0. A case without a valid principal diagnosis goes to the error group S9999Z. Codes have the form `S` + MDC + base + split, for example `S0511A`.

**National catalogue.** Relative weights are derived the way national agencies derive them from calculation hospitals (InEK, 2016): mean cost per DRG divided by the mean cost of all cases. Here the "national" cases are a Monte Carlo reference population of 2,000 cases per group, costed with national reference unit costs (ward day, ICU day, procedure minute and so on). The sample also contains emergency readmissions and a small share of patients whose planned procedure was not done, so every one of the 169 groups has a weight. The reference unit costs differ a little from SGH's own costs, as those of any single hospital do. Claim per case = relative weight × base rate (EUR 3,900); the claim is part of the billing process (L2, L3), and the costing does not set it against the cost (D-061).

## 7. Clinical detail and true finances

After the patient flow, each stay's timeline drives:

| Detail | Method |
|---|---|
| Laboratory | Panels by group profile at admission, follow-up draws at 06:00, daily in ICU. Each value comes from a normal or an abnormal distribution; the abnormal share is set per profile and is lower on follow-up draws. LOINC codes, UCUM units. |
| Imaging | Exams by group; a non-preemptive priority scheduler over the scanners (2 CT, 1 MRI, 3 radiography, 4 ultrasound) with opening hours per priority class (ED and inpatients first). |
| Medication | Doses per day by drug profile, anaesthesia drugs per operation, ward-stock drugs per bed-day by bed class. |
| Nursing | Daily care level 1 to 4 per patient around the group's mean care level, higher on the admission day and around an operation; a daily workload score in intensive care. |
| Materials | Ward-stock consumption per bed-day with gamma noise; procedure sets and implants per operation. |
| Payroll and rostering | Monthly pay per employee from the staff-group cost; hours worked by cost centre, with department physicians split by where they work. |
| Ledger | Monthly postings by account and cost centre: payroll, materials, drugs, laboratory reagents, food and laundry per patient-day, fixed costs, energy and depreciation. Total cost in 2025: EUR 129.8 million. |
| Energy | True consumption per cost centre from floor area and intensity, with a heating season profile. |
| Assets | A register of buildings and equipment with straight-line depreciation. |

## 8. Planted truths

The model plants facts that later layers must recover without seeing the truth:

1. **Appointment reminders.** From 1 July 2025, four outpatient clinics (cardiology, gastroenterology, paediatrics and urology) send a text message before the appointment, and a quarter fewer appointments are missed (multiplier 0.75, 1.5 percentage points on average; D-062). The booking times do not change. A simple difference-in-differences on the truth gives −1.77 percentage points, which shows that the effect is detectable; L6 must find it from the source data.
2. **Data defects** in the source systems at known rates (L2).
3. **Seasonality and trend** in emergency arrivals, for forecasting (L6).

## 9. Reproducibility

One master seed (2025). Each module draws from its own named stream: the name is hashed with SHA-256 into the spawn key of a NumPy `SeedSequence` (`src/hdvc/rng.py`). Changing one module does not shift the random numbers of another. Each data file's SHA-256 hash is written to `manifest.json` together with a combined hash; with the same library versions, two full runs give the same combined hash (`3394d0bb6153…` for version 1.0.0), also in another folder, and a test checks this for the demo scale.

## 10. Verification and validation

*Verification* asks whether the model is built right; *validation* asks whether it is the right model for its purpose (Sargent, 2013).

**Verification** (automated tests, `tests/`):
- configuration cross-references (every code, ward, procedure and profile exists);
- no unit over capacity at any time and no bed or room booked twice;
- stays and movements consistent; all timestamps in order;
- emergency volumes and the ED hour profile match their inputs;
- named random streams reproducible and independent; two runs identical;
- grouper results for hand-checked cases; every possible DRG code has a weight;
- no person names anywhere; payroll equals personnel cost in the ledger.

**Validation** against the calibration targets (full scale, year 2025):

| Target | Value | Band | Source |
|---|---:|---|---|
| Inpatient cases | 17,864 | 16,000 – 18,500 | C-01 |
| Day cases | 8,057 | 7,000 – 9,000 | C-01 |
| ED visits | 41,373 | 36,000 – 44,000 | C-01 |
| Outpatient visits | 144,822 | 135,000 – 165,000 | C-01 |
| Mean length of stay (days) | 5.68 | 5.0 – 7.5 | C-02 |
| Ward bed occupancy | 0.801 | 0.70 – 0.88 | C-03 |
| Emergency share of inpatients | 0.694 | 0.55 – 0.80 | C-04 |
| ED admission rate | 0.300 | 0.18 – 0.32 | C-04 |
| ED median stay (hours) | 2.71 | 2.0 – 5.0 | C-04 |
| Elective OR utilisation | 0.720 | 0.65 – 0.90 | C-05 |
| 30-day emergency readmission | 0.082 | 0.06 – 0.13 | C-06 |
| In-hospital mortality | 0.028 | 0.015 – 0.035 | C-06 |
| Winter / summer admissions | 1.248 | 1.08 – 1.35 | C-07 |
| Personnel share of cost | 0.636 | 0.56 – 0.68 | C-08 |
| Cost per inpatient case (EUR) | 6,753 | 5,000 – 7,500 | C-08 |

Further indicators: ICU occupancy 0.69; outlier placements 10.5%; left without being seen 1.2%; case mix index of the inpatients 1.35. The demo scale (one winter month) is for tests only and is not expected to meet annual targets.

## 11. Limitations

- One hospital, one year, one seed. Results describe a plausible hospital, not an average one; no claim is made about any real hospital or country.
- Imaging, laboratory and pharmacy capacity do not feed back into length of stay (`docs/decisions.md`, D-016).
- Staff are not scheduled shift by shift; staffing enters through payroll and rostered hours, not as a resource that delays care.
- Clinical logic is simplified: one main diagnosis group per stay, at most one main procedure, no complications that change the pathway during the stay.
- The simulation clock is local wall-clock time without summer time. The hour skipped in March and the hour repeated in October exist once each in the simulation; the source systems apply the time zone when they record a time (L2, D-035).
- Most parameters are assumptions tuned to aggregate targets (`docs/calibration_register.md`). They are plausible, not estimated.

## References

- Busse, R., Geissler, A., Quentin, W., & Wiley, M. (Eds.) (2011). *Diagnosis-Related Groups in Europe*. Open University Press.
- Fetter, R. B., Shin, Y., Freeman, J. L., Averill, R. F., & Thompson, J. D. (1980). Case mix definition by diagnosis-related groups. *Medical Care*, 18(2 Suppl), 1–53.
- Günal, M. M., & Pidd, M. (2010). Discrete event simulation for performance modelling in health care: A review of the literature. *Journal of Simulation*, 4(1), 42–51. https://doi.org/10.1057/jos.2009.25
- Iezzoni, L. I. (Ed.) (2013). *Risk Adjustment for Measuring Health Care Outcomes* (4th ed.). Health Administration Press.
- InEK, DKG, GKV-Spitzenverband, PKV (2016). *Kalkulation von Behandlungskosten: Handbuch zur Anwendung in Krankenhäusern*, Version 4.0. Siegburg: InEK.
- Law, A. M. (2015). *Simulation Modeling and Analysis* (5th ed.). McGraw-Hill.
- Lewis, P. A. W., & Shedler, G. S. (1979). Simulation of nonhomogeneous Poisson processes by thinning. *Naval Research Logistics Quarterly*, 26(3), 403–413. https://doi.org/10.1002/nav.3800260304
- Sargent, R. G. (2013). Verification and validation of simulation models. *Journal of Simulation*, 7(1), 12–24. https://doi.org/10.1057/jos.2012.20
- Team SimPy. *SimPy: Discrete event simulation for Python*, version 4. https://simpy.readthedocs.io
