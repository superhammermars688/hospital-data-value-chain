"""Shared machinery for the source-system emulators (layer L2).

Each emulator reads the truth and writes the records its system would hold at the
extract date: with its own identifiers, code sets, clock conventions and delays, and
with planted defects at known rates. Every planted defect is logged, so later layers
can be scored against the truth.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ..config import Config
from ..rng import Streams
from ..simulation.run import Truth
from ..world.calendar import WorkCalendar


def sequential_ids(prefix: str, n: int, width: int, start: int = 1) -> list[str]:
    """Identifiers numbered in order of creation, as most hospital systems issue them.

    Each system starts from its own range, so the same number never means the same
    thing in two systems.
    """
    return [f"{prefix}{start + i:0{width}d}" for i in range(n)]


def luhn_digit(digits: str) -> str:
    """Luhn (mod 10) check digit, a common check digit on patient and card numbers."""
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 0:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return str((10 - total % 10) % 10)


def luhn_valid(number: str) -> bool:
    """Check the trailing Luhn digit of an identifier (letters in a prefix are ignored)."""
    digits = "".join(ch for ch in number if ch.isdigit())
    return len(digits) > 1 and digits[-1] == luhn_digit(digits[:-1])


def mrn_ids(n: int, start: int = 1_204_331) -> list[str]:
    """Medical record numbers: SGH + 7-digit sequence + Luhn check digit."""
    return [f"SGH{start + i:07d}{luhn_digit(f'{start + i:07d}')}" for i in range(n)]


@dataclass
class DefectLog:
    rows: list[dict] = field(default_factory=list)

    def add(self, system: str, table: str, defect: str, record_key: str, truth_ref: str | None = None,
            detail: str = "") -> None:
        self.rows.append({"system": system, "table": table, "defect_type": defect, "record_key": record_key,
                          "truth_ref": truth_ref, "detail": detail})

    def frame(self) -> pd.DataFrame:
        df = pd.DataFrame(self.rows, columns=["system", "table", "defect_type", "record_key", "truth_ref", "detail"])
        df.insert(0, "defect_id", [f"DF{i + 1:07d}" for i in range(len(df))])
        return df


@dataclass
class Context:
    """Everything the emulators share: config, truth, random streams, id maps, defect log."""

    cfg: Config
    truth: Truth
    streams: Streams
    defects: DefectLog
    extract_at: pd.Timestamp
    tz: str
    rates: dict
    ids: dict[str, dict[str, str]] = field(default_factory=dict)
    out: dict[str, dict[str, pd.DataFrame]] = field(default_factory=dict)
    _calendar: WorkCalendar | None = field(default=None, repr=False)

    @property
    def t(self) -> dict[str, pd.DataFrame]:
        return self.truth.tables

    @property
    def w(self) -> dict[str, pd.DataFrame]:
        return self.truth.world

    def person_info(self) -> dict[str, tuple]:
        """person_id -> (birth_date, sex, region, insurer, insurance_no), built once."""
        if "_persons" not in self.ids:
            p = self.t["persons"]
            self.ids["_persons"] = dict(zip(p["person_id"], zip(p["birth_date"], p["sex"], p["region"],
                                                                p["insurer"], p["insurance_no"], strict=True), strict=True))
        return self.ids["_persons"]

    def rng(self, name: str) -> np.random.Generator:
        return self.streams.get(f"sources.{name}")

    @property
    def calendar(self) -> WorkCalendar:
        """Working days and public holidays of the fictional state."""
        if self._calendar is None:
            self._calendar = WorkCalendar.from_config(self.cfg.simulation)
        return self._calendar

    def put(self, system: str, table: str, df: pd.DataFrame) -> None:
        self.out.setdefault(system, {})[table] = df.reset_index(drop=True)

    def finance_code(self, cc: pd.Series) -> pd.Series:
        m = {k: v.finance_code for k, v in self.cfg.cost_centres.items()}
        return cc.map(m)

    def visible(self, ts: pd.Series) -> pd.Series:
        """True where an event happened before the extract."""
        return ts.notna() & (ts <= self.extract_at)

    def mask_future(self, ts: pd.Series) -> pd.Series:
        """Times after the extract are not yet known to the system."""
        return ts.where(ts <= self.extract_at)


STATION = {"ICU1": "STN-ICU", "ED": "STN-ED", "ANA": "STN-OP", "DCU": "STN-DCU", "DEL": "STN-DEL", "PHA": "STN-PHA"}


def station_code(unit: str) -> str:
    """Pharmacy station codes: wards W1A -> STN-1A; other units by a fixed table."""
    if unit in STATION:
        return STATION[unit]
    if unit.startswith("W") and len(unit) == 3:
        return f"STN-{unit[1:]}"
    return f"STN-{unit}"
