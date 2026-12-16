"""The two Tableau workbooks and the rows behind them (written by `hdvc export-tableau`).

Rows and workbooks are committed, so they are read here as published: groups only, no count
under 10, the same figures as the website. A workbook must be the one its module makes from
those rows, every field, sheet and window it names must exist, and its extract must hold the
rows of the CSV files.
"""

from __future__ import annotations

import csv
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from itertools import combinations
from pathlib import Path

import pytest

from hdvc.export import tableau_cost as cost
from hdvc.export import tableau_operations as operations
from hdvc.export.tableau import DASHBOARDS
from hdvc.export.twb import check, write

ROOT = Path(__file__).resolve().parents[1]
READ = {"string": str, "date": date.fromisoformat, "real": float, "integer": int, "count": int}
GROUPS = {"Department", "Disease", "Body system", "Area", "Complications"}
FIELD = re.compile(r"\[[^\]]+\]")
both = pytest.mark.parametrize("dashboard", DASHBOARDS, ids=lambda d: d.NAME)


def folder(dashboard) -> Path:
    return ROOT / "bi" / "dashboards" / dashboard.NAME


def published_rows(dashboard) -> dict:
    """File name -> (columns, rows), with the types the extract has."""
    data = {}
    for file, cols in dashboard.FILES.items():
        with (folder(dashboard) / "data" / file).open(encoding="utf-8", newline="") as f:
            head, *body = csv.reader(f)
        assert head == [c for c, _ in cols]
        data[file] = (cols, [tuple(READ[ty](v) for v, (_, ty) in zip(r, cols, strict=True)) for r in body])
    return data


def published_workbook(dashboard) -> str:
    with zipfile.ZipFile(folder(dashboard) / f"{dashboard.NAME}.twbx") as z:
        return z.read(f"{dashboard.NAME}.twb").decode("utf-8")


def website(name: str) -> dict:
    return json.loads((ROOT / "web" / "data" / f"{name}.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------------------------ rows

@both
def test_rows_are_groups_of_at_least_ten_cases(dashboard):
    for file, (cols, rows) in published_rows(dashboard).items():
        check(file, (cols, rows), least=10)
        assert {c for c, ty in cols if ty == "string"} <= GROUPS, file
        assert any(ty == "count" for _, ty in cols), file


def test_a_small_count_is_refused():
    cols = [("Department", "string"), ("Stays", "count")]
    check("stays.csv", (cols, [("A", 10)]), least=10)
    for rows in ([("A", 10), ("B", 9)], []):
        with pytest.raises(ValueError, match="stays.csv"):
            check("stays.csv", (cols, rows), least=10)


def test_cost_figures_are_those_of_the_website():
    web = website("cost")["disease"]
    disease, area, _ = (rows for _, rows in published_rows(cost).values())
    assert len(disease) == web["half_of_cost"]
    for r, w in zip(disease, web["rows"], strict=False):
        assert (r[1], r[3]) == (w["disease"], w["cases"])
        assert r[5] == pytest.approx(w["cost_full"], abs=0.01)
    means = {(a["disease"], a["area"]): a["mean_cost_full"] for a in web["areas"]}
    for r in area:
        assert r[5] == pytest.approx(means[r[1], r[3]], abs=0.01)


def in_use(rows) -> float:
    return sum(r[2] for r in rows) / sum(r[3] for r in rows)


def test_operations_figures_are_those_of_the_website():
    web = website("decisions")
    hospital = {i["indicator"]: i["value"] for i in web["d1"]["indicators"]}
    beds, year, days = (rows for _, rows in published_rows(operations).values())
    stays, nights, emergencies, followed_up, came_back = (sum(r[i] for r in year) for i in range(1, 6))
    assert stays == hospital["inpatient_discharges"]
    assert emergencies == web["d7"]["cases_by_pathway"]["emergency admission"]
    assert nights / stays == pytest.approx(hospital["average_length_of_stay"], abs=1e-4)
    assert came_back / followed_up == pytest.approx(hospital["readmission_rate_30d"], abs=1e-4)
    assert in_use(beds) == pytest.approx(hospital["bed_occupancy"], abs=1e-4)

    months = {m["period"]: m["value"] for m in web["d1"]["monthly"] if m["indicator"] == "bed_occupancy"}
    assert {r[1].isoformat() for r in beds} == set(months)
    for month, value in months.items():
        assert in_use([r for r in beds if r[1].isoformat() == month]) == pytest.approx(value, abs=1e-4)

    labels = (ROOT / "web" / "src" / "lib" / "labels.ts").read_text(encoding="utf-8")
    names = dict(re.findall(r'(\w+): "([^"]+)"', re.search(r"DEPARTMENTS\b[^{]*\{([^}]*)\}", labels)[1]))
    departments = {names[d["department"]]: d for d in web["d1"]["by_department"]}
    assert {r[0] for r in beds} == {r[0] for r in year} | {"Intensive Care"}
    for name, *counts in year:
        w = departments[name]
        assert counts[0] == w["inpatient_discharges"]
        assert counts[1] / counts[0] == pytest.approx(w["average_length_of_stay"], abs=1e-4)
        assert counts[4] / counts[3] == pytest.approx(w["readmission_rate_30d"], abs=1e-4)
        assert in_use([r for r in beds if r[0] == name]) == pytest.approx(w["bed_occupancy"], abs=1e-4)

    page = {r["department"]: r for r in web["d1"]["beds"]["by_department"]}
    assert set(page) == {r[0] for r in beds}
    for name, w in page.items():
        rows = sorted((r for r in beds if r[0] == name), key=lambda r: r[1])
        assert w["months"] == pytest.approx([r[2] / r[3] for r in rows], abs=1e-6)
        assert w["year"] == pytest.approx(in_use(rows), abs=1e-6)

    last = [d for d in web["d3"]["backtest"] if d["series"] == "ed_visits" and d["fold"] == len(web["d3"]["origins"])]
    assert len(last) == web["d3"]["horizon_days"]
    for (day, *values), w in zip(days, last, strict=True):
        assert day.isoformat() == w["date"]
        assert values == pytest.approx([w["sarimax"], w["sarimax_lo95"], w["sarimax_hi95"], w["actual"]], abs=0.01)


# -------------------------------------------------------------------------------- workbook

@both
def test_published_workbook_fits_the_code_and_the_rows(dashboard):
    data, web = published_rows(dashboard), website("cost")
    facts = {"period": web["period"][0][:4], "min_cell": 10}
    if dashboard is cost:
        facts |= {"half": web["disease"]["half_of_cost"], "groups": web["disease"]["groups"],
                  "cases": int(web["drg"]["cases"]), "cost": web["drg"]["cost_full"]}
    else:
        facts |= operations.facts(None, data)
    assert published_workbook(dashboard) == dashboard.workbook(data, facts)


@both
def test_everything_the_workbook_names_exists(dashboard):
    root = ET.fromstring(published_workbook(dashboard).split("\n", 1)[1])
    fields = {d.get("name"): {c.get("name") for c in d.findall("column")} for d in root.find("datasources")}
    known = {}
    for sheet in root.iter("worksheet"):
        name, known[sheet.get("name")] = sheet.get("name"), set()
        for use in sheet.iter("datasource-dependencies"):
            source, columns = use.get("datasource"), {c.get("name") for c in use.findall("column")}
            in_formulas = {f for c in use.iter("calculation") for f in FIELD.findall(c.get("formula"))}
            assert in_formulas <= columns <= fields[source], name
            assert {i.get("column") for i in use.findall("column-instance")} <= columns, name
            known[name] |= {f"[{source}].{i.get('name')}" for i in use.findall("column-instance")}
        used = set(re.findall(r"\[federated\.[^\]]+\]\.\[[^\]]+\]", ET.tostring(sheet, encoding="unicode")))
        assert used == known[name]
    zones = list(root.iter("zone"))
    assert {z.get("name") for z in zones} - {None} == set(known)
    assert all(z.get("param") in known[z.get("name")] for z in zones if z.get("param"))
    page = root.find("dashboards/dashboard").get("name")
    assert sorted(w.get("name") for w in root.iter("window")) == sorted([*known, page])
    for action in root.iter("action"):
        left_out = [s for p in action.iter("param") if p.get("name") == "exclude" for s in p.get("value").split(",")]
        assert {action.find("source").get("worksheet", page), *left_out} <= {*known, page}
    for ids in ([z.get("id") for z in zones], [i.get("uuid") for i in root.iter("simple-id")]):
        assert len(ids) == len(set(ids))


@both
def test_every_data_source_has_what_tableau_needs_to_open_it(dashboard):
    """Without the two percentages Tableau refuses the whole file."""
    root = ET.fromstring(published_workbook(dashboard).split("\n", 1)[1])
    for source in root.find("datasources"):
        assert {"dim-percentage", "measure-percentage"} <= set(source.find("layout").attrib), source.get("caption")


@both
def test_parts_of_the_page_do_not_overlap(dashboard):
    root = ET.fromstring(published_workbook(dashboard).split("\n", 1)[1])
    boxes = [[int(z.get(k)) for k in "xywh"] for z in root.find("dashboards/dashboard/zones/zone").findall("zone")]
    assert all(x >= 0 and y >= 0 and x + w <= 100000 and y + h <= 100000 for x, y, w, h in boxes)
    for (x1, y1, w1, h1), (x2, y2, w2, h2) in combinations(boxes, 2):
        assert x1 + w1 <= x2 or x2 + w2 <= x1 or y1 + h1 <= y2 or y2 + h2 <= y1


@both
def test_texts_say_synthetic_and_nothing_about_profit(dashboard):
    text = published_workbook(dashboard)
    assert "Synthetic data, generated" in text
    assert not re.search(r"revenue|profit|margin of|payment", text, re.I)


def test_every_value_has_its_colour():
    _, area, level = (rows for _, rows in published_rows(cost).values())
    assert {r[3] for r in area} <= set(cost.AREA_COLOURS)
    assert {r[3] for r in level} == set(cost.LEVEL_COLOURS)
    root = ET.fromstring(published_workbook(operations).split("\n", 1)[1])
    formula = next(c.find("calculation").get("formula") for c in root.find("datasources").iter("column") if c.get("name") == "[Level]")
    assert set(re.findall(r'"([^"]+)"', formula)) == set(operations.LEVEL_COLOURS)


@pytest.mark.parametrize(("january", "sentence"), [
    (290, "On an average night 78% of the 20 beds are in use. In January it is 90% or more, "
          "and geriatrics is at 85% or more in two months of the year."),
    (250, "On an average night 76% of the 20 beds are in use. No month reaches 90%, "
          "but geriatrics is at 85% or more in one month of the year."),
])
def test_message_says_what_the_rows_show(january, sentence):
    """Made-up rows: two departments with ten beds each, three months."""
    nights = {"Geriatrics": (january, 240, 200), "Urology": (275, 200, 200)}
    beds = [(d, date(2025, m, 1), n, 10 * days) for d, row in nights.items() for m, n, days in zip((1, 2, 3), row, (31, 28, 31), strict=True)]
    data = {"beds_by_month.csv": (operations.FILES["beds_by_month.csv"], beds),
            "departments.csv": (operations.FILES["departments.csv"], []),
            "emergency_forecast.csv": (operations.FILES["emergency_forecast.csv"], [(date(2025, 4, 1), 100.0, 81.0, 119.0, 121)])}
    facts = {"period": "2025", "min_cell": 10} | operations.facts(None, data)
    assert facts["range"] == (80, 140)      # room for the day on which more came than expected
    assert sentence in operations.workbook(data, facts)


# --------------------------------------------------------------------------------- package

@both
def test_extract_holds_the_rows_of_the_csv_files(dashboard, tmp_path):
    h = pytest.importorskip("tableauhyperapi")
    with zipfile.ZipFile(folder(dashboard) / f"{dashboard.NAME}.twbx") as z:
        hyper = f"Data/{dashboard.NAME}/{dashboard.NAME}.hyper"
        assert sorted(z.namelist()) == sorted([f"{dashboard.NAME}.twb", hyper])
        extract = z.extract(hyper, tmp_path)
    quiet = h.Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU
    with (h.HyperProcess(telemetry=quiet, parameters={"log_dir": str(tmp_path)}) as server,
          h.Connection(server.endpoint, extract) as con):
        for file, (cols, rows) in published_rows(dashboard).items():
            table = h.TableName("Extract", file.removesuffix(".csv"))
            assert [c.name.unescaped for c in con.catalog.get_table_definition(table).columns] == [c for c, _ in cols]
            found = con.execute_list_query(f"select * from {table}")
            assert sorted(tuple(v.to_date() if isinstance(v, h.Date) else v for v in r) for r in found) == sorted(rows)


def test_an_unchanged_workbook_is_left_alone(tmp_path):
    pytest.importorskip("tableauhyperapi")
    data = {"stays.csv": ([("Department", "string"), ("Stays", "count")], [("A", 10)])}
    assert write(tmp_path, "stays", data, "<workbook />")
    first = (tmp_path / "stays.twbx").read_bytes()
    assert not write(tmp_path, "stays", data, "<workbook />")
    assert (tmp_path / "stays.twbx").read_bytes() == first
    assert write(tmp_path, "stays", data, "<workbook version='2' />")
