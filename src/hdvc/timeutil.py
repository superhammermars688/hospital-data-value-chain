"""Simulation clock.

The simulation runs in minutes of local wall-clock time since the start of the run.
Daylight-saving shifts are ignored inside the simulation (a simplification); they are
applied only when a source system records a time. The simulation therefore has local times
in the hour that is skipped when summer time starts (02:00 to 03:00 on the last Sunday of
March). No real clock shows those times: every reading of them moves to the end of the gap
(03:00:00 local, the same instant to_utc gives), so all sources agree on the instant.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

MIN_PER_DAY = 1440.0


@dataclass(frozen=True)
class Clock:
    start: pd.Timestamp
    analysis_start: pd.Timestamp
    analysis_end: pd.Timestamp
    extract_at: pd.Timestamp
    timezone: str

    @classmethod
    def from_config(cls, sim_cfg: dict, scale: str, timezone: str) -> Clock:
        s = sim_cfg["scales"][scale]
        analysis_end = pd.Timestamp(s["analysis_end"])
        return cls(
            start=pd.Timestamp(s["start"]),
            analysis_start=pd.Timestamp(s["analysis_start"]),
            analysis_end=analysis_end,
            extract_at=analysis_end + pd.Timedelta(days=int(sim_cfg["extract_lag_days"])),
            timezone=timezone,
        )

    # minutes <-> timestamps ------------------------------------------------------

    def minutes(self, ts: pd.Timestamp) -> float:
        return (ts - self.start) / pd.Timedelta(minutes=1)

    def to_ts(self, minutes) -> pd.Series | pd.Timestamp:
        if np.isscalar(minutes):
            return self.start + pd.Timedelta(minutes=float(minutes))
        arr = pd.to_timedelta(np.asarray(minutes, dtype="float64"), unit="m")
        return (self.start + arr).round("s")

    @property
    def end_minutes(self) -> float:
        """Arrivals stop at the end of the analysis window."""
        return self.minutes(self.analysis_end)

    @property
    def extract_minutes(self) -> float:
        return self.minutes(self.extract_at)

    def day_index(self, minutes: float) -> int:
        return int(minutes // MIN_PER_DAY)

    def weekday(self, minutes: float) -> int:
        return (self.start + pd.Timedelta(minutes=minutes)).weekday()

    def day_of_year(self, minutes: float) -> int:
        return (self.start + pd.Timedelta(minutes=minutes)).day_of_year

    def years_from_mid_analysis(self, minutes: float) -> float:
        mid = self.analysis_start + (self.analysis_end - self.analysis_start) / 2
        return (self.to_ts(minutes) - mid) / pd.Timedelta(days=365.25)


def wall_clock(local: pd.Series, timezone: str) -> pd.Series:
    """Naive local times as a clock in the zone can show them.

    A time in the skipped hour becomes 03:00:00 (the end of the gap), so a source that records
    local time agrees with one that records UTC through to_utc; other times are unchanged.
    """
    s = pd.to_datetime(local)
    localized = s.dt.tz_localize(timezone, ambiguous=np.zeros(len(s), dtype=bool), nonexistent="shift_forward")
    return localized.dt.tz_localize(None).astype(s.dtype)


def to_utc(local: pd.Series, timezone: str) -> pd.Series:
    """Localise naive local times and convert to UTC (ambiguous times read as standard time)."""
    s = pd.to_datetime(local)
    localized = s.dt.tz_localize(timezone, ambiguous=np.zeros(len(s), dtype=bool), nonexistent="shift_forward")
    return localized.dt.tz_convert("UTC").dt.tz_localize(None)


def to_offset_string(local: pd.Series, timezone: str) -> pd.Series:
    """Format naive local times as ISO 8601 strings with the UTC offset, e.g. 2025-03-01T10:15:00+01:00."""
    s = pd.to_datetime(local)
    localized = s.dt.tz_localize(timezone, ambiguous=np.zeros(len(s), dtype=bool), nonexistent="shift_forward")
    out = localized.dt.strftime("%Y-%m-%dT%H:%M:%S%z")
    return out.str.replace(r"([+-]\d{2})(\d{2})$", r"\1:\2", regex=True)
