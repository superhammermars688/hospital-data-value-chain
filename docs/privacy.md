# Privacy statement

**Every record in this project is synthetic.** The data describes no real person, no real hospital and no real organisation. This page explains how the data is made, why it is not personal data, and how the model still shows the protections a real hospital platform needs.

## 1. How the data is made

1. **Parameters, not records.** The generator starts from parameters: bed numbers, case volumes, length-of-stay distributions, prices and so on (`config/`). Each parameter is either set from published aggregate statistics or is an assumption; the source or the tag is recorded in `docs/calibration_register.md`.
2. **Random draws.** A discrete-event simulation draws patients, ages, diagnoses, times and outcomes from these distributions with a fixed master seed. No record of a real person is used at any stage, not as a seed, a template or a test case.
3. **Synthetic identifiers.** Person numbers (`P-0000001`), medical record numbers (`SGH…`), insurance numbers (`SYN…`), employee numbers (`EMP…`) and all other identifiers are generated. They have the format of real identifiers but no real counterpart.
4. **Fictional context.** The hospital, its wards, the 14 regions (`R01` to `R14`), the four insurers (`INS-A` to `INS-D`) and the fictional EU member state do not exist.
5. **Labels.** Every Parquet and JSON file carries the notice "SYNTHETIC DATA … Describes no real person, hospital or organisation" in its metadata. The run manifest and every published page repeat it.

## 2. Why this is not personal data

Under the General Data Protection Regulation, personal data is information relating to an identified or identifiable natural person (Article 4(1)). Recital 26 states that the principles of data protection do not apply to information that does not relate to an identified or identifiable natural person.

The synthetic records are not derived from real persons, so there is no person they could relate to. A synthetic record can, by chance, share some attributes with a real person (for example a birth date, sex and region). Such a coincidence reveals nothing about that person, because no information about any real person went into the data. This differs from synthetic data that is *trained on* real patient records, where the training data can leak into the output and a re-identification assessment is needed. This project does not use real data at any step.

## 3. What the data contains, and what it leaves out

| Kept (synthetic) | Left out |
|---|---|
| Sex, date of birth (source systems only), fictional region, fictional insurer | Names, addresses, postcodes, phone numbers, e-mail addresses |
| Diagnoses, procedures, tests, drugs, times, costs | Free-text clinical notes (discharge letters are fixed templates filled with coded facts) |
| Staff: employee number, role code, staff group, cost centre, pay | Staff names, personal data of any real employee |

The interface layer (L3) follows the same rule. HL7 v2 messages carry the placeholder `SYNTHETIC^^^^^^S` in the patient-name field (`PID-5`, name type S, a pseudo-name used to ensure anonymity), and appointment messages name the booking office, never a person. FHIR resources leave `Patient.name` out, and every resource is tagged as synthetic test data (`meta.tag` SYNTHETIC, `meta.security` HTEST); `docs/decisions.md`, D-024.

## 4. Privacy by design, shown anyway

Health data is a special category of personal data (GDPR Article 9). A real hospital data platform must protect it by design and by default (Article 25). Although no protection is needed for synthetic data, the model applies the controls a real platform would use, so that they can be shown and tested:

| Control | Where |
|---|---|
| **Data minimisation** (Article 5(1)(c)): from the pseudonymised zones on (`core`, `marts`) only the birth year exists; the full date stays in the restricted zones, where the patient index needs it (D-031). Analytical tables carry no source identifiers; a test scans them for medical record, visit, employee and specimen numbers. | L4 data platform |
| **Pseudonymisation** (Article 4(5)): patient, visit, employee and other identifiers are replaced by keyed pseudonyms (HMAC-SHA-256, one domain per kind of identifier) at the boundary to the analytical zones; the key comes from the environment and is never stored with the data, and the re-identification tables sit in a separate zone (`vault`). The approach follows the EDPB Guidelines 01/2025 on pseudonymisation. The published synthetic data use a documented demo key; with real data the key would be secret. | L4 |
| **Access zones and role views**: restricted zones with source identifiers (`raw`, `staging`, `vault`, `quality`) for integration and data stewardship; analytical zones with pseudonyms (`core`, `marts`); finance role views without diagnoses (`finance`). Only `marts` leaves the platform, in the BI export; the decision marts of L6 sit there too. | L4, L6 |
| **Small-cell suppression**: published tables and charts hide cells with fewer than 10 cases (threshold in `config/decision.yaml`). The key-figure mart empties such cells and flags them, and the dashboards follow the same rule (D-047). Only primary suppression is applied, as the data are synthetic; real data would add secondary suppression (Hundepool et al., 2012). Background: k-anonymity (Sweeney, 2002) and the Article 29 Working Party's opinion on anonymisation techniques (2014). | L6, website |
| **Secondary use**: the European Health Data Space Regulation (EU) 2025/327 frames how such a platform would make data available for research and policy. | Documentation |

The source systems (L2) keep the full synthetic date of birth on purpose, because real patient administration and laboratory systems do; the platform shows where and how it is reduced (`docs/decisions.md`, D-014).

## 5. Confidentiality towards third parties

No data, document, figure, system design or code of any employer or other organisation is used. Parameters come from public statistics or are marked as assumptions, and methods come from published papers, handbooks and standards, cited in each method document. The author chose, combined and adapted them, drawing on general professional experience; the model belongs to no company and copies none.

## 6. This website

The website shows the output of one run of the model as static pages. It shows groups of patients, never one person (`docs/decisions.md`, D-059): its examples are disease groups, such as the hip fractures of the year; no figure covers fewer than 10 cases; and no record number, visit number, insurance number, date of birth or time of a single person appears. HL7 and FHIR messages are explained by their structure, field by field, not by one person's message. The export step stops with an error if it would publish a count of cases under 10. Counts of messages, records and planted errors check the model itself; they do not count patients and are shown in full. The site sets no cookies, runs no analytics or tracking, and loads nothing from other sites: the fonts (Inter, Source Serif 4) and all scripts are served with the pages. Every number on it is written by the model's export step (`hdvc export-web`) and carries the same synthetic-data notice. The web host may keep the usual server logs; the site itself collects nothing. The links to the two dashboards lead to Tableau Public, a service of another company with its own privacy rules; nothing of it is loaded before a click.

## References

- Article 29 Data Protection Working Party (2014). *Opinion 05/2014 on Anonymisation Techniques* (WP216).
- European Data Protection Board (2025). *Guidelines 01/2025 on Pseudonymisation*, version for public consultation, January 2025.
- Hundepool, A., Domingo-Ferrer, J., Franconi, L., Giessing, S., Schulte Nordholt, E., Spicer, K., & de Wolf, P.-P. (2012). *Statistical Disclosure Control*. Wiley.
- Regulation (EU) 2016/679 (General Data Protection Regulation), Recital 26 and Articles 4, 5, 9 and 25.
- Regulation (EU) 2025/327 on the European Health Data Space.
- Sweeney, L. (2002). k-anonymity: A model for protecting privacy. *International Journal of Uncertainty, Fuzziness and Knowledge-Based Systems*, 10(5), 557–570. https://doi.org/10.1142/S0218488502001648
