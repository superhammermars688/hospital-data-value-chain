"""Working days, public holidays and the elective-activity calendar."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class WorkCalendar:
    holidays: frozenset[pd.Timestamp]
    factors: tuple[tuple[str, str, float], ...]

    @classmethod
    def from_config(cls, sim_cfg: dict) -> WorkCalendar:
        cal = sim_cfg["calendar"]
        hol = frozenset(pd.Timestamp(d) for d in cal["public_holidays"])
        facs = tuple((f["from"], f["to"], float(f["factor"])) for f in cal["elective_factors"])
        return cls(holidays=hol, factors=facs)

    def is_working_day(self, day: pd.Timestamp) -> bool:
        day = pd.Timestamp(day).normalize()
        return day.weekday() < 5 and day not in self.holidays

    def working_days(self, start: pd.Timestamp, end: pd.Timestamp) -> list[pd.Timestamp]:
        """Working days in [start, end)."""
        days = pd.date_range(start, end - pd.Timedelta(days=1), freq="D")
        return [d for d in days if self.is_working_day(d)]

    def next_working_day(self, day: pd.Timestamp) -> pd.Timestamp:
        d = pd.Timestamp(day).normalize() + pd.Timedelta(days=1)
        while not self.is_working_day(d):
            d += pd.Timedelta(days=1)
        return d

    def _next_day_map(self, days, working_only: bool, inclusive: bool) -> dict:
        """For each day: itself (if `inclusive` and allowed) or the next allowed day."""
        out = {}
        for x in days:
            d = pd.Timestamp(x)
            if not inclusive:
                d += pd.Timedelta(days=1)
            while working_only and not self.is_working_day(d):
                d += pd.Timedelta(days=1)
            out[pd.Timestamp(x)] = d
        return out

    def roll_forward(self, dates: pd.Series) -> pd.Series:
        """Dates on a weekend or public holiday move to the next working day (time of day kept)."""
        dates = pd.Series(dates)
        day = dates.dt.normalize()
        m = self._next_day_map(day.dropna().unique(), working_only=True, inclusive=True)
        return day.map(m) + (dates - day)

    def into_hours(self, ts: pd.Series, rng: np.random.Generator, start_h: float, end_h: float,
                   working_days_only: bool, spread_minutes: float) -> pd.Series:
        """Times outside opening hours move to the next opening, plus a random delay.

        Used for work that people do in office hours (signing reports and letters): a
        report finished at 03:00 is signed after the next opening, not at night.
        """
        ts = pd.Series(ts)
        n = len(ts)
        delay = pd.Series(pd.to_timedelta(rng.uniform(0.0, spread_minutes, n), unit="m"), index=ts.index)
        day = ts.dt.normalize()
        hour = (ts - day) / pd.Timedelta(hours=1)
        if working_days_only:
            ok = day.map({d: self.is_working_day(d) for d in day.dropna().unique()}).astype("boolean")
        else:
            ok = pd.Series(True, index=ts.index, dtype="boolean")
        inside = ok & (hour >= start_h) & (hour < end_h)
        same_day = ok & (hour < start_h)
        move = ts.notna() & ~inside.fillna(False)
        later = move & ~same_day.fillna(False)
        target = day.copy()
        if later.any():
            nxt = self._next_day_map(day[later].unique(), working_days_only, inclusive=False)
            target[later] = day[later].map(nxt)
        new = target + pd.Timedelta(hours=start_h) + delay
        return ts.where(~move, new)

    def raw_factor(self, day: pd.Timestamp) -> float:
        md = day.strftime("%m-%d")
        for lo, hi, f in self.factors:
            if lo <= md <= hi:
                return f
        return 1.0

    def elective_factors(self, days: list[pd.Timestamp]) -> np.ndarray:
        """Relative elective volume per working day, normalised to a mean of 1."""
        raw = np.array([self.raw_factor(d) for d in days], dtype=float)
        return raw / raw.mean() if len(raw) else raw
