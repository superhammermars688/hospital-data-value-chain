"""Physical and logical invariants of the simulated truth."""

import numpy as np
import pandas as pd


def _max_concurrent(starts, ends) -> int:
    ev = sorted([(s, 1) for s in starts] + [(e, -1) for e in ends], key=lambda x: (x[0], x[1]))
    cur = best = 0
    for _, d in ev:
        cur += d
        best = max(best, cur)
    return best


def test_no_unit_over_capacity_and_no_double_booked_bed(cfg, demo):
    truth, _, _ = demo
    mv = truth.tables["movements"]
    caps = {c: w.beds for c, w in cfg.wards.items()}
    caps.update({"ICU1": cfg.cost_centres["ICU1"].beds, "DCU": cfg.hospital["resources"]["day_care_places"],
                 "DEL": cfg.hospital["resources"]["delivery_rooms"]})
    for unit, g in mv.groupby("unit"):
        assert _max_concurrent(g["start_at"], g["end_at"]) <= caps[unit], unit
    for slot, g in mv.groupby("slot"):
        g = g.sort_values("start_at")
        assert (g["start_at"].to_numpy()[1:] >= g["end_at"].to_numpy()[:-1]).all(), slot


def test_rooms_are_never_double_booked(demo):
    truth, _, _ = demo
    pr = truth.tables["procedures"]
    for room, g in pr[pr["resource"].isin(["OR", "CATH", "ENDO"])].groupby("room"):
        g = g.sort_values("in_room_at")
        assert (g["in_room_at"].to_numpy()[1:] >= g["out_room_at"].to_numpy()[:-1]).all(), room
    im = truth.tables["imaging_exams"]
    for room, g in im.groupby("room"):
        g = g.sort_values("performed_at")
        assert (g["performed_at"].to_numpy()[1:] >= g["completed_at"].to_numpy()[:-1]).all(), room


def test_stays_and_movements_are_consistent(demo):
    truth, _, _ = demo
    st = truth.tables["stays"].set_index("encounter_id")
    assert (st["discharge_at"] >= st["admit_at"]).all()
    mv = truth.tables["movements"].join(st[["admit_at", "discharge_at"]], on="encounter_id")
    assert (mv["start_at"] >= mv["admit_at"] - pd.Timedelta(seconds=1)).all()
    assert (mv["end_at"] <= mv["discharge_at"] + pd.Timedelta(seconds=1)).all()
    assert (mv["end_at"] > mv["start_at"]).all()      # no zero-length place (death while waiting for a bed)
    for _, g in mv.groupby("encounter_id"):
        assert (g["start_at"].to_numpy()[1:] >= g["end_at"].to_numpy()[:-1]).all()


def test_timestamps_are_ordered(demo):
    truth, _, _ = demo
    ed = truth.tables["ed_visits"].dropna(subset=["treatment_start_at"])
    assert (ed["arrival_at"] <= ed["triage_at"]).all()
    assert (ed["triage_at"] <= ed["treatment_start_at"]).all()
    assert (ed["treatment_start_at"] <= ed["decision_at"]).all()
    assert (ed["decision_at"] <= ed["departure_at"]).all()
    lab = truth.tables["lab_results"]
    assert (lab["ordered_at"] <= lab["collected_at"]).all()
    assert (lab["collected_at"] <= lab["received_at"]).all()
    assert (lab["received_at"] <= lab["resulted_at"]).all()
    pr = truth.tables["procedures"]
    assert ((pr["in_room_at"] <= pr["start_at"]) & (pr["start_at"] <= pr["end_at"]) &
            (pr["end_at"] <= pr["out_room_at"])).all()


def test_no_person_names_anywhere(demo):
    truth, sources, _ = demo
    assert list(truth.tables["persons"].columns) == ["person_id", "sex", "birth_date", "region", "insurer",
                                                     "insurance_no"]
    for system, tables in sources.items():
        for name, df in tables.items():
            assert not any("name" in c.lower() for c in df.columns if c not in ("name",)), (system, name)


def test_payroll_drives_personnel_cost(cfg, demo):
    truth, _, _ = demo
    led = truth.tables["ledger"]
    pay = truth.tables["payroll"]
    personnel = led[led["source"] == "payroll"]["amount"].sum()
    assert np.isclose(personnel, (pay["gross_pay"] + pay["employer_social"]).sum(), rtol=1e-6)
    assert (led["amount"] >= 0).all()


def test_reminders_act_on_their_clinics_from_the_start_date_only(cfg):
    """With a multiplier of zero nobody misses an appointment in the reminder clinics after
    the start; before it, and in the other clinics, patients still do."""
    import copy
    import dataclasses

    from hdvc.rng import Streams
    from hdvc.simulation.outpatient import build_outpatients
    from hdvc.timeutil import Clock
    from hdvc.world.calendar import WorkCalendar
    from hdvc.world.population import PersonRegistry

    sim = copy.deepcopy(cfg.simulation)
    sim["planted"]["appointment_reminders"].update(start="2025-01-01", multiplier=0.0)
    c = dataclasses.replace(cfg, simulation=sim, _cache={})
    clock = Clock.from_config(sim, "demo", cfg.hospital["hospital"]["timezone"])
    streams = Streams(sim["seed"])
    stays = pd.DataFrame(columns=["encounter_type", "admit_at"])
    op = build_outpatients(c, clock, WorkCalendar.from_config(sim), streams.get("sim.outpatient"),
                           PersonRegistry(sim, streams.get("world.population")), stays, iter(range(10**7)).__next__)
    after = op["appointment_at"] >= clock.minutes(pd.Timestamp("2025-01-01"))
    reminded = op["department"].isin(sim["planted"]["appointment_reminders"]["clinics"])
    missed = op["status"] == "no_show"
    assert (after & reminded).any() and not missed[after & reminded].any()
    assert missed[~after & reminded].mean() > 0.04 and missed[after & ~reminded].mean() > 0.04
