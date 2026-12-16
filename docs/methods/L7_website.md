# L7 Website

**In one paragraph.** Layer L7 shows the whole chain to two kinds of visitor: someone from hospital finance or IT who has a few minutes and wants to see what the model does, and a technical reader who wants to check how. It is a static website of 17 pages (an overview; one page for each of the five steps of the chain; one page for each of the eight management questions; the two Tableau dashboards; methods; and data and privacy), built with Next.js from eight JSON files that the model writes at the end of a run (`hdvc export-web`, 0.59 MB in total). Each step page opens with what the step does, its method in plain words and where the method comes from (D-064). The site shows groups of patients, never one person: its example is a disease group, and no figure covers fewer than 10 cases (D-059). Nothing on it is typed in by hand: every number comes from the run, the export step checks that the figures it publishes add up (the cost flows to the case costs, each group's cost parts to its cost) and that no count of cases falls under the threshold, and every page names the run it shows. Charts are drawn in plain HTML or with Apache ECharts, and each has its numbers in a table beside it. The site sets no cookies, runs no analytics and loads nothing from other servers. On a phone-sized screen with simulated mobile network, every page scores 96 to 99 for performance and 100 for accessibility in Lighthouse when served compressed, as a web host serves it (success criterion S7).

Code: `web/` (Next.js, TypeScript), `src/hdvc/export/` (Python export). Data: `web/data/*.json`, written by `hdvc export-web --scale full`. Build: `tools/web_build.sh` (or `npm ci && npm run build` in `web/` on a disk with symbolic links). Output: `web/out/`, a folder of static files. The public site is https://www.leojune688.dev/hospital/: the host builds it for that path with `web/vercel.json`, and the author's site forwards the path to it. Without `NEXT_PUBLIC_BASE_PATH` the site is built for the root of a server, for a local preview.

| Module | Role |
|---|---|
| `src/hdvc/export/web.py` | Reads the warehouse and the reports of a run; writes one JSON file per page, with checks and a size budget |
| `src/hdvc/export/cohorts.py` | The four disease groups: who is in them, their pathway, the systems and messages, their cost; merges every category under 10 cases |
| `src/hdvc/export/anatomy.py` | The structure of eleven kinds of message, segment by segment and field by field, from a sample of the message store; keeps only values that are the same in every sampled message |
| `src/hdvc/export/docs.py` | Takes the summary, sections and references of the method documents, the privacy statement and the course and practice tables of `docs/project.md` |
| `web/src/app/` | One folder per page |
| `web/src/components/` | Page parts: the opening of a page with its methods and the marks for their origin (`story.tsx`), the group pathway, the message anatomy, the lineage explorer, the decision explorers, charts |
| `web/src/lib/` | The five steps and the eight questions, each with its method and the origin of the method (`chain.ts`, `questions.ts`); the pathway of a disease group (`pathway.ts`); the two dashboards with their addresses (`dashboards.ts`); formats, labels, colours |

## 1. Who the site is for

The site has two readers (`docs/project.md`). Someone from hospital finance or healthcare IT should understand the chain from the home page and one disease group's pathway, without knowing HL7 or dbt. A technical reader should be able to open any number and see where it comes from: the message field behind a record, the dbt models behind a column, the method behind an estimate, and the document behind the method. The pages are therefore built in depths: the answer on the first screen, what a manager learns from it below, and at the end everything for specialists, closed until opened (D-060).

Every page keeps to a simple form: one message, a picture before any long explanation, plain words, few numbers.

The site also shows where the methods come from, so the step pages and the question pages have the same opening (D-064). It says what the step does, explains the method in plain words (what it is, and how it is used here), and names where the method comes from: a filled mark stands for the MSc in Computer Science at Leiden, an open mark for published work. The technical terms stand in one line under the method, so that a specialist finds them and other readers can pass over them. On the step pages one lesson learned in practice follows, then the result in one picture, three findings, and at the end the panels for specialists. On the decisions page three questions with their answers take the place of the one picture.

## 2. The pages

| Page | Layer | What it shows | What a visitor can do |
|---|---|---|---|
| Home | all | What the project does and who built it. One picture: what treatment costs, and why, for the eight largest disease groups; three findings. The two Tableau dashboards, each with its question and answer. The five steps side by side, each with what it does, its method, where the method comes from and the lesson from practice. What the data is and where the methods come from | Point at a disease to see it in all three charts; open any step |
| Patients and systems | L1, L2 | Method: a year simulated, event by event. Result: four disease groups (hip fracture, heart attack, normal birth, planned hip replacement), each with its pathway from the first contact to the payment, the median time of each step and the systems that record it. For specialists: the calibration against published statistics, the planted errors, the thirteen systems, the messages of each step, the four groups side by side | Switch between the groups; compare them side by side |
| Integration | L3 | Method: one hub for all messages, and the standards HL7 and FHIR. Result: the deliveries from each sending to each receiving system. For specialists: the structure of eleven kinds of message in HL7 v2 and FHIR, and the key by which each meets the platform's FHIR data; the planted outages and how the monitoring found them; the error queue; daily volumes, retries and refusals; the interface catalogue; the checks of S3 | Switch between message types; open the fields of each message; open every chart's numbers |
| Data platform | L4 | Methods: a fingerprint for every record (the patient index) and rules about time (the rule monitor). Result: how many of the planted errors were found, by kind. For specialists: the seven layers from raw to marts; the patient index by its agreement patterns, with the number of candidate pairs and of true duplicates in each; the data-quality checks; the rules; the lineage | Pick any model to see what it reads and what reads it; trace a column back to the raw field |
| DRG cost | L5 | Method: from the accounts to the patients in three moves. Result: the cost of diseases in three charts (where the cost goes, what one case is made of, why the same disease varies), three findings, and a picture of the same analysis as a Tableau dashboard, which leads to the page about the dashboards. For specialists: the ledger to the cent, each move against the truth, the allocation methods against each other, the InEK cost matrix, one disease group in detail, the cost per DRG, unused capacity. Cost only (D-061) | Point at a disease to see it in all three charts; open the numbers |
| Decisions | L6 | Methods: what would have happened anyway (D6) and a search for the best plan (D5). Result: three questions in the order a manager works, each with one figure and one picture: look ahead (D3, emergency demand), test a change (D8, waiting for surgery), check that it worked (D6, the appointment reminders); the other five questions as a list with their answers and methods. For specialists: the causal estimate against the hidden truth, the queueing formula against the simulation | Open any question |
| Eight question pages | L6 | The answer, the method in plain words beside one picture, and, folded below, the technical account, tables and further charts. On the page about the beds (D1) the picture is the Tableau dashboard of the operations overview, which leads to the page about the dashboards (D-065) | Change the forecast origin, the ward, the Pareto setting, the scenario measure |
| Tableau dashboards | L5, L6 | The two dashboards, each with its question, its answer, what it shows and what it helps to decide. For those who build dashboards: one definition per figure, the test against the results, and the calculated fields (D-066) | Open each dashboard on Tableau Public; get the workbook |
| Methods | all | How each step is scored against the known truth; the three fields the project covers and the tools it uses; the summary, sections and references of each method document; the Leiden courses used; the market practice and the stand-ins; how to reproduce | Read the full documents in the repository |
| Data and privacy | all | The privacy statement (`docs/privacy.md`), licences, how the work was made | |

Some choices behind the pages. The interface map is a flow diagram from sending system through the engine to the receivers, weighted by deliveries, because in a node-and-edge map every link runs through the one hub and the volumes are hard to compare. Examples show groups and structures, never a single synthetic record (D-059): a disease group's pathway, the fields of each kind of message, the agreement patterns of all candidate pairs, and the cost of one disease group. The decisions have an overview and one page per question, so that each answer can be read on its own. The cost flow ends at the kind of visit; costs per disease are shown in their own chart, because a Sankey diagram with 169 DRGs on its right side cannot be read.

## 3. From the run to the page

**One source.** The website does not query anything at run time. `hdvc export-web` reads the warehouse (`data/full/platform/warehouse.duckdb`), the costing and decision outputs and the reports of the run, and writes `web/data/site.json`, `cohorts.json`, `journeys.json`, `integration.json`, `platform.json`, `cost.json`, `decisions.json` and `methods.json`. The pages import these files when the site is built, so the built pages hold the numbers themselves and need no server. Each file carries the synthetic-data notice, the model version and the hash of the run (`site.json`: run `manifest`, the start of the combined SHA-256 over every data file of the run), and the footer of every page repeats them.

**Rounding.** A figure is stored with more digits than any page shows and is rounded once, on the page. A figure rounded in the data and again on the page can end one step off (D-064); a test fails if the figures concerned are stored as coarsely as they are shown.

**Checks in the export.** A figure that is shown in two places must be the same in both, and a total must equal the sum of its parts. The export stops with an error if:

- the cost flows of the Sankey diagram do not add up to the full cost of the cases in `marts.fct_case_cost`;
- the cost parts of a disease group do not add up to the full cost of its cases (within one euro);
- a disease group, or the DRG cases in it, number fewer than 10;
- any file would show a count of cases under 10 (D-059);
- a message type cannot be assigned to its sending system;
- the export is larger than its budget of 15 MB.

All but the last are checked before any file is written. The tests (`tests/test_web_export.py`) also scan every file for record, visit and insurance numbers, dates of birth, times of a single person and message texts.

Such checks, and reading the pages against the reports, found three errors in the export (D-058): the emergency visit that leads to a stay was missing from the stay's cost, the delivery count left out the deliveries that were refused at first and delivered after the error was resolved, and the raw layer counted two bookkeeping tables of the loader. The model itself had two errors that the pages made visible (D-055, D-056).

**Disease groups.** The example of the site is a group of patients, not a patient (D-059). A group is the stays discharged in 2025 with a coded principal diagnosis and a kind of admission, as the data platform holds them after coding: hip fracture (ICD-10 S72, emergency, 357 stays), heart attack (I21, emergency, 545), normal birth (O80, labour and delivery, 1,253) and planned hip replacement (M16, elective, 455). The pathway comes from the event log of process mining (D7): for each step, the share of the group's cases that had it and the median time from the first event of the case; a step that fewer than 10 cases had is left out. Every count covers at least 10 cases: a smaller category is merged with its neighbour (age bands) or into "Other" (DRGs), and a sending system with fewer than 10 cases is left out; means, medians and quantiles are taken over the whole group.

**Messages by their structure.** The integration page explains HL7 v2 and FHIR by the structure of eleven kinds of message, from the registration of an emergency visit (ADT^A04) to the claim (FHIR Claim). For each kind the export reads 400 stored messages, evenly spread over the message store, and reports for each segment how often it is present and for each field how often it is filled; a value is shown only when it is the same in every sampled message and its segment never repeats (an event code, a version, a sending application), so no value of one patient appears. Field names come from the HL7 v2.5.1 definitions in hl7apy. The page also names the key by which each message meets its FHIR resource in the platform, and the share of sampled messages for which it does: all of them, except 96.8% for laboratory results, whose remainder are results for patients registered only in the laboratory system. The radiology report and the discharge letter have no FHIR counterpart in this model.

**Patient-index patterns.** The platform page shows the patient index by its agreement patterns: for each combination of agreement levels on the five fields it compares (insurance number, date of birth, sex, region, insurer) and each decision (match, review, non-match), the number of candidate pairs and how many of them are truly one person. Patterns with fewer than 10 pairs are merged within their decision, and a number of true duplicates under 10 is shown as "under 10". The 42 rows cover all 350,115 candidate pairs.

## 4. Charts and tables

**Library.** Apache ECharts (Li et al., 2018) draws the charts, with its SVG renderer, so that text stays sharp and can be selected; the process map of D7 is an ECharts graph with a fixed layout. ECharts is loaded only when a chart comes near the screen, so the text of a page is readable before any chart code arrives. The three cost charts of the home page and the cost page, the group pathway, the calibration ranges and the interval of the causal estimate are drawn in HTML by the page itself, and the small trend lines of the key figures in SVG. The two Tableau dashboards are pictures (64 and 84 KB), not embedded views, which would load scripts from another server; a click on their own page opens them on Tableau Public in a new tab (D-061, D-066).

**Rules.** The charts follow a small set of rules, taken from the graphical-perception literature (Cleveland & McGill, 1984; Few, 2012) and checked on every chart:

- position and length carry the values; colour separates series and never encodes a value on its own;
- one categorical palette in a fixed order, checked for colour-vision deficiencies with a validator, so that a series keeps its colour on every chart;
- one value axis per chart: two measures of different scale get two charts;
- text in text colours, never in the colour of a series; a status is shown by an icon and a word, never by colour alone;
- every chart has a "Show the numbers" table with the values it draws, which is in the page's HTML and readable without JavaScript;
- the true minus sign (−) for negative numbers, and no sign on a value that rounds to zero;
- every number can be read: no number is written across a reference line, and numbers on dark cells are white.

**Phones.** On screens 360 and 390 pixels wide no page is wider than the screen: tables and the two widest charts (the cost flow and the InEK matrix) scroll sideways inside their own box, with a note saying so; HL7 text and long links wrap; axis labels that would overlap are left out. In bar charts the names break into two lines, so that the bars keep about half of the width, and the value axis shows no numbers where each bar carries its own.

## 5. Privacy and dependencies

The site is static. It sets no cookies, runs no analytics or tracking, and loads nothing from other servers: the fonts (Inter, Source Serif 4) and all scripts are served with the pages. The build sends no usage data (`NEXT_TELEMETRY_DISABLED=1` in `tools/web_build.sh`), like the platform's dbt runs (`docs/privacy.md`, Section 6). Every page carries a "Synthetic data and Methodology" button at the top; it opens the two statements on the home page, which link to the privacy statement and the methods page (D-060). The key figures keep the platform's small-cell rule (fewer than 10 cases hidden, D-047); at this hospital's size no cell of D1 is that small. Every page follows the rule of D-059: it shows groups, never one person; every count of cases covers at least 10; no record number, visit number, insurance number, date of birth or time of a single person appears; and messages are shown by their structure, not by their content. Counts of records, messages and planted defects, which are there to check the model, are not counts of patients and are shown in full.

The site depends on Next.js, React, Apache ECharts, marked and Tailwind CSS, and the export on hl7apy, all under permissive licences (`THIRD_PARTY_NOTICES.md`). Markdown from the method documents is rendered when the site is built, from the repository's own files.

## 6. Verification

The checks below were run on the built site, served locally. "Compressed" means served with gzip, as a web host serves it; "plain" means a local file server without compression.

| Check | Result |
|---|---|
| Pages built | 17 pages and a not-found page, all static |
| Requests to other servers | None (scripts, styles, fonts and images all from the site) |
| Internal links and anchors | All resolve; every deep-dive panel opens from its link |
| Script errors in the browser console | None on any page |
| Width at 360 and 390 pixels | No page wider than the screen |
| Lighthouse, mobile, compressed: performance | 96 to 99 on every page over several runs (largest contentful paint 2.0 to 2.8 s, no layout shift) |
| Lighthouse, mobile: accessibility | 100 on every page |
| Lighthouse, mobile: best practices, SEO | 100 on every page |
| Lighthouse, mobile, plain: performance | 59 to 84, because the pages are sent uncompressed |
| "Synthetic data and Methodology" button | On every page, at the top |

S7 asks for performance and accessibility of at least 90. Both are met when the pages are served compressed; the web host sends them compressed. Lighthouse figures vary from run to run by a few points.

Every page was also read on screen at desktop and phone width, and the figures quoted in its text were checked against the reports of the run (see D-055 to D-058).

## 7. Reproducibility

```
hdvc run --scale full          # L1 to L6
hdvc scenarios --scale full    # D8
hdvc export-web --scale full   # web/data/*.json
tools/web_build.sh             # web/out/
```

The export is deterministic: the same run gives byte-identical JSON files. The JSON files are committed with the site's code, so the site can be built (for example by the web host) without running the model.

## 8. Limitations

- The site shows one run. A rerun with another seed gives other numbers; the site would be rebuilt from it.
- Charts need JavaScript; without it, the tables under each chart still give every number. The three pictures of the decisions overview have their tables on the pages of their questions.
- The four disease groups are chosen to cover the main paths through the hospital (emergency surgery, emergency cardiology, obstetrics, planned surgery); other groups would follow the same rules but are not shown.
- A pathway shows the share and the median time of each step, not their spread or the order of steps within one case; the order is in the process view of D7.

## References

- Cleveland, W. S., & McGill, R. (1984). Graphical perception: Theory, experimentation, and application to the development of graphical methods. *Journal of the American Statistical Association*, 79(387), 531–554. https://doi.org/10.1080/01621459.1984.10478080
- Few, S. (2012). *Show Me the Numbers: Designing Tables and Graphs to Enlighten* (2nd ed.). Analytics Press.
- Li, D., Mei, H., Shen, Y., Su, S., Zhang, W., Wang, J., Zu, M., & Chen, W. (2018). ECharts: A declarative framework for rapid construction of web-based visualization. *Visual Informatics*, 2(2), 136–146. https://doi.org/10.1016/j.visinf.2018.04.011
- W3C (2018). *Web Content Accessibility Guidelines (WCAG) 2.1*. W3C Recommendation. https://www.w3.org/TR/WCAG21/
