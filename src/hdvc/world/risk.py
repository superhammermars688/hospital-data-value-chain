"""Secondary diagnoses and patient risk.

Each case draws secondary diagnoses from age-banded prevalences (multiplied by the
group's `comorb` factor). The summed CC level r drives length of stay, ICU use,
mortality and readmission through multipliers exp(beta * r). To keep each group's
configured mean, the multiplier is divided by its expected value E[exp(beta * r)] in
the group, estimated once by Monte Carlo.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..config import Config
from .population import sample_ages


@dataclass(frozen=True)
class SecondaryDx:
    codes: tuple[str, ...]
    ccs: tuple[int, ...]

    @property
    def cc_sum(self) -> int:
        return int(sum(self.ccs))


class ComorbiditySampler:
    def __init__(self, cfg: Config) -> None:
        rows = cfg.catalogues["secondary_diagnoses"]
        self.codes = np.array([r["code"] for r in rows])
        self.cc = np.array([r["cc"] for r in rows], dtype=int)
        self.prev = np.array([r["prev"] for r in rows], dtype=float)  # (n, 3)

    @staticmethod
    def band(age: float) -> int:
        return 0 if age < 50 else (1 if age < 70 else 2)

    def sample(self, rng: np.random.Generator, age: float, factor: float, exclude: str | None = None) -> SecondaryDx:
        p = np.clip(self.prev[:, self.band(age)] * factor, 0.0, 0.95)
        hit = rng.random(len(p)) < p
        if exclude is not None:
            hit &= self.codes != exclude
        idx = np.flatnonzero(hit)
        # Order: highest CC first (as a coder would list the most relevant first).
        idx = idx[np.argsort(-self.cc[idx], kind="stable")]
        return SecondaryDx(tuple(self.codes[idx].tolist()), tuple(self.cc[idx].tolist()))


class RiskModel:
    """Group-normalised risk multipliers."""

    def __init__(self, cfg: Config, sampler: ComorbiditySampler, rng: np.random.Generator, n: int = 3000) -> None:
        r = cfg.simulation["risk"]
        self.beta = {
            "los": r["los_per_cc"],
            "icu": r["icu_per_cc"],
            "mortality": r["mortality_per_cc"],
            "readmission": r["readmission_per_cc"],
        }
        self.norm: dict[str, dict[str, float]] = {}
        for g in cfg.inpatient_groups.values():
            ages = sample_ages(rng, g.age.mean, g.age.sd, g.age.min, g.age.max, n)
            bands = np.where(ages < 50, 0, np.where(ages < 70, 1, 2))
            p = np.clip(sampler.prev[:, bands].T * g.comorb, 0.0, 0.95)
            hit = rng.random(p.shape) < p
            hit[:, sampler.codes == g.icd10] = False
            sums = (hit * sampler.cc).sum(axis=1)
            self.norm[g.key] = {k: float(np.mean(np.exp(b * sums))) for k, b in self.beta.items()}

    def multiplier(self, group: str, kind: str, cc_sum: int) -> float:
        return float(np.exp(self.beta[kind] * cc_sum) / self.norm[group][kind])
