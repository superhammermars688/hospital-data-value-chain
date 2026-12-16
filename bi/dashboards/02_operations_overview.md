# Dashboard 2: Operations overview

**Question.** When and where do the beds run short, and how many emergency patients will come
in the next four weeks?
**Audience.** Hospital management; heads of department click their own department.
**Decision it supports.** Which months and which departments to plan for first (D1), and how
many emergency patients to staff for (D3).

**What it shows.** On an average night 80% of the 350 beds are in use, which sounds like
enough room. The average hides the winter and the differences between departments: January and
February reach 90% and more, and geriatrics is at 85% or more in eleven months of the year.

## The charts

| No. | Chart | Question it answers | Form | File |
|---|---|---|---|---|
| | The year in five figures | How many stays, how long, how full, how urgent? | five tiles | `departments.csv`, `beds_by_month.csv` |
| 1 | When the beds run short | In which months is the hospital full? | bars by month, with a line at 85% | `beds_by_month.csv` |
| 2 | Where they run short | Which departments are full, and when? | coloured cells, the fullest department first | `beds_by_month.csv` |
| 3 | What comes next | How many emergency patients a day should we expect? | a bar for the expected range of each day, a dot for the number that came | `emergency_forecast.csv` |

**The two levels.** Above about 85% of beds in use, a patient who must be admitted at once may
find no free bed, and from 90% on an acute hospital can expect regular shortages (Bagust, Place
and Posnett, 1999). That study simulated a pool of 200 beds for emergency patients and looked
at the average over a long time. For a single month or department the levels are therefore a
guide, not a limit. Shares count in whole percent, as they are shown. A cell of 85% or more
carries its number, so its meaning does not rest on colour alone.

**Interaction.** A click on a department in chart 2 shows the figures of this department in
chart 1 and in the tiles; a second click brings the hospital back. Intensive care has beds but
no stays of its own, because its patients belong to the department that treats them. For
intensive care only the share of beds in use is therefore filled. Pointing at a tile shows how
its figure is defined.

## Data

`hdvc export-tableau --scale full` writes three small files to `operations_overview/data/`.
They hold counts per department and the forecast for the hospital. No row stands for a patient,
and no count is below 10, because anyone can download the data behind a workbook on Tableau
Public (D-059).

| File | One row is | Columns |
|---|---|---|
| `beds_by_month.csv` | a department and a month (11 departments, 12 months) | Department, Month, Patient nights, Bed nights |
| `departments.csv` | a department in the year (10; intensive care has no stays of its own) | Department, Stays, Nights stayed, Came as an emergency, Followed up, Came back |
| `emergency_forecast.csv` | a day, 4 to 31 December | Date, Expected, Lowest expected, Highest expected, Came |

A patient night is a patient present at midnight, a bed night a bed set up that night. Beds
are counted where they stand: a patient who lies on the ward of another department counts
there. "Followed up" are the stays of patients who left the hospital alive. The shares are
calculated in Tableau from the counts. So they are right for one department as well as for the
whole hospital, which a mean of shares would not be.

| Figure | Calculation in Tableau | Metric in [`../metrics.yaml`](../metrics.yaml) |
|---|---|---|
| Inpatient stays | `SUM([Stays])` | `inpatient_discharges` |
| Mean stay | `SUM([Nights stayed]) / SUM([Stays])` | `average_length_of_stay` |
| Beds in use | `SUM([Patient nights]) / SUM([Bed nights])` | `bed_occupancy` |
| Came in as an emergency | `SUM([Came as an emergency]) / SUM([Stays])` | `emergency_admission_share` |
| Back as an emergency within 30 days | `SUM([Came back]) / SUM([Followed up])` | `readmission_rate_30d` |

The forecast is the last of the six test forecasts of D3: a seasonal time-series model
(SARIMAX), made from the data up to 3 December. The range is its 95% interval. Over all six
test forecasts 94% of the days fell inside it
([L6, D3](../../docs/methods/L6_decisions.md)).

## The workbook

The same command writes `operations_overview/operations_overview.twbx`, a packaged workbook
with eight sheets (the three charts and the five tiles), the dashboard and its data. How it is
built is described in the [README](README.md) of this folder.

| Sheet | Rows | Columns | Colour | Tooltip |
|---|---|---|---|---|
| 1 When the beds run short | Beds in use, 0 to 100% | Month | Level (below) | beds in use, patient nights, bed nights |
| 2 Where they run short | Department, sorted by beds in use | Month | Level (below) | beds in use, patient nights, bed nights |
| 3 What comes next | Lowest to highest expected (bar) and patients who came (dot), one axis | Date | bar `#b6d5f8` with the edge `#338ced`, dot `#0f172a` | expected, range, came |
| Five tiles | | | | the definition of the figure |

| Level | Beds in use | Colour |
|---|---|---|
| Under 85% | below 85% | `#cfe0f5` |
| Tight | 85 to 89% | `#f9c3a1` |
| Short of beds | 90% or more | `#f47230` |

```
+--------------------------------------------------------------------------+
| Operations overview: when and where the beds run short                   |
| Synthetic General Hospital, 2025. On an average night 80% of the 350     |
| beds are in use. In January and February it is 90% or more, and ...      |
+--------------+--------------+--------------+--------------+--------------+
| 17,853       | 5.7 days     | 80%          | 69%          | 7.9%         |
| stays        | mean stay    | of beds used | emergencies  | came back    |
+--------------+--------------+--------------+--------------+--------------+
| Beds in use:  under 85%   85 to 89%: tight   90% or more: short of beds  |
+-------------------------------+------------------------------------------+
| 1  When the beds run short    | 2  Where they run short                  |
|    bars by month, 85% line    |    departments by month                  |
+-------------------------------+------------------------------------------+
| 3  What comes next                                                       |
|    emergency patients a day: expected range, and who came                |
+--------------------------------------------------------------------------+
| Synthetic data, generated by the Hospital Data Value Chain model. ...    |
| The 85% level: Bagust, Place and Posnett (1999). Leo Zhu.                |
+--------------------------------------------------------------------------+
```

The dashboard has a fixed size of 1400 x 1000 pixels. The sentence under the title is written
from the data, so a new run of the model changes it together with the charts.

**Picture.** `web/public/tableau/operations-overview.webp` shows the dashboard as Tableau Public
2026.3.2 draws it, in one and a half times its size. The website has it on the page about the
dashboards and on the page about the beds (D1).

**Published.** https://public.tableau.com/views/Operationsoverview_17974395499810/Operationsoverview?:showVizHome=no

## Checks

- The tiles show 17,853 stays, 5.7 days, 80%, 69% and 7.9%.
- Chart 1: February is the fullest month (92%), August the quietest (69%).
- Chart 2: geriatrics comes first; only its May is below 85%.
- Chart 3 shows 28 days; on every one the dot lies inside the bar.
- A click on geriatrics shows 627 stays, 12.5 days, 91%, 85% and 15.2%.
- The figures equal D1 and D3 in `data/full/reports/decision.md` and on the website; a test
  compares them (`tests/test_tableau_export.py`).

## References

- Bagust, A., Place, M., & Posnett, J. W. (1999). Dynamics of bed use in accommodating emergency admissions: stochastic simulation model. *BMJ*, 319(7203), 155–158. https://doi.org/10.1136/bmj.319.7203.155
- Few, S. (2013). *Information Dashboard Design: Displaying Data for At-a-Glance Monitoring* (2nd ed.). Analytics Press.
- Hyndman, R. J., & Athanasopoulos, G. (2021). *Forecasting: Principles and Practice* (3rd ed.). OTexts. https://otexts.com/fpp3/
