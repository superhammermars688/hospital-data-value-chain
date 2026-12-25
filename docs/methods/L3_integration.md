# L3 System interaction and integration

**In one paragraph.** In a hospital the systems of layer L2 do not share a database; they exchange messages. Layer L3 turns what each system records into the messages it would send, and passes them through an integration engine that parses, filters, transforms and routes them to the systems that need them, as hospitals do with a commercial interface engine. Inside the hospital the messages are HL7 v2.5.1 over MLLP. Claims go to the insurer as FHIR R4 over HTTPS, and the hospital's FHIR API answers a Bulk Data export. Systems without a real-time interface send files every night or every month. The engine is simulated: for every message and every destination it computes when the message was sent, received, delivered and acknowledged, including retries, rejected messages, an error queue worked by staff in office hours, and three planted outages. Every message parses, all 1.43 million HL7 messages pass strict validation against the HL7 v2.5.1 message structures, and every FHIR resource validates against FHIR R4.

Code: `src/hdvc/integration/`. Output: `data/<scale>/integration/` (message store, delivery log, error queue, monitoring, batch-file log, interface catalogue, FHIR Bulk Data export) and `truth/integration_incidents.parquet`. Report: `reports/integration.md`.

| Module | Role |
|---|---|
| `er7.py` | HL7 v2 encoding (ER7): escaping, segments, timestamps in each system's clock, a parser |
| `messages.py` | One builder per message type, from the L2 source tables |
| `engine.py` | Parsing, filters, transforms, routing, delivery, acknowledgements, error queue, monitoring |
| `batch.py` | Scheduled file transfers (SFTP) |
| `fhir.py` | FHIR R4 resources, claims exchange, Bulk Data export, validation |
| `validate.py` | The fifteen L3 checks and strict HL7 validation |

---

## 1. How hospitals connect their systems

**Hub and spoke.** Connecting *n* systems point to point needs up to *n*(*n* − 1) one-way interfaces. Hospitals therefore route messages through an integration engine: each system has one connection to the engine, and the engine decides who receives what. The engine's building blocks are the patterns of enterprise integration (Hohpe & Woolf, 2003): a *channel* per interface, a *message filter* (the pharmacy receives only inpatient and day-case events), a *message translator* (pharmacy station codes become ward codes), a *content-based router*, a *message store* that keeps every message, and an *invalid-message channel* where messages a receiver refuses wait for a person. Commercial engines (for example InterSystems Health Connect, Rhapsody or NextGen Connect) organise their configuration in similar terms: channels, filters, transformers and routes.

**HL7 v2 inside, FHIR at the edge.** HL7 v2 is the workhorse of event messaging inside hospitals: admissions, orders, results and charges travel as v2 messages, typically over MLLP, a minimal framing protocol on TCP (HL7 v2.5.1, Appendix C). FHIR adds resources with a REST API and is used where systems are opened to other organisations, apps and analytics (Bender & Sartipi, 2013; Benson & Grieve, 2021). Both are in use side by side, and national programmes build on FHIR: in Germany, gematik specifies FHIR interfaces for hospital information systems (ISiK, under § 373 SGB V), and in the Netherlands the health and care information models (zibs) are implemented as FHIR R4 profiles (nl-core). The model follows this division: HL7 v2.5.1 inside the hospital, FHIR R4 for the insurer and for the data export.

**IHE profiles.** IHE profiles fix which actor sends which transaction with which message, so that products of different vendors fit together. The model's interfaces take the roles of four profiles: Patient Administration Management (ADT, transaction ITI-31) and Patient Identifier Cross-referencing (ITI-8) from IT Infrastructure; Laboratory Testing Workflow (LAB-1 order, LAB-3 result) from Pathology and Laboratory Medicine; and Scheduled Workflow (RAD-2 order) from Radiology. Where IHE allows several messages, the choice is recorded in `docs/decisions.md` (D-021, D-022).

**MLLP and acknowledgements.** Over MLLP a sender transmits one message, waits for the receiver's acknowledgement (ACK), and only then sends the next. Each link therefore behaves as a single-server queue that serves messages in order (first in, first out). The receiver answers in HL7's original acknowledgement mode: `AA` (accepted), `AE` (application error: the content cannot be accepted) or `AR` (application reject: the receiver cannot process the message now). An `AR` is answered by resending; an `AE` needs a person (D-027).

---

## 2. The interfaces

```mermaid
flowchart LR
    subgraph Sources
        PAS["PAS / ADT"]; CPOE["Order entry"]; LIS["Laboratory"]; RIS["Radiology"]
        PH["Pharmacy"]; EPR["EPR"]; THR["Theatre"]; BILL["Coding and billing"]
    end
    ENG{{"Integration engine<br/>parse, filter, transform, route"}}
    PAS -- "IF-01 ADT, IF-02 SIU" --> ENG
    CPOE -- "IF-03 OML, IF-05 OMG" --> ENG
    LIS -- "IF-04 ORU, IF-09 DFT" --> ENG
    RIS -- "IF-06 ORU, IF-09 DFT" --> ENG
    PH -- "IF-07 RDS" --> ENG
    EPR -- "IF-08 MDM" --> ENG
    THR -- "IF-09 DFT" --> ENG
    ENG --> DEST["EPR, LIS, RIS, pharmacy, theatre,<br/>coding, referrer portal"]
    ENG --> PLAT[("Data platform<br/>layer L4")]
    BILL -- "IF-10 FHIR Claim, HTTPS" --> INS["Insurer gateway"]
    NB["Nursing, theatre, materials, coding,<br/>HR, ERP, facilities"] -- "IF-20 to IF-26 CSV over SFTP" --> PLAT
    FHIRAPI["FHIR API"] -- "Bulk Data export" --> PLAT
```

Ten real-time channels with 23 links (channel and destination), and seven nightly or monthly file transfers. Volumes are for the full scale: 14½ months of messages, from the start of the warm-up on 1 November 2024 to the extract on 15 January 2026.

| Channel | Source | Messages | Volume | Destinations | IHE role |
|---|---|---|---:|---|---|
| IF-01 Patient administration | PAS | `ADT^A01` admit, `A02` transfer, `A03` discharge, `A04` register, `A08` update | 325,891 | EPR, LIS, RIS, platform; pharmacy and theatre only inpatients and day cases | ITI-31, ITI-8 |
| IF-02 Outpatient scheduling | PAS | `SIU^S12` booked, `SIU^S26` did not attend | 168,746 | EPR, platform | |
| IF-03 Laboratory orders | CPOE | `OML^O21` | 156,039 | LIS, platform | LAB-1 |
| IF-04 Laboratory results | LIS | `ORU^R01` | 201,475 | EPR (only patients with an MRN), platform | LAB-3 |
| IF-05 Imaging orders | CPOE | `OMG^O19` | 76,856 | RIS, platform | RAD-2 |
| IF-06 Imaging reports | RIS | `ORU^R01` | 74,771 | EPR, platform | |
| IF-07 Pharmacy dispensing | Pharmacy | `RDS^O13` | 140,771 | EPR (station mapped to ward), platform | |
| IF-08 Clinical documents | EPR | `MDM^T02` discharge letters | 29,874 | platform; referrer portal if discharged home | |
| IF-09 Service capture | Theatre, RIS, LIS | `DFT^P03` | 254,921 | coding, platform | |
| IF-10 Claims | Coding and billing | FHIR `Claim` over HTTPS | 29,512 | insurer gateway | |

| Batch | Source | Content | Schedule | Files | Records |
|---|---|---|---|---:|---:|
| IF-20 | Nursing | daily acuity | daily 23:30 | 440 | 142,433 |
| IF-21 | Theatre | cases ended that day | daily 02:00 | 432 | 13,384 |
| IF-22 | Materials | issues | daily 01:00 | 439 | 49,656 |
| IF-23 | Coding | coded cases | daily 21:00 | 436 | 29,671 |
| IF-24 | HR | payroll | monthly, 3 days after month end | 14 | 18,564 |
| IF-25 | ERP | general ledger | monthly, 8 days after month end | 14 | 2,789 |
| IF-26 | Facilities | meter readings | monthly, 2 days after month end | 14 | 56 |

The interface catalogue (`interfaces.parquet`) lists every link with its protocol, IHE role, filter, transform and measured volumes and latencies. It is the kind of register an integration team keeps for its hospital.

---

## 3. Message design

**Common conventions.**
- `MSH`: sending application per system (`SGH-PAS`, `SGH-LIS`, …), receiving application `SGH-ENGINE`, facility `SGH`, version `2.5.1`, processing ID `P`, character set UTF-8. `MSH-10` is the message control ID: a system prefix and a ten-digit sequence per system in sending order.
- Identifiers: `PID-3` carries the MRN with identifier type `MR`; the laboratory adds its own patient number (`PI`). A laboratory patient never linked to an MRN carries only the `PI` (L2 defect "unlinked laboratory patient"). `PV1-19` carries the visit number (`VN`).
- No names: `PID-5` is `SYNTHETIC^^^^^^S`, name type S, the HL7 "coded pseudo-name to ensure anonymity" (D-024). Dates of birth are synthetic; the address holds only a region code.
- Clocks: each system writes timestamps in its own convention (L2): local time without offset in most systems, UTC (`+0000`) in the laboratory, local time with its offset in radiology.
- Codes: LOINC for laboratory tests and document types, UCUM for units, HL7 tables where HL7 defines the values, and the hospital's own code systems (`SGH-PRC` procedures, `SGH-RAD` imaging exams, `SGH-DRUG` drugs) otherwise.

**Per channel.**

| Message | Design |
|---|---|
| `ADT^A01/A02/A03/A04` | One per PAS event, stored when the clerk enters it (the entry time, not the event time, L2). 15% of ED registrations are followed 1 to 48 hours later by an `A08` update, as missing details are completed. |
| `SIU^S12/S26` | `S12` when the appointment is booked (no visit number yet), `S26` when the patient does not attend. The booking office is named in `SCH-16/20`, never a person. |
| `OML^O21` | One message per order with one `ORC`/`TQ1`/`OBR` group per test (test-centred, IHE LAB-1). Each test has its own placer number `ORD…-NN`; `ORC-4` carries the order as placer group number. |
| `ORU^R01` (laboratory) | One message per specimen and transmission batch: results released within 30 minutes travel together. `OBR-2` placer number (empty for a paper request), `OBR-3` filler number, `OBX` with LOINC, UCUM and reference range. |
| `OMG^O19` | One imaging order per message (IHE RAD-2, HL7 v2.5.1 option, D-022). |
| `ORU^R01` (radiology) | Report text as `OBX` of type TX (LOINC 18782-3, radiology study observation) and the DICOM study instance UID as `OBX` of type ST (DICOM code 110180). |
| `RDS^O13` | One per visit and day, sent in the pharmacy's morning run (06:00–08:00); a patient admitted after the run gets the items of that day 30 to 120 minutes after admission (D-055). One `ORC`/`RXD`/`RXR` group per item (D-021); each item's station in `RXD-13` (dispense-to location), the first item's station in `PV1-3`. |
| `MDM^T02` | Discharge letter when signed: `TXA-2` `DS`, signing time in `TXA-22`, text as one `OBX` per sentence (LOINC 18842-5, discharge summary). |
| `DFT^P03` | Charges for procedures, theatre and anaesthesia minutes (theatre), examinations and contrast (RIS) and each charged test (LIS). |
| FHIR `Claim` | One per invoice, posted by the 19:00 billing run on the claim date. |

**Examples** of four messages, with the segments on separate lines. What belongs to one person or one moment is replaced by a name in ‹ ›: the project shows how a message is built, not what one patient's message says (D-059).

An elective admission to a urology bed:

```
MSH|^~\&|SGH-PAS|SGH|SGH-ENGINE|SGH|‹sent›||ADT^A01^ADT_A01|‹message ID›|P|2.5.1||||||UNICODE UTF-8
EVN|A01|‹recorded›||||‹admitted›
PID|1||‹record number›^^^SGH^MR||SYNTHETIC^^^^^^S||‹birth date›|‹sex›|||^^^^^^^‹region›
PV1|1|I|W5A^^‹bed›^SGH|C||||||URO||||||||EL|‹visit number›^^^SGH^VN|||||||||||||||||||||||||‹admitted›
IN1|1|BASIC^Basic cover^SGH-PLAN|‹insurer›^^^SGH|||||||||||||||||||||||||||||||||‹insurance number›
```

A laboratory order with two tests:

```
MSH|^~\&|SGH-CPOE|SGH|SGH-ENGINE|SGH|‹sent›||OML^O21^OML_O21|‹message ID›|P|2.5.1||||||UNICODE UTF-8
PID|1||‹record number›^^^SGH^MR||SYNTHETIC^^^^^^S||‹birth date›|‹sex›|||^^^^^^^‹region›
PV1|1|I|W4B^^^SGH|E||||||ORT||||||||EM|‹visit number›^^^SGH^VN|||||||||||||||||||||||||‹admitted›
ORC|NW|‹order number›-01^SGH-CPOE||‹order number›^SGH-CPOE|IP||||‹ordered›||||W4B^^^SGH
TQ1|1||||||||R^Routine^HL70485
OBR|1|‹order number›-01^SGH-CPOE||718-7^Haemoglobin^LN
ORC|NW|‹order number›-02^SGH-CPOE||‹order number›^SGH-CPOE|IP||||‹ordered›||||W4B^^^SGH
TQ1|1||||||||R^Routine^HL70485
OBR|2|‹order number›-02^SGH-CPOE||1988-5^C-reactive protein^LN
```

A result for a laboratory patient never linked to an MRN. The EPR answers `AE` and the message goes to the error queue; the data platform accepts it.

```
MSH|^~\&|SGH-LIS|SGH|SGH-ENGINE|SGH|‹sent, UTC›||ORU^R01^ORU_R01|‹message ID›|P|2.5.1||||||UNICODE UTF-8
PID|1||‹laboratory patient number›^^^SGH-LIS^PI||SYNTHETIC^^^^^^S||‹birth date›|‹sex›
PV1|1|U
OBR|1||‹specimen number›-01^SGH-LIS|1988-5^C-reactive protein^LN|||‹collected, UTC›|||||||‹received, UTC›||||||||‹reported, UTC›||LAB|F
OBX|1|NM|1988-5^C-reactive protein^LN||‹value›|mg/L^^UCUM|0-5|‹flag›|||F|||‹collected, UTC›|||||‹reported, UTC›
```

Charges from the theatre system after a caesarean section:

```
MSH|^~\&|SGH-OR|SGH|SGH-ENGINE|SGH|‹sent›||DFT^P03^DFT_P03|‹message ID›|P|2.5.1||||||UNICODE UTF-8
EVN|P03|‹recorded›
PID|1||‹record number›^^^SGH^MR||SYNTHETIC^^^^^^S||‹birth date›|‹sex›|||^^^^^^^‹region›
PV1|1|I|W5B^^^SGH|L||||||OBG||||||||BI|‹visit number›^^^SGH^VN|||||||||||||||||||||||||‹admitted›
FT1|1|||‹service time›|‹posted›|CG|PRC-OBG-002^Caesarean section^SGH-PRC|||1|||OR^OR^SGH-CC|||||||‹employee number›^^^^^^^^SGH
FT1|2|||‹service time›|‹posted›|CG|TH-MIN^Theatre room minutes^SGH-SVC|||‹minutes›|||OR^OR^SGH-CC
FT1|3|||‹service time›|‹posted›|CG|AN-MIN^Anaesthesia minutes^SGH-SVC|||‹minutes›|||ANA^ANA^SGH-CC
```

**Send delay.** A message leaves its system a short, log-normal time after the record is stored (median 1 to 5 seconds for most channels, 30 seconds for charges, 10 minutes for claims). Messages stored before the start of the window or sent after the extract are not in the store.

---

## 4. The integration engine

**Steps.** For each message the engine computes, in UTC:

$$
\begin{aligned}
\text{received} &= \text{sent} + \text{network} \\
\text{processed} &= \text{received} + \text{processing} \quad \text{(parse, filter, transform, route)} \\
a_i &= \text{processed} + \text{network} \quad \text{(first delivery attempt on a link)}
\end{aligned}
$$

with log-normal times (median network 8 ms, processing 35 ms, receiver 140 ms; `config/interfaces.yaml`). Every message is parsed; a message that does not parse would be stopped here (none fails). Filters read `PV1-2` patient class, `PV1-18` patient type and the discharge disposition; 521,724 deliveries are filtered out, mostly ADT events of outpatients that the pharmacy and theatre systems do not need.

**FIFO delivery.** On each link the acknowledgement of message *i* comes after its attempt *a<sub>i</sub>* and after the acknowledgement of message *i* − 1, plus the receiver's service time *s<sub>i</sub>*. This is Lindley's recursion for a single-server queue (Lindley, 1952):

$$
c_i = \max(a_i,\; c_{i-1}) + s_i .
$$

With cumulative service $S_i = \sum_{j \le i} s_j$ it has the closed form

$$
c_i = S_i + \max_{j \le i}\,\bigl(a_j - S_{j-1}\bigr),
$$

which the engine evaluates for all messages of a link at once with a cumulative maximum, without a loop. The same formula gives each message's waiting time and the backlog on the link when it arrives.

**Acknowledgements and retries** (D-027).
- `AR`: the receiver is briefly unable to process the message (0.15% of deliveries, 5,486 at full scale); the engine resends it after 5 minutes, and the resend succeeds. The messages behind it wait for those 5 minutes (head-of-line blocking), so the monitoring shows short backlogs of 10 or more messages on a link every few days.
- Destination down: the connection is refused. The message at the head of the queue is retried every 5 minutes until the destination is back; the messages behind it wait, in order.
- `AE`: the EPR cannot accept a laboratory result for a patient it does not know, because `PID-3` has no MRN (HL7 error code 204, unknown key identifier). The message goes to the error queue.

**Error queue.** A person resolves an `AE` by checking the patient's identity and filing the result; 85% are resolved, with a log-normal work time (median 6 hours) that counts only office hours, 08:00 to 18:00 on working days. A message queued on a Friday evening is typically resolved on Monday; the median time from queueing to resolution is 22 hours. Resolved messages are redelivered. At the extract, the queue holds 6,103 laboratory results (5,179 resolved and redelivered, 924 open) and 72 claims the insurer refused (section 6).

```mermaid
sequenceDiagram
    participant LIS
    participant ENG as Engine
    participant PLAT as Data platform
    participant EPR
    participant Q as Error queue
    LIS->>ENG: ORU^R01 (PID-3 lab number only)
    ENG->>PLAT: ORU^R01
    PLAT-->>ENG: ACK AA
    ENG->>EPR: ORU^R01
    EPR-->>ENG: ACK AE (204 unknown key identifier)
    ENG->>Q: queued with reason
    Note over Q: identity check in office hours
    Q->>ENG: resolved
    ENG->>EPR: redelivered
    EPR-->>ENG: ACK AA
```

**Transform.** The pharmacy writes its own station codes (`STN-2B`, or a retired `ST-…` code) into `PV1-3`. The link to the EPR maps them to ward codes through the pharmacy's station table, as a message translator would; the platform receives the original. Every station code, retired ones included, maps to a ward (D-026).

**Monitoring.** `engine_daily.parquet` holds, per day and link, the messages received and delivered, retries, `AR` and `AE` counts, latency percentiles (median, 95th, maximum) and the largest backlog: the figures an integration team watches on its dashboard. Outside incidents, the median time from sending to acknowledgement is 0.20 seconds and the 95th percentile 0.54 seconds.

---

## 5. Batch transfers

Nursing acuity, theatre cases, material issues and coded cases leave their systems once a day; payroll, ledger and meter readings once a month, a few days after the month closes. Each run writes one CSV file per period, also when the period has no records (a header-only file tells the receiver that nothing is missing). The engine polls the inbound folder every 5 minutes, so a file waits up to 300 seconds, and moves it to the data platform's landing zone (`integration/landing/<interface>/`, D-029); the file log records its SHA-256 digest, record count, write time and pick-up time. Files that would be written after the extract are not in the log. During the maintenance window (INC-03) the theatre file for 14 June, written at 02:00 on 15 June, waited until the engine was back: 49 minutes instead of at most 5.

---

## 6. FHIR: claims and the Bulk Data export

**Claims (IF-10).** The billing system posts each claim as a FHIR `Claim` (type institutional, one item: the SynDRG with base rate, relative weight and amount; diagnoses as ICD-10 categories) to the insurer gateway. The gateway answers `201 Created`, or `422 Unprocessable Entity` with an `OperationOutcome` for claims it refuses: in the model, the 72 claims grouped to an error DRG. Accepted claims are adjudicated a log-normal median of 5 days later (`ClaimResponse`, paid as claimed), if that is before the extract.

**Bulk Data export.** The data platform loads, besides the message store, a system-level export from the hospital's FHIR API, as defined by the FHIR Bulk Data Access implementation guide: one NDJSON file per resource type and a manifest `export.json` with the transaction time and the list of files. The files are stored gzip-compressed.

| Resource | Count (full) | Built from |
|---|---:|---|
| Organization | 15 | hospital, departments, insurers |
| Patient | 137,929 | PAS patients, without name |
| Coverage | 137,929 | insurer and member number |
| Encounter | 244,281 | PAS visits, with diagnoses and the episode they belong to |
| Condition | 259,343 | EPR diagnoses |
| Procedure | 17,852 | EPR and theatre procedures |
| ServiceRequest | 878,687 | laboratory tests and imaging orders |
| Observation | 803,526 | laboratory results |
| MedicationDispense | 472,265 | pharmacy dispensing |
| ChargeItem | 914,057 | service capture |
| Claim | 29,555 | billing |
| ClaimResponse | 29,079 | insurer adjudication |
| OperationOutcome | 72 | refusals of the insurer gateway |

Every resource carries `meta.tag` SYNTHETIC and `meta.security` HTEST (test health data); identifier and code systems use the reserved domain `fhir.sgh.example` (RFC 2606). The export shows the source systems as they are, defects included (D-025): an unlinked laboratory patient appears as a logical reference by laboratory number, a duplicate result as a second `Observation`.

**Validation.** Each resource is validated against the official FHIR R4 JSON Schema, which checks structure, data types, required value sets and unknown elements, and against the required elements of the R4 StructureDefinitions, which the JSON Schema does not enforce. The validator (`jsonschema-rs`) needs about 2 microseconds per resource. All 3,924,590 resources are valid.

---

## 7. Planted incidents

Three incidents are planted (`config/interfaces.yaml`) and logged in the truth with their true windows. Layer L4 must find them from the monitoring data alone.

| Incident | What happens | Window (local time) | Effect measured |
|---|---|---|---|
| INC-01 | The EPR's result listener stops after a certificate renewal; IF-04 → EPR refuses connections | 11 March 2025, 22:40, to 12 March, 04:10 | 36 results held, longest wait 330 minutes; the platform link is unaffected |
| INC-02 | The pharmacy system restarts during an update; IF-01 → pharmacy refuses connections | 2 September 2025, 10:05 to 12:05 | 27 ADT messages held, longest wait 120 minutes |
| INC-03 | Planned engine maintenance; all channels queue at the source | 15 June 2025, 02:00 to 02:45 | 72 deliveries held, longest wait 44.8 minutes; one batch file late |

In each case the queue drains in order once the destination is back, as MLLP links do.

---

## 8. Verification

Fifteen checks run with every pipeline run (`reports/integration.md`); all pass at both scales.

| Check | Full scale |
|---|---|
| Every message parses | 1,458,856 of 1,458,856 |
| `MSH-10` equals the message ID; IDs are unique | 1,429,344 HL7 messages |
| Strict validation (`hl7apy`, STRICT level) of a sample of every message type | 400 messages in 16 combinations of channel, sender and message type, 0 invalid |
| Every FHIR resource is valid | 3,924,590 resources in 13 types, 0 invalid |
| Routed + filtered = received on every link | 23 links |
| Every delivery is delivered, rejected or in flight | 3,670,040 deliveries |
| Each link acknowledges in arrival order | all links |
| `AE` exactly for results without an MRN | 6,103 and 6,103 |
| `422` exactly for claims the insurer refuses | 72 and 72 |
| Error queue = rejected deliveries | 6,175 |
| Each planted incident visible in the delivery log | 3 of 3 |
| Batch files cover every period | 1,789 files |
| Latency plausible (median < 1 s, 95th percentile < 5 s) | 0.20 s and 0.54 s |

The command `hdvc validate-hl7 --scale full` validates every message, not only the sample, at hl7apy's STRICT level: **all 1,429,344 HL7 messages are valid** (16 combinations of channel, source and message type; about one hour with 8 processes). The result is written to `reports/hl7_strict.md`. `OML^O21` messages with several orders are validated one order group at a time, because hl7apy's group finder assigns a second order group to the optional prior-result group of the first; their group sequence is checked separately against the message syntax (D-023).

Unit tests (`tests/test_integration.py`) cover escaping and parsing, the Lindley recursion against a hand-computed case, office-hour arithmetic over a weekend, the station mapping, the incidents, the error queue and the claim responses. They also check that no message or resource contains a name and that every timestamp follows its predecessor in the message flow.

---

## 9. Limitations

- The engine is a model of timing and routing, not network software: no sockets, TLS or MLLP framing bytes are produced, and receivers' acknowledgement messages are not stored, only their codes and times.
- Only the receivers modelled in L2 exist. The LIS and RIS do not answer orders with order responses (`ORL^O22`, `ORG^O20`), and the engine has no patient query (PDQ) or master patient index; patient identity is resolved in L4.
- Medication orders and administrations are not modelled; the pharmacy reports dispensing (D-021).
- Claims are adjudicated as claimed; partial payments, appeals and remittance advice are outside the model.
- The timing parameters are plausible assumptions (`docs/calibration_register.md`), not measurements from a hospital.

---

## References

- Bender, D., & Sartipi, K. (2013). HL7 FHIR: An agile and RESTful approach to healthcare information exchange. *Proceedings of the 26th IEEE International Symposium on Computer-Based Medical Systems (CBMS 2013)*, 326–331. https://doi.org/10.1109/CBMS.2013.6627810
- Benson, T., & Grieve, G. (2021). *Principles of Health Interoperability: FHIR, HL7 and SNOMED CT* (4th ed.). Springer. https://doi.org/10.1007/978-3-030-56883-2
- Eastlake, D., & Panitz, A. (1999). *Reserved Top Level DNS Names*. RFC 2606. https://doi.org/10.17487/RFC2606
- gematik. *Informationstechnische Systeme in Krankenhäusern (ISiK)*, FHIR implementation guides, Basismodul. https://github.com/gematik/spec-ISiK-Basismodul
- HL7 International. *HL7 Version 2.5.1 Messaging Standard*: chapter 2 (control, acknowledgement modes), chapters 3, 4, 4A, 6, 7, 9 and 10 (the messages used here) and Appendix C (lower layer protocols, MLLP).
- HL7 International (2019). *FHIR Release 4 (4.0.1)*, including the JSON Schema `fhir.schema.json`. https://hl7.org/fhir/R4/
- HL7 International (2021). *FHIR Bulk Data Access Implementation Guide*, version 2.0.0 (STU 2). https://hl7.org/fhir/uv/bulkdata/STU2/
- Hohpe, G., & Woolf, B. (2003). *Enterprise Integration Patterns: Designing, Building, and Deploying Messaging Solutions*. Addison-Wesley.
- IHE International. *IHE IT Infrastructure (ITI) Technical Framework, Volume 2* (ITI-8, ITI-31). https://profiles.ihe.net/ITI/
- IHE International (2024). *IHE Pathology and Laboratory Medicine (PaLM) Technical Framework, Volume 2a*, Revision 11.0 (LAB-1, LAB-3). https://profiles.ihe.net/PaLM/
- IHE International (2025). *IHE Radiology (RAD) Technical Framework, Volume 2*, Revision 23.0 (RAD-2; acknowledgements, Section 2.4.4). https://profiles.ihe.net/RAD/
- Lindley, D. V. (1952). The theory of queues with a single server. *Mathematical Proceedings of the Cambridge Philosophical Society*, 48(2), 277–289. https://doi.org/10.1017/S0305004100027638
- Nictiz. *FHIR Profiling Guidelines for FHIR R4* (zib and nl-core profiles). https://informatiestandaarden.nictiz.nl/wiki/FHIR:V1.0_FHIR_Profiling_Guidelines_R4
- Sozialgesetzbuch, Fünftes Buch (SGB V), § 373: Spezifikationen zu den offenen und standardisierten Schnittstellen für informationstechnische Systeme in Krankenhäusern und in der pflegerischen Versorgung; Gebühren und Auslagen; Verordnungsermächtigung. https://www.gesetze-im-internet.de/sgb_5/__373.html
- Software: `hl7apy` 1.3.5, CRS4 (MIT licence), https://github.com/crs4/hl7apy; `jsonschema-rs` (MIT licence), https://github.com/Stranger6667/jsonschema.
