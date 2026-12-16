import numpy as np

from hdvc.rng import Streams
from hdvc.simulation.arrivals import ArrivalModel
from hdvc.timeutil import Clock
from hdvc.world.calendar import WorkCalendar


def test_emergency_arrivals_match_expected_volume(cfg):
    clock = Clock.from_config(cfg.simulation, "full", cfg.hospital["hospital"]["timezone"])
    am = ArrivalModel(cfg, clock, WorkCalendar.from_config(cfg.simulation))
    arr = am.emergencies(Streams(1).get("t"))
    years = clock.end_minutes / (365.25 * 1440)
    expected = sum(g.annual * g.emergency for g in cfg.inpatient_groups.values()) * years
    assert abs(len(arr) / expected - 1) < 0.03


def test_ed_arrivals_follow_the_hour_profile(cfg):
    clock = Clock.from_config(cfg.simulation, "full", cfg.hospital["hospital"]["timezone"])
    am = ArrivalModel(cfg, clock, WorkCalendar.from_config(cfg.simulation))
    t = am.nhpp(Streams(2).get("t"), 30000, 0.0)
    hours = ((t % 1440) // 60).astype(int)
    counts = np.bincount(hours, minlength=24)
    assert counts[11] > 3 * counts[4]          # late morning far busier than 4 am
