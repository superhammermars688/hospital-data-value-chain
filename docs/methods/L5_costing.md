# L5 Full-cost system

**In one paragraph.** Layer L5 answers the question hospital boards ask most often and that is hardest to answer: what does a patient cost? It takes the general ledger of the costing year from the data platform (L4) and passes every euro through three steps. Cost types go to the cost centres where the resources were used, personnel by the hours staff worked and energy by meters and floor area. Indirect cost centres (buildings, cleaning, administration, IT, pharmacy, sterile supply) are allocated to the clinical ones, by the direct, step-down and reciprocal methods side by side. The clinical cost centres' costs then go to the visits that used them, by the reference variables of the German InEK calculation handbook (InEK, 2016). Time-driven activity-based costing (Kaplan & Anderson, 2004) and a top-down per-diem method (Tan et al., 2009) run beside it. The result is a cost for every visit, an InEK cost matrix, the cost of every disease group (what it adds up to, what one case is made of and why cases differ) and the cost of unused capacity. Because the simulation (L1) knows where staff really worked and where energy was really used, the model can also say how much cost each step puts in the wrong place. No euro gets lost: for every method, ledger = cases + unused capacity + cost not attributable to a visit, to the cent (success criterion S5).

Code: `src/hdvc/costing/` (Python), `dbt/models/costing/` (SQL and Python models, schema `costing`; marts in schema `marts`). Configuration: `config/costing.yaml`. Output: the `costing` schema of the warehouse, the cost marts in the BI export (`data/<scale>/bi/`), report `reports/costing.md`. Run: `hdvc run` (L1 to L6) or `hdvc costing` (L5 only, on a finished run).

| Module | Role |
|---|---|
| `allocation.py` | Key matrices; direct, step-down and reciprocal allocation |
| `primary.py` | Step 1: personnel by hours worked, social contributions by staff group, energy by meters and area; accounts to cost-type groups |
| `cases.py` | Reference quantities per visit, InEK absorption, individual costs, time-driven costing, practical capacity |
| `model.py` | The table functions behind the five dbt Python models |
| `evaluate.py`, `report.py` | Checks against the truth of the simulation, S5, run report |
| `dbt/models/costing/*.sql` | Ledger, hours, keys and activity of the costing year, taken from the platform |
| `dbt/models/costing/marts/` | Case costs, cost matrix, DRG costs, allocation, reconciliation (S5) |

---

## 1. Why hospitals cost cases, and how

A hospital's ledger says what was spent on salaries, drugs or energy, and on which cost centre it was booked. It does not say what a hip replacement or a pneumonia cost. That question matters for three reasons. Payers set prices from case costs: in Germany the InEK derives the DRG relative weights each year from the case costs of a sample of calculation hospitals, and in the Netherlands the NZa sets regulated tariffs from the cost prices of providers (NZa, 2023). Hospitals need case costs to see what each treatment takes, where in the hospital that cost arises, and why two patients with the same disease differ. And cost per case over a full cycle of care is the denominator of value in health care (Kaplan & Porter, 2011).

Two families of methods exist. **Top-down** methods divide a total by a simple measure of output: cost per day or per admission. They are cheap and need little data, but treat every day and every patient alike. **Bottom-up** methods (micro-costing) follow resources to the patient: minutes of staff, minutes of theatre, items of drugs and implants. They are more precise and need detailed activity data (Tan et al., 2009). Full-cost (absorption) systems such as InEK's sit in between: they keep the logic of cost centres and allocate every euro, but distribute each cost centre's cost by a measure of the patient's use.

Time-driven activity-based costing (TDABC) asks a different question: what does one minute of a resource cost when the resource is used at its practical capacity? Its rate is the cost of the capacity supplied divided by the practical capacity in minutes; a patient pays for the minutes used, and what nobody used is reported as unused capacity instead of being spread over the patients who came (Kaplan & Anderson, 2004). Keel et al. (2017) review its use in health care. This model runs it for a whole hospital, beside InEK, on the same data.

```mermaid
flowchart LR
    GL["General ledger<br/>cost types x cost centres"] --> S1["Step 1<br/>personnel by hours worked<br/>energy by meters and area"]
    S1 --> S2["Step 2<br/>indirect -> direct cost centres<br/>direct, step-down, reciprocal"]
    S2 --> S3["Step 3 (InEK)<br/>reference variables per<br/>cost-centre and cost-type group"]
    S2 --> TD["Time-driven ABC<br/>rate per minute of capacity"]
    IND["Individual costs<br/>drugs, implants, sets"] --> S3
    IND --> TD
    S3 --> CASE["Cost per visit and case<br/>cost matrix, disease groups"]
    TD --> CASE
    TD --> UNUSED["Unused capacity"]
    ACT["Activity from L4<br/>stays, minutes, tests, exams"] --> S3
    ACT --> TD
```

## 2. Costing year and cost objects

**Costing year.** Costs and activity come from the same year (InEK, 2016, Kap. 3.4, pp. 17–18): the analysis year of the run (2025 at full scale, January 2025 at demo scale). The ledger is taken for the months of the year; every activity measure is cut at its start and end, so a stay that began before 1 January carries only its days in the year, the handbook's alternative 2 for such stays.

**Cost objects.** The model costs visits, the units the source systems record: inpatient stays, day cases, emergency visits and outpatient clinic visits. A *case* is the unit of the DRG system, what a claim is written for. An emergency visit that ends in an admission belongs to the inpatient case it led to (`ed_encounter_key` in `fct_encounter`), as in the DRG system; other visits are cases of their own. The DRG view covers the cases that were admitted and discharged in the year, coded, grouped and claimed (D-037).

**Inputs from the platform.** The costing reads only the analytical layer of L4, never the truth of the simulation:

| Model | Content |
|---|---|
| `cost_ledger` | General-ledger postings of the year (personnel, material, other, depreciation) |
| `cost_staff_hours` | Hours worked per employee, month and cost centre (roster), with the Q10 correction (Section 3.1) |
| `cost_personnel_key` | Payroll cost and employer contributions per employee and month, spread by the hours |
| `cost_energy_key` | Monthly zone meters (electricity, heat) spread over the cost centres of a zone by floor area |
| `cost_activity` | Per visit and cost centre: time in the unit, nursing minutes, ICU severity, theatre and anaesthesia minutes, interventions, imaging and laboratory work, clinic minutes |
| `cost_individual` | Drugs dispensed for a named patient, implants and procedure sets issued to a case |
| `cost_allocation_base` | Key quantities: floor area, hours, patient days, sterile units, cases, booked clinic minutes |

## 3. Step 1: cost types to cost centres

### 3.1 Personnel

The ledger books salaries on the cost centre that pays the employee. Staff do not all work there: surgeons paid by their ward operate in the theatres, internists cover the emergency department, physicians of the wards hold the outpatient clinics. InEK requires the cost of the four clinical services, physicians, nursing, medical-technical and functional service, to follow the time worked, ideally from staff-level time records (*mitarbeiterbezogene Zeiterfassung*; InEK, 2016, Kap. 4.2, pp. 32–36). The model does exactly that: the payroll cost of each employee and month is spread over the cost centres in proportion to the hours of the roster. Administrative and service staff stay where they are paid.

Employer social contributions (account 6100) are booked as one amount per cost centre. They are split over staff groups in proportion to the employer contributions in the payroll of the same cost centre and month, and then follow their staff group.

Rosters have errors. The data platform's check Q10 flags hours booked on a cost centre where the employee does not usually work (L4, Section 6). Before spreading, these hours are moved back to the employee's usual cost centres of the month, or of the year if the whole month was booked on a flagged cost centre (D-043).

### 3.2 Energy

Electricity and heat are booked centrally on facilities. Anlage 9 (p. 263) names consumption, or floor area, as the key. The model has both: monthly meters per building zone, and within a zone the floor area of each cost centre. Energy goes first to zones by their meters, then to the cost centres of a zone by area.

### 3.3 Cost-type groups

Each account is mapped to an InEK cost-type group, as Anlage 4.1 (pp. 243–247) maps the German hospital chart of accounts (KHBV):

| Group | Content | Accounts in the model |
|---|---|---|
| 1, 2, 3 | Physicians, nursing, medical-technical and functional service | 6000, 6010 and agency nursing 6050, 6020; social contributions by staff group |
| 4a, 4b | Drugs, as overhead or as individual cost | 6600 drugs, 6601 blood products |
| 5 | Implants | 6610 |
| 6a, 6b | Other medical supplies, as overhead or individual cost | 6620 ward stock, 6630 procedure sets, 6640 reagents, 6650 contrast media |
| 6c | Medical services bought from third parties | 6660 (in the emergency department: patient transport, group 7) |
| 7, 8 | Medical and non-medical infrastructure | Maintenance of medical equipment 7200 (7); administration, service staff, energy, cleaning, IT, insurance (8) |
| dep | Depreciation | 7600, 7610, 7620 |

Costs that reach a direct cost centre through allocation become group 7 (from medical infrastructure: pharmacy, sterile supply, medical records) or group 8 (from non-medical infrastructure), whatever their account (Anlage 4.1, introduction). Depreciation stays its own group, *dep*: InEK leaves investment costs out (Anlage 2, p. 239), because in Germany the federal states pay for investment and DRG payments for operating costs. The model keeps both views (D-038): the *full cost* includes depreciation and reconciles with the whole ledger, the *InEK cost* leaves it out.

## 4. Step 2: indirect cost centres to direct ones

The hospital has nine indirect cost centres: facilities, cleaning, catering, administration, human resources and IT (non-medical infrastructure), and pharmacy, sterile supply and medical records (medical infrastructure). They also serve each other: cleaning cleans the pharmacy, IT supports administration. Three textbook methods handle these mutual services differently (Horngren, Datar & Rajan, 2015, ch. 15).

Let *S* be the matrix of key shares: row *i* holds the shares in which indirect cost centre *i* sends its cost to the other indirect cost centres (block S<sub>ss</sub>) and to the direct ones (block S<sub>sf</sub>); each row sums to one. *C* is the vector of primary costs of the indirect cost centres after step 1.

- **Direct method** (*Anbauverfahren*). Flows between indirect cost centres are ignored; each sends its primary cost to the direct cost centres only, with its shares rescaled to them.
- **Step-down method** (*Stufenleiterverfahren*). Indirect cost centres are closed one after another; a closed centre receives nothing more. The order matters. The handbook prescribes it: the cost centre with the highest cost first (InEK, 2016, Kap. 5.2.1, p. 92).
- **Reciprocal method** (*Gleichungsverfahren*). All mutual services are taken into account by solving the linear system

  x = C + S<sub>ss</sub><sup>T</sup> x, that is (I − S<sub>ss</sub><sup>T</sup>) x = C,

  where x<sub>i</sub> is the total cost of indirect cost centre *i* including what it received. The direct cost centres then receive S<sub>sf</sub><sup>T</sup> x. Every indirect cost centre sends a positive share to the direct cost centres, so S<sub>ss</sub> is strictly substochastic, I − S<sub>ss</sub><sup>T</sup> is invertible and the solution is unique.

All three methods conserve the total: everything the indirect cost centres hold ends up on direct cost centres. InEK accepts the step-down or the reciprocal method, and the direct method only from hospitals taking part for the first time (p. 94). Cases are costed after the reciprocal method; the other two are kept for comparison (D-040).

**Keys** (Anlagen 8 and 9, pp. 262–263), all built from the data of the year:

| Indirect cost centre | Key | Source in the platform |
|---|---|---|
| Facilities | Floor area | Area register of the facilities system |
| Cleaning | Cleaned area (floor area without plant rooms) | Area register |
| Catering | Patient days | Ward and ICU stays |
| Administration, human resources, IT | Full-time equivalents (hours worked after step 1) | Roster |
| Pharmacy | Primary drug cost | Ledger after step 1 |
| Sterile supply | Sterile units issued | Materials management (procedure sets) |
| Medical records | Inpatient and day cases | Patient administration |

The outpatient clinics are an *abzugrenzende Kostenstelle*: ambulatory care is outside the DRG scope, so they receive their share of indirect costs but never send.

## 5. Step 3: InEK case costing

After step 2, each direct cost centre *c* holds a pool of cost per cost-type group *g*. InEK distributes each pool by a reference variable (*Bezugsgröße*, Anlage 5, p. 252) that measures how much a case used the cost centre: rate = pool / sum of the reference quantities of all visits; a visit's cost = its quantity × rate.

| Cost centre (group) | Reference variable in the model |
|---|---|
| Normal wards (01) | Physicians, functional service, infrastructure: patient days. Nursing, ward-stock drugs and supplies: nursing minutes of the nursing classification (PPR minutes) |
| Intensive care (02) | ICU hours weighted by the visit's mean severity score relative to the unit's mean |
| Day care unit (01) | Hours in the unit |
| Theatres (04) | Physicians: incision-to-closure time × simultaneity factor 1 + set-up time. Functional service: the same with factor 2 (Anlage 5, footnote 5: "in der Regel 2"). Other groups: time in the room |
| Anaesthesia (05) | Time in the room of cases under general or spinal anaesthesia |
| Delivery suite (06) | Hours in the delivery suite |
| Catheter laboratory (07), endoscopy (08) | Intervention time |
| Radiology (09) | Points of the imaging catalogue (here its standard minutes) |
| Laboratory (10) | Points of a laboratory catalogue (relative values set for the model) |
| Physiotherapy (12) | Ward days (no sessions are recorded; D-041) |
| Emergency department (13) | Hours in the department |
| Outpatient clinics | Booked minutes of attended appointments |

A missing incision time (the planted defect behind check Q08) is imputed from the mean ratio of incision-to-closure time to room time of the same procedure.

**Individual costs** (*Einzelkosten*, Kap. 6.2.1; Anlage 10, p. 264) go to the case that used them, at the documented price: a drug dispensed for a named patient becomes group 4b when its cost for the visit reaches 300 EUR ("teure Medikamente ab 300 € Kosten pro Fall"); implants group 5; procedure sets issued to a case group 6b. They leave the pool of the cost centre that booked them, so nothing is counted twice. Where the documented value on a cost centre exceeds its ledger, it is scaled down to the ledger. Implants are individual by nature, so the ledger of the implant account is scaled to them in full.

The result is the **InEK cost matrix**: for every case, cost by cost-centre group (rows) and cost-type group (columns). It is the format in which calculation hospitals deliver their data, and the format in which InEK publishes its results per DRG (`marts.fct_case_cost_matrix`, `marts.mart_cost_matrix`).

Cost that has no visit to go to (here, laboratory work for tests the platform could not link to a visit) is reported as *not attributable to a visit*. It is small, and it is kept, not spread, so that S5 can show it.

## 6. Time-driven activity-based costing

TDABC runs on the same pools after the reciprocal allocation. For each cost centre with a time-based resource, the *capacity cost* is its full cost without materials and individual costs: cost-type groups 1, 2, 3, 7, 8 and depreciation. The rate per minute is capacity cost / practical capacity; a visit is charged its minutes × rate. Materials (4a to 6c) follow use as in InEK.

**Practical capacity** comes from the resources of the hospital configuration (D-042):

| Cost centre | Capacity | Minutes used (time equation) |
|---|---|---|
| Wards, intensive care | Beds × 24 hours × days of the year | Time in the unit |
| Emergency department | Cubicles × 24 hours × days | Time in the department |
| Delivery suite | Delivery rooms × 24 hours × days | Time in the suite |
| Day care unit | Places × 16 hours (06:00–22:00) × working days | Time in the unit |
| Theatres | Elective rooms × session × working days + emergency rooms × 24 hours × days | Time in the room + changeover time of the procedure |
| Anaesthesia | As theatres | Time in the room under general or spinal anaesthesia |
| Catheter laboratory, endoscopy | Rooms × session × working days | Time in the room + changeover time |
| Radiology | 85% of the hours its functional staff worked | Standard examination minutes |
| Outpatient clinics | Booked appointment minutes | Minutes of attended appointments |

An empty bed-hour counts as unused: the hospital pays for the bed whether or not it is used. For staff, Kaplan and Anderson (2004) put practical capacity at about 80% to 85% of the theoretical one, nearer 80% for people, because of breaks, training and meetings. The model starts from the hours worked, without holidays and sick leave, and takes 85% of them, an assumption at the upper end of that range. The laboratory and physiotherapy record no times; they keep the InEK result and report no unused capacity.

Unused capacity = capacity cost − minutes used × rate. It is not loaded onto patients: the TDABC case cost is lower than the InEK cost, and the difference sits on the line *unused capacity* of the reconciliation.

## 7. Top-down per diem

The simplest method divides the InEK cost of all DRG cases by their days (at least one day per case) and charges each case its days × this one hospital-wide rate. It needs nothing but the ledger and the length of stay, and is still used where activity data are missing; Tan et al. (2009) compare such top-down estimates with bottom-up ones. In this model the comparison shows what the per diem misses: surgical cases, with short stays and expensive theatres, come out too cheap, medical cases with long and light stays too expensive (Section 11).

## 8. Disease groups

A manager or a doctor thinks in diseases, not in 169 DRGs. A **disease group** here is a DRG without the letter that splits it by complications or other illnesses (`base_drg` in `dim_drg`): S0421A, S0421B and S0421C are one group, "Pneumonia". The plain names are set in `config/syndrg.yaml` (`plain_names`). Three marts answer three questions, for the cases that were admitted and discharged in the year, coded and grouped:

| Question | Mart | Content |
|---|---|---|
| Where does the cost go? | `mart_disease_cost` | Cases, mean stay, full cost, share of the cost of all DRG cases and running share, mean cost and quartiles, ranked by full cost |
| What is one case made of? | `mart_disease_cost_area` | Mean cost per case in seven areas of the hospital: ward, theatre and anaesthesia, intensive care, heart catheter laboratory, delivery suite, diagnostics and therapy, emergency department. The areas fold the cost-centre groups of the InEK matrix |
| Why does the same disease vary? | `mart_disease_cost_level` | Cases, mean stay, mean cost and quartiles by level of complications: none (split letter C), some (B), major (A) |

The amounts are full cost (InEK, reciprocal allocation, with depreciation). `mart_drg_cost` still gives every DRG with the mean cost by every method.

**Small groups.** A disease group, or a level of one, with fewer than 10 cases counts in the totals but has no row of its own (D-059). The same holds for an area that fewer than 10 cases of a group used: a few intensive-care days after a gallbladder removal would otherwise point to a handful of patients. The test `costing_disease_cost_adds_up` requires the totals to equal the case costs, and the areas shown to add up to the mean cost, less only what is left out for small numbers (for the 20 largest groups never more than 2%).

**Cost only.** The view stops at cost: what the treatment of a disease costs, what that cost is made of and why it varies (D-061).

## 9. Comparison: the Dutch cost-price model

The Netherlands takes a different route to the same end. The NZa sets the tariffs of the regulated segment of medical specialist care "op basis van werkelijke kostprijzen van instellingen" (NZa, 2023, art. 4): cost prices calculated after the fact and attributed to care products (DBC *zorgproducten*), which are built from care activities (*zorgactiviteiten*).

| | Germany (InEK) | Netherlands (NZa) |
|---|---|---|
| Unit of costing | Case (DRG) | Care product, built from care activities |
| Who calculates | A sample of calculation hospitals | Providers; the NZa collects their cost prices |
| Capital costs | Excluded (paid by the federal states) | Included: depreciation, rent, energy and financing costs of buildings |
| Method rules | Detailed: cost centres, keys, reference variables, cost matrix | The policy rule sets the scope and cost categories, not an allocation method |
| Excluded | Non-DRG services, investment | Costs paid outside care products: academic component, availability payments, training funds |

The model's *full cost* is close to the Dutch scope (it includes depreciation; its ledger has no financing costs), its *InEK cost* to the German one. The method of steps 1 to 3 would serve both.

## 10. Checks

**S5: no euro lost.** `marts.mart_cost_reconciliation` gives, for each of the four methods (InEK after direct, step-down and reciprocal allocation, and TDABC):

1. ledger of the costing year;
2. to 5. cost of inpatient cases, day cases, emergency visits without admission and outpatient clinic visits;
6. unused capacity (TDABC only);
7. cost not attributable to a visit;
8. difference = line 1 − lines 2 to 7.

S5 requires line 8 to be 0.00 EUR for every method. The dbt test `costing_reconciles` fails the build otherwise; `costing_steps_conserve` checks that step 1, every allocation method and the case costing each keep the ledger total within half a cent; `costing_case_cost_not_negative` that no visit has a negative cost; `costing_flagged_hours_moved` that no flagged roster hours stay where they were booked (unless the employee has no other hours in the year) and that every employee keeps the hours worked in each month.

**Unit and property tests** (`tests/test_costing.py`). A worked example of two support and two operating departments, solved by hand, for all three allocation methods. Property-based tests (Hypothesis) with random cost structures: every method conserves the total; step-down equals reciprocal when no service flows backwards in the order; absorption and TDABC account for every euro.

**Against the truth.** The simulation knows the hours each employee really worked on each cost centre, and the energy each cost centre really used; the costing never reads them. `evaluate.py` measures the share of cost placed on the wrong cost centre (half the sum of absolute differences of cost shares, the total variation distance) for each variant of step 1.

**Determinism.** Two runs with the same seed give byte-identical cost marts (S1, D-034): sums are taken in decimal arithmetic, and the Python models read their inputs in a fixed order.

## 11. Results

One year at full scale, seed 2025, from `reports/costing.md` of the full run. Demo-scale values are given where they differ in kind.

### 11.1 No euro lost (S5)

| Line (EUR) | InEK, direct | InEK, step-down | InEK, reciprocal | Time-driven ABC |
|---|---:|---:|---:|---:|
| Ledger of the costing year | 129,818,830.88 | 129,818,830.88 | 129,818,830.88 | 129,818,830.88 |
| Inpatient cases | 97,907,038.84 | 97,969,637.21 | 97,975,858.47 | 77,891,632.72 |
| Day cases | 10,528,898.95 | 10,843,640.62 | 10,843,239.66 | 8,329,876.34 |
| Emergency visits without admission | 7,101,562.44 | 7,009,469.32 | 6,998,955.69 | 5,881,324.21 |
| Outpatient clinic visits | 14,280,010.97 | 13,994,781.70 | 13,999,476.08 | 12,223,278.66 |
| Unused capacity | 0.00 | 0.00 | 0.00 | 25,491,417.97 |
| Not attributable to a visit | 1,319.68 | 1,302.02 | 1,300.98 | 1,300.98 |
| **Difference** | **0.00** | **0.00** | **0.00** | **0.00** |

S5 is met for all four methods, at full scale and in the demo month (ledger 10,907,785.86 EUR). The cost not attributable to a visit, 1,301 EUR, is the laboratory work for 190 tests that the data platform could not link to a visit. Time-driven costing leaves 25.5 million EUR, 19.6% of the ledger, as unused capacity.

### 11.2 Step 1 against the truth

| Cost | Method | On the wrong cost centre |
|---|---|---:|
| Clinical personnel | as paid (home cost centre) | 15.0% |
| Clinical personnel | hours worked as booked | 0.30% |
| Clinical personnel | hours worked, flagged bookings corrected (Q10) | 0.10% |
| Energy | floor area | 19.8% |
| Energy | zone meters, then floor area | 6.8% |

Left on the paying cost centre, 15% of clinical personnel cost would sit in the wrong place. Physicians are paid by a ward of their department (D-012), but they also work on its other wards; in the theatres, the endoscopy, the catheter laboratory, the delivery suite, the day care unit and the outpatient clinics, which pay no physicians at all; and in the emergency department, which pays only part of the physicians who work there. Following the roster brings the error down to 0.30%, and correcting the bookings that the data platform flagged as unusual to 0.10%: the rest are booked hours that differ from the true ones without being flagged. Zone meters cut the error of an energy allocation by floor area alone to about a third; the rest is the difference in use between cost centres of one zone, which no meter sees.

### 11.3 Step 2: the three allocation methods

The step-down and the reciprocal method differ by at most 0.4% in the full cost of a direct cost centre, and by 0.03% on average per DRG case. The direct method differs by up to 4.9% (the day care unit) and by 1.26% per DRG case. The day care unit gains most when the services between indirect cost centres are counted. It receives a large share from medical records (key: cases; the unit discharges 8,174 day cases) and from the pharmacy (key: drug cost; the unit gives cancer drugs), and both of these pass on what they receive from facilities, administration and IT. The direct method ignores this.

### 11.4 Cases and DRGs

| Case type | Cases | DRG cases | Full cost (InEK, reciprocal), EUR | Time-driven ABC, EUR |
|---|---:|---:|---:|---:|
| Inpatient | 18,148 | 17,443 | 97,975,858 | 77,891,633 |
| Day case | 8,174 | 8,019 | 10,843,240 | 8,329,876 |
| Emergency, not admitted | 28,949 | – | 6,998,956 | 5,881,324 |
| Outpatient | 144,738 | – | 13,999,476 | 12,223,279 |

The table counts every case that used resources in 2025. Stays that began in 2024 or had not ended by the last day of the year are in it with the cost of 2025, so it holds a few more cases than the 17,853 stays and 8,173 day cases discharged in the year. A DRG case is admitted and discharged inside the year, coded and claimed.

The 25,462 DRG cases have a full cost of 105.81 million EUR, 4,156 EUR per case on average, of which 176 EUR is depreciation.

**Where the cost goes.** The cases fall into 84 disease groups, 80 of them with at least 10 cases. Fifteen groups make up half of the full cost; the ten largest:

| Disease group | Cases | Mean stay, days | Cost per case, EUR | Full cost, EUR | Share | Running share |
|---|---:|---:|---:|---:|---:|---:|
| Pneumonia | 1,046 | 6.7 | 5,575 | 5,830,993 | 5.5% | 5.5% |
| Stroke | 612 | 10.4 | 8,403 | 5,142,693 | 4.9% | 10.4% |
| Heart failure | 796 | 7.5 | 6,008 | 4,782,148 | 4.5% | 14.9% |
| Planned knee replacement | 483 | 5.8 | 8,809 | 4,254,933 | 4.0% | 18.9% |
| Normal birth | 1,236 | 2.6 | 3,360 | 4,153,523 | 3.9% | 22.8% |
| Hip fracture surgery | 290 | 13.6 | 13,016 | 3,774,697 | 3.6% | 26.4% |
| Planned hip replacement | 449 | 5.7 | 8,115 | 3,643,810 | 3.4% | 29.8% |
| Sepsis | 336 | 9.0 | 10,716 | 3,600,461 | 3.4% | 33.3% |
| COPD flare-up | 593 | 7.4 | 5,701 | 3,380,953 | 3.2% | 36.4% |
| Heart attack, catheter treatment | 431 | 5.2 | 7,707 | 3,321,851 | 3.1% | 39.6% |

The list mixes two kinds of group: common illnesses at a moderate cost per case (pneumonia, birth), and rarer ones with an expensive case (hip fracture surgery). The first kind is changed by the pathway of many patients, the second by what happens in a few.

**What one case is made of.** For a planned hip replacement, 59% of the cost arises in the theatre (with the implant) and 37% on the ward. For hip fracture surgery it is the other way round: 64% on the ward, where the patients stay 13.6 days, and 28% in the theatre. Across all inpatient cases the correlation between length of stay and full cost is 0.83.

**Why the same disease varies.** Mean full cost per case by level of complications, for those of the ten largest groups that have at least 30 cases in every level:

| Disease group | None, EUR | Some, EUR | Major, EUR | Major / none | Mean stay, none to major, days |
|---|---:|---:|---:|---:|---|
| Sepsis | 6,088 | 9,424 | 12,846 | 2.11 | 7.1 to 9.8 |
| Pneumonia | 4,253 | 5,028 | 7,060 | 1.66 | 5.8 to 7.8 |
| COPD flare-up | 4,638 | 5,312 | 7,564 | 1.63 | 6.6 to 8.9 |
| Heart attack, catheter treatment | 5,749 | 7,764 | 9,269 | 1.61 | 4.2 to 6.0 |
| Stroke | 6,905 | 7,796 | 9,992 | 1.45 | 9.0 to 11.9 |
| Heart failure | 4,825 | 5,448 | 6,963 | 1.44 | 6.3 to 8.4 |
| Planned hip replacement | 7,791 | 8,099 | 9,051 | 1.16 | 5.2 to 7.2 |
| Planned knee replacement | 8,509 | 8,900 | 9,611 | 1.13 | 5.3 to 7.3 |

In sepsis the difference is mostly intensive care, which costs 3,501 EUR in a case with some and 7,293 EUR in a case with major complications. Planned joint surgery varies least, because the theatre cost hardly changes with the level (4,818, 4,838 and 4,777 EUR for a hip replacement); only the stay gets longer.

**Per diem against bottom-up.** The per-diem cost of a DRG case differs from its InEK cost by 40.8% on average; for 87 of the 113 DRGs with at least 30 cases the mean differs by more than 20%. The errors do not cancel by type of case: the per diem puts operative cases (partition O, 7,505 cases) at 0.73 of their InEK cost and medical cases (M, 17,891) at 1.18. A hospital that planned by cost per day would put surgery too low and medicine too high, without seeing it.

**Time-driven ABC against InEK.** TDABC charges operative cases 0.77 and medical cases 0.81 of their full cost; the difference is the unused capacity, which InEK spreads over the cases that came. It differs from InEK by 21.6% per DRG case on average.

**Unit costs against the reference.** The synthetic DRG weights come from national reference unit costs set in L1 (`config/syndrg.yaml`), not from this hospital. The run report sets the hospital's own InEK cost per unit of activity (without individual costs and depreciation) beside them:

| Unit | Reference, EUR | Hospital, EUR | Hospital / reference |
|---|---:|---:|---:|
| Ward day, medical | 540 | 585 | 1.08 |
| Ward day, surgical | 600 | 534 | 0.89 |
| Ward day, paediatric | 640 | 942 | 1.47 |
| Ward day, maternity | 470 | 671 | 1.43 |
| ICU day | 2,250 | 1,949 | 0.87 |
| Emergency visit | 240 | 205 | 0.85 |
| Day-care place (per stay) | 170 | 342 | 2.01 |
| Theatre, minute of procedure | 24.00 | 16.98 | 0.71 |
| Catheter laboratory, minute of procedure | 21.00 | 18.78 | 0.89 |
| Endoscopy, minute of procedure | 11.00 | 17.18 | 1.56 |
| Anaesthesia, minute in the room | 9.00 | 8.43 | 0.94 |

Theatre minutes and surgical ward days cost less here than in the reference; day care, endoscopy, paediatric and maternity days cost more. The paediatric ward is half empty (next section), so each day carries more of its fixed cost. A difference shows which unit is worth a closer look. It does not show that the unit works badly.

### 11.5 Capacity

| Cost centre | Utilisation | Capacity cost, EUR | Unused, EUR |
|---|---:|---:|---:|
| Theatres (elective rooms in session, emergency room around the clock) | 63.7% | 8,224,481 | 2,983,705 |
| Anaesthesia | 49.6% | 5,391,250 | 2,719,649 |
| Delivery suite | 37.3% | 2,222,334 | 1,393,217 |
| Catheter laboratory | 91.0% | 1,718,392 | 155,256 |
| Endoscopy | 74.3% | 2,131,571 | 546,930 |
| Radiology (85% of staff hours) | 62.0% | 5,408,504 | 2,055,791 |
| Emergency department | 82.9% | 7,909,799 | 1,355,288 |
| Day care unit | 57.9% | 2,735,365 | 1,151,628 |
| Outpatient clinics (booked minutes) | 94.3% | 8,177,330 | 462,977 |
| Intensive care | 69.2% | 7,191,483 | 2,211,525 |
| Paediatric ward | 48.6% | 4,039,743 | 2,076,942 |
| Maternity and gynaecology ward | 57.3% | 4,223,280 | 1,801,874 |
| Nine other wards | 80.6% to 91.2% | 46,932,495 | 6,576,635 |

Utilisation is lowest where capacity must be held for demand that comes unplanned: delivery rooms, the emergency theatre, intensive care, paediatrics and maternity. Theatre utilisation here counts the emergency room around the clock, so it is lower than the 0.72 of the elective sessions in the calibration. Anaesthesia's capacity is the theatres' capacity, but only cases under general or spinal anaesthesia use it.

## 12. Limitations

- **Stand-ins for missing activity data** (D-041). Physiotherapy cost follows ward days, because no sessions are recorded. Laboratory points are relative values set for this model, not a real fee catalogue. IT is allocated by full-time equivalents, cleaning by cleaned area without a weight for intensity. Medical services bought from third parties (6c) are overhead of the cost centre that books them.
- **Outpatient visits before an admission** count as cases of their own. In Germany, treatment before an admission (up to three days within the five days before it, § 115a SGB V) is paid with the DRG of the stay; the model does not link such visits to the stay.
- **Practical capacity** counts the theatre and day-care sessions the hospital does not run in the summer holidays as unused (D-042). A hospital that plans these closures would take them out of capacity, and its unused capacity would be lower.
- **Cost only.** The model says what treatment costs and why, not whether it should be given (D-061).
- **Complications as coded.** The level of a case comes from its coded secondary diagnoses. A hospital that codes more completely would show more cases with complications, not sicker patients.
- **One year, one hospital.** InEK weights come from many hospitals and are checked for plausibility at case level; the model costs one hospital and checks against the truth of its simulation.

## References

- Horngren, C. T., Datar, S. M., & Rajan, M. V. (2015). *Cost Accounting: A Managerial Emphasis* (15th ed.). Pearson. Chapter 15: Allocation of support-department costs, common costs, and revenues.
- InEK, DKG, GKV-Spitzenverband, PKV (2016). *Kalkulation von Behandlungskosten: Handbuch zur Anwendung in Krankenhäusern*, Version 4.0, 10 October 2016. Siegburg: InEK. Page numbers are those printed in the handbook.
- Kaplan, R. S., & Anderson, S. R. (2004). Time-driven activity-based costing. *Harvard Business Review*, 82(11), 131–138.
- Kaplan, R. S., & Porter, M. E. (2011). How to solve the cost crisis in health care. *Harvard Business Review*, 89(9), 46–64.
- Keel, G., Savage, C., Rafiq, M., & Mazzocato, P. (2017). Time-driven activity-based costing in health care: A systematic review of the literature. *Health Policy*, 121(7), 755–763. https://doi.org/10.1016/j.healthpol.2017.04.013
- Nederlandse Zorgautoriteit (2023). *Beleidsregel Kostprijsmodel zorgproducten medisch-specialistische zorg* (BR/REG-23152). Staatscourant 2023, 12816.
- Tan, S. S., Rutten, F. F. H., van Ineveld, B. M., Redekop, W. K., & Hakkaart-van Roijen, L. (2009). Comparing methodologies for the cost estimation of hospital services. *European Journal of Health Economics*, 10(1), 39–45. https://doi.org/10.1007/s10198-008-0101-x
