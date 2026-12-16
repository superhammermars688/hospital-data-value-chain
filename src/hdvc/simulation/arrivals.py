"""Arrival streams.

Emergency arrivals follow a non-homogeneous Poisson process with intensity

    lambda_g(t) = base_g * hour(t) * weekday(t) * season_g(t) * trend(t),

sampled by thinning (Lewis and Shedler, 1979): candidates are drawn from a homogeneous
process with rate lambda_max and each is kept with probability lambda_g(t) / lambda_max.
The seasonal factor is 1 + A_g * cos(2 pi (day_of_year - peak) / 365.25), so it
averages one over a year. Elective admissions and day cases are booked on working
days; chemotherapy patients come in series of sessions every 21 days.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ..config import Config
from ..timeutil import MIN_PER_DAY, Clock
from ..world.calendar import WorkCalendar

YEAR_MIN = 365.25 * MIN_PER_DAY


@dataclass(order=True)
class Arrival:
    time: float
    seq: int
    kind: str = field(compare=False)       # emergency | labour | elective | daycase | ed_only
    group: str = field(compare=False)
    series: int = field(compare=False, default=0)       # chemotherapy series number (0 = none)
    referral_at: float = field(compare=False, default=float("nan"))  # waiting-list entry (booked cases)


def _norm(profile: list[float]) -> np.ndarray:
    a = np.asarray(profile, dtype=float)
    return a / a.mean()


class ArrivalModel:
    def __init__(self, cfg: Config, clock: Clock, calendar: WorkCalendar) -> None:
        self.cfg = cfg
        self.clock = clock
        self.cal = calendar
        arr = cfg.simulation["arrivals"]
        self.ed_hour = _norm(arr["ed_hour_profile"])
        self.ed_wday = _norm(arr["ed_weekday_profile"])
        self.labour_hour = _norm(arr["labour_hour_profile"])
        self.peak = float(arr["season_peak_day_of_year"])
        self.trend = float(arr["emergency_trend_per_year"])
        self.horizon = clock.end_minutes  # arrivals stop at the end of the analysis window
        mid = clock.analysis_start + (clock.analysis_end - clock.analysis_start) / 2
        # For the demo window, centre the trend on the middle of the year anyway.
        if (clock.analysis_end - clock.analysis_start) < pd.Timedelta(days=300):
            mid = pd.Timestamp(year=clock.analysis_start.year, month=7, day=2)
        self.mid_minutes = clock.minutes(mid)

    # -- helpers ------------------------------------------------------------------

    def _calendar_parts(self, t: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        ts = pd.DatetimeIndex(self.clock.start + pd.to_timedelta(t, unit="m"))
        return ts.hour.to_numpy(), ts.day_of_week.to_numpy(), ts.day_of_year.to_numpy()

    def _season(self, doy: np.ndarray, amplitude: float) -> np.ndarray:
        return 1.0 + amplitude * np.cos(2 * np.pi * (doy - self.peak) / 365.25)

    def _trend(self, t: np.ndarray) -> np.ndarray:
        return 1.0 + self.trend * (t - self.mid_minutes) / YEAR_MIN

    def nhpp(self, rng: np.random.Generator, annual: float, amplitude: float, labour: bool = False) -> np.ndarray:
        """Arrival times (minutes) of one stream over [0, horizon) by thinning."""
        base = annual / YEAR_MIN
        hour = self.labour_hour if labour else self.ed_hour
        wday = np.ones(7) if labour else self.ed_wday
        t_max = (1 + abs(self.trend) * 2)
        lam_max = base * hour.max() * wday.max() * (1 + abs(amplitude)) * t_max
        n = rng.poisson(lam_max * self.horizon)
        cand = np.sort(rng.uniform(0.0, self.horizon, n))
        h, w, d = self._calendar_parts(cand)
        lam = base * hour[h] * wday[w] * self._season(d, amplitude) * self._trend(cand)
        keep = rng.random(n) < lam / lam_max
        return cand[keep]

    # -- streams --------------------------------------------------------------------

    def emergencies(self, rng: np.random.Generator) -> list[Arrival]:
        out: list[tuple[float, str, str]] = []
        for g in self.cfg.inpatient_groups.values():
            annual = g.annual * g.emergency
            if annual <= 0:
                continue
            times = self.nhpp(rng, annual, g.season, labour=g.maternity)
            kind = "labour" if g.maternity else "emergency"
            out.extend((float(t), kind, g.key) for t in times)
        return [Arrival(t, 0, k, key) for t, k, key in out]

    def ed_only(self, rng: np.random.Generator) -> list[Arrival]:
        arr = self.cfg.simulation["arrivals"]
        amp = float(self.cfg.simulation["process"]["ed_only_season_amplitude"])
        times = self.nhpp(rng, float(arr["ed_only_visits_per_year"]), amp)
        keys = list(self.cfg.ed_only_groups)
        p = np.array([g.share for g in self.cfg.ed_only_groups.values()])
        p /= p.sum()
        idx = rng.choice(len(keys), size=len(times), p=p)
        return [Arrival(float(t), 0, "ed_only", keys[i]) for t, i in zip(times, idx, strict=True)]

    def _booking_days(self) -> tuple[list[pd.Timestamp], np.ndarray, float]:
        """Working days in the simulated period, their elective factors, and working days per year."""
        days = self.cal.working_days(self.clock.start, self.clock.analysis_end)
        year = self.clock.analysis_start.year
        ref = self.cal.working_days(pd.Timestamp(year=year, month=1, day=1), pd.Timestamp(year=year + 1, month=1, day=1))
        raw_ref = np.array([self.cal.raw_factor(d) for d in ref])
        factors = np.array([self.cal.raw_factor(d) for d in days]) / raw_ref.mean()
        return days, factors, float(len(ref))

    BOOKED = ("OR", "ENDO", "CATH")

    def _booked_resource(self, g) -> str | None:
        if g.procedure is None or g.procedure.prob < 0.5:
            return None
        res = self.cfg.procedures[g.procedure.key].resource
        return res if res in self.BOOKED else None

    def _book_minutes(self, g) -> float:
        p = self.cfg.procedures[g.procedure.key]
        extra = self.cfg.simulation["process"]["booking"]["extra_minutes"]
        add = extra["anaesthesia"] if p.anaesthesia else extra.get(p.resource, 5)
        return p.minutes + add + p.turnover

    def planned_care(self, rng_el: np.random.Generator, rng_dc: np.random.Generator) -> list[Arrival]:
        """Elective admissions and day cases.

        Groups whose main procedure needs an operating room are booked from a waiting
        list into session capacity; the others are spread over working days.
        """
        days, factors, per_year = self._booking_days()
        sim = self.cfg.simulation
        el_lo, el_hi = sim["times"]["elective_admission_hour"]
        dc_lo, dc_hi = sim["times"]["daycase_arrival_hour"]
        out: list[Arrival] = []
        requests: dict[str, list[tuple[float, str, str, float]]] = {r: [] for r in self.BOOKED}

        groups = [(g, "elective", g.annual * (1 - g.emergency), rng_el) for g in self.cfg.inpatient_groups.values()]
        groups += [(g, "daycase", g.annual, rng_dc) for g in self.cfg.daycase_groups.values()]
        for g, kind, annual, rng in groups:
            if annual <= 0:
                continue
            if kind == "daycase" and g.repeat_patients > 1:
                out.extend(self._series(rng, g, dc_lo, dc_hi))
                continue
            res = self._booked_resource(g)
            if res is not None:
                counts = rng.poisson(annual / per_year, size=len(days))
                minutes = self._book_minutes(g)
                for day, c in zip(days, counts, strict=True):
                    for _ in range(int(c)):
                        t = self.clock.minutes(day) + rng.uniform(8, 17) * 60
                        requests[res].append((t, kind, g.key, minutes))
                continue
            lo, hi = (el_lo, el_hi) if kind == "elective" else (dc_lo, dc_hi)
            counts = rng.poisson(annual / per_year * factors)
            for day, c in zip(days, counts, strict=True):
                for _ in range(int(c)):
                    out.append(Arrival(self.clock.minutes(day) + rng.uniform(lo, hi) * 60, 0, kind, g.key))

        self.booking_stats = {}
        for res, reqs in requests.items():
            out.extend(self._book(res, reqs, days, rng_el))
        return out

    def _book(self, resource: str, requests: list[tuple[float, str, str, float]], days: list[pd.Timestamp],
              rng: np.random.Generator) -> list[Arrival]:
        """First-come, first-served booking into daily session capacity (a waiting list)."""
        sim = self.cfg.simulation
        bk = sim["process"]["booking"]
        res = self.cfg.hospital["resources"]
        rooms = {"OR": res["or_rooms"] - res["or_emergency_rooms_24h"], "ENDO": res["endoscopy_rooms"],
                 "CATH": res["cath_labs"]}[resource]
        h0, m0 = map(int, res["or_session"]["start"].split(":"))
        h1, m1 = map(int, res["or_session"]["end"].split(":"))
        session = (h1 * 60 + m1) - (h0 * 60 + m0)
        cap = np.array([rooms * session * bk["fill"][resource] * self.cal.raw_factor(d) for d in days])
        day_min = np.array([self.clock.minutes(d) for d in days])
        el_lo, el_hi = sim["times"]["elective_admission_hour"]
        dc_lo, _ = sim["times"]["daycase_arrival_hour"]
        self.booking_stats[resource] = {
            "requests": len(requests), "capacity_minutes_per_day": round(float(cap.mean()), 1),
            "demand_minutes_per_day": round(float(sum(r[3] for r in requests) / max(len(days), 1)), 1)}
        requests.sort(key=lambda r: (r[0], r[2]))
        out = []
        for t, kind, group, minutes in requests:
            earliest = t + bk["min_wait_days"][kind] * MIN_PER_DAY
            d = int(np.searchsorted(day_min, earliest - MIN_PER_DAY + 1))
            while d < len(days) and cap[d] < minutes:
                d += 1
            if d >= len(days):
                continue
            cap[d] -= minutes
            lo, hi = (el_lo, el_hi) if kind == "elective" else (dc_lo, dc_lo + 3)
            arrival = day_min[d] + rng.uniform(lo, hi) * 60
            out.append(Arrival(arrival, 0, kind, group, referral_at=t))
        return out

    def _series(self, rng: np.random.Generator, g, lo: float, hi: float) -> list[Arrival]:
        """Chemotherapy: a new patient starts now and then and returns every 21 days."""
        out = []
        lead = 130
        start_day = self.clock.start - pd.Timedelta(days=lead)
        span = (self.clock.analysis_end - start_day).days
        rate = g.annual / g.repeat_patients / 365.25
        for _ in range(rng.poisson(rate * span)):
            self._series_no += 1
            first = start_day + pd.Timedelta(days=int(rng.integers(0, span)))
            k = 1 + rng.poisson(g.repeat_patients - 1)
            for s in range(k):
                day = first + pd.Timedelta(days=21 * s + int(rng.integers(-1, 2)))
                while not self.cal.is_working_day(day):
                    day += pd.Timedelta(days=1)
                if day < self.clock.start or day >= self.clock.analysis_end:
                    continue
                t = self.clock.minutes(day) + rng.uniform(lo, hi) * 60
                out.append(Arrival(t, 0, "daycase", g.key, series=self._series_no))
        return out

    def all(self, rng_em: np.random.Generator, rng_el: np.random.Generator,
            rng_dc: np.random.Generator, rng_ed: np.random.Generator) -> list[Arrival]:
        self._series_no = 0
        arrivals = self.emergencies(rng_em) + self.planned_care(rng_el, rng_dc) + self.ed_only(rng_ed)
        arrivals.sort(key=lambda a: (a.time, a.kind, a.group))
        for i, a in enumerate(arrivals):
            a.seq = i
        return arrivals
