# Hospital Data Value Chain

**One year in an invented hospital, from the patient's visit to the manager's decision, with a check at every step.**

What does it cost to treat a disease, and why? What would make patients wait less for surgery? This project answers such questions with a working model of a hospital: patients are treated, thirteen systems record it, the records are cleaned and joined, every euro is traced to the patients, and managers test a change before they make it. All data is synthetic.

**[Open the website](https://www.leojune688.dev/hospital/)** · [Tableau dashboards](https://www.leojune688.dev/hospital/dashboards/) · [Five steps](#five-steps) · [Results in detail](docs/results.md) · [Run it yourself](#run-it-yourself)

[![Home page of the website: where the cost goes, what one case is made of, and why the same disease varies](docs/images/website-home.webp)](https://www.leojune688.dev/hospital/)

## The right answers are known, so every step is checked

In a real hospital nobody knows how many errors are in the data. Here they were hidden on purpose, so each method gets a mark.

| 99.4% | €0.00 | 1.8 points |
|:---|:---|:---|
| of the errors hidden in the data were found | difference between the accounts and the cost model | fewer missed appointments after reminders; the hidden answer, 1.5, lies inside the measured range of 1.4 to 2.3 |

## Five steps

| | Step | What happens | Method | Where the method comes from |
|:---:|---|---|---|---|
| 1 | **Patients and systems** | Patients arrive, are treated and go home. Thirteen hospital systems record it, with errors. | A year simulated, event by event | Published research |
| 2 | **Integration** | The systems send each other standard messages, so that data need not be typed twice. | One hub for all messages, in HL7 and FHIR | Open standards |
| 3 | **Data platform** | All records meet in one place, where errors are found and marked. | Fingerprints that find a patient registered twice; rules about time | **Leiden:** Advances in Data Mining; master's thesis |
| 4 | **DRG cost** | Every euro spent is traced to the patients it was spent on, by disease group (DRG). | Full costing, to the cent | Costing handbook of German hospitals (InEK) |
| 5 | **Decisions** | Managers look ahead, test a change and check that it worked. | Comparison with what would have happened anyway; a search for the best plan | **Leiden:** Causal Inference, Evolutionary Algorithms, Multicriteria and Data-driven Optimisation |

Leiden stands for the MSc in Computer Science at Leiden University. The order of the work comes from practice in hospital finance and IT: agree on the data standard first, define every figure once, follow the cost from the department to the activity and the disease.

## Two Tableau dashboards

**What does treatment cost, and why?** 15 of 84 disease groups make up half of the cost of inpatient stays and day cases. Surgery after a hip fracture costs 1.6 times as much as a planned hip replacement, and the ward makes the difference.

[![Tableau dashboard of the cost per disease group: where the cost goes, what one case is made of, and why the same disease varies](web/public/tableau/drg-cost-analysis.webp)](https://public.tableau.com/views/DRGcostanalysis/DRGcostanalysis?:showVizHome=no)

**When and where do the beds run short?** On average 80% of the beds are in use, but 90% in January and 92% in February. Geriatrics is at 85% or more in eleven months of the year.

[![Tableau dashboard of the operations overview: when the beds run short, in which departments, and how many emergency patients to expect](web/public/tableau/operations-overview.webp)](https://public.tableau.com/views/Operationsoverview_17974395499810/Operationsoverview?:showVizHome=no)

Click a picture to open the dashboard in the browser. [What they show and how they are made](https://www.leojune688.dev/hospital/dashboards/) · workbooks: [cost per disease group](bi/dashboards/drg_cost_analysis/drg_cost_analysis.twbx), [operations overview](bi/dashboards/operations_overview/operations_overview.twbx)

## Find your way around

| If you want to see | Go to |
|---|---|
| the whole story in pictures | the [website](https://www.leojune688.dev/hospital/) |
| all results with their figures | [Results in detail](docs/results.md) |
| how cost is worked out | [L5 Full-cost system](docs/methods/L5_costing.md) |
| how the management questions are answered | [L6 Decision platform](docs/methods/L6_decisions.md) |
| how errors and double patients are found | [L4 Data platform](docs/methods/L4_data_platform.md), SQL in [`dbt/`](dbt) |
| how the hospital and its systems are simulated | [L1 Simulation](docs/methods/L1_simulation.md), [L2 Source systems](docs/methods/L2_source_systems.md), [L3 Integration](docs/methods/L3_integration.md) |
| where every parameter comes from | [Calibration register](docs/calibration_register.md) |
| goals, scope, courses and market practice | [About the project](docs/project.md) |
| why it was built this way | [Design decisions](docs/decisions.md) |

Built with Python, SQL (dbt on DuckDB), HL7 v2 and FHIR R4, Tableau, and a static website in Next.js.

## Run it yourself

Python 3.11 or later. One winter month takes about 1.5 minutes on a laptop.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
hdvc run --scale demo
```

<details>
<summary>The full year, the website and all other commands</summary>

```bash
hdvc check                         # validate the configuration
hdvc run --scale full              # the full year, 10 to 15 minutes and 9 GB of memory
hdvc platform --scale full         # rebuild the data platform, costing and decisions on a finished run
hdvc costing --scale full          # rebuild only the cost model, about 20 seconds
hdvc decide --scale full           # rebuild only the decisions, about 2.5 minutes
hdvc scenarios --scale full        # the what-if scenarios: 15 re-runs of the simulation, 3 to 4 minutes
hdvc validate-hl7 --scale full     # strict check of every HL7 message (optional, about one hour)
hdvc export-web --scale full       # the data of the website (web/data/), about 15 seconds
hdvc export-tableau --scale full   # the two Tableau workbooks; needs pip install -e ".[tableau]"
pytest                             # tests; the same start number gives the same files
```

The website needs Node.js 20.9 or later: `cd web && npm ci && npm run build` builds it into `web/out/`. On a disk without symbolic links use `tools/web_build.sh`. `make all` runs the full year, the scenarios and the website in one go.

The output goes to `data/<scale>/`; [data/README.md](data/README.md) describes the folders.

</details>

## What the model cannot say

It is one invented hospital and one year, and many settings are assumptions. Staff never run short in the model, and in real life they often do. So the figures say nothing about a real hospital. What can be used elsewhere is the method.

## Synthetic data and methodology

**No real data.** Every record is generated by an algorithm. No real patient, employee, hospital or company is in it. The website and the dashboards show groups only, and no figure covers fewer than 10 cases. See the [privacy statement](docs/privacy.md).

**No company's model.** The methods come from published papers, handbooks and standards, cited in each method document. Leo Zhu chose, combined and adapted them, with experience in hospital finance and IT. The model is illustrative and makes no clinical claims.

## Author and licence

[Leo Zhu](https://www.leojune688.dev): model design, parameter choices and validation. Built with AI coding tools.

Code and configuration: [MIT](LICENSE). Documents, images, workbooks and synthetic data: [CC BY 4.0](LICENSE-DATA). Code systems and standards of third parties (ICD-10, INN, LOINC, UCUM, DICOM, HL7, FHIR) are not covered; see the [third-party notices](THIRD_PARTY_NOTICES.md).
