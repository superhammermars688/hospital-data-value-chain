"""Dashboard 2, the operations overview (bi/dashboards/02_operations_overview.md).

    five tiles                the year: stays, mean stay, beds in use, emergencies, returns
    1  When the beds run short   share of beds in use, by month
    2  Where they run short      the same share by department and month
    3  What comes next           emergency patients a day: the forecast for four weeks, and who came

Clicking a department in chart 2 shows its own figures in the tiles and in chart 1. The shares
are calculated in Tableau from the counts below them, as bi/metrics.yaml defines them, so they
are right for one department as well as for the whole hospital. The data are counts per
department; no count is below the small-cell limit (D-059), because anyone can download the
data behind a workbook on Tableau Public.
"""

from __future__ import annotations

import math
from calendar import monthrange
from datetime import timedelta
from urllib.parse import quote

from .. import SYNTHETIC_NOTICE
from ..io import RunPaths
from .twb import (
    GRID,
    INK,
    MUTED,
    Columns,
    Source,
    Table,
    Workbook,
    attr,
    heading,
    margin,
    runs,
    tooltip,
    zone,
)

NAME = "operations_overview"

# Above about 85% of beds in use a hospital risks running short; from 90% on it can expect
# regular shortages (Bagust, Place and Posnett, 1999). Shares count in whole percent, as shown.
TIGHT, SHORT = 0.85, 0.90
LEVEL_COLOURS = {"Under 85%": "#cfe0f5", "85 to 89%": "#f9c3a1", "90% or more": "#f47230"}
# The light range bars have a darker edge, so their ends are easy to see. The captions are dark
# enough for a contrast of 4.5:1 on the tiles (WCAG 2.1).
RANGE, EDGE = "#b6d5f8", "#338ced"
TILE, CAPTION = "#f4f7fb", "#475569"

# The names the website uses (web/src/lib/labels.ts), where they are shorter.
SHORT_NAMES = {"General and Visceral Surgery": "General Surgery", "Orthopaedics and Trauma Surgery": "Orthopaedics and Trauma"}
NUMBERS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"]

FILES: dict[str, Columns] = {
    "beds_by_month.csv": [("Department", "string"), ("Month", "date"), ("Patient nights", "count"), ("Bed nights", "count")],
    "departments.csv": [
        ("Department", "string"), ("Stays", "count"), ("Nights stayed", "count"), ("Came as an emergency", "count"),
        ("Followed up", "count"), ("Came back", "count")],
    "emergency_forecast.csv": [
        ("Date", "date"), ("Expected", "real"), ("Lowest expected", "real"), ("Highest expected", "real"), ("Came", "count")],
}


# ------------------------------------------------------------------------------------ data

def tables(con, paths: RunPaths) -> dict[str, Table]:
    """File name -> (columns, rows): beds per department and month, the year per department, and
    the latest of the test forecasts (D3)."""
    beds = con.execute("""
        select coalesce(n.department_name, 'Intensive Care'), d.month, sum(c.midnight_census)::bigint, sum(c.beds)::bigint
        from marts.fct_bed_census c
        join marts.dim_date d on d.date = c.date and d.in_analysis_period
        join marts.dim_unit u on u.unit = c.unit
        left join marts.dim_department n on n.department = u.department
        group by 1, 2 order by 1, 2""").fetchall()
    year = con.execute("""
        with k as (
            select department, department_name,
                   max(cases) filter (where indicator = 'inpatient_discharges') as stays,
                   max(numerator) filter (where indicator = 'average_length_of_stay') as nights,
                   max(denominator) filter (where indicator = 'readmission_rate_30d') as followed_up,
                   max(numerator) filter (where indicator = 'readmission_rate_30d') as came_back
            from marts.mart_kpi_month where period_type = 'year' and department <> 'ALL' group by 1, 2
        ), e as (
            select department, count(*) filter (where ed_encounter_key is not null) as emergencies
            from marts.fct_encounter where encounter_class = 'inpatient' and discharged_in_analysis_period group by 1
        )
        select department_name, stays::bigint, nights::bigint, emergencies::bigint, followed_up::bigint, came_back::bigint
        from k join e using (department) order by 1""").fetchall()
    days = con.execute("""
        select cast(date as date), round(sarimax, 2), round(sarimax_lo95, 2), round(sarimax_hi95, 2), actual::bigint
        from read_csv(?) where series = 'ed_visits' qualify fold = max(fold) over () order by 1""",
                       [str(paths.base / "decision" / "forecast_backtest.csv")]).fetchall()
    beds, year = ([(SHORT_NAMES.get(r[0], r[0]), *r[1:]) for r in rows] for rows in (beds, year))
    return {file: (cols, rows) for (file, cols), rows in zip(FILES.items(), (beds, year, days), strict=True)}


def _share(rows: list[tuple]) -> float:
    """Beds in use over some rows of beds_by_month.csv, in whole percent as the dashboard counts it."""
    return round(sum(r[2] for r in rows) / sum(r[3] for r in rows), 2)


def facts(con, data: dict[str, Table]) -> dict:
    """The figures that the texts of the dashboard name."""
    beds, days = data["beds_by_month.csv"][1], data["emergency_forecast.csv"][1]
    months, names = sorted({r[1] for r in beds}), sorted({r[0] for r in beds})
    tight = {d: sum(_share([r]) >= TIGHT for r in beds if r[0] == d) for d in names}
    fullest = max(names, key=lambda d: (tight[d], _share([r for r in beds if r[0] == d])))
    return {
        "beds": round(sum(r[3] for r in beds) / sum(monthrange(m.year, m.month)[1] for m in months)), "share": _share(beds),
        "short_months": [f"{m:%B}" for m in months if _share([r for r in beds if r[1] == m]) >= SHORT],
        "fullest": fullest, "tight_months": tight[fullest], "origin": days[0][0] - timedelta(days=1),
        "range": (20 * math.floor(min(r[2] for r in days) / 20), 20 * math.ceil(max(max(r[3], r[4]) for r in days) / 20)),
    }


# -------------------------------------------------------------------------------- workbook

def _rules(**rules: str) -> str:
    """The style of a sheet: one rule per element, without field names, lines between cells and null warnings."""
    rules = {
        "worksheet": "".join(f"<format attr='display-field-labels' scope='{s}' value='false' />" for s in ("rows", "cols")),
        "table": "<format attr='show-null-value-warning' value='false' /><format attr='background-color' value='#00000000' />",
        "table-div": "".join(f"<format attr='line-visibility' scope='{s}' value='off' />" for s in ("rows", "cols")),
        "zeroline": "<format attr='line-visibility' value='off' />",
        "gridline": "<format attr='line-visibility' value='off' />",
        **{k.replace("_", "-"): v for k, v in rules.items()},
    }
    return "<style>" + "".join(f"<style-rule element='{e}'>{v}</style-rule>" for e, v in rules.items()) + "</style>"


def _pane(mark: str, encodings: str, style: str, *, line: str = "", tip: str = "", label: str = "", axis: str = "") -> str:
    return (f"<pane{axis} selection-relaxation-option='selection-relaxation-allow'><view><breakdown value='auto' /></view>"
            f"<mark class='{mark}' /><encodings>{encodings}</encodings>{line}{tip}{label}<style>{style}</style></pane>")


# Numbers stand in the middle of their mark, in dark ink.
INSIDE = ("<style-rule element='cell'><format attr='text-align' value='center' /><format attr='vertical-align' value='center' /></style-rule>"
          "<style-rule element='datalabel'><format attr='color-mode' value='user' /><format attr='color' value='" + INK + "' />"
          "<format attr='font-size' value='{size}' /></style-rule>")


def _tile(wb: Workbook, src: Source, name: str, field: str, how: str, unit: str, caption: str, meaning: str) -> str:
    """One large figure with a line of text below it; pointing at it shows how it is defined."""
    ref = src.ref(field, how)
    big = {"fontsize": "22", "bold": "true", "fontcolor": INK}
    label = runs((f"<{ref}>", big), *([(unit, big)] if unit else []), ("\n" + caption, {"fontsize": "10", "fontcolor": CAPTION}))
    pane = _pane(
        "Text", f"<text column={attr(ref)} />",
        "<style-rule element='cell'><format attr='text-align' value='center' /><format attr='vertical-align' value='center' /></style-rule>"
        "<style-rule element='mark'><format attr='mark-labels-show' value='true' /></style-rule>",
        tip=f"<customized-tooltip show-buttons='false'>{runs((meaning, {'fontcolor': INK, 'fontsize': '10'}))}</customized-tooltip>",
        label=f"<customized-label>{label}</customized-label>")
    return wb.sheet(src, name, "", [(field, how)], style=_rules(), panes=pane, rows="", cols="")


def _choose(wb: Workbook, n: int, source: str, src: Source, target: Source, keep: list[str]) -> str:
    """Filter action: a click on a department filters the sheets on `target`, all but those in `keep`."""
    left = quote(f"[{target.id}].[Department]~s0", safe="")
    link = f"tsl:{quote(wb.dashboard, safe='')}?{left}=<[{src.id}].[Department]~na>"
    caption = attr(f"Show the department ({target.caption.lower()})")
    return (f"<action caption={caption} name='[Action{n}_HDVC]'><activation auto-clear='true' type='on-select' />"
            f"<source dashboard={attr(wb.dashboard)} type='sheet' worksheet={attr(source)} />"
            f"<link caption={caption} delimiter=',' escape='\\' expression={attr(link)} include-null='true' multi-select='true' "
            f"url-escape='true' /><command command='tsc:tsl-filter'><param name='exclude' value={attr(','.join(keep))} />"
            f"<param name='target' value={attr(wb.dashboard)} /></command></action>")


def workbook(data: dict[str, Table], facts: dict) -> str:
    wb = Workbook(NAME, "Operations overview")
    whole, count = "p0%", "n#,##0"
    beds = Source(NAME, "beds_by_month.csv", data["beds_by_month.csv"][0],
                  {"Patient nights": count, "Bed nights": count, "Beds in use": whole, "Share from 85%": whole},
                  colours=("Level", "usr", LEVEL_COLOURS),
                  calcs={
                      "Beds in use": ("real", "SUM([Patient nights]) / SUM([Bed nights])"),
                      "Level": ("string", f'IF ROUND([Beds in use], 2) >= {SHORT} THEN "90% or more" '
                                          f'ELSEIF ROUND([Beds in use], 2) >= {TIGHT} THEN "85 to 89%" ELSE "Under 85%" END'),
                      "Share from 85%": ("real", f"IF ROUND([Beds in use], 2) >= {TIGHT} THEN [Beds in use] END"),
                      "Cell": ("integer", "MIN(1)"),
                  })
    year = Source(NAME, "departments.csv", data["departments.csv"][0],
                  {"Stays": count, "Mean stay": "n#,##0.0", "Emergency share": whole, "Return share": "p0.0%"},
                  calcs={
                      "Mean stay": ("real", "SUM([Nights stayed]) / SUM([Stays])"),
                      "Emergency share": ("real", "SUM([Came as an emergency]) / SUM([Stays])"),
                      "Return share": ("real", "SUM([Came back]) / SUM([Followed up])"),
                  })
    days = Source(NAME, "emergency_forecast.csv", data["emergency_forecast.csv"][0],
                  {"Date": "*dddd d mmmm yyyy", "Expected": count, "Lowest expected": count, "Highest expected": count, "Came": count},
                  calcs={"Range": ("real", "SUM([Highest expected]) - SUM([Lowest expected])")})

    # The tiles.
    sheets = {
        "Stays": _tile(wb, year, "Stays", "Stays", "sum", "", "inpatient stays", "Inpatient stays that ended in the year."),
        "Mean stay": _tile(wb, year, "Mean stay", "Mean stay", "usr", " days", "mean stay", "Nights from admission to discharge, on average."),
        "Beds in use": _tile(wb, beds, "Beds in use", "Beds in use", "usr", "", "of beds in use on an average night",
                             "Patients present at midnight, divided by the beds set up."),
        "Emergencies": _tile(wb, year, "Emergencies", "Emergency share", "usr", "", "came in as an emergency",
                             "Share of the inpatient stays that began in the emergency department."),
        "Returns": _tile(wb, year, "Returns", "Return share", "usr", "", "back as an emergency within 30 days",
                         "Share of the stays after which the patient came back as an emergency within 30 days."),
    }
    tiles = list(sheets)

    # Charts 1 and 2: the same share, the same colours.
    share, level, month, department = beds.ref("Beds in use", "usr"), beds.ref("Level", "usr"), beds.ref("Month", "mn"), beds.ref("Department", "none")
    parts = "".join(f"<lod column={attr(beds.ref(c, 'sum'))} />" for c in ("Patient nights", "Bed nights"))
    lines = [("Beds in use", share), ("Patient nights", beds.ref("Patient nights", "sum")), ("Bed nights", beds.ref("Bed nights", "sum"))]
    months = (f"<format attr='text-format' field={attr(month)} value='iLLL' /><format attr='font-size' field={attr(month)} value='10' />"
              f"<format attr='color' field={attr(month)} value='{MUTED}' /><format attr='text-orientation' field={attr(month)} value='0' />")
    used = [("Beds in use", "usr"), ("Level", "usr"), ("Month", "mn"), ("Patient nights", "sum"), ("Bed nights", "sum")]
    s1, s2, s3 = "When the beds run short", "Where they run short", "What comes next"
    sheets[s1] = wb.sheet(
        beds, s1, heading(f"1  {s1}", "Share of beds in use at midnight, by month. The line marks 85%."), used,
        style=_rules(
            axis=(f"<encoding attr='space' class='0' field={attr(share)} field-type='quantitative' max='1.0' min='0.0' range-type='fixed' "
                  f"scope='rows' type='space' /><format attr='display' class='0' field={attr(share)} scope='rows' value='false' />"),
            cell=f"<format attr='text-format' field={attr(share)} value='{whole}' />", label=months,
            refline=("<format attr='fill-above' id='refline0' value='#00000000' /><format attr='fill-below' id='refline0' value='#00000000' />"
                     "<format attr='line-visibility' id='refline0' value='on' /><format attr='line-pattern-only' id='refline0' value='dashed' />"
                     f"<format attr='stroke-color' id='refline0' value='{INK}' />")),
        panes=_pane(
            "Bar", f"<color column={attr(level)} /><text column={attr(share)} />{parts}",
            INSIDE.format(size=11) + "<style-rule element='mark'><format attr='mark-labels-show' value='true' />"
            "<format attr='mark-labels-cull' value='true' /><format attr='size' value='1.8' /></style-rule>",
            line=(f"<reference-line axis-column={attr(share)} enable-instant-analytics='true' formula='constant' id='refline0' label-type='none' "
                  f"scope='per-table' value='{TIGHT}' value-column={attr(share)} z-order='1' />"),
            tip=tooltip([month], lines)),
        rows=share, cols=month)
    # Each cell of chart 2 is a bar from 0 to 1 that fills its cell; square marks would leave gaps or overlap.
    cell, shown = beds.ref("Cell", "usr"), beds.ref("Share from 85%", "usr")
    sheets[s2] = wb.sheet(
        beds, s2, heading(f"2  {s2}", "The same share by department. Click a department to see its own figures."),
        [*used, ("Department", "none"), ("Share from 85%", "usr"), ("Cell", "usr")],
        sort=f"<computed-sort column={attr(department)} direction='DESC' using={attr(share)} />",
        style=_rules(
            axis=(f"<encoding attr='space' class='0' field={attr(cell)} field-type='quantitative' max='1.0' min='0.0' range-type='fixed' "
                  f"scope='cols' type='space' /><format attr='display' class='0' field={attr(cell)} scope='cols' value='false' />"),
            cell=f"<format attr='text-format' field={attr(shown)} value='{whole}' />",
            label=months + f"<format attr='font-size' field={attr(department)} value='10' /><format attr='color' field={attr(department)} value='{INK}' />",
            header=f"<format attr='width' field={attr(department)} value='190' />"),
        panes=_pane(
            "Bar", f"<color column={attr(level)} /><text column={attr(shown)} /><lod column={attr(share)} />{parts}",
            INSIDE.format(size=9) + "<style-rule element='mark'><format attr='mark-labels-show' value='true' />"
            "<format attr='mark-labels-cull' value='false' /><format attr='size' value='2' /><format attr='has-stroke' value='true' />"
            "<format attr='stroke-color' value='#ffffff' /></style-rule>",
            tip=tooltip([department, month], lines)),
        rows=department, cols=f"({month} / {cell})")

    # Chart 3: a bar from the lowest to the highest expected number, and a dot for the number that came.
    low, came, date = days.ref("Lowest expected", "sum"), days.ref("Came", "sum"), days.ref("Date", "none")
    bottom, top = facts["range"]
    detail = [("Expected", "sum"), ("Lowest expected", "sum"), ("Highest expected", "sum"), ("Came", "sum")]
    lod = "".join(f"<lod column={attr(days.ref(*d))} />" for d in detail)
    tip = tooltip([date], [("Expected", days.ref("Expected", "sum")), ("Range", low, days.ref("Highest expected", "sum")), ("Came", came)])
    size = f"<size column={attr(days.ref('Range', 'usr'))} />"
    mark = "<style-rule element='mark'><format attr='mark-color' value='{0}' /><format attr='size' value='{1}' />{2}</style-rule>"
    bar = mark.format(RANGE, 1.1, f"<format attr='has-stroke' value='true' /><format attr='stroke-color' value='{EDGE}' />")
    sheets[s3] = wb.sheet(
        days, s3, heading(f"3  {s3}", f"Emergency patients a day, four weeks ahead. Bars: the range the forecast expected on {facts['origin']:%-d %B}. "
                                      "Dots: the patients who came."),
        [*detail, ("Date", "none"), ("Range", "usr")],
        style=_rules(
            axis=(f"<encoding attr='space' class='0' field={attr(low)} field-type='quantitative' max='{top}.0' min='{bottom}.0' range-type='fixed' "
                  f"scope='rows' type='space' /><encoding attr='space' class='0' field={attr(came)} field-type='quantitative' fold='true' "
                  f"scope='rows' synchronized='true' type='space' /><format attr='title' class='0' field={attr(low)} scope='rows' value='' />"
                  f"<format attr='display' class='0' field={attr(came)} scope='rows' value='false' />"),
            label=(f"<format attr='text-format' field={attr(date)} value='*ddd d' /><format attr='text-orientation' field={attr(date)} value='0' />"
                   + "".join(f"<format attr='font-size' field={attr(r)} value='9' /><format attr='color' field={attr(r)} value='{MUTED}' />"
                             for r in (date, low))),
            gridline=(f"<format attr='line-visibility' scope='rows' value='on' /><format attr='stroke-color' scope='rows' value='{GRID}' />"
                      "<format attr='line-visibility' scope='cols' value='off' />")),
        panes=(_pane("GanttBar", size + lod, bar, tip=tip)
               + _pane("GanttBar", size + lod, bar, tip=tip, axis=f" id='1' y-axis-name={attr(low)}")
               + _pane("Circle", lod, mark.format(INK, 0.6, ""), tip=tip, axis=f" id='2' y-axis-name={attr(came)}")),
        rows=f"({low} + {came})", cols=date)

    # The page.
    when = " and ".join([", ".join(facts["short_months"][:-1]), facts["short_months"][-1]] if len(facts["short_months"]) > 1 else facts["short_months"])
    message = (f"On an average night {100 * facts['share']:.0f}% of the {facts['beds']} beds are in use. "
               + (f"In {when} it is 90% or more, and " if when else "No month reaches 90%, but ")
               + f"{facts['fullest'].lower()} is at 85% or more in {NUMBERS[facts['tight_months']]} "
               + ("month" if facts["tight_months"] == 1 else "months") + " of the year.")
    title = runs(("Operations overview: when and where the beds run short", {"fontsize": "20", "bold": "true", "fontcolor": INK}),
                 (f"\nSynthetic General Hospital, {facts['period']}. {message}", {"fontsize": "11", "fontcolor": MUTED}))
    small = {"fontsize": "10", "fontcolor": MUTED}
    key = [(" under 85%      ", "Under 85%"), (" 85 to 89%: tight      ", "85 to 89%"), (" 90% or more: short of beds", "90% or more")]
    legend = runs(("Beds in use:   ", small), *(r for text, v in key for r in (("■", {"fontsize": "12", "fontcolor": LEVEL_COLOURS[v]}), (text, small))))
    foot = runs((SYNTHETIC_NOTICE.replace("SYNTHETIC DATA - generated", "Synthetic data, generated")
                 + f" No figure covers fewer than {facts['min_cell']} cases. The 85% level: Bagust, Place and Posnett (1999). Leo Zhu.",
                 {"fontsize": "9", "fontcolor": MUTED}))
    alt = {
        s1: "Bar chart of the share of beds in use in each month of the year, with a line at 85%.",
        s2: "Heat map of the share of beds in use, by department and month. Shares of 85% or more carry their number.",
        s3: "Chart of 28 days: the range of emergency patients the forecast expected, and the number that came.",
    }
    zones = (zone(2, 800, 900, 98400, 8600, title + margin(4), type_v2="text")
             + "".join(zone(3 + i, 1000 + i * 19680, 9800, 19280, 8800, margin(0, TILE), name=s, show_title="false") for i, s in enumerate(tiles))
             + zone(8, 800, 19200, 98400, 3200, legend + margin(4), type_v2="text")
             + zone(9, 800, 22600, 40400, 42000, margin(4), name=s1, alt_text=alt[s1])
             + zone(10, 42000, 22600, 57200, 42000, margin(4), name=s2, alt_text=alt[s2])
             + zone(11, 800, 65200, 98400, 30600, margin(4), name=s3, alt_text=alt[s3])
             + zone(12, 800, 96000, 98400, 3400, foot + margin(4), type_v2="text"))

    # A click on a department in chart 2 filters chart 1 and the tiles.
    choose = (_choose(wb, 1, s2, beds, beds, [s2, s3, *(t for t in tiles if t != "Beds in use")])
              + _choose(wb, 2, s2, beds, year, [s1, s2, s3, "Beds in use"])
              + "<datasources>" + "".join(f"<datasource caption={attr(s.caption)} name={attr(s.id)} />" for s in (beds, year)) + "</datasources>"
              + "".join(f"<datasource-dependencies datasource={attr(s.id)}>{s.column('Department')}</datasource-dependencies>" for s in (beds, year)))
    return wb.document([beds, year, days], choose, sheets, zones, hidden=tuple(tiles))
