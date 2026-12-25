# Third-party notices

This project's own code and documents are covered by its licence files. The items below belong to third parties. They are **not** covered by the project licence, and their own terms apply.

The project uses these code systems only as identifiers or format conventions inside synthetic data. It does not include or redistribute any classification table, code list file or terminology release.

## ICD-10 (World Health Organization)

Diagnosis fields use three-character category codes of the *International Statistical Classification of Diseases and Related Health Problems, 10th Revision* (ICD-10) as identifiers, for example `I21` or `J18`. The descriptive labels in `config/catalogues.yaml` are the project's own short wording, not the official WHO titles.

ICD-10 is © World Health Organization. The ICD-10 codes are not licensed under this project's licence. Any further use of ICD-10 beyond the identifiers in this synthetic dataset requires the permission of WHO.

## LOINC (Regenstrief Institute)

Laboratory test fields use LOINC codes, for example `718-7` (haemoglobin). Test labels are the project's own short wording, not LOINC names. Two document codes in the HL7 messages, `18782-3` (radiology report) and `18842-5` (discharge summary), are shown with their LOINC display names.

This material contains content from LOINC (https://loinc.org). LOINC is copyright © Regenstrief Institute, Inc. and the Logical Observation Identifiers Names and Codes (LOINC) Committee and is available at no cost under the license at https://loinc.org/license. LOINC® is a registered United States trademark of Regenstrief Institute, Inc.

## UCUM (Regenstrief Institute)

Units of measure are written in the syntax of the Unified Code for Units of Measure, for example `mmol/L` or `10*3/uL`. UCUM is copyright © Regenstrief Institute, Inc., all rights reserved, and is licensed under the UCUM License (https://ucum.org/license), which also holds the disclaimer of warranties.

## DICOM (NEMA)

Imaging records use DICOM modality codes (`CT`, `MR`, `DX`, `US`) and study instance UIDs in the `2.25.<integer>` form defined in DICOM PS3.5, Annex B.2. DICOM® is the registered trademark of the National Electrical Manufacturers Association (NEMA) for its Standards publications relating to digital communications of medical information.

The radiology report messages also use the DICOM code `110180` (Study Instance UID) of the DICOM Controlled Terminology (PS3.16, coding scheme `DCM`).

## HL7 Version 2 and HL7 FHIR (HL7 International)

Messages follow the HL7 Version 2.5.1 standard (message structures, segment and field definitions, HL7 tables such as 0004, 0007, 0162, 0200 and 0203), and the FHIR export follows HL7 FHIR Release 4 (4.0.1), using code systems published on terminology.hl7.org as identifiers. The standards themselves are not redistributed.

`resources/fhir-r4/` contains the official FHIR R4 JSON Schema, unchanged, and a list of required elements derived from the official StructureDefinitions. The FHIR specification is published by HL7 International under the Creative Commons "No Rights Reserved" licence (CC0).

HL7® and FHIR® are registered trademarks of Health Level Seven International; their use here does not constitute endorsement by HL7.

## IHE technical frameworks

Interfaces are designed after the roles of IHE integration profiles (PAM, PIX, LTW, SWF). The frameworks are cited, not reproduced. IHE® is a registered trademark of IHE International, Inc.

## International Nonproprietary Names (WHO)

Drug records use International Nonproprietary Names (INN), for example *paracetamol*. INNs are public names by design. Drug codes (`SYN-D…`) are fictional; the WHO ATC/DDD index is not used.

## Software dependencies

The project depends on the following open-source packages, installed separately by the user and not redistributed here. dbt's anonymous usage statistics are switched off in the project (`dbt/dbt_project.yml` and the environment of each run), so the platform sends nothing to external services.

| Package | Licence |
|---|---|
| NumPy | BSD 3-Clause |
| pandas | BSD 3-Clause |
| PyArrow (Apache Arrow) | Apache License 2.0 |
| SimPy | MIT |
| PyYAML | MIT |
| Pydantic | MIT |
| Typer | MIT |
| hl7apy | MIT |
| jsonschema-rs | MIT |
| DuckDB | MIT |
| dbt-core, dbt-duckdb | Apache License 2.0 |
| sqlglot | MIT |
| SciPy | BSD 3-Clause |
| statsmodels (with patsy) | BSD 3-Clause; BSD 2-Clause |
| HiGHS (`highspy`) | MIT |
| pymoo | Apache License 2.0 |
| Tableau Hyper API (`tableauhyperapi`, optional, for `hdvc export-tableau`) | Apache License 2.0 |
| PyTorch | BSD 3-Clause; bundled components under Apache 2.0, MIT and other permissive licences |
| pytest, Hypothesis, Ruff (development only) | MIT; MPL 2.0; MIT |

No dependency is under a strong copyleft licence; Hypothesis, a development tool that is not distributed, is under the file-level MPL 2.0. PM4Py (AGPL-3.0) was considered for process mining and left out for that reason; the methods are implemented in this project (`docs/decisions.md`, D-053).

## Website

The website (`web/`) is built with the packages below. The built site contains compiled code from them and the files of the Inter and Source Serif 4 typefaces, so their notices travel with it. Next.js's anonymous telemetry is switched off for every build (`NEXT_TELEMETRY_DISABLED=1` in `tools/web_build.sh`).

| Package | Licence |
|---|---|
| Next.js (with styled-jsx and @swc/helpers) | MIT; MIT; Apache License 2.0 |
| React, React DOM | MIT |
| Apache ECharts (with ZRender and tslib) | Apache License 2.0; BSD 3-Clause; 0BSD |
| marked | MIT |
| Tailwind CSS (build only) | MIT |
| TypeScript (build only) | Apache License 2.0 |
| Inter typeface (Rasmus Andersson), served with the site | SIL Open Font License 1.1 |
| Source Serif 4 typeface (Frank Grießhammer, Adobe), served with the site | SIL Open Font License 1.1 |

Apache ECharts carries this notice: "Apache ECharts. Copyright 2017-2026 The Apache Software Foundation. This product includes software developed at The Apache Software Foundation (https://www.apache.org/)."

### Copyright lines and licence texts

- Next.js: Copyright (c) 2025 Vercel, Inc. styled-jsx: Copyright (c) 2016-present Vercel, Inc.
- React, React DOM: Copyright (c) Meta Platforms, Inc. and affiliates.
- marked: Copyright (c) 2018+, MarkedJS (https://github.com/markedjs/); Copyright (c) 2011-2018, Christopher Jeffrey (https://github.com/chjj/).
- ZRender: Copyright (c) 2017, Baidu Inc.
- Inter: Copyright 2020 The Inter Project Authors (https://github.com/rsms/inter).
- Source Serif 4: Copyright 2014 The Source Serif 4 Project Authors (https://github.com/adobe-fonts/source-serif).

Both typefaces are under the SIL Open Font License, Version 1.1: https://openfontlicense.org. The Apache License, Version 2.0, is at https://www.apache.org/licenses/LICENSE-2.0.

MIT licence (Next.js, styled-jsx, React, React DOM, marked):

> Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions: The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

BSD 3-Clause licence (ZRender):

> Redistribution and use in source and binary forms, with or without modification, are permitted provided that the following conditions are met: * Redistributions of source code must retain the above copyright notice, this list of conditions and the following disclaimer. * Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following disclaimer in the documentation and/or other materials provided with the distribution. * Neither the name of the copyright holder nor the names of its contributors may be used to endorse or promote products derived from this software without specific prior written permission. THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
