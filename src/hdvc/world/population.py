"""Synthetic persons.

A person is created when the simulation first needs one, with an age and sex drawn
from the case-mix group's distribution. Persons have no names and no addresses: only
a synthetic identifier, sex, date of birth, a region code and an insurer.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

# A large prime used to scramble insurance numbers so that they look random but stay
# unique and reproducible.
_SCRAMBLE = 982_451_653


def sample_age(rng: np.random.Generator, mean: float, sd: float, lo: float, hi: float) -> float:
    """Truncated normal by rejection (falls back to clipping after 20 tries)."""
    for _ in range(20):
        a = rng.normal(mean, sd)
        if lo <= a <= hi:
            return float(a)
    return float(np.clip(rng.normal(mean, sd), lo, hi))


def sample_ages(rng: np.random.Generator, mean: float, sd: float, lo: float, hi: float, n: int) -> np.ndarray:
    """Vectorised truncated normal by rejection."""
    out = rng.normal(mean, sd, n)
    for _ in range(20):
        bad = (out < lo) | (out > hi)
        if not bad.any():
            break
        out[bad] = rng.normal(mean, sd, int(bad.sum()))
    return np.clip(out, lo, hi)


class PersonRegistry:
    def __init__(self, sim_cfg: dict, rng: np.random.Generator) -> None:
        pop = sim_cfg["population"]
        self._regions = list(pop["regions"])
        self._region_p = np.array(list(pop["regions"].values()), dtype=float)
        self._region_p /= self._region_p.sum()
        self._insurers = list(pop["insurers"])
        self._insurer_p = np.array(list(pop["insurers"].values()), dtype=float)
        self._insurer_p /= self._insurer_p.sum()
        self.rng = rng
        self._rows: list[tuple] = []
        self._index: dict[str, int] = {}

    def __len__(self) -> int:
        return len(self._rows)

    def new(self, sex: str, age_years: float, at: pd.Timestamp) -> str:
        n = len(self._rows) + 1
        pid = f"P-{n:07d}"
        birth = (pd.Timestamp(at) - pd.Timedelta(days=age_years * 365.2425)).normalize()
        region = self._regions[self.rng.choice(len(self._regions), p=self._region_p)]
        insurer = self._insurers[self.rng.choice(len(self._insurers), p=self._insurer_p)]
        insurance_no = f"SYN{(n * _SCRAMBLE + 123_456_789) % 1_000_000_000:09d}"
        self._index[pid] = len(self._rows)
        self._rows.append((pid, sex, birth, region, insurer, insurance_no))
        return pid

    def birth_date(self, pid: str) -> pd.Timestamp:
        return self._rows[self._index[pid]][2]

    def sex(self, pid: str) -> str:
        return self._rows[self._index[pid]][1]

    def age_at(self, pid: str, at: pd.Timestamp) -> float:
        return (pd.Timestamp(at) - self.birth_date(pid)).days / 365.2425

    def to_frame(self) -> pd.DataFrame:
        return pd.DataFrame(
            self._rows,
            columns=["person_id", "sex", "birth_date", "region", "insurer", "insurance_no"],
        )
