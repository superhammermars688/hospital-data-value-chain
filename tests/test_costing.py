"""Layer L5: allocation methods, cost moves, absorption and time-driven costing.

The end-to-end check of success criterion S5 on a demo run is in test_platform.py."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from hdvc.costing import allocation as al
from hdvc.costing import cases as cs
from hdvc.costing import primary as pr

# --------------------------------------------------------------------- allocation

SENDERS, FINALS = ["S1", "S2"], ["P1", "P2"]
KEYS = pd.DataFrame([("S1", "S2", 20), ("S1", "P1", 50), ("S1", "P2", 30),
                     ("S2", "S1", 10), ("S2", "P1", 40), ("S2", "P2", 50)],
                    columns=["sender", "receiver", "quantity"])
COST = np.array([[6000.0], [4000.0]])


def _received(method: str, order=None) -> np.ndarray:
    S = al.key_matrix(KEYS, SENDERS, FINALS)
    return al.allocate(COST, S, method, SENDERS, FINALS, ["x"], order).flows.sum(axis=(0, 2))


def test_textbook_example_by_hand():
    # Two support and two operating departments; results worked out by hand.
    # Reciprocal: x1 = 6000 + 0.1 x2, x2 = 4000 + 0.2 x1 -> x1 = 6530.61, x2 = 5306.12.
    np.testing.assert_allclose(_received("reciprocal"), [5387.755102, 4612.244898], atol=1e-6)
    # Direct: S1 split 50:30, S2 split 40:50.
    np.testing.assert_allclose(_received("direct"), [5527.777778, 4472.222222], atol=1e-6)
    # Step-down, S1 first: S2 then carries 4000 + 1200 and splits 40:50.
    np.testing.assert_allclose(_received("step_down", ["S1", "S2"]), [5311.111111, 4688.888889], atol=1e-6)


def test_step_down_order_follows_cost():
    assert al.order_by_cost(np.array([[1.0], [5.0], [5.0]]), ["A", "C", "B"]) == ["B", "C", "A"]


def test_key_matrix_rejects_a_sender_without_key():
    with pytest.raises(ValueError, match="no key quantity for S2"):
        al.key_matrix(KEYS[KEYS["sender"] == "S1"], SENDERS, FINALS)


@st.composite
def structures(draw):
    n = draw(st.integers(1, 6))
    m = draw(st.integers(1, 6))
    layers = draw(st.integers(1, 3))
    q = st.floats(0, 1000, allow_nan=False)
    keys = []
    for i in range(n):
        for j in range(m):
            keys.append((f"S{i}", f"F{j}", draw(q)))
        keys.append((f"S{i}", f"F{draw(st.integers(0, m - 1))}", draw(st.floats(1, 1000))))  # reaches a final
        for k in range(n):
            if k != i:
                keys.append((f"S{i}", f"S{k}", draw(q)))
    cost = np.array(draw(st.lists(st.lists(st.floats(0, 1e7, allow_nan=False), min_size=layers, max_size=layers),
                                  min_size=n, max_size=n)))
    return [f"S{i}" for i in range(n)], [f"F{j}" for j in range(m)], pd.DataFrame(
        keys, columns=["sender", "receiver", "quantity"]), cost


@settings(max_examples=200, deadline=None)
@given(structures())
def test_every_method_conserves_cost_layer_by_layer(s):
    senders, finals, keys, cost = s
    S = al.key_matrix(keys, senders, finals)
    for method in al.METHODS:
        res = al.allocate(cost, S, method, senders, finals, [str(k) for k in range(cost.shape[1])],
                          al.order_by_cost(cost, senders))
        assert (res.flows >= -1e-9).all()
        np.testing.assert_allclose(res.flows.sum(axis=(0, 1)), cost.sum(axis=0), rtol=1e-9, atol=1e-6)


@settings(max_examples=100, deadline=None)
@given(structures())
def test_step_down_equals_reciprocal_without_backward_flows(s):
    # When every sender serves only senders closed after it, nothing flows back and
    # the step-down method is exact: it gives the reciprocal result.
    senders, finals, keys, cost = s
    pos = {x: k for k, x in enumerate(senders)}
    keys = keys[~keys["receiver"].isin(senders) | (keys["receiver"].map(pos) > keys["sender"].map(pos))]
    S = al.key_matrix(keys, senders, finals)
    layers = [str(k) for k in range(cost.shape[1])]
    a = al.allocate(cost, S, "step_down", senders, finals, layers, senders)
    b = al.allocate(cost, S, "reciprocal", senders, finals, layers)
    np.testing.assert_allclose(a.flows.sum(axis=0), b.flows.sum(axis=0), rtol=1e-9, atol=1e-6)


# ------------------------------------------------------------------------ step 1


def test_spread_moves_cost_by_shares_and_keeps_rows_without_key():
    rows = pd.DataFrame({"month": [1, 1], "booked": ["A", "B"], "cost_centre": ["A", "B"],
                         "amount": [100.0, 50.0], "step": "ledger"})
    key = pd.DataFrame({"month": [1, 1], "booked": ["A", "A"], "cost_centre": ["A", "C"], "w": [3.0, 1.0]})
    out = pr.spread(rows, key, ["month", "booked"], "w", "personnel")
    got = out.groupby(["cost_centre", "step"])["amount"].sum().to_dict()
    assert got == {("A", "ledger"): 75.0, ("C", "personnel"): 25.0, ("B", "ledger"): 50.0}


# -------------------------------------------------------------------- cost objects


def _pools_and_activity(rng, n_cc=4, n_obj=30):
    ccs = [f"C{k}" for k in range(n_cc)]
    pools = pd.DataFrame([(c, g, float(rng.uniform(1e3, 1e5))) for c in ccs for g in ("1", "2", "8")],
                         columns=["cost_centre", "cost_type_group", "amount"])
    refmap = pd.DataFrame([(c, g, "t" if g != "2" else "n") for c in ccs for g in ("1", "2", "8")],
                          columns=["cost_centre", "cost_type_group", "driver"])
    rows = []
    for k in range(n_obj):
        obj = None if k == 0 else f"E{k}"
        for c in rng.choice(ccs, 2, replace=False):
            rows.append((obj, c, "t", float(rng.uniform(1, 500))))
            rows.append((obj, c, "n", float(rng.uniform(1, 500))))
    return pools, refmap, pd.DataFrame(rows, columns=[cs.OBJ, "cost_centre", "driver", "quantity"])


def test_absorption_and_tdabc_explain_every_euro():
    rng = np.random.default_rng(7)
    pools, refmap, qty = _pools_and_activity(rng)
    pools = pd.concat([pools, pd.DataFrame([("C9", "1", 500.0)], columns=pools.columns)])   # no activity
    refmap = pd.concat([refmap, pd.DataFrame([("C9", "1", "t")], columns=refmap.columns)])
    cost, unabsorbed = cs.absorb(pools, refmap, qty)
    assert unabsorbed["amount"].sum() == pytest.approx(500.0)
    assert cost["amount"].sum() + unabsorbed["amount"].sum() == pytest.approx(pools["amount"].sum(), rel=1e-12)
    tot, un = cs.absorb_totals(pools, refmap, qty)
    assert tot["amount"].sum() + un == pytest.approx(pools["amount"].sum(), rel=1e-12)

    used = qty[qty["driver"] == "t"].groupby("cost_centre")["quantity"].sum()
    cap = pd.DataFrame({"cost_centre": used.index, "usage_driver": "t", "capacity_minutes": used.values * 1.25})
    per_visit, table, un2 = cs.tdabc(pools, refmap, qty, cap, material_groups=["2"])
    total = per_visit["amount"].sum() + table["unused_cost"].sum() + un2
    assert total == pytest.approx(pools["amount"].sum(), rel=1e-12)
    np.testing.assert_allclose(table["utilisation"], 0.8)
    np.testing.assert_allclose(table["unused_cost"], 0.2 * table["capacity_cost"])


def test_individual_costs_threshold_and_scaling():
    cfg = {"individual_costs": {"drug_threshold_per_case": 300.0, "implant_account": "6610"}}
    ind = pd.DataFrame([
        ("E1", "W", "6600", "drug", "D1", 200.0), ("E1", "ICU", "6600", "drug", "D1", 150.0),   # 350 per case: in
        ("E2", "W", "6600", "drug", "D1", 299.0),                                              # below threshold
        ("E1", "OR", "6610", "implant", "M1", 1000.0), ("E2", "OR", "6630", "set", "M2", 400.0)],
        columns=[cs.OBJ, "cost_centre", "account", "kind", "item", "amount"])
    ledger = pd.DataFrame([("W", "6600", 5000.0), ("ICU", "6600", 100.0), ("OR", "6610", 1100.0), ("OR", "6630", 900.0)],
                          columns=["cost_centre", "account", "amount"])
    x = cs.individual(ind, ledger, cfg).set_index([cs.OBJ, "cost_centre", "account"])["amount"]
    assert x[("E1", "W", "6600")] == 200.0
    assert x[("E1", "ICU", "6600")] == 100.0         # documented 150 > ledger 100: scaled to the ledger
    assert ("E2", "W", "6600") not in x.index
    assert x[("E1", "OR", "6610")] == pytest.approx(1100.0)   # implants carry their account in full
    assert x[("E2", "OR", "6630")] == 400.0


def test_drivers_from_activity():
    cfg = {"gzf": {"physician": 1.0, "functional": 2.0}, "anaesthesia_types": ["general"],
           "lab_points": {"default": 1.0, "by_loinc": {"600-7": 6.0}}}
    act = pd.DataFrame([
        ("E1", "OR", "room_minutes", "P1", 100.0), ("E1", "OR", "procedure_minutes", "P1", 70.0),
        ("E1", "OR", "theatre_cases", "P1", 1.0), ("E1", "ANA", "anaesthesia_room_minutes", "general", 100.0),
        ("E2", "ANA", "anaesthesia_room_minutes", "local", 30.0), ("E1", "LAB", "lab_tests", "600-7", 2.0),
        ("E1", "W", "stay_hours", "ward", 48.0)], columns=[cs.OBJ, "cost_centre", "measure", "item", "quantity"])
    d = cs.drivers(act, {"OR": "service", "ANA": "service", "LAB": "service", "W": "ward"},
                   {"OR": "OR", "ANA": "ANA", "LAB": "LAB", "W": "W1"}, cfg, {"P1": 15.0})
    q = d.set_index([cs.OBJ, "cost_centre", "driver"])["quantity"]
    assert q[("E1", "OR", "or_physician_min")] == 100.0            # 70 x 1 + 30 set-up
    assert q[("E1", "OR", "or_functional_min")] == 170.0           # 70 x 2 + 30 set-up
    assert q[("E1", "OR", "room_turnover_minutes")] == 115.0       # room time + changeover
    assert q[("E1", "ANA", "anaesthesia_min")] == 100.0
    assert ("E2", "ANA", "anaesthesia_min") not in q.index         # local anaesthesia: no anaesthetist
    assert q[("E1", "LAB", "lab_points")] == 12.0
    assert q[("E1", "W", "patient_days")] == 2.0
