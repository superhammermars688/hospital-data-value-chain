"""Layer L4: pseudonymisation, patient index, rule monitor and the platform end to end."""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import hmac
import re

import duckdb
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from hdvc import SYNTHETIC_NOTICE
from hdvc.platform import empi, rules
from hdvc.platform.pseudonym import pseudonym, register

# ------------------------------------------------------------------ pseudonymisation


def test_pseudonym_is_keyed_hmac_sha256():
    key = b"test-key"
    want = hmac.new(key, b"patient:SGH12345678", hashlib.sha256).hexdigest()[:16]
    assert pseudonym(key, "patient", "SGH12345678") == want
    assert pseudonym(key, "encounter", "SGH12345678") != want          # domains separate
    assert pseudonym(b"other-key", "patient", "SGH12345678") != want   # the key matters
    assert pseudonym(key, "patient", None) is None


def test_duckdb_function_matches_python():
    con = duckdb.connect()
    register(con, b"k", 16)
    got = con.execute("select pseudonym('patient', v) from (values ('A'), ('B'), (null)) t(v)").fetchall()
    assert [g[0] for g in got] == [pseudonym(b"k", "patient", "A"), pseudonym(b"k", "patient", "B"), None]


# ------------------------------------------------------------------ MinHash and LSH


def test_lsh_collision_curve():
    assert empi.collision_probability(1.0, 30, 2) == 1.0
    assert empi.collision_probability(0.0, 30, 2) == 0.0
    # The S-curve rises steeply around the threshold (1/b)^(1/r).
    t = (1 / 30) ** (1 / 2)
    assert empi.collision_probability(t / 2, 30, 2) < 0.5 < empi.collision_probability(2 * t, 30, 2)


def test_minhash_estimates_jaccard():
    rng = np.random.default_rng(1)
    pairs = []
    for _ in range(200):
        base = [f"t{x}" for x in rng.choice(10_000, 20, replace=False)]
        k = int(rng.integers(0, 21))
        other = base[:k] + [f"u{x}" for x in rng.choice(10_000, 20 - k, replace=False)]
        pairs.append((base, other, k / (40 - k)))
    sig = empi.minhash_signatures([t for p in pairs for t in p[:2]], n_perm=200, seed=7)
    est = (sig[0::2] == sig[1::2]).mean(axis=1)
    true = np.array([p[2] for p in pairs])
    assert np.abs(est - true).mean() < 0.03


def test_identical_records_always_collide():
    toks = [["a", "b", "c"], ["a", "b", "c"], ["x", "y", "z"]]
    pairs, _ = empi.lsh_candidates(empi.minhash_signatures(toks, 60, 2025), 30, 2)
    assert [0, 1] in pairs.tolist()
    assert [0, 2] not in pairs.tolist()


# ------------------------------------------------------------------ Fellegi-Sunter EM


def test_em_recovers_planted_parameters():
    """All pairs drawn from the model itself (matches from m, non-matches from u): EM with u
    held fixed recovers the prior and the m-probabilities."""
    rng = np.random.default_rng(3)
    n_all, n_match = 300_000, 300
    m_true = {"insurance_no": [0.999 * 0.7, 0.001 * 0.7, 0.3], "birth_date": [0.85, 0.09, 0.06, 0.0],
              "sex": [1.0, 0.0], "region": [0.97, 0.03, 0.0], "insurer": [0.98, 0.02, 0.0]}
    u = {"insurance_no": np.array([1e-6, 0.9, 0.099999]), "birth_date": np.array([2e-4, 4e-4, 1e-5, 0.99939]),
         "sex": np.array([0.5, 0.5]), "region": np.array([0.1, 0.9, 1e-9]), "insurer": np.array([0.3, 0.7, 1e-9])}
    rows = []
    for f in empi.LEVELS:
        mm = rng.choice(len(m_true[f]), n_match, p=np.array(m_true[f]) / sum(m_true[f]))
        uu = rng.choice(len(u[f]), n_all - n_match, p=u[f] / u[f].sum())
        rows.append(np.concatenate([mm, uu]))
    gamma = pd.DataFrame(np.column_stack(rows), columns=list(empi.LEVELS)).astype(np.int8)
    res = empi.fellegi_sunter_em(gamma, u, n_all, 0.999, iterations=200)
    assert res["lambda"] * n_all == pytest.approx(n_match, rel=0.1)
    assert res["m"]["insurance_no"][2] == pytest.approx(0.3, abs=0.06)
    assert res["m"]["birth_date"][0] == pytest.approx(0.85, abs=0.06)
    # And the posterior separates the two groups.
    p = empi.match_probability(empi.match_weights(gamma, res), res["lambda"])
    assert (p[:n_match] > 0.5).mean() > 0.95 and (p[n_match:] > 0.5).mean() < 1e-3


def test_union_find_clusters():
    lab = empi.clusters(5, np.array([[0, 1], [1, 2], [3, 4]]))
    assert lab[0] == lab[1] == lab[2] and lab[3] == lab[4] and lab[0] != lab[3]


# ------------------------------------------------------------------ rule monitor


def test_configured_rules_parse(cfg):
    for r in cfg.platform["rules"]:
        rules.parse(r["formula"])
    phi = rules.parse("G(discharge -> O[0,inf] (admit | register))")
    assert phi == rules.Implies(rules.Atom("discharge"),
                                rules.Or(rules.Once(0, np.inf, "admit"), rules.Once(0, np.inf, "register")))


def _events(rows):
    return pd.DataFrame(rows, columns=["entity_id", "event", "time_utc", "ref_key"]).assign(
        time_utc=lambda d: pd.to_datetime(d["time_utc"]))


def test_deadline_robustness_and_verdicts():
    ev = _events([("a", "sent", "2025-01-01 10:00", "1"), ("a", "acknowledged", "2025-01-01 10:05", "1"),
                  ("b", "sent", "2025-01-01 10:00", "2"), ("b", "acknowledged", "2025-01-01 10:20", "2"),
                  ("c", "sent", "2025-01-01 10:00", "3"),
                  ("d", "sent", "2025-01-01 23:55", "4")])
    out = rules.monitor("G(sent -> F[0,15m] acknowledged)", ev, horizon=pd.Timestamp("2025-01-02 00:00")).set_index("entity_id")
    assert out.loc["a", "robustness_min"] == 10.0        # ten minutes to spare
    assert out.loc["b", "robustness_min"] == -5.0        # five minutes late
    assert out.loc["c", "no_witness"] and out.loc["c", "verdict"] == "violated"
    assert out.loc["d", "verdict"] == "inconclusive"     # its deadline lies after the extract


def test_bed_release_before_occupy_at_the_same_instant():
    ev = _events([("bed1", "occupy", "2025-01-01 08:00", "v1"), ("bed1", "release", "2025-01-01 12:00", "v1"),
                  ("bed1", "occupy", "2025-01-01 12:00", "v2"), ("bed1", "occupy", "2025-01-01 13:00", "v3")])
    ev["tie"] = (ev["event"] == "occupy").astype(int)
    out = rules.monitor("G(occupy -> (Y release | first))", ev)
    assert out["violated"].tolist() == [False, False, True]


ATOMS = ["p", "q", "r"]
FORMULAS = ["G(p -> O[0,inf] q)", "G(p -> O[0,30m] q)", "G(p -> O[10m,1h] q)", "G(p -> F[0,15m] q)",
            "G(p -> F[5m,2h] (q | r))", "G((p -> O[0,inf] q) & (r -> O[0,1h] p))", "G(p -> (Y q | first))",
            "G(p -> !O[0,20m] r)", "G(p & !q -> F[0,1h] r)"]


@settings(max_examples=150, deadline=None)
@given(formula=st.sampled_from(FORMULAS),
       trace=st.lists(st.tuples(st.sampled_from(["e1", "e2", "e3"]), st.sampled_from(ATOMS),
                                st.integers(0, 240)), min_size=1, max_size=25))
def test_vectorised_monitor_matches_brute_force(formula, trace):
    ev = pd.DataFrame(trace, columns=["entity_id", "event", "minute"])
    ev["time_utc"] = pd.Timestamp("2025-01-01") + pd.to_timedelta(ev["minute"], unit="m")
    ev["ref_key"] = [str(i) for i in range(len(ev))]
    ev = ev.drop(columns="minute")
    a = rules.monitor(formula, ev)
    b = rules.brute_force(formula, ev)
    assert len(a) == len(b)
    np.testing.assert_array_equal(a["violated"].to_numpy(), b["violated"].to_numpy())
    np.testing.assert_allclose(a["robustness_min"].to_numpy(dtype=float), b["robustness_min"].to_numpy(dtype=float),
                               equal_nan=True)


# ------------------------------------------------------------------ end to end (demo)

TEST_INCIDENTS = [
    {"id": "T-01", "kind": "destination_down", "channel": "IF-04", "destination": "epr",
     "start": "2025-01-14 22:40", "hours": 5.5},
    {"id": "T-02", "kind": "destination_down", "channel": "IF-01", "destination": "pharmacy",
     "start": "2025-01-21 10:05", "hours": 2.0},
    {"id": "T-03", "kind": "engine_maintenance", "start": "2025-01-19 02:00", "hours": 0.75},
]


@pytest.fixture(scope="module")
def platform_run(cfg, tmp_path_factory):
    """A demo run with interface outages inside the demo window, through the platform."""
    from hdvc.pipeline import run

    itf = copy.deepcopy(cfg.interfaces)
    itf["incidents"] = TEST_INCIDENTS
    tcfg = dataclasses.replace(cfg, interfaces=itf)
    out = tmp_path_factory.mktemp("platform")
    res = run("demo", out_root=out, cfg=tcfg, log=lambda *a: None)
    return res["platform"], res["paths"]


def test_success_criterion_s4(platform_run):
    res, _ = platform_run
    s4 = res["evaluation"]["s4"]
    assert s4["pass"], s4
    for r in res["evaluation"]["defect_types"]:
        if r["observable"]:
            assert r["recall"] >= 0.9 and r["precision"] >= 0.9, r


def test_patient_index_and_lab_linkage(platform_run):
    ev = platform_run[0]["evaluation"]
    assert ev["patient_index"]["pair_completeness"] >= 0.99
    assert ev["patient_index"]["match"]["precision"] == 1.0
    assert ev["patient_index"]["match_or_review"]["recall_registered"] >= 0.95
    assert ev["lab_linkage"]["accuracy"] >= 0.99


def test_rule_monitor_finds_the_planted_outages(platform_run):
    inc = platform_run[0]["evaluation"]["incidents"]
    assert inc["planted_in_window"] == 3
    assert inc["detected"] == 3
    assert inc["scope_right"] == 3          # two single links, one engine-wide outage
    assert inc["precision"] == 1.0
    r = platform_run[0]["evaluation"]["rules"]
    assert r["r04_theatre_order"]["violations"] == r["r04_theatre_order"]["explained_by_missing_incision"]
    assert r["r05_bed_conflicts"]["conflicts"] == r["r05_bed_conflicts"]["explained_by_late_discharge"]
    median = {x["rule_id"]: x["robustness_median_min"] for x in platform_run[0]["rules"]}
    assert pd.isna(median["R01"])                       # no deadline: unbounded, not a finite number
    assert 0 < median["R03"] <= 60                       # minutes to spare within the 60-minute target


IDENTIFIER = re.compile(r"^(SGH\d{8}|E\d{9}|EMP\d+|LP\d+|S\d{10}|ORD\d+|DSP\d+|OR-\d{4}-\d+|CPOE\d+|LIS\d+)$")


def test_marts_carry_no_source_identifiers(platform_run):
    _, paths = platform_run
    con = duckdb.connect(str(paths.platform / "warehouse.duckdb"), read_only=True)
    cols = con.execute("select table_schema, table_name, column_name from information_schema.columns "
                       "where table_schema in ('core', 'marts', 'finance', 'costing') and data_type = 'VARCHAR'").fetchall()
    for s, t, c in cols:
        vals = [v for (v,) in con.execute(f'select distinct "{c}" from {s}."{t}" where "{c}" is not null limit 2000').fetchall()]
        bad = [v for v in vals if IDENTIFIER.match(v)]
        assert not bad, f"{s}.{t}.{c}: {bad[:3]}"


def test_bi_export(platform_run):
    res, paths = platform_run
    bi = paths.base / "bi"
    names = {t["table"] for t in res["bi_export"]["tables"]}
    assert {"fct_encounter", "fct_bed_census", "dim_date", "mart_dq_scorecard", "fct_case_cost",
            "mart_cost_reconciliation"} <= names
    for t in names:
        assert (bi / "csv" / f"{t}.csv").exists()
        meta = pq.read_schema(bi / "parquet" / f"{t}.parquet").metadata
        assert meta[b"hdvc.notice"].decode() == SYNTHETIC_NOTICE
    dic = pd.read_csv(bi / "data_dictionary.csv")
    assert dic["description"].notna().all() and (dic["description"].str.len() > 3).all()
    assert (bi / "metrics.yaml").exists()


def test_lineage_reaches_the_raw_layer(platform_run):
    cols = {(c["model"], c["column"]): c for c in platform_run[0]["lineage"]["columns"]}
    assert "raw.hl7_message.payload" in cols[("fct_encounter", "los_days")]["from"]
    assert "staging.stg_hl7__adt" in cols[("fct_encounter", "los_days")]["models"]


def test_success_criterion_s5(platform_run):
    import json

    res, paths = platform_run
    assert res["costing_s5"]["pass"] and res["costing_s5"]["methods"] == 4
    ev = json.loads((paths.reports / "costing.json").read_text(encoding="utf-8"))
    led = [x["amount"] for x in ev["reconciliation"] if x["line_no"] == 1]
    assert len(set(led)) == 1 and led[0] > 0
    # Moving clinical personnel cost by hours worked puts far less of it on the wrong cost centre.
    assert ev["personnel"]["misplaced_hours_corrected"] < 0.25 * ev["personnel"]["misplaced_as_paid"]
    assert ev["energy"]["misplaced_zone_meters"] < ev["energy"]["misplaced_floor_area"]
    # Time-driven costing leaves unused capacity outside the cases, never more than the ledger.
    tdabc = {x["line_no"]: x["amount"] for x in ev["reconciliation"] if x["method"] == "tdabc"}
    assert 0 < tdabc[6] < tdabc[1]


def test_decision_layer_on_demo(platform_run):
    """Layer L6 on the demo: key figures, budget against actual and process mining run;
    the methods that need a year of data say so instead of guessing (S6 needs the full scale)."""
    import json

    _, paths = platform_run
    r = json.loads((paths.reports / "decision.json").read_text(encoding="utf-8"))
    assert r["s6"] is None
    for k in ("d3", "d4", "d5", "d6"):
        assert "full scale" in r[k]["skipped"]
    b = r["d1_d2"]["budget"]
    assert b["budget"] > 0 and b["actual"] > 0
    assert b["total"] == pytest.approx(b["volume"] + b["spending"], abs=0.05)
    con = duckdb.connect(str(paths.platform / "warehouse.duckdb"), read_only=True)
    gap, lines = con.execute("""select max(abs(spending_variance - usage_variance - price_timing_variance)), count(*)
                               from marts.mart_budget_variance where usage_variance is not null""").fetchone()
    con.close()
    assert lines > 0 and gap < 0.01                    # ward stock: spending = usage + price and timing
    hospital = {x["indicator"]: x for x in r["d1_d2"]["indicators"]}
    assert len(hospital) == 11 and "drg_margin" not in hospital and hospital["inpatient_discharges"]["value"] > 0
    assert r["d7"]["events"] == r["tables"]["process_event_log"] > r["d7"]["cases"] > 0
    for t in r["tables"]:
        assert (paths.base / "decision" / f"{t}.parquet").exists()
    assert "## D7" in (paths.reports / "decision.md").read_text(encoding="utf-8")
