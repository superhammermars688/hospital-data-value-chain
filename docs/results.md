# Results in detail

The figures behind the [README](../README.md): the full year 2025, model run `513ee03e9b32`. Every figure is written by the model; the method documents explain how. The website shows the same results as pictures.

## The hospital

The **Synthetic General Hospital** is a fictional general hospital in a fictional EU member state: 334 ward beds in 11 wards, 16 intensive-care beds, 7 operating rooms, an emergency department, a day care unit and ten outpatient clinics, with 1,326 employees (1,099 full-time equivalents).

| In 2025 | |
|---|---:|
| Inpatient stays | 17,853 |
| Day cases | 8,173 |
| Emergency department visits | 41,345 |
| Outpatient visits | 144,723 |
| Laboratory results | 704,535 |
| Imaging exams | 65,855 |
| Total cost (ledger) | EUR 129.8 million |
| Records in the source systems (whole extract) | 3.36 million in 37 tables |

## Calibration

The simulated year is checked against 15 targets set from public statistics (Eurostat, OECD, Destatis, NHS England) or marked as assumptions. All 15 are inside their bands. The values are measured in the simulation itself, before the systems record it, and scaled to a year of average length. They can therefore differ a little from the counts above and from the website, which come from the records.

| Target | Value | Band |
|---|---:|---|
| Mean length of stay (days) | 5.68 | 5.0 – 7.5 |
| Ward bed occupancy | 0.80 | 0.70 – 0.88 |
| Emergency share of inpatients | 0.69 | 0.55 – 0.80 |
| ED median stay (hours) | 2.71 | 2.0 – 5.0 |
| Elective operating-room utilisation | 0.72 | 0.65 – 0.90 |
| 30-day emergency readmission | 0.082 | 0.06 – 0.13 |
| In-hospital mortality | 0.028 | 0.015 – 0.035 |
| Winter / summer admissions | 1.25 | 1.08 – 1.35 |
| Personnel share of cost | 0.64 | 0.56 – 0.68 |
| Cost per inpatient case (EUR) | 6,753 | 5,000 – 7,500 |

The remaining targets, with definitions and sources, are in the [calibration register](calibration_register.md).

## What makes the data realistic

- **Queues, not random rows.** Patients compete for cubicles, beds, ICU places and operating rooms, so winter peaks, outlier placements, cancelled operations and waiting lists arise from the simulation itself.
- **Systems that disagree.** The laboratory has its own patient numbers and runs on UTC; the pharmacy still uses some retired ward codes; finance knows cost centres only by number; energy is metered per building zone.
- **Interfaces that fail.** The EPR refuses laboratory results for patients without a medical record number; staff clear the error queue in office hours; a certificate renewal, a system update and engine maintenance hold messages for minutes to hours.
- **Known errors.** Ten kinds of data defect (duplicate patients, late discharges, unit errors, duplicate results and others) are planted at known rates and logged, so the data platform can be scored on what it finds.
- **A hidden effect.** From July 2025 four outpatient clinics send a text message before the appointment, and a quarter fewer appointments are missed (−1.50 percentage points). The decision layer recovers the effect from the data alone: −1.77 points, 95% interval −2.34 to −1.36.

## Integration

The systems exchange **HL7 v2.5.1** messages through a simulated integration engine, as in a real hospital, and claims go to the insurer as **FHIR R4**. Full scale, from the warm-up in November 2024 to the extract in January 2026:

| | |
|---|---:|
| Real-time interfaces (channels, links) | 10, 23 |
| HL7 v2 messages and FHIR claims | 1.46 million in 14 message types |
| Deliveries, with acknowledgement and latency | 3.67 million |
| Results refused by the EPR (unknown patient), in the error queue | 6,103 |
| Daily and monthly file transfers | 1,789 files |
| FHIR R4 resources in the Bulk Data export, all valid | 3.92 million |
| Planted interface outages, visible in the monitoring | 3 |

Every message parses, all 1.43 million HL7 messages pass strict validation against the HL7 v2.5.1 message structures (`hl7apy`), and every FHIR resource validates against the official FHIR R4 schema. See [L3 Integration](methods/L3_integration.md).

## Data platform

Everything the interfaces delivered by the extract date lands in a raw layer exactly as received; a layered warehouse is then built with **dbt on DuckDB**, the pattern hospitals run on Snowflake, Databricks or Microsoft Fabric. The messages are parsed in SQL, times harmonised to UTC, the records of one patient linked across systems by a probabilistic patient index, every identifier replaced by a keyed pseudonym, and the result published as a star schema for BI tools. Because the simulation knows what really happened, the platform can be scored. Full scale:

| | |
|---|---:|
| Raw layer | 6.0 million rows in 35 tables |
| dbt build: models and data tests, all passing (including L5 and L6) | 159 and 179 |
| Patient index: candidate pairs from MinHash/LSH out of 9.28 × 10⁹ | 350,115 |
| Automatic links (match probability ≥ 0.99), all correct | 814 |
| Planted data defects found by 18 quality checks (success criterion S4) | recall 0.994, precision 0.996 |
| Business rules in metric temporal logic, rule instances checked | 7 rules, 4.85 million |
| Planted interface outages found by the rule monitor, with the right scope | 3 of 3 |
| BI export for Tableau (CSV and Parquet, data and metric dictionary, including L5 and L6) | 51 tables, 4.02 million rows |

Analytical tables hold pseudonyms and the year of birth only, and a test scans them for source identifiers. Column lineage traces each key indicator back to the raw message field it comes from. Reruns give byte-identical output. See [L4 Data platform](methods/L4_data_platform.md) and the [BI layer](../bi/README.md).

## Full-cost system

The general ledger of the year is turned into a cost for every visit, following the German InEK calculation handbook: personnel cost follows the hours staff worked, energy the zone meters, indirect cost centres are allocated to clinical ones (direct, step-down and reciprocal methods side by side), and each clinical cost centre's cost goes to the visits by InEK's reference variables, with drugs, implants and sets charged to the case that used them. Time-driven activity-based costing and a per-diem method run beside it. Because the simulation knows where staff really worked and where energy was really used, the costing can be checked against the truth. Full scale:

| | |
|---|---:|
| Ledger of the costing year | EUR 129.8 million |
| Success criterion S5: ledger = cases + unused capacity + not attributable, for 4 methods | difference EUR 0.00 |
| Personnel cost on the wrong cost centre: as paid, then by hours worked | 15.0% → 0.1% |
| Energy cost on the wrong cost centre: by floor area, then by zone meters | 19.8% → 6.8% |
| DRG cases costed; disease groups | 25,462; 84 |
| Disease groups that make up half of the full cost of these cases | 15 |
| Per-diem cost against bottom-up cost, mean deviation per case | 40.8% |
| Unused capacity found by time-driven ABC | EUR 25.5 million |

The results answer three questions for every disease group: where the cost goes, what one case is made of, and why the same disease varies. Pneumonia is the largest group (1,046 cases, EUR 5.8 million); with major complications a case costs EUR 7,060 instead of 4,253. An InEK cost matrix and a reconciliation that a dbt test checks to the cent stand behind them. The model is about cost only (D-061). See [L5 Full-cost system](methods/L5_costing.md).

## Decision platform

The platform and cost data are turned into answers to eight management questions, each with a method from the literature and a check. Key figures and budget variances are dbt marts, so the reports and the Tableau dashboards read the same numbers. Because the hospital is simulated, two answers can be graded against the truth: the causal estimate must contain the effect planted in the data (success criterion S6), and the analytical capacity model is tested against re-runs of the simulation. Full scale:

| Question | Method | Result |
|---|---|---|
| D1 How is the hospital doing? | 11 indicators by month and department, cells under 10 cases suppressed | occupancy 79.9%, length of stay 5.7 days, cost per DRG case EUR 3,980 |
| D2 Where are we off budget? | Flexible budget: volume, spending, usage and price-and-timing variances | +EUR 241,726 (+0.19%): volume +169,610, spending +72,115 |
| D3 How many emergency patients next month? | Seasonal naive, SARIMAX and a temporal convolutional network, six rolling origins | SARIMAX best: MASE 0.71 (network 0.79, naive 0.89); 95% intervals cover 94% |
| D4 How should theatre sessions be spread over the week? | Mixed-integer master surgical schedule (HiGHS), proven optimal | 27 sessions needed of 30 staffed; medical wards are limited by beds, not sessions |
| D5 What does shorter waiting cost? | Queueing model calibrated on the data, NSGA-II Pareto front | Booking sessions to 95% instead of 88% cuts the wait more cheaply than adding sessions |
| D6 Did appointment reminders help patients keep their appointments? | Difference-in-differences with a wild cluster bootstrap, event study, synthetic control, checks for patients | 4.3% missed instead of 6.1%: −1.77 percentage points [−2.34, −1.36]; true −1.50 (S6 met) |
| D7 How do patients move, where do they wait? | Event log, directly-follows graph, conformance against designed pathways | 82% of the operated hip fractures were in theatre within 36 h; coding takes a median 205 h |
| D8 What if? | Re-runs of the simulation with common random numbers | D5 within 0.7 days of the simulation; one room fewer: surgical wait 15.8 → 45.6 days; stays 10% shorter: days at ≥95% occupancy 26% → 12% |

See [L6 Decision platform](methods/L6_decisions.md) and the [dashboards](../bi/dashboards/README.md).
