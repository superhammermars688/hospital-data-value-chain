# Design decisions

Each entry records one choice in the design of the model, with its reason. The code and the documents refer to the entries by number. The numbers are not consecutive.

## D-002 A fictional hospital, without names

The model describes one fictional general hospital, the Synthetic General Hospital (SGH), of about 350 beds in a fictional EU member state. No record contains a person's name or address. Its sizes are set from public statistics and from what fits together (`docs/calibration_register.md`).

## D-003 Costing method

The full-cost layer (L5) follows the German InEK calculation handbook (InEK, 2016), with the Dutch NZa cost-price model as a comparison. The cost-centre groups in `config/hospital.yaml` follow InEK.

## D-006 Environment

Python 3.11 or later. Simulation with SimPy; tables with pandas and Apache Parquet (zstd compression); configuration in YAML, checked by Pydantic models and cross-reference rules (`hdvc check`).

## D-007 Code systems and licences

| Content | Choice | Reason |
|---|---|---|
| Diagnoses | WHO ICD-10 three-character categories as identifiers only, with our own short labels | ICD-10 is copyright of the World Health Organization. Redistribution of the classification needs WHO permission, and the codes may not be put under an open-source licence. Using bare category codes as identifiers, with our own wording and an attribution, keeps the content minimal. The codes are excluded from the project licence (`THIRD_PARTY_NOTICES.md`) and can be swapped for fictional codes by editing one configuration file. |
| Laboratory tests | LOINC codes with our own short labels; units in UCUM syntax | LOINC is free to use under the Regenstrief licence, with a required notice. |
| Drugs | International Nonproprietary Names (INN) with fictional codes `SYN-D…` | INNs are public names by design. The WHO ATC/DDD index may not be copied for commercial purposes, so ATC codes are not used. |
| Procedures | Fictional codes `PRC-…` | National procedure classifications (OPS, CBV/ZA, OPCS) have their own licences and are country-specific. |
| Materials | Fictional codes `SYN-M…` | No public European item catalogue fits. |
| Imaging | DICOM modality codes (CT, MR, DX, US); study UIDs in the `2.25` form of DICOM PS3.5 | Public standard. |

The notices of the owners are in `THIRD_PARTY_NOTICES.md`.

## D-008 Seven operating rooms

SGH has 7 operating rooms: 6 for elective sessions and 1 kept open 24 hours for emergencies. With 8 rooms, elective utilisation stays far below the C-05 band unless volumes rise beyond what 334 beds can carry.

## D-009 Configuration files

One file per subject: `hospital`, `simulation`, `casemix`, `catalogues`, `finance`, `syndrg`, `interfaces`, `platform`, `costing`, `decision` and `calibration` (`config/*.yaml`). Care pathways are kept with the case mix, one entry per diagnosis group, because each pathway is a set of parameters of that group (stay, ICU, procedure, tests, drugs).

## D-010 Identifiers

Every source system issues its own identifiers, sequentially, as real systems do: visit numbers in the PAS, order numbers in the CPOE, specimen and accession numbers in the laboratory and radiology systems, and so on. The medical record number (MRN) ends in a Luhn check digit (Luhn, 1960; ISO/IEC 7812-1), as many patient-number schemes do, so that typing errors can be detected. No identifier is computed from the truth, because such a pattern could be reversed.

## D-011 Births as their own admission type

Admission types are emergency, elective, birth and day case. Births are not counted as emergencies, as in national admission-method classifications that separate maternity admissions. This keeps the emergency share comparable with published figures (C-04).

## D-012 Where physicians are paid and where they work

Department physicians are paid from the cost centre of their department's first ward (the HR record), but the rostering system books their hours where they work: wards, clinics, operating rooms, the ED, endoscopy and so on. This is the usual situation that costing must correct when it moves physician cost to the services they deliver.

## D-013 Waiting-list booking for planned procedures

Planned procedures in the operating rooms, the endoscopy unit and the catheter laboratory are booked from a waiting list into session capacity (rooms × session minutes × fill share), with a minimum wait. Elective cases that arrive at random would cause many cancellations and a flat utilisation. With booking, waiting times rise in the holiday periods and fall afterwards, as they do in practice.

## D-014 Dates of birth

The source systems hold a full synthetic date of birth, as real patient administration systems do. The data platform (L4) reduces it to the birth year (where: see D-031). This shows data minimisation (GDPR Article 5(1)(c)) at the point where a real platform would apply it.

## D-015 Random streams

Each module draws from its own named random stream. The stream name is hashed (SHA-256) into the spawn key of a NumPy `SeedSequence` under the master seed. Adding or changing one module therefore does not change the random draws of the others, and two runs with the same seed give identical files (checked by a test and by the combined file hash).

## D-016 Clinical detail after the patient flow

The discrete-event simulation moves patients through beds, theatres and the ED. Laboratory tests, imaging, medication, nursing scores and materials are generated afterwards from each stay's timeline. Imaging has its own scheduler with machine capacity and opening hours, but imaging waits do not feed back into length of stay. This keeps the simulation fast (a full year in about one minute) at the cost of one feedback loop that matters little for the purposes of the model.

## D-017 A complete SynDRG catalogue

Every code the grouper can return has a relative weight. The national reference sample therefore includes emergency readmissions and a small share (1%) of patients admitted for a procedure that was then not done. Without them, readmitted elective patients would fall into medical partitions without a weight, and their claims would be zero. Surgical partitions are defined only for groups whose procedure counts as a major procedure; a configuration rule enforces this. An ungroupable case (no valid principal diagnosis) goes to the error group S9999Z, whose claim is rejected.

## D-021 Pharmacy messages report dispensing (RDS^O13)

The model's CPOE holds laboratory and imaging orders only; the pharmacy records what it dispenses for each patient and day. The pharmacy therefore sends `RDS^O13` (pharmacy dispense), one message per visit and day with one `ORC`/`RXD`/`RXR` group per item, and not `RDE^O11` (pharmacy encoded order). Medication orders and administration records remain outside the model (a limitation of L1/L2).

## D-022 Imaging orders as OMG^O19

IHE Radiology defines Placer Order Management [RAD-2] with `ORM^O01` for HL7 v2.3.1 and `OMG^O19` for its HL7 v2.5.1 option (IHE RAD TF-2, Rev. 23.0, Section 4.2). All other messages of the model are v2.5.1, so imaging orders use `OMG^O19`. Laboratory orders use `OML^O21`, the test-centred message of IHE LTW [LAB-1] (IHE PaLM TF-2a, Rev. 11.0, Section 3.1.4.1); laboratory results use `ORU^R01`, one of the two messages of [LAB-3] (Section 3.3.4.2).

## D-023 How messages and resources are validated

HL7 v2: the engine parses every message; `hl7apy` (MIT licence) validates a stratified sample of every message type at its STRICT level in each run, and the command `hdvc validate-hl7` validates every message once (multiprocess). `hl7apy` assigns a second ORDER group of `OML^O21` to the optional PRIOR_RESULT group of the first (its group finder is greedy), so `OML^O21` messages are validated one ORDER group at a time and their group sequence is checked against the abstract message syntax. FHIR: every resource is validated against the official FHIR R4 JSON Schema (`jsonschema-rs`, MIT licence; about 2 µs per resource) and against the required elements of the R4 StructureDefinitions. The Java-based HL7 validator is not used in the pipeline: it needs a Java runtime the project does not otherwise require and takes far longer for four million resources; it remains an option for spot checks.

## D-024 No names in messages or resources

HL7 `PID-5` carries `SYNTHETIC^^^^^^S`: name type S is HL7's "coded pseudo-name to ensure anonymity" (table 0200). FHIR `Patient.name` is left out. Every FHIR resource carries `meta.tag` SYNTHETIC and `meta.security` HTEST (test health data). Identifier and code systems use the `.example` domain reserved by RFC 2606.

## D-025 The FHIR export shows the source systems as they are

The FHIR R4 Bulk Data export is built from what the source systems hold at the extract date, with their defects: a result of a laboratory patient who was never linked to an MRN refers to the patient by the laboratory's own identifier (a logical reference), a duplicate result is a second `Observation`, a retired station code stays in `MedicationDispense.location`. Cleaning is the job of the data platform (L4), which can then be scored against the defect log.

## D-026 Retired station codes only for wards

Only ward stations were renumbered, so only they have a retired code in the pharmacy's station table. Stations elsewhere (day care, delivery suite) have none, and the defect is drawn for ward stations only. Its achieved rate is measured against dispensing at ward stations.

## D-027 Acknowledgements in HL7 original mode

Messages leave `MSH-15` and `MSH-16` empty, so the receiver answers in HL7's original acknowledgement mode with `AA`, `AE` or `AR` (HL7 v2.5.1, chapter 2, sections 2.9.2 and 2.9.3). The codes are used as IHE describes them: `AR` when the receiving application is unavailable (IHE RAD TF-2, Rev. 23.0, Section 2.4.4.4), after which the engine resends the message; `AE` when the content cannot be accepted, here a laboratory result for a patient the EPR does not know (HL7 table 0357, error code 204, unknown key identifier). `AE` messages go to the error queue. Enhanced mode (for example `MSH-15` = `AL`, `MSH-16` = `NE`) would instead call for the commit codes `CA`, `CE` and `CR`.

## D-028 One specimen per container and draw

A test listed twice in a laboratory profile is a serial test: the second troponin is drawn `repeat_minutes` later (180 minutes), a second blood-culture set comes from another site at the same time. Each draw has its own collection and receipt time, and the LIS registers one request (`request_no`) per order with one specimen per container and draw, as laboratories do. The rate of unlinked laboratory patients is measured per request.

## D-029 A landing zone for batch files

The engine moves each delivered batch file to the platform's landing zone (`integration/landing/<interface>/`), and the platform loads the file only after its SHA-256 hash matches the transfer log (check Q18). The catalogue checks of `config.py` reject unexpected keys in the catalogues, such as those an unquoted comma in a YAML flow mapping produces.

## D-030 Patient-index thresholds and scope

Pairs with a posterior match probability of at least 0.99 are linked automatically, pairs between 0.8 and 0.99 go to clerical review (Fellegi & Sunter, 1969, call this the possible-link region). The *u*-probabilities are exact frequencies of the register, the *m*-probabilities and the prior are estimated by EM, and the insurance number is anchored (agreement probability 0.999 when recorded on both records), as in Splink (Linacre et al., 2022). The index takes registered patients (ADT); a record known only from an appointment booking carries no insurance number and is linked at registration. Free EM without these choices converged on a split by region, or let duplicates without insurance number fall into the non-matches.

## D-031 Where the date of birth is reduced (amends D-014)

The full date of birth stays in the restricted zones of the platform (`staging`, `vault`), because the patient index and the laboratory linkage compare birth dates exactly, one day apart and with day and month swapped. From `core` on, only the year of birth exists. The reduction thus happens at the boundary to the pseudonymised zones, together with pseudonymisation, rather than at the first entry.

## D-032 Choices in the rule monitor

1. R03 measures the intra-laboratory turnaround of urgent numeric results, receipt to report, the usual laboratory standard (Hawkins, 2007). Measured from the order, the rule would flag blood cultures (results after days of incubation) and the timed second troponin.
2. R07 measures from sending, not from arrival at the engine, so that a maintenance window of the engine, during which messages wait at the source, counts as delay.
3. A time window that starts at the trigger (`[0,b]`) has no lower edge: robustness is the margin to the deadline.
4. Instances whose deadline lies after the extract are inconclusive (Bauer, Leucker & Schallhart, 2011).
5. `RDS^O13` messages carry each item's station in `RXD-13` (dispense-to location): one message holds a patient's items of a day, which need not share a station, so `PV1-3` alone would give every item the code of the first.

## D-033 Tableau as the main BI tool

The dashboards are built in Tableau (Tableau Desktop or Tableau Public); Power BI can read the same files. The platform delivers what any BI tool needs: a documented star schema exported as CSV and Parquet, a metric dictionary with a Tableau formula per indicator, and control totals.

## D-034 Deterministic platform output

Reruns with the same seed give byte-identical BI files (success criterion S1). Two sources of variation were removed: "latest record" choices break ties on the sending time with the message identifier, and sums of money and minutes are taken in decimal arithmetic, so that the result does not depend on the order in which parallel threads add.

## D-035 Rules for rare cases

Some rules matter only for a few cases in a year. Each is stated here once.

1. **Summer time.** The simulation clock ignores summer time (L1), so it produces times in the hour skipped on the last Sunday of March, which no real clock shows. The source systems record such a time as 03:00:00, the instant their own UTC conversion gives, so that all clocks agree and no result seems to come before its order.
2. **Death while waiting for a ward bed.** The wait for a bed ends at death, and the patient dies where they are. Without this rule a ward stay of length zero would appear, and a bed would be given to two patients at the same time.
3. **Missing incision times.** Check Q08 covers the main theatres, endoscopy and the catheter laboratory.
4. **Scoring.** Every pair of records of one person counts as a true pair, including two duplicates of the same original. A bed conflict is attributed to the patient still holding the bed, not to the last one who entered it.
5. **Robustness statistics.** Quantiles of time robustness treat an unbounded margin (no deadline) as +∞ and a missing witness as −∞, and are NULL when they fall on an infinite value. A median over the violations alone would look like a typical value.
6. **Interface incidents.** R07 breaches are grouped in time across all links, and the links an incident touches give its scope (one link, one destination, one channel, several channels). Grouped per link, one maintenance window of the engine on a quiet night would fall apart into several incidents or stay below the minimum of three messages.
7. **Laboratory linkage.** A laboratory patient is compared with the birth date of every record of a person after the patient index, so that a specimen taken under a duplicate record with a mistyped birth date still finds the right visit.

## D-036 InEK cost-centre groups of the emergency department, physiotherapy and day care

The cost-centre groups follow Anlage 6 of the InEK handbook (InEK, 2016, p. 253): the emergency department is group 13 (patient admission), physiotherapy group 12 (therapeutic procedures) and the day care unit group 01, because the handbook counts partial (day-case) stays, cost centres 967 and 968, among the wards. The outpatient clinics have no group: their visits are not DRG cases, so they are costed but stay outside the DRG view.

## D-037 Costing year and cost objects

Costs and activity come from the same calendar year, the analysis year, as the handbook requires (InEK, 2016, Kap. 3.4, pp. 17–18, "Prinzip der zeitlichen Kongruenz"). The cost objects are visits: inpatient stays, day cases, emergency visits and outpatient clinic visits. A stay is costed for the part that falls inside the year, the handbook's alternative 2 for stays that began in the previous year. An emergency visit that ends in an admission belongs to the inpatient case, as in the DRG system. The DRG view holds only cases that were admitted and discharged in the year, coded and claimed, because only these are complete. Stays that cross the start or the end of the year are costed but stay out of the DRG view.

## D-038 Full cost and InEK cost

The model reports two costs per case. The *full cost* includes depreciation and reconciles with the whole ledger (S5). The *InEK cost* leaves depreciation out: under dual financing, investment is paid by the federal states and not through DRGs, so the handbook excludes it (InEK, 2016, Anlage 2, p. 239). The InEK cost can be compared with the cost data of German hospitals. The full cost says what a treatment costs in all; it comes close to the Dutch cost price, which does include capital costs (NZa, 2023).

## D-039 Costing as dbt models

The costing layer is part of the dbt project (schema `costing`, tag `costing`), so it is built, tested and documented with the rest of the platform and appears in the lineage. Steps that need linear algebra or many joins in a loop (allocation, absorption, time-driven costing) are dbt Python models that call plain functions in `src/hdvc/costing/`; the unit tests and the evaluation call the same functions. To keep D-034, the Python models read their inputs in a fixed row order, and SQL sums of money are taken in decimal arithmetic.

## D-040 Allocation method for case costing

Cases are costed after reciprocal allocation, the handbook's *Gleichungsverfahren*. The handbook allows it or the step-down method for indirect cost centres (InEK, 2016, Kap. 5.2.1, pp. 92–94); the direct method is accepted only from hospitals taking part for the first time. Step-down allocation follows the handbook's order: the cost centre with the highest cost first. The direct and step-down methods are kept for comparison, and success criterion S5 is checked for all three. Allocation keys follow Anlagen 8 and 9 (pp. 262–263): floor area for buildings and energy, cleaned area for cleaning, full-time equivalents for administration, human resources and IT, patient days for catering, drug cost for the pharmacy, sterile units for sterile supply and cases for medical records.

## D-041 Stand-ins where the sources record no activity

Some reference quantities of Anlage 5 (p. 252) have no source in the model. (1) Physiotherapy records no sessions; its cost follows ward patient days. (2) Laboratory points are relative values set for this model, not a real fee catalogue. (3) The IT department is allocated by full-time equivalents; a real hospital might use devices or user accounts. (4) Cleaning is allocated by cleaned area, without a weight for the intensity of cleaning. (5) Medical services bought from third parties (cost-type group 6c) are treated as overhead of the cost centre that books them, not as individual costs of a case. Each stand-in is listed in the configuration and in the method document.

## D-042 Practical capacity in time-driven costing

Practical capacity is set from the resources of the hospital configuration (Kaplan & Anderson, 2004): beds, emergency cubicles and delivery rooms around the clock; day-care places from 06:00 to 22:00 on working days; elective theatres, catheter laboratories and endoscopy rooms during the session on working days, the emergency theatre around the clock; radiology as 85% of the hours its staff worked; outpatient clinics as the minutes booked. Sessions that the hospital plans not to run in the summer holidays are counted as unused capacity, not taken out of capacity: this keeps the measure simple, but it makes unused capacity look larger in summer.

## D-043 Hours on the wrong cost centre

Personnel cost follows the hours worked per cost centre (InEK, 2016, Kap. 4.2, pp. 32–36). Hours that the data-quality check Q10 flagged as booked on a cost centre the employee does not usually work on are moved to the employee's usual cost centres of the same month, in proportion to their other hours there. If the whole month was booked on a flagged cost centre, the hours go to the employee's usual cost centres of the year; only an employee without any unflagged hours in the year keeps the booking. The correction can be switched off in `config/costing.yaml` (`personnel.correct_suspect_hours`).

## D-044 The budget comes from planning runs of the same hospital

Budget against actual (D2) needs a budget that was set before the year and that the actual year can miss. The budget is the mean of three planning runs of the simulation of the same hospital, with their own seeds (`config/finance.yaml`, `budget`): an expected year, not one possible year. The planner assumes flat emergency demand and does not know of the appointment reminders decided in 2025 (D6), so the budget does not contain the effect D6 has to find. The ERP stores the budget as version B2025 with its planned activity per month, cost centre and driver, the way hospital controllers plan cost together with the activity behind it.

## D-045 Flexible budget, and why the residual is called "price and timing"

Variances follow the flexible-budget method (Horngren, Datar & Rajan, 2015, ch. 7): budget minus actual splits into a volume variance (flexible budget minus budget) and a spending variance (actual minus flexible budget). Variable lines are scaled by the actual over the planned activity of their cost centre's driver; personnel, energy, contracts and depreciation are fixed in the short run (`config/decision.yaml`, `budget_variance`). Ward stock has quantities and standard prices, so its spending variance splits into usage and a residual. The residual is not a pure price variance: wards are topped up on Mondays, Wednesdays and Fridays, so the issues booked in a month cover a slightly different span than the month's consumption. It is named `price_timing_variance` and documented as such, rather than presenting a cut-off effect as a price effect.

## D-046 Outpatient activity from the patient administration system

The actual number of clinic visits for D2 is counted from the outpatient encounters of the PAS, not from the appointments of the scheduling feed (HL7 SIU). The feed only carries appointments booked inside the simulated window, so at demo scale it misses visits booked before the window and would show clinics 19% below plan; the encounters are complete at both scales.

## D-047 Key figures with small cells suppressed

The indicator mart (`mart_kpi_month`) is in long form: period, department, indicator, with numerator, denominator and case count, so Tableau and the reports read the same number (D1). A cell with fewer than 10 cases shows no value, numerator or denominator and is flagged (`is_suppressed`), as statistical offices do with small counts (Hundepool et al., 2012). Only primary suppression is applied: a department's value could in principle be recovered from the hospital total and the other departments. The data are synthetic, so the rule is there to show the practice; a published dashboard on real data would add secondary suppression.

## D-048 Causal design for the appointment reminders

The reminders (four of ten clinics, from 1 July 2025) are evaluated with a difference-in-differences regression on a clinic x month panel with clinic and month fixed effects; the outcome is the share of appointments missed. Three choices:

- *Percentage points, not logs.* A small clinic can have a week without a missed appointment, so a logarithm does not work, and "1.5 in 100 fewer" is what a clinic manager can use.
- *Weighted by appointments.* The estimate then equals the regression on the single appointments (a test checks this), and a small clinic does not count as much as a large one.
- *Few clusters.* With ten clinics, cluster-robust t tests reject too often, so inference uses the restricted wild cluster bootstrap with Webb's six-point weights (Cameron, Gelbach & Miller, 2008; Webb, 2023; MacKinnon, Nielsen & Webb, 2023) and intervals by test inversion.

An event study tests the trends before the start. The robustness check is a synthetic control on weekly data (Abadie, Diamond & Hainmueller, 2010, demeaned as in Ferman & Pinto, 2021) for the four clinics together; the same calculation for all 210 ways to choose four of ten clinics gives its p-value. Two checks look at the patients: whether the time from booking to appointment changed, and whether older and younger patients both gained. The estimate is compared with the effect planted in the simulation (success criterion S6).

## D-049 Forecasting: a statistical model against a neural network

Daily emergency visits and emergency admissions are forecast 28 days ahead from six rolling origins (Hyndman & Athanasopoulos, 2021, ch. 5.10). Three methods compete: the seasonal naive forecast as the benchmark, SARIMAX with a yearly Fourier pair and a public-holiday regressor, and a temporal convolutional network (Bai, Kolter & Koltun, 2018) that sees the known calendar of the forecast period. Accuracy is the mean absolute scaled error (Hyndman & Koehler, 2006), and the SARIMAX intervals are checked for coverage. The network is the mean of three seeds, each trained in one thread with deterministic algorithms, so reruns give the same forecast (D-034).

## D-050 Theatre capacity in booked minutes

The master surgical schedule (D4) and the trade-off model (D5) measure theatre demand in the minutes a booking reserves: the planned procedure time, an allowance for anaesthesia induction and emergence or for preparation (`theatre.booking_allowance`), and the changeover after the case. Realised room minutes would understate the load by about a fifth (0.69 instead of 0.86 at today's setting), and D5 would predict waits far shorter than the simulation gives (D-052). For the same reason the overtime of D5 is calibrated on the overtime the platform recorded: the theatre suite moves cases that have not started late in the afternoon, which the normal model of a session's run time does not know. The changeover time per procedure comes from the procedure catalogue (`changeover_minutes` in `dim_procedure`). The schedule model assigns each specialty's sessions to weekdays to minimise the sum over wards of peak midnight census per bed (Beliën & Demeulemeester, 2007), solved to proven optimality with HiGHS.

## D-051 Elective theatre utilisation as a key figure

Theatre utilisation in D1 is the room time of elective and day-case operations over the session time of the elective rooms on working days: the theatre rooms less the one kept for emergencies, times 510 minutes. Both numbers come from the hospital configuration through dbt variables (`or_elective_rooms`, `or_session_minutes`). Overruns count as use, so the share can exceed one; changeover is not use. Sessions closed in the summer holidays stay in the denominator, as with practical capacity in L5 (D-042).

## D-052 Scenarios as a separate command, checked against the trade-off model

Scenarios (D8) re-run the whole simulation with changed parameters, three replications each with common random numbers (Law, 2015, section 11.2): every scenario uses the seeds of the baseline, so the differences are paired and their paired-t intervals (section 10.2) are narrow. They run with `hdvc scenarios`, outside `hdvc run`, because they take several full simulations; their files are not part of the run manifest. A theatre scenario adds or removes a whole room (five elective sessions a week), because the simulator opens rooms for whole working days. A fifth scenario books sessions to 95% instead of 88%, the change the D5 front recommends. The same settings are evaluated with the analytical model of D5, so the D5 approximation is tested against the simulation it approximates.

## D-053 Process mining without PM4Py

PM4Py is licensed under the AGPL-3.0, which does not fit the MIT licence of this project. The methods D7 needs (event log, directly-follows graph, variants, conformance against a designed directly-follows model, bottlenecks) are written in pandas, following van der Aalst (2016) and Leemans, Poppe & Wynn (2019). The event log is written in the case-activity-timestamp form of the XES standard (IEEE 1849-2016), so it can be opened in PM4Py, ProM or a commercial tool by whoever wants to.

## D-054 Libraries of the decision platform

The decision methods use statsmodels (SARIMAX; BSD-3-Clause), SciPy (BSD-3-Clause), HiGHS through `highspy` (MIT) for the integer program, pymoo (Apache-2.0) for NSGA-II and PyTorch on the CPU (BSD-3-Clause, with permissively licensed bundled components) for the network. All are permissive licences, listed in `THIRD_PARTY_NOTICES.md`. The wild cluster bootstrap of D6 is written here with numpy, from cluster-level sums as in Roodman et al. (2019), so it is short enough to read and is tested against statsmodels' cluster-robust covariance.

## D-055 Dispensing for patients admitted after the morning run

The pharmacy's unit-dose run leaves at a fixed morning time, and a patient admitted after it is not in it. The items of that day are dispensed on request, 30 to 120 minutes after admission, and never after discharge (a stay shorter than that gets them halfway through). Without this rule, items would be sent before the patient has arrived.

## D-056 Imaging count of the encounter fact

The column `imaging_exams` of `marts.fct_encounter` (and `finance.fin_encounter`) counts reported exams. The test `platform_encounter_counts_add_up` checks each activity count of the encounter fact (laboratory tests, imaging exams, theatre cases, implants, nursing days) against its detail table with a criterion of its own, so that a filter on a value that does not exist fails the build.

## D-057 One chart library, no tracking

The website is a static export of Next.js with TypeScript and Tailwind CSS. Charts use one library, Apache ECharts, with its SVG renderer, loaded only when a chart comes near the screen; small drawings are SVG or HTML made from the data by the page. The fonts are served with the site rather than from a font service, the build sends no telemetry (`NEXT_TELEMETRY_DISABLED=1`), and the site has no cookies or analytics, so a visit contacts no one but the web host. Markdown from the documents is rendered when the site is built, with marked. Every chart has its numbers in a table in the page's HTML. Method document: `docs/methods/L7_website.md`.

## D-058 Website figures reconcile with the model

Every figure on the website has to equal the figure in the run reports. Three totals need a rule:

1. **Case cost.** The case costing (`costing.cost_case`) keeps the cost of an emergency visit under that visit, also when it led to a stay. The export joins the emergency visit to its stay through `fct_encounter.ed_encounter_key`, as `marts.fct_case_cost` does.
2. **Deliveries.** The count is the sum of all delivery states, including deliveries that were refused at first and delivered after the error was resolved, as in the integration report.
3. **Raw layer.** The count is the number of tables with data, without the two bookkeeping tables of the loader, as in the platform report.

The export stops with an error when the cost flows or the cost parts of a group do not add up (L7, Section 3).

## D-059 Groups, not people

The data are synthetic: they describe no real person and are not personal data in the sense of the GDPR (Art. 4(1)). But a page that follows one patient through the hospital, with age, sex, the minute of arrival and record numbers, looks like an extract of personal health data. The project shows the opposite habit: privacy by design.

- The website, the dashboards and the documents show groups of patients, never one person. The example is a disease group, for instance the hip fractures of the year, counted as the data platform records them.
- No figure covers fewer than 10 cases, the threshold of the key figures (`config/decision.yaml`, `indicators.small_cell`). A smaller category is merged with its neighbour (age bands) or into "Other" (DRGs) until every category reaches it; means, medians and quantiles are taken over the whole group.
- No record number, visit number, insurance number, date of birth or time of a single person appears. HL7 and FHIR are explained by the structure of each message, field by field, not by one person's message.
- No row-level data is in the repository, not even a sample. Anyone who wants records can generate them with `hdvc run --scale demo` in about 1.5 minutes.
- The export checks every file and stops with an error when a count of cases falls under the threshold or a group's cost parts do not add up to its cost. The tests scan every file and every document for identifiers and single-patient times (`tests/test_web_export.py`).

## D-060 The website in five steps, read in depths

A visitor should see in the shortest time what the project does, and each part should be easy to read.

- The chain is told in five numbered steps (patients and systems, integration, data platform, DRG cost, decisions), on the home page and in the navigation.
- Every page has one message in plain words, one picture, and then what a manager learns from it. Every table and chart for specialists stays, folded at the end of the page. A visitor can stop after the first screen or read to the end.
- The decision step is an overview of the eight questions, with one page per question, so that each answer can be read on its own.
- Inter for text and Source Serif 4 for titles and key figures (one weight only, 21 KB; the variable font has 122 KB and would slow the first screen).
- A button on every page, "Synthetic data and Methodology", leads to the two things a visitor must not miss: every record is generated, and the methods come from published work.

Method document: `docs/methods/L7_website.md`.

## D-061 What treatment costs, and two dashboards

- **Cost only.** The project says what the treatment of a disease costs, what that cost is made of and why it varies. The claim and its payment stay in the platform as steps of the process (coding, claim, payment), whose waiting times D7 measures. Budget against actual (D2) compares spending with a plan.
- **Disease groups.** The analysis runs over 84 disease groups with plain names: a DRG without its split by complications. Three marts answer three questions (`docs/methods/L5_costing.md`, Section 8). A group, a level or an area with fewer than 10 cases has no row (D-059).
- **The stronger evidence is quoted.** The saving in waiting time is quoted everywhere from the simulation of the whole year (D8, 2.4 days) and not from the queueing formula (D5, 1.3 days).
- **Two dashboards.** The DRG cost analysis and the operations overview. The budget and the data-quality checks are on the website. Only totals and means go into a workbook, because anyone can download the data behind a workbook on Tableau Public. The website shows a picture of each dashboard and links to the workbook, not an embedded view, which would load scripts from another server.

## D-062 The evaluated change is appointment reminders

The causal question (D6) asks whether text message reminders help patients keep their appointments. Reasons: patients gain from the change that is evaluated; trials have studied it (Gurol-Urganci et al., 2013), so the size of the planted effect can be compared with published evidence; and the platform holds every appointment with its outcome, so the evaluation rests on single visits.

- **The planted effect is set low.** The review includes eight trials. In its comparison of a message with no reminder (seven studies), 79% of patients attended with a message and 68% without one, about a third fewer missed appointments, on evidence of low to moderate quality. The model plants a quarter fewer (6.0% to 4.5%), as the average over all appointments of the four clinics, with or without a message. No trial result is used beyond this.
- **Privacy.** In the scenario the message gives only the time and the place of the appointment, no speciality and no reason, and it goes only to patients who agreed to it. The model does not simulate who agreed.
- **Not modelled.** The cost of the messages, and other patients using a freed slot. A missed appointment is described by the care that did not take place, not by money lost (D-061).
- **The overtime of fuller theatre sessions stands beside the answer.** D8 recommends booking today's sessions fuller. The first question of the staff is overtime, so the website gives the simulated figure with the answer and not only in the table.

## D-063 The shortest waits are exact and the knee is not a recommendation

The knee of the D5 front is not stable: with 28 and with 29 sessions the front lies almost equally far out, so the last digits of a floating-point value can decide between them. An evolutionary search also does not always keep the best split of the sessions.

- The shortest wait for each number of sessions is therefore found by trying every split over the four specialties. The space is small enough, and the result does not depend on the search. A test compares it with the search.
- The knee is computed and reported, together with the number of settings that lie almost as far out (at least 95% of its distance), but it is not named as a recommendation.
- The conclusion of D5 does not depend on the knee: booking today's sessions fuller shortens the wait at little extra cost, and D8 confirms it with re-runs of the whole year.

## D-064 Each step says what it does, how, and where its method comes from

A visitor should see on the website itself, not only in the documents, what a step does, which method it uses, and what comes from study and what from practice.

- **One opening for every step page.** What this step does, in one or two sentences; the method in plain words, with a few figures from the run and its origin (a filled mark for the MSc in Computer Science at Leiden, an open mark for published work); the technical terms in one line; one lesson learned in practice. Then the result in one picture. The question pages of the decisions have the same form.
- **A course is named only where its material teaches the method.** Where a course gives the idea and published work the calculation, the page says so. The course table in `docs/project.md` is the only list of courses, and the website does not build if a page names a course outside it.
- **Lessons from practice are rules of work.** Each is one sentence on how such work is done, for example "Define every figure once, before departments are compared."
- **Figures are rounded once.** A figure is stored with more digits than any page shows and rounded only where it is shown, because rounding twice can move the last digit. A test fails if such a figure is stored as coarsely as it is shown.

## D-065 The operations overview asks when and where the beds run short

A page with all eleven indicators for every department would be a report, and a manager would have to look for the message.

- **One question.** On average 80% of the beds are in use, which sounds like enough room. The average hides that the hospital is short of beds in January and February, and geriatrics nearly all year. The dashboard shows this by month, then by department and month, and adds the emergency patients to expect in the next four weeks. Five tiles give the size and pace of the hospital. The eleven indicators of D1 stay on the website and in the reports.
- **Levels from a published study.** The colours change at 85% and at 90% of beds in use (Bagust, Place & Posnett, 1999). The study simulated a pool of 200 beds for emergency patients and looked at the average over a long time, so for a single month or department the levels are a guide and not a limit.
- **Counts in the file, shares in Tableau.** A click on a department must give the right shares, and a mean of shares would not. The data are therefore counts, and Tableau divides their sums. In some departments fewer than 10 patients a month come back as an emergency, so these counts are given for the year, and only the beds by month (D-059).
- **No cost on this dashboard.** What treatment costs, and why, is the subject of the other one.
- **Both workbooks from code.** One module knows the file format, and each dashboard has a module with its data and layout. Tests compare the figures with the website.
- **On the website, the dashboard is the answer to D1.** Its picture takes the place of the eleven indicators, which are folded below it with the beds of every department by month. The text above the picture says in two sentences when and where the beds run short.

## D-066 The dashboards are published and have a page of their own

A picture shows what a dashboard looks like, but not what it does.

- **Published on Tableau Public.** Both dashboards open in the browser, without an account or a download. The published workbooks are the files in `bi/dashboards/`.
- **One page for both.** It gives each dashboard its question, its answer, what it shows and what it helps to decide. The home page leads to it before the five steps, and the cost page and the page about the beds (D1) link to it.
- **Still no embedded view.** The website loads nothing from Tableau. A link opens the dashboard in a new tab (D-061).

## D-067 The glucose code fits its unit

The laboratory reports glucose in mmol/L, an amount of substance per volume. The LOINC code used at first, 2345-7, stands for a mass per volume, as in mg/dL. The code is now 14749-6, glucose in moles per volume in serum or plasma. The full year was run again and all HL7 messages were validated again. The code stands in the source data, so the run has a new number; no result has changed.

## D-068 The same run has the same number in every folder

The run number is a hash over the data files of a run. It also covered a working file of dbt, the tool that builds the data platform, and dbt writes the path of the project folder into that file. In another folder the same run therefore had another number.

- **Working files are left out.** The number now covers the data files only.
- **The test uses a second folder.** It runs the model again from a copy of the project in another folder and compares every file.
- **The library versions still count.** Another version of a library can write the same rows into a file with other bytes. The number is therefore only the same with the same versions, and the text now says so.

## References

- van der Aalst, W. M. P. (2016). *Process Mining: Data Science in Action* (2nd ed.). Springer.
- Abadie, A., Diamond, A., & Hainmueller, J. (2010). Synthetic control methods for comparative case studies: Estimating the effect of California's tobacco control program. *Journal of the American Statistical Association*, 105(490), 493–505.
- Bagust, A., Place, M., & Posnett, J. W. (1999). Dynamics of bed use in accommodating emergency admissions: stochastic simulation model. *BMJ*, 319(7203), 155–158. https://doi.org/10.1136/bmj.319.7203.155
- Bai, S., Kolter, J. Z., & Koltun, V. (2018). An empirical evaluation of generic convolutional and recurrent networks for sequence modeling. arXiv:1803.01271.
- Bauer, A., Leucker, M., & Schallhart, C. (2011). Runtime verification for LTL and TLTL. *ACM Transactions on Software Engineering and Methodology*, 20(4), 14.
- Beliën, J., & Demeulemeester, E. (2007). Building cyclic master surgery schedules with leveled resulting bed occupancy. *European Journal of Operational Research*, 176(2), 1185–1204.
- Cameron, A. C., Gelbach, J. B., & Miller, D. L. (2008). Bootstrap-based improvements for inference with clustered errors. *Review of Economics and Statistics*, 90(3), 414–427.
- Eastlake, D., & Panitz, A. (1999). *Reserved Top Level DNS Names*. RFC 2606. https://doi.org/10.17487/RFC2606
- Fellegi, I. P., & Sunter, A. B. (1969). A theory for record linkage. *Journal of the American Statistical Association*, 64(328), 1183–1210.
- Ferman, B., & Pinto, C. (2021). Synthetic controls with imperfect pretreatment fit. *Quantitative Economics*, 12(4), 1197–1221.
- Gurol-Urganci, I., de Jongh, T., Vodopivec-Jamsek, V., Atun, R., & Car, J. (2013). Mobile phone messaging reminders for attendance at healthcare appointments. *Cochrane Database of Systematic Reviews*, 2013(12), CD007458. https://doi.org/10.1002/14651858.CD007458.pub3
- Hawkins, R. C. (2007). Laboratory turnaround time. *Clinical Biochemist Reviews*, 28(4), 179–194.
- HL7 International. *HL7 Version 2.5.1*, chapter 2: sections 2.9.2–2.9.3 (acknowledgement modes), table 0200 (name type), table 0357 (message error condition codes).
- Horngren, C. T., Datar, S. M., & Rajan, M. V. (2015). *Cost Accounting: A Managerial Emphasis* (15th ed.). Pearson.
- Hundepool, A., Domingo-Ferrer, J., Franconi, L., Giessing, S., Schulte Nordholt, E., Spicer, K., & de Wolf, P.-P. (2012). *Statistical Disclosure Control*. Wiley.
- Hyndman, R. J., & Athanasopoulos, G. (2021). *Forecasting: Principles and Practice* (3rd ed.). OTexts. https://otexts.com/fpp3/
- Hyndman, R. J., & Koehler, A. B. (2006). Another look at measures of forecast accuracy. *International Journal of Forecasting*, 22(4), 679–688.
- IEEE (2016). *IEEE Standard for eXtensible Event Stream (XES) for Achieving Interoperability in Event Logs and Event Streams*, IEEE 1849-2016.
- IHE International (2024). *IHE Pathology and Laboratory Medicine (PaLM) Technical Framework, Volume 2a*, Revision 11.0. https://profiles.ihe.net/PaLM/
- IHE International. *IHE Radiology (RAD) Technical Framework, Volume 2*, Revision 23.0. https://profiles.ihe.net/RAD/
- InEK, DKG, GKV-Spitzenverband, PKV (2016). *Kalkulation von Behandlungskosten: Handbuch zur Anwendung in Krankenhäusern*, Version 4.0. Siegburg: InEK.
- ISO/IEC 7812-1:2017. *Identification cards — Identification of issuers — Part 1: Numbering system* (Annex B, Luhn formula).
- Kaplan, R. S., & Anderson, S. R. (2004). Time-driven activity-based costing. *Harvard Business Review*, 82(11), 131–138.
- Law, A. M. (2015). *Simulation Modeling and Analysis* (5th ed.). McGraw-Hill.
- Leemans, S. J. J., Poppe, E., & Wynn, M. T. (2019). Directly follows-based process mining: Exploration & a case study. *International Conference on Process Mining (ICPM)*, 25–32.
- Linacre, R., et al. (2022). Splink: Free software for probabilistic record linkage at scale. *International Journal of Population Data Science*, 7(3).
- Luhn, H. P. (1960). *Computer for verifying numbers*. US Patent 2,950,048.
- MacKinnon, J. G., Nielsen, M. Ø., & Webb, M. D. (2023). Cluster-robust inference: A guide to empirical practice. *Journal of Econometrics*, 232(2), 272–299.
- NEMA. *DICOM PS3.5: Data Structures and Encoding*, Annex B (UIDs). https://www.dicomstandard.org
- NZa (2023). *Beleidsregel Kostprijsmodel zorgproducten medisch-specialistische zorg*, BR/REG-23152. Staatscourant 2023, 12816.
- Regulation (EU) 2016/679 (General Data Protection Regulation), Article 5.
- Roodman, D., Nielsen, M. Ø., MacKinnon, J. G., & Webb, M. D. (2019). Fast and wild: Bootstrap inference in Stata using boottest. *Stata Journal*, 19(1), 4–60.
- Webb, M. D. (2023). Reworking wild bootstrap-based inference for clustered errors. *Canadian Journal of Economics*, 56(3), 839–858.
