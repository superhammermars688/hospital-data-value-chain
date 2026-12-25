"""L7: the website data in web/data/ (written by `hdvc export-web`) and the document export.

The JSON files are committed with the site, so these tests read them as published: each file
is labelled, the export stays within its budget, and figures shown in two places agree.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from hdvc import SYNTHETIC_NOTICE, __version__
from hdvc.export.cohorts import counts
from hdvc.export.docs import LAYER_DOCS, courses, method_doc, practice
from hdvc.export.web import FILES, SIZE_BUDGET_MB

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "web" / "data"

pytestmark = pytest.mark.skipif(not (DATA / "site.json").exists(), reason="website data not exported")


def load(name: str) -> dict:
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


def test_every_file_is_labelled_synthetic():
    for name in FILES:
        d = load(name)
        assert d["notice"] == SYNTHETIC_NOTICE, name
        assert d["version"] == __version__, name


def test_export_is_within_its_budget_and_reports_its_size():
    total = sum((DATA / f"{name}.json").stat().st_size for name in FILES) / 1e6
    assert total <= SIZE_BUDGET_MB
    assert load("site")["layers"]["L7"]["megabytes"] == pytest.approx(total, abs=0.01)


def test_no_missing_or_infinite_numbers():
    for name in FILES:
        text = (DATA / f"{name}.json").read_text(encoding="utf-8")
        assert not re.search(r"\bNaN\b|\bInfinity\b", text), name


def test_cost_flows_add_up_to_their_total():
    sankey = load("cost")["sankey"]
    stage = {n["name"]: n["stage"] for n in sankey["nodes"]}
    last = max(stage.values())
    into_visits = sum(link["value"] for link in sankey["links"] if stage[link["target"]] == last)
    assert into_visits == pytest.approx(sankey["total"], abs=1.0)


@pytest.mark.parametrize(("name", "path", "shown"), [
    ("cost", "disease.rows.mean_los_days", 1),
    ("cost", "disease.levels.mean_los_days", 1),
    ("cost", "drgs.mean_los_days", 1),
    ("cost", "capacity.utilisation", 3),
    ("journeys", "defects.achieved", 4),
])
def test_figures_are_stored_finer_than_they_are_shown(name, path, shown):
    """Rounded in the data and again on the page, a figure can end one step off: 5.049 -> 5.05 -> 5.1 (D-064)."""
    values = load(name)
    *groups, field = path.split(".")
    for g in groups:
        values = values[g]
    coarse = [row[field] for row in values if round(row[field], shown + 1) == row[field]]
    assert len(coarse) < len(values) / 2, (path, coarse[:5])


def test_deliveries_agree_between_pages():
    links = load("integration")["links"]
    assert sum(link["deliveries"] for link in links) == load("site")["layers"]["L3"]["deliveries"]


def test_method_documents_have_summary_sections_and_references():
    for layer, rel in LAYER_DOCS:
        doc = method_doc(ROOT, layer, rel)
        assert doc["title"].startswith(layer), rel
        assert len(doc["summary"]) > 200, rel
        assert doc["sections"] and doc["references"], rel


def test_courses_list_only_built_modules():
    listed = courses(ROOT)
    assert listed
    for c in listed:
        assert re.match(r"^(L|D)\d", c["used_in"]), c
        assert "`" not in c["course"], c


def test_practice_table_covers_the_layers():
    layers = [row["layer"].split()[0] for row in practice(ROOT)]
    assert layers == ["L2", "L3", "L4", "L5", "L6"]


# D-059: the website shows groups, not people.

# Record numbers, visit numbers, insurance numbers, an HL7 patient segment with its values,
# a birth date (a key with its value), and a time of day (a monthly label at midnight on the
# first is allowed).
IDENTIFIERS = re.compile(r"SGH\d{8}|\bE\d{9}\b|SYN\d{9}|PID\|[^\"]|\"birth(Date|_date)\":|"
                         r"\d{4}-\d{2}-(?!01T00:00:00)\d{2}T\d{2}:\d{2}|\d{4}-\d{2}-01T(?!00:00:00)\d{2}:\d{2}")


def test_no_file_holds_an_identifier_or_a_single_patients_time():
    for name in FILES:
        text = (DATA / f"{name}.json").read_text(encoding="utf-8")
        m = IDENTIFIERS.search(text)
        assert not m, (name, m and text[max(0, m.start() - 80):m.end() + 40])


# The same in the documents, where messages are quoted: numbers of people, visits, orders, specimens
# and staff, a birth date beside the sex, and a time to the second.
QUOTED = re.compile(r"SGH\d{8}|\bE\d{9}\b|SYN\d{9}|LP\d{8}|EMP\d{6}|ORD\d{9}|\bS\d{10}\b|\|\d{8}\|[MF]\b|\b20\d{12}\b")


def test_documents_quote_no_single_patient():
    docs = [ROOT / "README.md", *(ROOT / "docs").rglob("*.md"), *(ROOT / "bi").rglob("*.md"), ROOT / "data" / "README.md"]
    for path in docs:
        if path.name.startswith("._"):          # macOS side files on an exFAT disk
            continue
        m = QUOTED.search(path.read_text(encoding="utf-8"))
        assert not m, (path.name, m.group())


def test_no_file_holds_a_message_or_a_record_pair():
    integration, platform = load("integration"), load("platform")
    assert "samples" not in integration and "empi_examples" not in platform
    assert set(load("journeys")) == {"notice", "version", "calibration", "systems", "defects"}
    for m in integration["anatomy"]:
        assert "payload" not in m
        for seg in m.get("segments", []):
            for f in seg["fields"]:
                assert f["value"] is None or seg["repeats_median"] == 1, (m["type"], seg["segment"], f)


def test_disease_groups_show_no_count_under_the_threshold():
    d = load("cohorts")
    k = d["min_cell"]
    assert k >= 10
    small = [(p, n) for p, n in counts(d) if 0 < n < k]
    assert not small
    assert {g["key"] for g in d["groups"]} == {"hip-fracture", "heart-attack", "birth", "hip-replacement"}
    for g in d["groups"]:  # a share must not give a small count away either
        for key in ("icu_share", "implant_share"):
            assert g[key] is None or g[key] == 0 or round(g[key] * g["cases"]) >= k, (g["key"], key)


def test_possible_pairs_of_the_patient_index_are_the_same_everywhere():
    pi = load("platform")["patient_index"]
    assert pi["possible_pairs"] == pi["records"] * (pi["records"] - 1) // 2 > pi["candidate_pairs"]
    quoted = f"{pi['possible_pairs'] / 1e9:.2f} × 10⁹"
    for rel in ("docs/results.md", "docs/methods/L4_data_platform.md"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert quoted in text, (rel, quoted)
        assert set(re.findall(r"\d\.\d\d × 10⁹", text)) == {quoted}, rel


def test_the_s4_result_is_its_counts_everywhere():
    s4 = load("platform")["s4"]
    recall, precision = s4["detected"] / s4["observable"], s4["true_findings"] / s4["findings"]
    assert abs(s4["recall"] - recall) < 1e-6 and abs(s4["precision"] - precision) < 1e-6
    site = load("site")
    assert abs(site["layers"]["L4"]["precision"] - precision) < 1e-6
    written = f"ecall {recall:.3f}, precision {precision:.3f}"
    assert written in next(c["result"] for c in site["criteria"] if c["id"] == "S4")
    assert written in (ROOT / "docs" / "results.md").read_text(encoding="utf-8")


def test_the_readme_opens_with_the_figures_of_the_website():
    text, layers = (ROOT / "README.md").read_text(encoding="utf-8"), load("site")["layers"]
    d6 = layers["L6"]
    low, high = -100 * d6["ci_high"], -100 * d6["ci_low"]
    assert f"| {100 * layers['L4']['recall']:.1f}% | €{layers['L5']['difference']:.2f} | {-100 * d6['estimate']:.1f} points |" in text
    assert f"the hidden answer, {-100 * d6['true_effect']:.1f}, lies inside the measured range of {low:.1f} to {high:.1f}" in text
    assert f"{layers['L5']['disease_groups_half']} of {layers['L5']['disease_groups']} disease groups" in text
    results = (ROOT / "docs" / "results.md").read_text(encoding="utf-8")
    for key in ("inpatient_stays", "day_cases", "ed_visits", "outpatient_visits"):
        assert f"| {layers['L1'][key]:,} |" in results, key


def test_patient_index_patterns_show_no_small_count_and_cover_every_pair():
    d, k = load("platform"), load("cohorts")["min_cell"]
    rows = d["empi_patterns"]
    assert all(r["pairs"] >= k for r in rows)
    assert all(r["same_person"] is None or r["same_person"] == 0 or r["same_person"] >= k for r in rows)
    assert sum(r["pairs"] for r in rows) == d["patient_index"]["candidate_pairs"]
    match = [r for r in rows if r["decision"] == "match"]
    assert sum(r["pairs"] for r in match) == d["patient_index"]["match"]["pairs"]


def test_disease_group_figures_add_up():
    d = load("cohorts")
    for g in d["groups"]:
        assert sum(a["cases"] for a in g["age_bands"]) == g["cases"]
        assert sum(r["cases"] for r in g["cost"]["by_drg"]) == g["cost"]["cases"]
        assert sum(c["mean"] for c in g["cost"]["by_centre"]) == pytest.approx(g["cost"]["mean_full"], rel=1e-4)
        q = g["cost"]["quantiles"]
        assert q["p10"] <= q["q1"] <= q["median"] <= q["q3"] <= q["p90"]
        assert g["cost"]["cases"] <= g["cases"]
        steps = g["pathway"]["steps"]
        assert g["pathway"]["cases"] == g["cases"]
        assert [s["median_hours"] for s in steps] == sorted(s["median_hours"] for s in steps)
        assert all(s["cases"] <= g["cases"] for s in steps)


def test_hip_fracture_group_matches_the_process_view():
    g = next(x for x in load("cohorts")["groups"] if x["key"] == "hip-fracture")
    hip = load("decisions")["d7"]["hip_fracture"]
    assert g["cases"] == hip["cases"]
    assert g["operated"]["cases"] == hip["operated"]


def test_no_file_shows_a_count_of_cases_under_the_threshold():
    k = load("cohorts")["min_cell"]
    for name in FILES:
        small = [(p, n) for p, n in counts(load(name)) if 0 < n < k]
        assert not small, (name, small[:5])
    d7 = load("decisions")["d7"]
    for row in d7["conformance"]:
        for key in ("wrong_start", "wrong_end", "deviating_steps"):
            assert row[key] is None or row[key] == 0 or row[key] >= k, (row["pathway"], key)
    status = load("platform")["lab_linkage"]["status"]
    assert all(v is None or v == 0 or v >= k for v in status.values())


# ------------------------------------------------------------- cost only, per disease group (D-061)

def test_no_file_sets_cost_against_payment():
    for name in ("site", "cohorts", "journeys", "cost", "decisions"):
        text = (DATA / f"{name}.json").read_text(encoding="utf-8").lower()
        assert not re.search(r"margin|revenue|profit", text), name


def test_disease_costs_add_up_and_cover_enough_cases():
    d = load("cost")["disease"]
    rows = d["rows"]
    assert min(r["cases"] for r in rows) >= 10
    assert [r["cost_rank"] for r in rows] == sorted(r["cost_rank"] for r in rows)
    for r in rows:
        assert r["cost_full"] == pytest.approx(r["mean_cost_full"] * r["cases"], rel=1e-5)
        assert r["cost_q1"] <= r["cost_median"] <= r["cost_q3"]
    half = d["half_of_cost"]
    assert rows[half - 1]["cumulative_share"] >= 0.5 > rows[half - 2]["cumulative_share"]
    mean = {r["base_drg"]: r["mean_cost_full"] for r in rows}
    for base in (r["base_drg"] for r in rows[:half]):
        shown = sum(a["mean_cost_full"] for a in d["areas"] if a["base_drg"] == base)
        assert 0.98 * mean[base] <= shown <= mean[base] + 0.07, base


def test_the_website_carries_the_third_party_notices():
    assert (ROOT / "web/public/third-party-notices.txt").read_bytes() == (ROOT / "THIRD_PARTY_NOTICES.md").read_bytes()
