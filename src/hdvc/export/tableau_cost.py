"""Dashboard 1, the DRG cost analysis (bi/dashboards/01_drg_cost_analysis.md).

    1  Where the cost goes         the disease groups that make up half of the full cost
    2  What one case is made of    mean full cost per case, by area of the hospital
    3  Why the same disease varies mean full cost per case, by level of complications

The data are totals and means per disease group. No row stands for a patient or a case, and no
row covers fewer cases than the small-cell limit (D-059), because anyone can download the data
behind a workbook on Tableau Public.
"""

from __future__ import annotations

from xml.sax.saxutils import escape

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

NAME = "drg_cost_analysis"
MIN_LEVEL_CASES = 30     # sheet 3 compares means, so every level needs this many cases
LEVEL_DISEASES = 8       # sheet 3 shows the largest disease groups that qualify

# Same colours as the website (web/src/lib/cohort.ts); the order is checked for
# colour-blind readers (adjacent segments of a bar stay apart).
AREA_COLOURS = {
    "Ward": "#257de0", "Theatre and anaesthesia": "#00b894", "Intensive care": "#f47230",
    "Heart catheter lab": "#6a4ce2", "Delivery suite": "#ee7fac", "Diagnostics and therapy": "#008a17",
    "Emergency department": "#f2a600",
}
LEVEL_COLOURS = {"None": "#9dc8f7", "Some": "#338ced", "Major": "#0f4a96"}
BAR = "#0f766e"
EURO, EURO_M = 'c"€"#,##0;-"€"#,##0', 'c"€"#,##0,,.0M;-"€"#,##0,,.0M'
PERCENT = "p0%"

FILES: dict[str, Columns] = {
    "cost_by_disease.csv": [
        ("Rank", "integer"), ("Disease", "string"), ("Body system", "string"), ("Cases", "count"), ("Mean stay (days)", "real"),
        ("Full cost", "real"), ("Share of cost", "real"), ("Running share", "real"), ("Cost per case", "real"),
        ("Lower quartile", "real"), ("Upper quartile", "real")],
    "cost_by_area.csv": [
        ("Rank", "integer"), ("Disease", "string"), ("Area order", "integer"), ("Area", "string"), ("Cases", "count"),
        ("Cost per case", "real"), ("Share of case", "real")],
    "cost_by_complications.csv": [
        ("Rank", "integer"), ("Disease", "string"), ("Level order", "integer"), ("Complications", "string"), ("Cases", "count"),
        ("Mean stay (days)", "real"), ("Cost per case", "real"), ("Lower quartile", "real"), ("Upper quartile", "real")],
}


def tables(con, paths: RunPaths) -> dict[str, Table]:
    """File name -> (columns, rows). Sheets 1 and 2 cover the disease groups that make up half of
    the cost, sheet 3 the largest groups with every complication level."""
    half = con.execute("select min(cost_rank) from marts.mart_disease_cost where cumulative_share >= 0.5").fetchone()[0]
    disease = con.execute("""
        select cost_rank, disease, mdc_label, cases, mean_los_days, cost_full, cost_share, cumulative_share,
               mean_cost_full, cost_q1, cost_q3
        from marts.mart_disease_cost where cost_rank <= ? order by cost_rank""", [half]).fetchall()
    area = con.execute("""
        select cost_rank, disease, area_order, area, cases, mean_cost_full, share_of_case
        from marts.mart_disease_cost_area where cost_rank <= ? and mean_cost_full > 0
        order by cost_rank, area_order""", [half]).fetchall()
    level = con.execute("""
        with full_split as (
            select base_drg from marts.mart_disease_cost_level where cases >= ?
            group by base_drg having count(*) = 3 order by min(cost_rank) limit ?
        )
        select dense_rank() over (order by cost_rank) as position, disease, level_order, complications, cases,
               mean_los_days, mean_cost_full, cost_q1, cost_q3
        from marts.mart_disease_cost_level where base_drg in (select base_drg from full_split)
        order by cost_rank, level_order""", [MIN_LEVEL_CASES, LEVEL_DISEASES]).fetchall()
    return {file: (cols, rows) for (file, cols), rows in zip(FILES.items(), (disease, area, level), strict=True)}


def facts(con, data: dict[str, Table]) -> dict:
    """The figures that the texts of the dashboard name."""
    cases, cost, groups = con.execute("""
        select count(*), sum(cast(cost_full as decimal(38, 6)))::double, count(distinct d.base_drg)
        from marts.fct_case_cost join marts.dim_drg d using (drg) where in_drg_scope""").fetchone()
    return {"half": len(data["cost_by_disease.csv"][1]), "groups": groups, "cases": cases, "cost": cost}


def _sheet(wb: Workbook, src: Source, name: str, title: str, subtitle: str, *, dims: list[str], measures: list[tuple[str, str]],
           x: tuple[str, str], mark: str, encodings: str, manual_order: list[str], tip: str, size: float, labels: bool,
           axis: bool, label_format: str) -> str:
    """Bars or circles, one line per disease in the order of its rank."""
    disease, xref = src.ref("Disease", "none"), src.ref(*x)
    sort = f"<computed-sort column={attr(disease)} direction='ASC' using={attr(src.ref('Rank', 'min'))} />"
    if src.colours:
        buckets = "".join(f"<bucket>&quot;{escape(v)}&quot;</bucket>" for v in manual_order)
        sort += (f"<manual-sort column={attr(src.ref(src.colours[0], 'none'))} direction='ASC'>"
                 f"<dictionary>{buckets}</dictionary></manual-sort>")
    grid = "" if axis else "<format attr='line-visibility' scope='cols' value='off' />"
    style = (
        "<style>"
        f"<style-rule element='axis'><format attr='display' class='0' field={attr(xref)} scope='cols' value='{str(axis).lower()}' />"
        f"<format attr='title' class='0' field={attr(xref)} scope='cols' value='' />"
        f"<format attr='text-format' field={attr(xref)} value={attr(label_format)} /></style-rule>"
        f"<style-rule element='cell'><format attr='text-format' field={attr(xref)} value={attr(label_format)} /></style-rule>"
        f"<style-rule element='label'><format attr='font-size' field={attr(disease)} value='10' />"
        f"<format attr='color' field={attr(disease)} value='{INK}' /></style-rule>"
        f"<style-rule element='header'><format attr='width' field={attr(disease)} value='235' /></style-rule>"
        f"<style-rule element='gridline'><format attr='stroke-color' scope='cols' value='{GRID}' />{grid}</style-rule>"
        "<style-rule element='worksheet'><format attr='display-field-labels' scope='rows' value='false' /></style-rule>"
        "<style-rule element='table-div'><format attr='line-visibility' scope='rows' value='off' />"
        "<format attr='line-visibility' scope='cols' value='off' /></style-rule>"
        "<style-rule element='zeroline'><format attr='line-visibility' scope='cols' value='off' /></style-rule></style>")
    mark_style = (f"<format attr='mark-labels-show' value='{str(labels).lower()}' />"
                  f"<format attr='size' value='{size}' />"
                  + ("" if src.colours else f"<format attr='mark-color' value='{BAR}' />")
                  + "<format attr='mark-transparency' value='255' />")
    pane = ("<pane selection-relaxation-option='selection-relaxation-allow'><view><breakdown value='auto' /></view>"
            f"<mark class='{mark}' /><encodings>{encodings}</encodings>{tip}"
            f"<style><style-rule element='mark'>{mark_style}</style-rule></style></pane>")
    return wb.sheet(src, name, heading(title, subtitle), [(d, "none") for d in dims] + measures,
                    sort=sort, style=style, panes=pane, rows=disease, cols=xref)


def workbook(data: dict[str, Table], facts: dict) -> str:
    wb = Workbook(NAME, "DRG cost analysis")
    f = {"Full cost": EURO_M, "Cost per case": EURO, "Lower quartile": EURO, "Upper quartile": EURO,
         "Share of cost": PERCENT, "Running share": PERCENT, "Share of case": PERCENT, "Mean stay (days)": "n#,##0.0",
         "Cases": "n#,##0"}
    dis, area, lev = (Source(NAME, n, data[n][0], f, c) for n, c in (
        ("cost_by_disease.csv", None), ("cost_by_area.csv", ("Area", "none", AREA_COLOURS)),
        ("cost_by_complications.csv", ("Complications", "none", LEVEL_COLOURS))))
    s1, s2, s3 = "Where the cost goes", "What one case is made of", "Why the same disease varies"

    sheets = {s1: _sheet(
        wb, dis, s1, "1  Where the cost goes", f"Full cost of the year. These {facts['half']} of {facts['groups']} disease groups make up half of it.",
        dims=["Disease"], measures=[("Rank", "min"), ("Full cost", "sum"), ("Cases", "sum"), ("Cost per case", "sum"),
                                    ("Share of cost", "sum"), ("Mean stay (days)", "sum")],
        x=("Full cost", "sum"), mark="Bar",
        encodings=(f"<text column={attr(dis.ref('Full cost', 'sum'))} />"
                   + "".join(f"<lod column={attr(dis.ref(c, 'sum'))} />" for c in ("Cases", "Cost per case", "Share of cost", "Mean stay (days)"))),
        manual_order=[],
        tip=tooltip([dis.ref("Disease", "none")],
                    [("Full cost", dis.ref("Full cost", "sum")), ("Share of all DRG cases' cost", dis.ref("Share of cost", "sum")),
                     ("Cases", dis.ref("Cases", "sum")), ("Cost per case", dis.ref("Cost per case", "sum")),
                     ("Mean stay in days", dis.ref("Mean stay (days)", "sum"))]),
        size=1.1, labels=True, axis=False, label_format=EURO_M)}
    sheets[s2] = _sheet(
        wb, area, s2, "2  What one case is made of", "Mean full cost per case, by the area of the hospital where it arises.",
        dims=["Disease", "Area"], measures=[("Rank", "min"), ("Cost per case", "sum"), ("Share of case", "sum")],
        x=("Cost per case", "sum"), mark="Bar",
        encodings=f"<color column={attr(area.ref('Area', 'none'))} /><lod column={attr(area.ref('Share of case', 'sum'))} />",
        manual_order=list(reversed(AREA_COLOURS)),     # Tableau puts the last value next to the axis: the ward
        tip=tooltip([area.ref("Disease", "none"), area.ref("Area", "none")],
                    [("Cost per case in this area", area.ref("Cost per case", "sum")),
                     ("Share of the case", area.ref("Share of case", "sum"))]),
        size=1.1, labels=False, axis=True, label_format=EURO)
    sheets[s3] = _sheet(
        wb, lev, s3, "3  Why the same disease varies", "Mean full cost per case, by level of complications or other illnesses.",
        dims=["Disease", "Complications"], measures=[("Rank", "min"), ("Cost per case", "sum"), ("Cases", "sum"), ("Mean stay (days)", "sum")],
        x=("Cost per case", "sum"), mark="Circle",
        encodings=(f"<color column={attr(lev.ref('Complications', 'none'))} />"
                   + "".join(f"<lod column={attr(lev.ref(c, 'sum'))} />" for c in ("Cases", "Mean stay (days)"))),
        manual_order=list(LEVEL_COLOURS),
        tip=tooltip([lev.ref("Disease", "none")],
                    [("Complications", lev.ref("Complications", "none")), ("Cost per case", lev.ref("Cost per case", "sum")),
                     ("Cases", lev.ref("Cases", "sum")), ("Mean stay in days", lev.ref("Mean stay (days)", "sum"))]),
        size=2.2, labels=False, axis=True, label_format=EURO)

    title = runs(("DRG cost analysis: what treatment costs, and why", {"fontsize": "20", "bold": "true", "fontcolor": INK}),
                 (f"\nSynthetic General Hospital, {facts['period']}. {facts['cases']:,} inpatient and day cases, "
                  f"full cost €{facts['cost'] / 1e6:,.1f} million.", {"fontsize": "11", "fontcolor": MUTED}))
    foot = runs((SYNTHETIC_NOTICE.replace("SYNTHETIC DATA - generated", "Synthetic data, generated")
                 + f" No row covers fewer than {facts['min_cell']} cases. Leo Zhu.", {"fontsize": "9", "fontcolor": MUTED}))
    zones = (
        zone(2, 800, 1000, 98400, 9000, title + margin(4), type_v2="text")
        + zone(3, 800, 10500, 41200, 52500, margin(4), name=s1)
        + zone(4, 42000, 10500, 43200, 52500, margin(4), name=s2)
        + zone(5, 85200, 14500, 14000, 24000, margin(4), name=s2, pane_specification_id="0", param=area.ref("Area", "none"), type_v2="color")
        + zone(6, 800, 64000, 84400, 31500, margin(4), name=s3)
        + zone(7, 85200, 68000, 14000, 13000, margin(4), name=s3, pane_specification_id="0", param=lev.ref("Complications", "none"), type_v2="color")
        + zone(8, 800, 96000, 98400, 3400, foot + margin(4), type_v2="text"))
    highlight = (
        "<action caption='Highlight the disease' name='[Action1_HDVC]'><activation auto-clear='true' type='on-hover' />"
        f"<source dashboard={attr(wb.dashboard)} type='sheet' /><command command='tsc:brush'>"
        f"<param name='field-captions' value='Disease' /><param name='target' value={attr(wb.dashboard)} /></command></action>")
    return wb.document([dis, area, lev], highlight, sheets, zones)
