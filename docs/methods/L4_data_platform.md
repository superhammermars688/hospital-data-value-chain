# L4 Data platform

**In one paragraph.** Layer L4 is the hospital's data platform: the place where everything the systems send arrives, is checked, linked and turned into tables that finance, management and research can use. It loads what layer L3 delivered (at full scale 1.43 million HL7 v2 messages, 3.67 million delivery log entries, 1,789 batch files, the FHIR Bulk Data export and the database extracts: 6.0 million rows) into a raw layer exactly as received, and builds the rest with dbt on DuckDB, the same layered pattern hospitals run on Snowflake, Databricks or Microsoft Fabric. On the way it parses the messages in SQL, harmonises time zones and codes, links the records of one patient across systems with a probabilistic patient index, checks the data against 18 data-quality rules, monitors seven business rules written in metric temporal logic, replaces every identifier with a keyed pseudonym, and publishes a star schema with a data dictionary and a metric dictionary for BI tools (Tableau first). Because L1 knows what really happened and L2 planted the defects on purpose, the platform can be scored: it finds the planted defects with recall and precision above the targets of success criterion S4.

Code: `src/hdvc/platform/` (Python), `dbt/` (SQL and Python models). Configuration: `config/platform.yaml`. Output: `data/<scale>/platform/` (DuckDB warehouse, dbt artifacts, lineage), `data/<scale>/bi/` (BI export). Report: `reports/platform.md`. Run: `hdvc run` (L1 to L6) or `hdvc platform` (L4 to L6, on a finished run).

| Module | Role |
|---|---|
| `ingest.py` | Raw layer: messages delivered to the platform, engine logs, batch files after a SHA-256 check, FHIR export, database extracts, reference data |
| `dbt_runner.py`, `dbt_plugin.py` | dbt run in-process; the plugin registers the pseudonymisation function in DuckDB |
| `pseudonym.py` | Keyed pseudonyms: HMAC-SHA-256 per identifier domain |
| `empi.py` | Patient index: MinHash and LSH blocking, Fellegi–Sunter scoring with EM, clustering |
| `rules.py` | Rule monitor: parser and offline monitor for metric temporal logic with time robustness |
| `lineage.py` | Model lineage from the dbt manifest; column lineage with sqlglot |
| `export_bi.py` | BI export: CSV, Parquet, data dictionary, metric dictionary, control totals |
| `evaluate.py`, `report.py` | Scoring against the planted truth (S4) and the run report |

---

## 1. What a hospital data platform does

Hospital information is spread over many systems (L2) that talk through an interface engine (L3). Each system is built to run a process, not to answer questions across processes: the patient administration knows stays, the laboratory knows specimens, finance knows cost centres. A data platform brings these together and answers questions no single system can: what does a stay cost, how full are the wards, where are the data wrong.

Practice has converged on a layered design (Kimball & Ross, 2013; Armbrust et al., 2021). Data are first stored as received (*bronze*, raw), then parsed, typed and harmonised (*silver*), and finally modelled for use (*gold*): star schemas of facts and dimensions. Transformations are code under version control, tested and documented; dbt is the common tool for this, on cloud warehouses such as Snowflake, Databricks or Microsoft Fabric. Research networks add a common data model on top, for example OMOP (Hripcsak et al., 2015), used by OHDSI and by European networks such as EHDEN and DARWIN EU.

The model runs the same design on a laptop: DuckDB (Raasveldt & Mühleisen, 2019), an embedded analytical database, with dbt-core and the `dbt-duckdb` adapter. A full build of one simulated year takes minutes and needs no server or account.

```mermaid
flowchart LR
    L3["L3 integration<br/>messages, files, FHIR export, extracts"] --> RAW["raw<br/>as received"]
    RAW --> STG["staging<br/>parsed, typed, UTC"]
    STG --> VAULT["vault<br/>patient index, cross-references"]
    STG --> Q["quality<br/>18 checks, 7 rules"]
    VAULT --> CORE["core<br/>integrated, pseudonymised"]
    Q --> CORE
    STG --> CORE
    CORE --> MARTS["marts<br/>star schema, monitoring"]
    MARTS --> FIN["finance<br/>role views"]
    MARTS --> BI["BI export<br/>Tableau, Power BI"]
```

**Zones and who may see them.** The schemas are also access zones. `raw`, `staging`, `vault` and `quality` hold source identifiers (medical record numbers, visit numbers, employee numbers) because linking and data stewardship need them; in a real platform only the integration team and data stewards would read them. `core` and `marts` carry only pseudonyms and the year of birth; analysts work here. `finance` holds role views without diagnoses. Only `marts` leaves the platform, in the BI export (Section 8).

## 2. Raw layer

`ingest.py` builds the raw layer in a fresh DuckDB file. It takes only what reached the platform by the extract (local midnight of the extract date):

| Raw table | Content |
|---|---|
| `raw.hl7_message` | HL7 v2 messages delivered to the platform and acknowledged by the extract (192,517 at demo scale) |
| `raw.engine_delivery`, `raw.engine_error_queue` | The engine's delivery log (every message and destination, with send, receive and acknowledgement times) and its error queue; the planted-incident label is not loaded |
| `raw.landing_file`, `raw.file_<source>_<table>` | The batch-file log and each delivered CSV file, after its SHA-256 hash has been checked against the log |
| `raw.fhir_resource`, `raw.fhir_export` | The FHIR R4 Bulk Data export (Encounter, Condition, Procedure, Claim, ClaimResponse) as JSON |
| `raw.db_<system>_<table>` | Full extracts of tables that have no interface (waiting list, triage, pharmacy stations and catalogue, item master, HR, ERP, facilities) |
| `raw.ref_<table>` | Reference data: departments, cost centres, DRG catalogue, diagnoses, tests, imaging examinations, procedures |
| `raw.load_log` | One row per raw table: source, files, rows, verified files |

Nothing is cleaned here. A message with a defect stays as it was sent; cleaning is the job of the next layers, and the defects stay visible for audit.

## 3. Staging: parsing and harmonising

**HL7 v2 in SQL.** The staging models parse the ER7 encoding in SQL: segments split on carriage returns, fields on `|`, components on `^`, with HL7 escape sequences decoded (macros in `dbt/macros/hl7.sql`). Repeating groups (an order with several tests, a dispense message with several items) become one row per group by numbering the segments and cutting at each group's first segment. One staging model per message family: ADT, SIU, laboratory orders and results, imaging orders and reports, dispensing, documents (without letter text) and charges.

**Times.** Every timestamp after staging is UTC (`*_utc`). The source systems write local time without offset (most), UTC (laboratory) or local time with offset (radiology); see L2. Local times in the repeated hour at the end of summer time are read as standard time, as the sources' own conversion does (`dbt/macros/time.sql`).

**Codes.** Laboratory tests carry LOINC codes, units UCUM; imaging examinations, procedures and charge codes are checked against their catalogues (check Q12). The charge feed's own service codes are a seed of the platform (`dbt/seeds/ref_service_code.csv`).

**Integration models.** `int_patient_record` keeps one row per medical record number with its latest demographics from ADT and SIU; `int_encounter` one row per visit with class, times and place; `int_ward_stay` the stays of a patient in one ward, bed by bed, from the admission, transfer and discharge events. Where a source sends several versions of a record, the latest by sending time wins, with the message identifier as tie-breaker, so the result does not depend on the order in which rows are read.

## 4. Pseudonymisation

Identifiers are replaced in the step from staging and vault to `core`. Each identifier gets a keyed pseudonym

    pseudonym(domain, value) = first 16 hex digits of HMAC-SHA-256(key, domain ":" value)

with one domain per kind of identifier (patient, encounter, employee, order, specimen and so on), so that the same number in two domains gives unrelated pseudonyms. HMAC (Bellare, Canetti & Krawczyk, 1996) is a keyed hash: without the key, a pseudonym cannot be recomputed from a guessed identifier, which a plain hash would allow. The key comes from the environment variable `HDVC_PSEUDONYM_KEY` and is never stored with the data; for the public synthetic data a documented demo key is used, and the run log says so. A dbt plugin registers the function in DuckDB (`dbt/profiles.yml`), so pseudonymisation runs inside the SQL models.

This is pseudonymisation in the sense of GDPR Article 4(5): the data can be attributed to a person only with additional information (the key and the `vault` cross-reference tables) kept separately. The EDPB Guidelines 01/2025 on pseudonymisation describe the same pattern: a pseudonymising transformation with a secret, a pseudonymisation domain, and technical and organisational separation of the additional information. Data minimisation (Article 5(1)(c)) is applied at the same step: `core` keeps the year of birth, not the date; the date stays in the restricted zones, where the patient index needs it (D-014, amended by D-031).

## 5. Patient index (EMPI)

The same person can hold two medical record numbers: registered twice, under a typing error, or without an insurance card the second time. L2 plants such duplicates (71 at demo scale, 1,311 at full scale; a few persons have two). A master patient index finds them. It has two steps: *blocking* finds candidate pairs without comparing all *n*(*n* − 1)/2 pairs; *scoring* decides which candidates are the same person.

**Blocking with MinHash and LSH.** Each record becomes a set of tokens: the insurance number (repeated four times, so that it weighs more), the birth date with the day before and after and with day and month swapped, combined with sex, region and month of birth. Two records with similar token sets are likely to be the same person; the Jaccard similarity *J* of the sets measures this. MinHash (Broder, 1997) estimates *J* cheaply: for a random hash function, the probability that two sets have the same minimum hash value equals *J*. With 60 hash functions grouped into 30 bands of 2 rows, locality-sensitive hashing proposes a pair when all values of at least one band agree, which happens with probability

    P(candidate) = 1 − (1 − J^r)^b,   b = 30 bands, r = 2 rows,

an S-curve that is steep around *J* ≈ (1/*b*)^(1/*r*) ≈ 0.18 (Leskovec, Rajaraman & Ullman, 2020, chapter 3). At full scale the blocking proposes 350,115 of 9.28 × 10⁹ possible pairs of registered records (reduction ratio 0.99996) and keeps 99.7% of the true pairs (pair completeness).

**Scoring with Fellegi–Sunter.** Each candidate pair gets a comparison vector γ: insurance number (agree, disagree, missing), birth date (exact, one day apart, day and month swapped, other), sex, region and insurer. Fellegi and Sunter (1969) showed that the optimal decision rule compares the likelihood ratio

    m(γ) / u(γ),   m(γ) = P(γ | same person),   u(γ) = P(γ | different persons),

and, with independent fields, the match weight is the sum of log₂(m_k/u_k) over fields. The model takes the parameterisation of Splink (Linacre et al., 2022). The *u*-probabilities are computed exactly from the register: the chance that two random records agree on a birth date is Σ f², with *f* the share of each birth date (likewise for one day apart and swapped). The *m*-probabilities and the prior λ (the probability that two random records are the same person) are estimated with the EM algorithm (Dempster, Laird & Rubin, 1977; Winkler, 1988; Jaro, 1989) over the candidates, with the non-candidates counted as non-matches. The insurance number anchors the model: when both records have one, it agrees for the same person with probability 0.999 (a typing error otherwise); how often it is missing among duplicates is estimated, and a missing number is itself informative (a duplicate is often created without the card). The posterior probability of a match is

    P(match | γ) = 1 / (1 + 2^−(w + log₂(λ/(1−λ)))).

Pairs with P ≥ 0.99 are linked automatically; pairs with 0.8 ≤ P < 0.99 go to a data steward for review (D-030). At full scale, EM estimates λ = 1.349 × 10⁻⁷ (true value 1,249 / 9.28 × 10⁹ = 1.347 × 10⁻⁷, pairs of registered records) and the share of missing insurance numbers among duplicates as 0.349 (true 0.346). Linked pairs are merged into persons by union–find; the surviving record is the first one seen with an insurance number.

The index takes records that the patient administration registered (ADT). A record known only from an appointment booking (SIU) carries no insurance segment; on birth date, sex and region alone, its posterior stays far below the review threshold (the weights add up to about 18 bits against a prior of 10⁻⁷), so it is linked when the patient registers, as master patient index workflows do at check-in.

**Laboratory patients.** Requests that reach the laboratory on paper are registered under a new laboratory patient number without the medical record number (648 at demo scale). The platform links them to a visit by birth date, sex and the time of collection inside the visit (with two hours' margin; outpatient visits count four hours from arrival). Birth date and sex are compared with every record of a person after the patient index, so a visit held under a duplicate record with a mistyped birth date is still found. The visit nearest to the collection time links; when two persons are equally near, the request goes to review; without a candidate it is "not found".

## 6. Data quality

**Framework.** The checks follow the harmonised terminology of Kahn et al. (2016), used by OHDSI and PCORnet: *conformance* (values, relations and computations follow the rules), *completeness* (expected values are present) and *plausibility* (values are believable: unique where they should be, in range, in a sensible time order). Each check is a SQL model that returns one row per failing record with the source system, table and key, so a data steward can find it; `quality.dq_check` holds the catalogue.

| Check | Kahn category | Rule | Platform response |
|---|---|---|---|
| Q01 | plausibility / uniqueness | Two medical record numbers belong to one person | linked (P ≥ 0.99) or review |
| Q02 | plausibility / temporal | Discharge event time equals its entry time (EVN-6 = EVN-2) for a bed stay: entered late | flagged; bed census and length of stay use it with the flag |
| Q03 | completeness | Discharge without time of day | time repaired from the ADT event |
| Q04 | conformance / relational | Laboratory patient without medical record number | linked to a visit, or review |
| Q05 | plausibility / atemporal | Glucose above 35 mmol/L: a mg/dL value labelled mmol/L | converted (÷ 18.016), flag re-derived |
| Q06 | plausibility / uniqueness | Same test on the same specimen reported twice | second report removed |
| Q07 | completeness | Finished inpatient stay with diagnoses but no principal diagnosis | open |
| Q08 | completeness | Theatre case without incision time | open |
| Q09 | conformance / value | Dispense to a retired pharmacy station code | mapped to the ward |
| Q10 | plausibility / atemporal | Hours on a cost centre the employee does not usually work on | flagged |
| Q11 | plausibility / uniqueness | Two roster lines for one employee, month and cost centre | added up, flagged |
| Q12 | conformance / value | Code not in the catalogue of its code system | open |
| Q13 | conformance / relational | Record refers to a visit the patient administration never sent | open |
| Q14 | plausibility / temporal | Times within a record out of order | open |
| Q15 | conformance / computational | Personnel cost in the ledger differs from payroll by more than 0.5% | open |
| Q16 | completeness | Paid without rostered hours, or rostered without pay | open |
| Q17 | completeness | Stay discharged more than 30 days ago and not yet coded | open |
| Q18 | completeness | Batch file missing for a period, or failing its SHA-256 check | open |

Q10 needs history: a booking is unusual if the employee worked on that cost centre in fewer than a quarter of at least six months. With less history (the demo covers two months) it stays silent rather than guessing.

**Scorecard.** `marts.mart_dq_scorecard` gives, per check, source system and month, the records checked, the findings, how many the platform handled itself and how many wait for a person, and the pass rate. The denominators (`quality.dq_population`) are the records each check looked at, so rates compare across months and systems.

## 7. Rule monitor

**Why logic.** Data-quality checks look at one record. Many rules of a hospital are about the order and timing of events: a discharge needs an earlier admission, an urgent result is due within an hour, a bed is not given to the next patient before the previous one has left. Such rules are properties of *traces*, sequences of timed events, and the natural language for them is temporal logic. Monitoring a recorded trace against a formula is runtime verification in its offline form (Leucker & Schallhart, 2009).

**The logic.** Rules are written in metric temporal logic (MTL; Koymans, 1990), with past and future operators bounded by time windows:

    φ ::= p | first | ¬φ | φ ∧ φ | φ ∨ φ | φ → φ | O[a,b] p | F[a,b] p | Y p
    rule ::= G(φ)

`O[a,b] p` (once) holds when a *p*-event happened between *a* and *b* before now; `F[a,b] p` (eventually) when one happens between *a* and *b* after now; `Y p` when the entity's previous event is *p*; `first` at the entity's first event; `G` asks the formula to hold at every event. Each rule is checked per entity (a visit, an order line, a specimen, a theatre case, a bed, a message delivery). Quantifying over entities makes the rules first-order, in the sense of the monitoring of metric first-order temporal properties (Basin et al., 2015): "for every visit *v*, every discharge of *v* is preceded by an admission of *v*".

| Rule | Entity | Formula | Meaning |
|---|---|---|---|
| R01 | visit | `G(discharge -> O[0,inf] (admit \| register))` | Every discharge has an earlier admission or registration |
| R02 | order line | `G(result -> O[0,inf] order)` | No result before its order |
| R03 | specimen and test | `G(result_stat -> O[0,60m] received)` | An urgent (STAT) numeric result within 60 minutes of receipt in the laboratory (Hawkins, 2007) |
| R04 | theatre case | `G((incision -> O[0,inf] patient_in) & (closure -> O[0,inf] incision) & (patient_out -> O[0,inf] closure))` | Theatre times in order |
| R05 | bed | `G(occupy -> (Y release \| first))` | A bed is given to a new patient only after the previous one has left |
| R06 | visit | `G(discharge_inpatient -> F[0,7d] letter_signed)` | The discharge letter is signed within seven days |
| R07 | message delivery | `G(sent -> F[0,15m] acknowledged)` | Every message is acknowledged within 15 minutes of sending |

**Time robustness.** A yes/no verdict says that a rule failed; managers also want to know by how much. Robustness semantics give each verdict a margin (Fainekos & Pappas, 2009; Donzé & Maler, 2010). The model uses time robustness in minutes: for `F[a,b] p` at time *t* and a *p*-event at *t*′ = *t* + *d*, the margin is min(*d* − *a*, *b* − *d*): positive when *t*′ lies inside the window (by how far it could move and stay inside), negative when it lies outside (how far it would have to move to get in). A window that starts at the trigger (*a* = 0) has no lower edge to leave, so only the deadline counts: for R07, robustness = 15 − *d*, the minutes to spare, negative when late. The robustness of `O`/`F` is the best margin over witnesses (minus infinity without one); negation flips the sign; conjunction and disjunction take minimum and maximum. A rule instance is violated when its robustness is negative, and the value says by how many minutes.

**Unfinished traces.** The extract cuts every trace. A discharge two days before the extract whose letter is not yet signed has not violated R06: its deadline has not passed. Instances whose future window reaches beyond the extract and are not yet satisfied are *inconclusive*, the third verdict of runtime verification on finite prefixes (Bauer, Leucker & Schallhart, 2011).

**Implementation.** `rules.py` parses the formulas and evaluates robustness vectorised over all events with pandas; a plain loop implementation (`brute_force`) serves as a reference, and property-based tests with Hypothesis check that both agree on random traces and formulas. The event log is a SQL model (`quality.rule_event`), the monitor a dbt Python model (`quality.rule_instance`).

**From rules to incidents.** Breaches of R07 on any link that lie less than 30 minutes apart form one incident, if it holds at least three delayed messages; the links it touches give its scope: one link (that destination's listener), one destination, one channel (the sender), or several channels (the engine or the network). Grouping per link would split an engine outage into one small window per link, below the minimum on a quiet night (`quality.interface_incident`, D-035). This is how the platform finds the planted interface outages of L3 without being told about them.

**Link to the author's thesis.** The thesis works on specification and control with first-order temporal logic over signals; robustness-based quantitative semantics for Signal First-Order Logic (Bakhirkin et al., 2018) has recently been developed by Chalupa, Henzinger, Saraç and Yu (2026). The rule monitor applies the same ideas (first-order quantification, real-time windows, robustness as a margin) to event logs of a hospital, where they become data governance.

## 8. Analytical layer and BI

**Star schema.** `marts` follows dimensional modelling (Kimball & Ross, 2013): facts at a stated grain, joined to conformed dimensions by keys.

| Dimensions | Facts | Monitoring |
|---|---|---|
| `dim_date` (working calendar, analysis period), `dim_patient` (pseudonymous, year of birth), `dim_employee` (role, home cost centre), `dim_department`, `dim_unit`, `dim_cost_centre` (slowly changing, type 2), `dim_drg` (with MDC), `dim_diagnosis`, `dim_procedure`, `dim_lab_test`, `dim_imaging_exam`, `dim_drug`, `dim_item`, `dim_account` | `fct_encounter` (one row per stay or visit, with length of stay, coding, readmission, claim and resource use), `fct_bed_census` (ward and day), `fct_lab_result`, `fct_imaging_exam`, `fct_dispense`, `fct_ward_stock_issue`, `fct_material_issue`, `fct_implant`, `fct_or_case`, `fct_nursing_day`, `fct_charge`, `fct_appointment`, `fct_waiting_list`, `fct_claim`, `fct_staff_hours`, `fct_payroll`, `fct_gl`, `fct_energy` | `mart_dq_scorecard`, `mart_rule_kpi`, `mart_interface_daily`, `mart_interface_incident` |

Every column is documented in `dbt/models/marts/_marts.yml`, and the models are tested: primary keys unique and not null, the grain of each table unique, foreign keys present in their dimension, coded values in their allowed set. A failing test stops the build.

**Definitions that matter.** Length of stay counts midnights. The bed census counts patients present at the midnight that ends the day, per ward; occupancy is census ÷ beds (OECD Health Statistics). A readmission is an emergency inpatient admission within 30 days of the patient's previous inpatient discharge (0 to 29 days between discharge date and admission date, as in the NHS indicator); `fct_encounter` flags both ends, the index stay (`readmitted_within_30d`, which the rate counts) and the readmission (`is_readmission_30d`). Sums of money and minutes are taken in decimal arithmetic, so that results do not depend on the order in which parallel threads add them.

**Role views.** `finance.fin_encounter` shows cases with DRG, claim and resource use but without diagnoses or age; `finance.fin_cost_centre_month` shows ledger actuals. This is role-based minimisation (GDPR Articles 5(1)(c) and 25) in the form warehouses implement it: a view per role, granted instead of the base tables.

**BI export.** `hdvc platform` writes the marts to `data/<scale>/bi/` as CSV (which Tableau Desktop, Tableau Public and Power BI read directly) and Parquet (with the synthetic-data notice in the file metadata), in a fixed row order so that reruns give identical files. Next to them: `data_dictionary.csv/.md` (every column with type and description, taken from the dbt documentation), `metrics.yaml` (the metric dictionary, `bi/metrics.yaml`: 39 indicators, eight of them from the full-cost system (L5), with question, definition, filter, formula, unit, reference and the Tableau calculated field), and `control_totals.csv` (row counts and column sums a dashboard must reproduce). Tableau is the main BI tool; the dashboards use these definitions only, so a number means the same everywhere (D-033).

## 9. Lineage

dbt records which model reads which; `lineage.py` turns its manifest into the model graph (195 nodes, 385 dependencies) and a layer summary. For key indicator columns it traces each column through the compiled SQL of every model to the raw columns it comes from, with sqlglot's lineage analysis: the length of stay in `fct_encounter` comes from `core.encounter`, `int_encounter` and `stg_hl7__adt`, and finally from the ADT messages in `raw.hl7_message`; the cost weight from the coding system's batch file. Python models (the patient index, the rule monitor) end a trace; their logic is in `src/hdvc/platform/`. Commercial platforms show the same view (Unity Catalog, Microsoft Purview, dbt Explorer). The full-cost model (L5) adds cost per case.

## 10. Evaluation (S4)

The platform never reads the truth. After it has run, `evaluate.py` compares its findings with the defects L2 planted (`truth/defects.parquet`). A planted defect counts only if its record reached the platform before the extract; recall is taken over these observable defects, precision over the findings of the checks that target a planted defect type.

**Demo scale** (one month):

| Defect | Check | Observable | Found | Recall | Findings | Precision |
|---|---|---:|---:|---:|---:|---:|
| Duplicate patient record | Q01 | 71 | 64 | 0.901 | 64 | 1.000 |
| Discharge entered late | Q02 | 97 | 97 | 1.000 | 101 | 0.960 |
| Discharge without time | Q03 | 18 | 18 | 1.000 | 18 | 1.000 |
| Laboratory patient without MRN | Q04 | 648 | 648 | 1.000 | 648 | 1.000 |
| Glucose in mg/dL labelled mmol/L | Q05 | 9 | 9 | 1.000 | 9 | 1.000 |
| Result transmitted twice | Q06 | 240 | 240 | 1.000 | 240 | 1.000 |
| Principal diagnosis missing | Q07 | 22 | 22 | 1.000 | 22 | 1.000 |
| Incision time missing | Q08 | 16 | 16 | 1.000 | 16 | 1.000 |
| Retired pharmacy station code | Q09 | 248 | 248 | 1.000 | 248 | 1.000 |
| Hours on the wrong cost centre | Q10, Q11 | 0 | – | – | 3 | 1.000 |
| **All** | | **1,369** | **1,362** | **0.995** | **1,369** | **0.997** |

S4 (recall ≥ 0.95, precision ≥ 0.90) is met. All seven duplicates not found involve a record known only from an appointment booking (Section 5); among registered records the index finds all 64 (40 linked automatically, 24 for review), with no false link. All 643 linked laboratory patients are linked to the right visit (5 go to review). Q02's four extra findings are discharges that were in fact entered at the moment they happened. Wrong cost centres are not observable in two months (Section 6).

### 10.1 Full scale

One year, seed 2025 (`reports/platform.md` of the full run). The planted wrong cost centres become observable once the roster has enough history to show where an employee usually works.

| Defect | Check | Observable | Found | Recall | Findings | Precision |
|---|---|---:|---:|---:|---:|---:|
| Duplicate patient record | Q01 | 1,311 | 1,242 | 0.947 | 1,277 | 0.975 |
| Discharge entered late | Q02 | 615 | 615 | 1.000 | 621 | 0.990 |
| Discharge without time | Q03 | 92 | 92 | 1.000 | 93 | 0.989 |
| Laboratory patient without MRN | Q04 | 4,701 | 4,701 | 1.000 | 4,701 | 1.000 |
| Glucose in mg/dL labelled mmol/L | Q05 | 98 | 98 | 1.000 | 98 | 1.000 |
| Result transmitted twice | Q06 | 1,695 | 1,695 | 1.000 | 1,695 | 1.000 |
| Principal diagnosis missing | Q07 | 201 | 201 | 1.000 | 201 | 1.000 |
| Incision time missing | Q08 | 138 | 138 | 1.000 | 138 | 1.000 |
| Retired pharmacy station code | Q09 | 2,014 | 2,014 | 1.000 | 2,014 | 1.000 |
| Hours on the wrong cost centre | Q10, Q11 | 230 | 230 | 1.000 | 230 | 1.000 |
| **All** | | **11,095** | **11,026** | **0.994** | **11,068** | **0.996** |

S4 is met at full scale as well. Q01 counts duplicate records. Of its 69 misses, almost all involve a record known only from an appointment booking (Section 5); the rest are among the 0.3% of true pairs that the MinHash blocking misses by design. Counted as pairs, the patient index proposes 814 automatic links, all of them true (including the pairs formed by two duplicates of the same original), and 463 pairs for review, of which 431 are true; together they hold 1,245 of the 1,249 true pairs of registered records (recall 0.997). Of 4,701 laboratory patients without a medical record number, 4,665 are linked, all to the right visit; 36 go to review. One planted retired station code (Q09) had not reached the platform by the extract and is not observable. Q17 finds 126 stays discharged more than 30 days before the extract and not yet coded, a real property of the simulated coding backlog.

**Rule monitor at full scale.** 4.85 million rule instances. R01 and R02 have no violations. R03: 6.16% of 228,812 urgent results take longer than 60 minutes from receipt, median margin 24.9 minutes. R04: 138 violations, all of them the planted missing incision times. R05: 471 bed conflicts, every one of them while the previous patient's discharge had not yet been typed in (planted late discharge entries). R06: 6.0% of discharge letters signed later than seven days; 14 are inconclusive at the extract. R07: 108 messages acknowledged later than 15 minutes; grouped in time they form 4 incidents, all during the 3 planted outages, each found with the right scope: the two receiving systems that were down as single links (IF-04 to the EPR, IF-01 to the pharmacy), the engine maintenance as an incident across several channels.

**Cross-checks from the rule monitor.** Rules find the consequences of defects, independently of the checks. At demo scale all 65 bed conflicts (R05) follow a late discharge entry of the bed's previous patient: the bed seems occupied until the discharge is typed in, while the next patient is already in it. All 16 theatre-order violations (R04) are the planted missing incision times. R03 and R06 measure process performance: 93.8% of urgent results are reported within 60 minutes of receipt, as the simulated turnaround times imply (lognormal around 35 minutes, σ = 0.35, gives 6.2% above 60 minutes), and 94.1% of discharge letters are signed within seven days.

**Against the truth.** The midnight census agrees with the simulation's own census within 0.6% in total at both scales (at most 1.1% on one ward); the small excess is the late discharge entries, which keep a bed looking occupied. Intensive care agrees to the patient at demo scale and within 0.1% over the year. Thirty-day readmissions, on the same definition: 78 against 79 in the simulation at demo scale, 1,370 against 1,375 over the year.

## 11. Limitations

- The platform rebuilds everything at each run (full refresh). Real platforms load increments and keep history; the layering and tests would be the same.
- The patient index compares coded fields only; real indexes also compare names and addresses with string similarity (Jaro–Winkler), which the synthetic data deliberately does not contain.
- The rule monitor is offline: it reads the recorded trace after the extract. An online monitor would evaluate the past-time rules as events arrive and raise alerts.
- Access zones are schemas in one DuckDB file. A real platform enforces them with grants, row-level security and separate key management.
- The checks are those the planted defects call for plus general ones; they are not a complete data-quality programme.

## References

- Armbrust, M., Ghodsi, A., Xin, R., & Zaharia, M. (2021). Lakehouse: A new generation of open platforms that unify data warehousing and advanced analytics. *CIDR 2021*.
- Bakhirkin, A., Ferrère, T., Henzinger, T. A., & Ničković, D. (2018). The first-order logic of signals. *EMSOFT 2018*. https://hal.archives-ouvertes.fr/hal-01924403
- Basin, D., Klaedtke, F., Müller, S., & Zălinescu, E. (2015). Monitoring metric first-order temporal properties. *Journal of the ACM*, 62(2), 15.
- Bauer, A., Leucker, M., & Schallhart, C. (2011). Runtime verification for LTL and TLTL. *ACM Transactions on Software Engineering and Methodology*, 20(4), 14.
- Bellare, M., Canetti, R., & Krawczyk, H. (1996). Keying hash functions for message authentication. *CRYPTO '96*, LNCS 1109, 1–15.
- Broder, A. Z. (1997). On the resemblance and containment of documents. *Compression and Complexity of Sequences 1997*, 21–29.
- Chalupa, M., Henzinger, T. A., Saraç, N. E., & Yu, E. (2026). Quantitative monitoring of Signal First-Order logic. *FM 2026*, LNCS 16557, 214–233. https://arxiv.org/abs/2603.00728
- Christen, P. (2012). *Data Matching: Concepts and Techniques for Record Linkage, Entity Resolution, and Duplicate Detection*. Springer.
- Dempster, A. P., Laird, N. M., & Rubin, D. B. (1977). Maximum likelihood from incomplete data via the EM algorithm. *Journal of the Royal Statistical Society B*, 39(1), 1–38.
- Donzé, A., & Maler, O. (2010). Robust satisfaction of temporal logic over real-valued signals. *FORMATS 2010*, LNCS 6246, 92–106.
- European Data Protection Board (2025). *Guidelines 01/2025 on Pseudonymisation*, version for public consultation, January 2025.
- Fainekos, G. E., & Pappas, G. J. (2009). Robustness of temporal logic specifications for continuous-time signals. *Theoretical Computer Science*, 410(42), 4262–4291.
- Fellegi, I. P., & Sunter, A. B. (1969). A theory for record linkage. *Journal of the American Statistical Association*, 64(328), 1183–1210. https://doi.org/10.1080/01621459.1969.10501049
- Hawkins, R. C. (2007). Laboratory turnaround time. *Clinical Biochemist Reviews*, 28(4), 179–194.
- Hripcsak, G., et al. (2015). Observational Health Data Sciences and Informatics (OHDSI): Opportunities for observational researchers. *Studies in Health Technology and Informatics*, 216, 574–578.
- Jaro, M. A. (1989). Advances in record-linkage methodology as applied to matching the 1985 census of Tampa, Florida. *Journal of the American Statistical Association*, 84(406), 414–420.
- Kahn, M. G., Callahan, T. J., Barnard, J., Bauck, A. E., Brown, J., Davidson, B. N., et al. (2016). A harmonized data quality assessment terminology and framework for the secondary use of electronic health record data. *eGEMs*, 4(1), 1244. https://doi.org/10.13063/2327-9214.1244
- Kimball, R., & Ross, M. (2013). *The Data Warehouse Toolkit* (3rd ed.). Wiley.
- Koymans, R. (1990). Specifying real-time properties with metric temporal logic. *Real-Time Systems*, 2(4), 255–299.
- Leskovec, J., Rajaraman, A., & Ullman, J. D. (2020). *Mining of Massive Datasets* (3rd ed.). Cambridge University Press.
- Leucker, M., & Schallhart, C. (2009). A brief account of runtime verification. *Journal of Logic and Algebraic Programming*, 78(5), 293–303.
- Linacre, R., Lindsay, S., Manassis, T., Slade, Z., Hepworth, T., Kennedy, R., & Bond, A. (2022). Splink: Free software for probabilistic record linkage at scale. *International Journal of Population Data Science*, 7(3).
- Raasveldt, M., & Mühleisen, H. (2019). DuckDB: An embeddable analytical database. *SIGMOD 2019*, 1981–1984.
- Regulation (EU) 2016/679 (General Data Protection Regulation), Articles 4(5), 5(1)(c), 25.
- Winkler, W. E. (1988). Using the EM algorithm for weight computation in the Fellegi–Sunter model of record linkage. *Proceedings of the Section on Survey Research Methods, American Statistical Association*, 667–671.
