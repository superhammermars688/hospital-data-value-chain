# L6 Decision platform

**In one paragraph.** Layer L6 turns the data platform (L4) and the full-cost system (L5) into answers to eight questions a hospital's management asks: how are we doing (D1), where are we off budget and why (D2), how many emergency patients will come in the next four weeks (D3), how should theatre sessions be spread over the week so the wards stay level (D4), what does shorter waiting cost (D5), did appointment reminders help patients keep their appointments (D6), how do patients really move through the hospital and where do they wait (D7), and what would change with more theatre time or shorter stays (D8). Each question has a method from the literature and a check. Because the hospital is simulated, some checks compare the answer with the truth: the causal estimate of D6 must contain the effect planted in the simulation (success criterion S6), and the analytical model of D5 is tested against re-runs of the simulation in D8. Key figures and budget variances are dbt marts, so Tableau and the reports read the same numbers; the other methods write tables to `data/<scale>/decision/`.

Code: `src/hdvc/decision/` (Python), `dbt/models/decision/` (SQL marts, schema `marts`). Configuration: `config/decision.yaml`, the budget in `config/finance.yaml`. Output: `data/<scale>/decision/` (CSV and Parquet), the marts in the BI export, reports `data/<scale>/reports/decision.md` and `scenarios.md`. Run: `hdvc run` (L1 to L6), `hdvc decide` (L6 on a finished run), `hdvc scenarios` (D8). Dashboards: `bi/dashboards/`.

| Module | Question | Method |
|---|---|---|
| `dbt/models/decision/mart_kpi_month.sql`, `review.py` | D1 How is the hospital doing? | 11 indicators by month and department, small cells suppressed |
| `mart_activity_month.sql`, `mart_budget_variance.sql`, `review.py` | D2 Where are we off budget? | Flexible budget; volume, spending, usage, price-and-timing variances |
| `forecast.py` | D3 How many emergency patients next month? | Seasonal naive, SARIMAX, temporal convolutional network; rolling origins; MASE |
| `theatre.py` | D4 How should sessions be spread over the week? | Mixed-integer master surgical schedule, HiGHS |
| `tradeoff.py` | D5 What does shorter waiting cost? | Queueing approximation calibrated on the data; NSGA-II Pareto front; exact shortest waits |
| `causal.py`, `stats.py` | D6 Did the appointment reminders work? | Difference-in-differences, wild cluster bootstrap, event study, synthetic control, checks for patients |
| `process.py` | D7 How do patients move, where do they wait? | Event log, directly-follows graph, variants, conformance, bottlenecks |
| `scenarios.py` | D8 What if? | Re-runs of the simulation with common random numbers |
| `report.py`, `__init__.py` | | Reports and the runner |

Results quoted below are from the full-scale run (seed 2025, analysis year 2025). The demo scale (January 2025) runs D1, D2 and D7 and reports that D3 to D6 need a year of data.

---

## 1. From data to decisions

```mermaid
flowchart LR
    P["Data platform L4<br/>facts and marts"] --> K["D1 key figures<br/>mart_kpi_month"]
    C["Full cost L5<br/>case cost, rates"] --> K
    B["ERP budget B2025<br/>cost and activity plan"] --> V["D2 budget against actual<br/>mart_budget_variance"]
    P --> V
    P --> F["D3 forecast"]
    P --> S["D4 session schedule"]
    C --> S
    S --> T["D5 cost against waiting"]
    P --> T
    P --> D["D6 causal evaluation"]
    P --> M["D7 process mining"]
    T -. checked by .-> X["D8 scenarios<br/>re-run the simulation"]
    C --> BI["Tableau dashboards"]
    K --> BI
    F --> BI
```

Every method reads only what a hospital would have: the marts of the platform and the costs of L5. The truth of the simulation is read in two places only, to grade the answers: S6 (the planted effect of the appointment reminders) and D8 (which re-runs the simulation itself).

## 2. D1 Key figures

**Indicators.** Eleven indicators, defined once in `bi/metrics.yaml` with their sources: inpatient discharges, average length of stay, bed occupancy at midnight, emergency visits, case-mix index, emergency readmissions within 30 days, median wait for an elective admission, outpatient no-shows, theatre room minutes per case, elective theatre session utilisation and cost per DRG case (InEK cost, L5).

**Mart.** `mart_kpi_month` holds one row per period, department and indicator, with value, numerator, denominator and the number of cases behind it, at four levels: month and department, month for the hospital, year and department, year for the hospital (SQL `grouping sets`). Medians are computed separately, as they do not add up. Theatre utilisation is a hospital figure only: sessions are not owned by departments in the source data (D-051).

**Small cells.** A cell with fewer than 10 cases keeps its row but loses its value, numerator and denominator, and is flagged `is_suppressed` (Hundepool et al., 2012; D-047). At full scale no cell is that small (0 of 1,222 cells), nor in the demo month (0 of 188); the rule matters for finer cuts and for smaller hospitals.

**Results, hospital, 2025.**

| Indicator | Value | Indicator | Value |
|---|---:|---|---:|
| Inpatient discharges | 17,853 | Readmission within 30 days | 7.9% |
| Average length of stay | 5.7 days | Median wait, elective | 13.0 days |
| Bed occupancy | 79.9% | Outpatient no-shows | 5.7% |
| Emergency visits | 41,345 | Room minutes per case | 77 |
| Case-mix index | 1.005 | Elective session utilisation | 62.1% |
| Cost per DRG case | 3,980 EUR | | |

Session utilisation counts room time only. The calibration target of L1 (C-05) counts room time with changeover and reaches 0.72; GIRFT's "touch time" leaves changeover out, as this indicator does, and the sessions closed in the summer holidays stay in the denominator (D-051).

**When and where the beds run short.** The yearly average hides the winter and the differences between departments. Occupancy is 89.9% in January and 91.7% in February, and 69% in August; from 90% on an acute hospital can expect regular bed shortages, and risks begin above about 85% (Bagust, Place & Posnett, 1999). The study simulated 200 beds for emergency patients over a long time, so for one month or one department these levels are a guide, not a limit. Geriatrics is at 85% or more in eleven months of the year, paediatrics and obstetrics in none. The operations overview shows this by month and department (Section 10).

**Checks.** The dbt test `decision_kpi_consistent` recomputes discharges, length of stay and cost per DRG case for the hospital year directly from the facts and requires the mart to agree; it also checks that no suppressed cell shows a number and no shown cell has fewer than 10 cases.

## 3. D2 Budget against actual

**The budget.** A budget must be set before the year and must be able to miss. It is planned with the hospital's own model: three planning runs of the simulation with their own seeds, averaged (D-044). The plan expects flat emergency demand and knows nothing of the appointment reminders decided in 2025. The ERP stores it as version B2025 with two tables: cost per month, cost centre and account, and the activity behind it per month, cost centre and driver.

**Drivers.** Each cost centre has one activity driver (`config/decision.yaml`, `budget_variance.drivers`): patient days for wards and intensive care, visits for the emergency department and the clinics, day cases, theatre minutes for the theatres and anaesthesia, procedures for the catheter laboratory and endoscopy, deliveries, laboratory tests, imaging exams, and hospital patient days for catering and cleaning. The actual activity (`mart_activity_month`) uses the same definitions as the plan, from the platform's facts. Ward stock has a driver per item (`item:<code>`), so its quantities can be compared item by item.

**Variances** (Horngren, Datar & Rajan, 2015, ch. 7). For each month, cost centre and account, with budget $B$, planned activity $P$, actual activity $A$ and actual cost $C$:

$$
\text{flexible budget } F = \begin{cases} B \cdot A/P & \text{variable account, } P > 0 \\ B & \text{otherwise} \end{cases}
\qquad
\underbrace{C - B}_{\text{total}} = \underbrace{F - B}_{\text{volume}} + \underbrace{C - F}_{\text{spending}}
$$

For ward stock (account 6620) the spending variance splits by item $i$, with planned quantity $q_i^P$, actual quantity $q_i^A$ and standard price $p_i$:

$$
\text{usage} = \sum_i \left(q_i^A - q_i^P \frac{A}{P}\right) p_i, \qquad \text{price and timing} = \text{spending} - \text{usage}.
$$

The residual is called price *and timing* because ward stock is topped up on Mondays, Wednesdays and Fridays: a month's issues cover a slightly different span than its consumption (D-045). Signs are actual minus plan, so a positive variance is cost above plan.

**Results, 2025.**

| | EUR |
|---|---:|
| Budget | 129,577,105 |
| Flexible budget | 129,746,715 |
| Actual | 129,818,831 |
| Total variance | +241,726 (+0.19%) |
| Volume | +169,610 |
| Spending | +72,115 |
| of which ward stock, usage | -21,635 |
| of which ward stock, price and timing | -10,411 |

Activity came close to plan: patient days -0.2%, emergency visits -0.3%, theatre minutes +2.3%, procedures in the catheter laboratory and endoscopy +3.4%. The volume variance is mostly material on these lines. Personnel is fixed and 215,492 EUR over plan, which is where a controller would look: physician salaries on wards 2A and 2B and nursing salaries on wards 1A and 4A are above plan, the laboratory and paediatric nursing below. The largest single line is favourable: drugs in the day care unit, 116,689 EUR below what the day cases justified.

Ward stock is the one account with quantities and standard prices per item, so its spending splits further. Both parts are small against a flexible budget of 4.56 million EUR (usage -0.5%, price and timing -0.2%), and in neither half of the year is a ward more than 3% away from the quantities its patient days justify.

**Checks.** The dbt test `decision_budget_variance_adds_up` requires: no duplicate lines; total = volume + spending and spending = usage + price and timing on every line; volume 0 on fixed lines; the mart's budget equals the ERP budget; the mart's actual equals the ledger cost of the period.

## 4. D3 Forecasting the emergency demand

**Data.** Daily emergency-department visits and emergency admissions from the platform, from 1 November 2024 (the first day the simulation records) to 31 December 2025, with the public holidays of the hospital's calendar.

**Methods.**

- *Seasonal naive*: every day of the next four weeks repeats the same weekday of the last week. It is the benchmark a method must beat.
- *SARIMAX* (Hyndman & Athanasopoulos, 2021, ch. 9): a seasonal ARIMA on the weekly cycle with exogenous regressors, a yearly sine-cosine pair and a public-holiday dummy. The order is chosen by AIC among five candidates on the first training window and kept. Intervals of 80% and 95% come from the model.
- *Temporal convolutional network* (Bai, Kolter & Koltun, 2018): causal dilated convolutions (dilations 1, 2, 4, 8; kernel 3; 16 channels) over the last 56 days of the scaled series and the calendar; a head combines the last state with the known calendar of the 28 days ahead and outputs all 28 days at once. Trained with Adam on the mean absolute error for 300 epochs; the forecast is the mean of three seeds. Each training runs in one thread with deterministic algorithms, the trainings run in parallel processes, so a rerun gives the same numbers.

**Evaluation** (Hyndman & Athanasopoulos, 2021, section 5.10). Six rolling origins, the last six 28-day blocks of the data (from 17 July to 31 December 2025). Each block is forecast from all days before it. The score is the mean absolute scaled error, MAE over the in-sample MAE of the seasonal naive method (Hyndman & Koehler, 2006): below 1 is better than the naive method.

**Results.**

| Series | Model | MASE | MAE | Bias | 80% / 95% coverage |
|---|---|---:|---:|---:|---|
| ED visits | seasonal naive | 0.891 | 10.6 | -1.0 | |
| ED visits | **SARIMAX** (1,0,0)(0,1,1)7 | **0.708** | 8.4 | -2.4 | 80% / 94% |
| ED visits | TCN | 0.785 | 9.3 | +0.8 | |
| Emergency admissions | seasonal naive | 0.929 | 6.0 | -0.1 | |
| Emergency admissions | **SARIMAX** (1,0,1)(1,1,1)7 | **0.749** | 4.8 | -1.6 | 81% / 95% |
| Emergency admissions | TCN | 0.885 | 5.7 | +1.4 | |

SARIMAX wins on both series, and its intervals cover what they promise. The network beats the benchmark but not the statistical model: with about 400 days of history there are few independent training windows, and the series is close to what SARIMAX assumes (weekly pattern, a smooth yearly cycle, Poisson-like noise). In the M4 competition, too, the pure machine-learning methods did not beat the statistical benchmarks (Makridakis, Spiliotis & Assimakopoulos, 2018). For staffing, the useful output is the SARIMAX interval: its upper 95% bound says how many patients to be ready for on a busy day.

## 5. D4 Master surgical schedule

**Question.** Elective operations decide when surgical patients arrive on the wards. A specialty that operates late in the week fills its ward over the weekend. How should each specialty's sessions be spread over Monday to Friday so that the wards stay level? (Beliën & Demeulemeester, 2007; review: Cardoen, Demeulemeester & Beliën, 2010.)

**Data from the platform.** The booked minutes of each specialty per week: planned procedure minutes, an allowance of 25 minutes for anaesthesia induction and emergence (5 minutes without anaesthesia), and the changeover after the case from the procedure catalogue (D-050). The sessions a specialty needs at 85% fill (C-05) follow from them. The elective inpatients per session, and for each unit the nights a patient spends there by day relative to the operation (pre-operative night, ward, intensive care), from the ward stays. The baseline census of each unit by weekday from all other patients. Beds per unit.

**Model.** With $x_{s,d}$ the sessions of specialty $s$ on weekday $d$, $c_s$ patients per session, $q_{s,u}(k)$ nights on unit $u$ on day $k$ after the operation and $B_{u,t}$ the baseline:

$$
E_{u,t} = B_{u,t} + \sum_s \sum_d x_{s,d}\, c_s \sum_k q_{s,u}(k)\, [\, (d + k) \bmod 7 = t \,]
$$

$$
\min \sum_u \frac{\text{peak}_u}{\text{beds}_u} \quad \text{s.t.} \quad \text{peak}_u \ge E_{u,t}\ \forall u,t; \quad \sum_d x_{s,d} = n_s; \quad \sum_s x_{s,d} \le \text{rooms}; \quad 0 \le x_{s,d} \le 3,\ \text{integer}.
$$

The week is cyclic: a Friday patient who stays four nights is on the ward on Monday. The current pattern (each specialty's recorded weekday shares applied to the same sessions) is evaluated with the same model, and the model's census for it is compared with the census the platform recorded. Solved with HiGHS (Huangfu & Hall, 2018) to a proven optimum (gap 0).

**Results.** Booked demand needs 27 sessions a week at 85% fill (obstetrics and gynaecology 4, orthopaedics 11, general surgery 7, urology 5), against 30 staffed (6 elective rooms on 5 days). The bed model reproduces the recorded census with a mean absolute error of 0.18 beds. The optimal schedule lowers the surgical peaks a little (W4B 34.8 to 34.6 beds, W5A 19.3 to 18.9, W5B 18.4 to 17.7) and leaves the medical wards unchanged. The medical wards (W1A to W3B) run at 89% to 92% of their beds at the weekly peak, and their load comes from emergencies, which no theatre schedule can move. To keep their peak at 85%, W1A and W1B would need 37 beds instead of 34. The maternity and gynaecology ward W5B peaks at 61%. The useful answer is therefore not the schedule but the comparison: beds, not sessions, limit the medical side.

## 6. D5 Cost against waiting time

**Question.** The elective theatre capacity is set by two choices: how many sessions each specialty gets per week ($n_s$) and how full a session is booked (booking fill $f$, one rule for all specialties). More sessions cost money; fuller sessions shorten the queue but run late more often. What is the best that can be had on cost, waiting time and overtime together?

**Model** (per week, calibrated on the platform's data). Demand $\lambda_s$ in booked minutes (as in D4); load $\rho_s = \lambda_s / (n_s f \cdot 510)$.

- *Waiting time*: $W_s = w_s^0 + \beta\, \rho_s / (1 - \rho_s)$, demand-weighted over specialties. $w_s^0$ is the minimum notice before an operation, from the shortest recorded waits; the second term is the heavy-traffic form of Kingman's approximation for a queue (Kingman, 1961). $\beta$ (0.59 days) is calibrated so that today's setting gives the waits the platform recorded.
- *Overtime*: a booked session holds $k = f \cdot 510 / \bar b_s$ cases ($\bar b_s$ the mean booked minutes per case). Its run time is taken as normal with mean $k \bar u_s$ and variance $k \sigma_s^2$ from the recorded room time and changeover per case; the expected overrun is the normal loss $\sigma\,[\varphi(z) - z(1 - \Phi(z))]$ beyond the session end. Sessions used per week: $n_s \min(\rho_s, 1)$.
- *Cost*: sessions times the capacity cost of a session (5,342 EUR, from the theatre and anaesthesia rates of L5) plus overtime at 1.5 times the same rate per minute.

**Search.** NSGA-II (Deb et al., 2002) in pymoo (Blank & Deb, 2020): population 100, 200 generations; sessions per specialty from its minimum to 1.2 times today's, fill from 0.70 to 0.95; settings that load any specialty above 0.97 are infeasible. The knee of the front, the point farthest beyond the plane through the extreme points after scaling each objective to [0, 1] (Das, 1999; Branke et al., 2004), is reported for information only: where several settings are almost equally good, its place is not firm (D-063). The front itself is searched; the shortest wait for each number of sessions in the table below is exact, because the number of ways to split the sessions over four specialties is small enough to try every one.

**Overtime calibration.** Uncalibrated, the normal-loss model predicts 7.0 hours of overtime a week for today's setting; the platform recorded 1.6 (the last elective patient out of each room after 16:30, over the year). The theatre suite moves a case that has not started by late afternoon to another day, so long overruns are rarer than the model expects. The overtime term is scaled by the factor 0.23 that makes today's setting give the recorded overtime, as $\beta$ does for the wait.

**Results.** Today's setting (30 sessions, fill 0.88) has a load of 0.86, a predicted mean wait of 15.2 days and 1.6 hours of overtime a week, at 161,803 EUR a week. The front shows that the booking rule matters more than the number of sessions:

| Sessions a week | Booking fill | Cost per week (EUR) | Shortest mean wait (days) | Overtime (h/week) | Highest load |
|---:|---:|---:|---:|---:|---:|
| 27 | 95% | 146,806 | 18.3 | 2.7 | 95% |
| 28 | 95% | 152,149 | 15.3 | 2.7 | 89% |
| 29 | 95% | 157,491 | 14.5 | 2.7 | 86% |
| 30 | 95% | 162,834 | 13.9 | 2.7 | 84% |
| 33 | 95% | 178,861 | 13.2 | 2.7 | 80% |
| 39 | 95% | 210,916 | 12.5 | 2.7 | 63% |
| *today: 30* | *88%* | *161,803* | *15.2* | *1.6* | *86%* |

Booking the same 30 sessions to 95% instead of 88% would shorten the mean wait from 15.2 to 13.9 days for about one hour more overtime a week. With 28 sessions booked to 95% the wait would be 15.3 days, about the same as today, at a capacity cost 9,654 EUR a week lower (6.0%). The knee of the front lies at these 28 sessions, but it is not firm: four settings with 28 to 30 sessions lie almost as far out, so no single setting is recommended. Below 28 sessions the wait rises steeply, because the queue is close to full; above 33, each extra session buys little. The saving of a session is a capacity cost, not cash: it is saved only if its staff and room are used elsewhere or no longer paid (Kaplan & Anderson, 2004).

**Check against the simulation.** The model is an approximation of a queue; D8 re-runs the hospital for five settings, among them the fuller booking the front points to (Section 9).

## 7. D6 Causal evaluation of the appointment reminders

**Question.** From 1 July 2025 four of the ten outpatient clinics (cardiology, gastroenterology, paediatrics and urology) send a text message before the appointment. Did it help patients keep their appointments? The evaluation reads only what the hospital's own documentation says: which clinics, and since when (`config/decision.yaml`, `causal.programme`). The effect planted in the simulation is used only for the S6 check. In the scenario the message gives only the time and the place, and goes only to patients who agreed to it (D-062).

**Panel.** Clinic x month, January to December 2025: the share of the appointments that were missed, from `fct_appointment` (outcome attended or no-show; 153,484 appointments). Four clinics with reminders, six others.

**Design** (Angrist & Pischke, 2009, ch. 5). A two-way fixed-effects regression of the share on clinic and month fixed effects and the treatment indicator, weighted by the number of appointments. The weighting gives the same estimate as a regression on the single appointments; a test checks this. Effects are differences of shares, in percentage points (pp): logarithms would fail in a week without a missed appointment (D-048).

**Inference with 10 clusters.** Errors are clustered by clinic. With few clusters the cluster-robust (CR1) t test rejects too often (Cameron, Gelbach & Miller, 2008; MacKinnon, Nielsen & Webb, 2023). The p-value comes from the restricted wild cluster bootstrap: residuals under the null, Webb's six-point weights per cluster (Webb, 2023), 9,999 replications, computed from cluster-level sums (Roodman et al., 2019). The 95% interval inverts this test by bisection. The CR1 interval with $t(G-1)$ is shown beside it. Two Monte Carlo checks are in the tests (`tests/test_decision.py`): on 200 panels with 12 clusters and no effect the bootstrap rejects at close to the nominal 5%; on 100 artificial sets of ten clinics, without an effect and with the planted one, the estimate is right on average and about nine in ten or more of the intervals contain the truth.

**Diagnostics.**

- *Event study*: one coefficient per month relative to June 2025. The joint test of the five months before the start gives bootstrap p = 0.133 (CR1 F test: p = 0.0024), although April on its own differs from June (-1.5 pp [-2.9, -0.2], CR1); a linear trend before the start is +0.00 pp a month [-0.33, +0.39], p = 1.000.
- *Synthetic control* (Abadie, Diamond & Hainmueller, 2010): the four clinics together against a weighted mix of the six others, fitted on the 25 weeks before the start and demeaned (Ferman & Pinto, 2021). The same calculation for all 210 ways to choose four of the ten clinics gives the p-value: the share of choices with an effect at least as large.
- *Checks for patients*: the days from booking to appointment, and the missed appointments of older (from 65 years) and younger patients, with the same design.

**Results.**

| Method | Effect | 95% interval | p |
|---|---:|---|---:|
| Difference-in-differences (120 clinic-months) | -1.77 pp | [-2.34, -1.36] wild bootstrap | 0.0005 |
| same, CR1 t interval | | [-2.21, -1.33] | |
| Synthetic control (weekly) | -1.63 pp | 210 choices of clinics | 0.005 |
| **Planted in the simulation** | **-1.50 pp** | | |

In plain numbers: after the start 4.3% of the 28,792 appointments in the four clinics were missed; without the message it would have been 6.1%. That is 29% fewer missed appointments, about 509 more visits in six months [390, 674].

| Check | Before, clinics with reminders | Effect | 95% interval |
|---|---:|---:|---|
| Appointments missed, patients from 65 years (9 clinics) | 6.5% | -2.38 pp | [-3.06, -1.92] |
| Appointments missed, younger patients | 6.2% | -1.48 pp | [-2.31, -0.60] |
| Days from booking to appointment | 31.4 days | +0.18 days | [-0.33, +0.62] |

S6 is met: the interval contains the planted effect, and the estimate is 0.27 pp away from it. The booking times did not change, so the gain does not come from appointments made at shorter notice, and no age group missed more appointments than before. The effect looks larger for older than for younger patients, but that difference is chance: the simulation lowers the risk by the same quarter at every age. A hospital could not know this, which is why results for parts of a group should be read with care. The direction agrees with the trials: in the Cochrane review of text-message reminders, patients who got one attended more often than patients without (risk ratio 1.14, Gurol-Urganci et al., 2013). The planted effect was set below theirs (D-062).

## 8. D7 Process mining

**Event log.** One case per inpatient stay or day case discharged in 2025; an emergency admission starts with its emergency-department visit. Activities from the platform: ED arrival, triage, admission, each move into a unit (ward, intensive care, day care, delivery suite), the start of each theatre, endoscopy, catheter-laboratory or imaging procedure, discharge, discharge letter signed, coding finished, claim submitted, paid or refused. Repeats of the same activity in a row are merged. The log has the case-activity-timestamp form of the XES standard (IEEE, 2016): 26,025 cases, 229,374 events, 17 activities.

**Methods** (van der Aalst, 2016; for hospitals, Mans, van der Aalst & Vanwersch, 2015). The directly-follows graph with frequency, median and 90th-percentile time of each step (Leemans, Poppe & Wynn, 2019); variants per pathway; conformance of each complete case against the designed pathway (allowed starts, ends and directly-follows steps), as case fitness and step fitness; the slowest common steps of each stage as bottlenecks. Implemented in pandas, without PM4Py, whose AGPL licence does not fit this project (D-053).

**Results.**

| Pathway | Complete cases | Fitting | Most frequent deviation |
|---|---:|---:|---|
| Birth | 1,372 | 87.8% | coded before the letter was signed (166) |
| Day case | 7,472 | 69.6% | an overnight stay on a ward (1,347) |
| Elective admission | 3,591 | 86.9% | coded before the letter was signed (460) |
| Emergency admission | 11,010 | 87.4% | coded before the letter was signed (1,337) |

The deviations are process findings, not data errors. Three in ten day cases leave the designed pathway, most often because the patient stayed overnight on a ward. In one complete case in eight (2,933 of 23,445), coding was finished before the physician signed the discharge letter, so the coder worked from the record without the physician's summary.

The slow steps are administrative: from a signed letter to finished coding takes a median of 205 hours (90th percentile 390), from claim to payment 113 hours, from coding to claim 98 hours. From discharge to payment takes a median of 21 days (90th percentile 29 days), and the wait for coding is the largest part of it. Clinical standards: 82.3% of the operated hip fractures were in theatre within 36 hours of arrival in the emergency department (median 23.7 hours). The target is the NHS best-practice tariff's, which stops the clock at the start of anaesthesia; the log records the entry into the theatre, where the model's anaesthesia begins (NHS England, 2021); NICE CG124 asks for surgery on the day of, or the day after, admission. 63.2% of the emergency admissions reached the ward within four hours of arrival (median 3.3 hours; NHS four-hour standard).

## 9. D8 Scenarios

**Design.** Each scenario changes parameters of the hospital and re-runs the simulation of the year, three times, with the seeds of the baseline (common random numbers; Law, 2015, section 11.2). The difference to the baseline is taken pair by pair, with a 95% paired-t interval (section 10.2); with three pairs the t quantile is 4.30, so only clear effects show. The outcomes are read from the simulation itself: re-running the source systems, the platform and the costing for each replication would add time and nothing to these operational measures. Five settings:

- *baseline*: the hospital as it is;
- *one room more* and *one room fewer*: 8 or 6 theatre rooms, one of them for emergencies (35 or 25 elective sessions a week instead of 30; the simulator opens rooms for whole working days);
- *booking to 95%*: elective sessions booked to 95% of their time instead of 88%, the change the D5 front points to;
- *stays 10% shorter*: the median length of stay of every inpatient group times 0.9.

**Results** (mean of three runs; in brackets the paired difference to the baseline and its 95% interval):

| Measure | Baseline | One room more | One room fewer | Booking to 95% | Stays 10% shorter |
|---|---:|---:|---:|---:|---:|
| Wait, surgical specialties, mean (days) | 15.8 | 12.6 (−3.2 [−4.4, −2.1]) | 45.6 (+29.8 [+23.8, +35.8]) | 13.4 (−2.4 [−3.2, −1.5]) | 15.6 (−0.2 [−0.4, −0.1]) |
| Wait for planned care, 90th percentile (days) | 20.1 | 14.5 | 63.5 | 16.2 | 19.8 |
| Planned operations in the main theatres | 5,165 | +14 [−44, +71] | −784 [−939, −630] | +1 [−77, +79] | −6 [−67, +55] |
| Theatre overtime (h/week) | 1.7 | −0.3 [−1.0, +0.3] | −0.8 [−1.0, −0.6] | +0.2 [−0.1, +0.4] | −0.8 [−1.2, −0.4] |
| Bed occupancy at midnight | 80.6% | −0.5 pp | −2.3 pp [−3.3, −1.3] | −0.7 pp | −7.5 pp [−8.8, −6.2] |
| Unit-days at 95% of beds or more | 26.2% | −0.9 pp | −3.5 pp [−4.9, −2.2] | −1.5 pp | −14.1 pp [−17.6, −10.6] |
| Admitted ED patients within 4 hours | 62.9% | −0.6 pp | +1.5 pp | +0.7 pp | +7.3 pp [+2.8, +11.8] |
| Admitted ED patients waiting over 1 hour for a bed | 16.4% | −0.3 pp | −2.6 pp [−3.7, −1.6] | −1.0 pp | −10.0 pp [−13.6, −6.5] |
| Ledger cost (EUR) | 129,893,467 | −37,284 | −780,259 | −67,506 | −587,015 [−764,591, −409,439] |

Full table: `data/full/reports/scenarios.md`.

**Reading.**

- *Theatre capacity shortens the queue; it does not add volume.* One room more cuts the surgical wait by 3.2 days but adds no operations: the demand is the same, it is served sooner. The ledger hardly moves because the simulation keeps staff fixed; the room's cost is the capacity cost of five sessions, about 26,700 EUR a week (D5).
- *One room fewer has no steady state.* The booked demand is 103% of what 25 sessions hold. The queue grows through the year: the mean surgical wait triples, and 784 operations are not done by the end of the year. The lower ledger cost is the cost of the operations not done.
- *Fuller booking works.* At the same 30 sessions, booking to 95% cuts the surgical wait by 2.4 days with no clear rise in overtime or cancellations: the change D5 points to holds in the simulation.
- *Shorter stays relieve the emergency side.* With stays 10% shorter, the days on which a unit is 95% full fall from 26% to 12%, the share of admitted emergency patients who wait over an hour for a bed falls by 10 points and the four-hour share rises by 7 points. The elective queue hardly changes. This agrees with D4: the medical wards are limited by beds, not by theatre time.

**Check of the D5 approximation** (surgical specialties):

| Scenario | Sessions | Booking fill | Load | Wait, D5 | Wait, simulated | Overtime, D5 | Overtime, simulated |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baseline | 30 | 88% | 86% | 15.2 | 15.8 | 1.6 | 1.7 |
| One room more | 35 | 88% | 74% | 13.2 | 12.6 | 1.6 | 1.3 |
| One room fewer | 25 | 88% | 103% | no steady state | 45.6 | 1.6 | 0.9 |
| Booking to 95% | 30 | 95% | 80% | 13.9 | 13.4 | 2.7 | 1.9 |
| Stays 10% shorter | 30 | 88% | 86% | 15.2 | 15.6 | 1.6 | 0.9 |

Where the load is below one, the D5 wait is within 0.7 days of the simulation, also for the fuller booking it was not calibrated on. Its overtime is too high for the fuller booking, because the model does not know the late-afternoon rule, and it misses the lower overtime with shorter stays, probably because fewer operations then start late waiting for a bed, which the model does not represent either. Beyond capacity the approximation has no answer, and says so; the simulation shows what happens.

The check also shows why demand has to be counted in booked minutes (D-050). Counted as the room time the cases used, without the anaesthesia allowance and the changeover that a booking reserves, today's load would be about 0.69 instead of 0.86, and the predicted wait with one room fewer 19 days, where the simulation gives 46.

## 10. Dashboards

Two Tableau dashboards belong to the model (`bi/dashboards/`); `hdvc export-tableau` writes both workbooks. The DRG cost analysis (L5) shows what the treatment of a disease costs and why. The operations overview (D1, D3) shows when and where the beds run short, and how many emergency patients to expect in the next four weeks; a click on a department shows its own figures (D-065). Each has three charts and answers one question. They read small tables of counts, totals and means, never single cases, and define every measure as `bi/metrics.yaml` does, so a number on a dashboard equals the number in this document and in the reports (D-061).

## 11. Reproducibility

Every query has an explicit order; sums of money are decimal; the bootstrap, NSGA-II, the solver (one thread, fixed seed) and the network (one thread per training, deterministic algorithms, fixed seeds) are seeded. Two runs with the same seed give the same tables. At full scale L6 takes about 2.5 minutes on an 8-core laptop, of which the network trainings take 2; D8 takes about 3 to 4 minutes more (15 simulation runs, four at a time).

## 12. Limitations

- **One hospital, one year.** Forecasts are evaluated on six blocks of one year; a second winter would test the yearly cycle properly.
- **The budget is the model's own forecast.** Real budgets carry negotiation and policy; here the plan is the mean of planning runs, so the variances are mostly chance.
- **D4 schedules sessions, not surgeons.** Surgeon availability is a single cap of three sessions per specialty and day.
- **D5 is a steady-state approximation.** It ignores the seasons, the late-afternoon rule, cancellations and the beds; D8 shows how far it is off (within 0.7 days on the wait, too high on overtime).
- **D8 has three replications per scenario.** Common random numbers make the paired differences precise enough for the large effects; small ones stay inside their intervals.
- **D6 has four treated clinics.** The bootstrap keeps the test honest but cannot make a small sample precise. The clinics were not drawn at random, so the result rests on the trends before the start being alike.
- **D7 checks against a designed pathway written for this model**, not a clinical guideline.

## References

- van der Aalst, W. M. P. (2016). *Process Mining: Data Science in Action* (2nd ed.). Springer.
- Abadie, A., Diamond, A., & Hainmueller, J. (2010). Synthetic control methods for comparative case studies: Estimating the effect of California's tobacco control program. *Journal of the American Statistical Association*, 105(490), 493–505.
- Angrist, J. D., & Pischke, J.-S. (2009). *Mostly Harmless Econometrics: An Empiricist's Companion*. Princeton University Press.
- Bagust, A., Place, M., & Posnett, J. W. (1999). Dynamics of bed use in accommodating emergency admissions: stochastic simulation model. *BMJ*, 319(7203), 155–158. https://doi.org/10.1136/bmj.319.7203.155
- Bai, S., Kolter, J. Z., & Koltun, V. (2018). An empirical evaluation of generic convolutional and recurrent networks for sequence modeling. arXiv:1803.01271.
- Beliën, J., & Demeulemeester, E. (2007). Building cyclic master surgery schedules with leveled resulting bed occupancy. *European Journal of Operational Research*, 176(2), 1185–1204.
- Blank, J., & Deb, K. (2020). pymoo: Multi-objective optimization in Python. *IEEE Access*, 8, 89497–89509.
- Branke, J., Deb, K., Dierolf, H., & Osswald, M. (2004). Finding knees in multi-objective optimization. *Parallel Problem Solving from Nature – PPSN VIII*, LNCS 3242, 722–731.
- Cameron, A. C., Gelbach, J. B., & Miller, D. L. (2008). Bootstrap-based improvements for inference with clustered errors. *Review of Economics and Statistics*, 90(3), 414–427.
- Cardoen, B., Demeulemeester, E., & Beliën, J. (2010). Operating room planning and scheduling: A literature review. *European Journal of Operational Research*, 201(3), 921–932.
- Das, I. (1999). On characterizing the "knee" of the Pareto curve based on normal-boundary intersection. *Structural Optimization*, 18(2–3), 107–115.
- Deb, K., Pratap, A., Agarwal, S., & Meyarivan, T. (2002). A fast and elitist multiobjective genetic algorithm: NSGA-II. *IEEE Transactions on Evolutionary Computation*, 6(2), 182–197.
- Ferman, B., & Pinto, C. (2021). Synthetic controls with imperfect pretreatment fit. *Quantitative Economics*, 12(4), 1197–1221.
- Gurol-Urganci, I., de Jongh, T., Vodopivec-Jamsek, V., Atun, R., & Car, J. (2013). Mobile phone messaging reminders for attendance at healthcare appointments. *Cochrane Database of Systematic Reviews*, (12), CD007458. https://doi.org/10.1002/14651858.CD007458.pub3
- Horngren, C. T., Datar, S. M., & Rajan, M. V. (2015). *Cost Accounting: A Managerial Emphasis* (15th ed.). Pearson.
- Huangfu, Q., & Hall, J. A. J. (2018). Parallelizing the dual revised simplex method. *Mathematical Programming Computation*, 10(1), 119–142.
- Hundepool, A., Domingo-Ferrer, J., Franconi, L., Giessing, S., Schulte Nordholt, E., Spicer, K., & de Wolf, P.-P. (2012). *Statistical Disclosure Control*. Wiley.
- Hyndman, R. J., & Athanasopoulos, G. (2021). *Forecasting: Principles and Practice* (3rd ed.). OTexts. https://otexts.com/fpp3/
- Hyndman, R. J., & Koehler, A. B. (2006). Another look at measures of forecast accuracy. *International Journal of Forecasting*, 22(4), 679–688.
- IEEE (2016). *IEEE Standard for eXtensible Event Stream (XES) for Achieving Interoperability in Event Logs and Event Streams*, IEEE 1849-2016.
- Kaplan, R. S., & Anderson, S. R. (2004). Time-driven activity-based costing. *Harvard Business Review*, 82(11), 131–138.
- Kingman, J. F. C. (1961). The single server queue in heavy traffic. *Mathematical Proceedings of the Cambridge Philosophical Society*, 57(4), 902–904.
- Law, A. M. (2015). *Simulation Modeling and Analysis* (5th ed.). McGraw-Hill.
- Leemans, S. J. J., Poppe, E., & Wynn, M. T. (2019). Directly follows-based process mining: Exploration & a case study. *International Conference on Process Mining (ICPM)*, 25–32.
- MacKinnon, J. G., Nielsen, M. Ø., & Webb, M. D. (2023). Cluster-robust inference: A guide to empirical practice. *Journal of Econometrics*, 232(2), 272–299.
- Makridakis, S., Spiliotis, E., & Assimakopoulos, V. (2018). The M4 Competition: Results, findings, conclusion and way forward. *International Journal of Forecasting*, 34(4), 802–808.
- Mans, R. S., van der Aalst, W. M. P., & Vanwersch, R. J. B. (2015). *Process Mining in Healthcare: Evaluating and Exploiting Operational Healthcare Processes*. Springer.
- NHS England (2021). *2021/22 National Tariff Payment System*, Annex DtC: Guidance on best practice tariffs, section 10.2 (fragility hip fracture). https://www.england.nhs.uk/wp-content/uploads/2021/03/21-22NT_Annex-DtC-Best-practice-tariffs.pdf
- NICE (2011). *Hip fracture: management*. Clinical guideline CG124 (last updated 2023). https://www.nice.org.uk/guidance/cg124
- Roodman, D., Nielsen, M. Ø., MacKinnon, J. G., & Webb, M. D. (2019). Fast and wild: Bootstrap inference in Stata using boottest. *Stata Journal*, 19(1), 4–60.
- Webb, M. D. (2023). Reworking wild bootstrap-based inference for clustered errors. *Canadian Journal of Economics*, 56(3), 839–858.
