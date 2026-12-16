# BI layer

Definitions and dashboards of the BI layer. Tableau is the main tool
(Tableau Desktop or Tableau Public); Power BI can use the same files.

| Item | Content |
|---|---|
| `metrics.yaml` | Metric dictionary: 39 indicators with question, definition, filter, formula, unit, reference and the Tableau calculated field |
| `dashboards/` | The two Tableau dashboards, DRG cost analysis and operations overview, each with its workbook, data files and specification |
| `../data/<scale>/bi/` | The data (written by `hdvc platform` or `hdvc run`): the star schema and marts as CSV and Parquet, `data_dictionary.md`, `control_totals.csv` |
| `../data/<scale>/decision/` | Results of the decision methods D3 to D7 as CSV and Parquet (written by `hdvc run` or `hdvc decide`) |

**Connecting Tableau.** Open `data/full/bi/csv/fct_encounter.csv` as a text file, then add
the dimensions as related tables (Tableau relationships): `dim_patient` on `patient_key`,
`dim_department` on `department`, `dim_drg` on `drg`, `dim_date` on `admit_date` or
`discharge_date` = `date`. Other facts relate in the same way (`cost_centre`, `unit`, `loinc`,
`exam_code`, `drug_code`, `item_code`, `account`, `employee_key`). Reproduce the row counts
and sums in `control_totals.csv` before building a view.

**Rules.** Every indicator on a dashboard comes from `metrics.yaml`; indicators on encounters
filter `discharged_in_analysis_period`, daily indicators `dim_date.in_analysis_period`.
Published views hide cells with fewer than 10 cases; `mart_kpi_month` already empties them (`is_suppressed`).

All data are synthetic (algorithmically generated) and describe no real person, hospital
or organisation.
