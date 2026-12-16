"""The clinical course of one case, drawn when the patient arrives.

A `CasePlan` fixes what will happen to a patient if nothing gets in the way: length of
stay, ICU stay, main procedure, transfer, death and readmission. The discrete-event
simulation then carries the plan out against limited beds, theatres and rooms, which
adds waiting and can change the timing. The same functions draw the reference
population of the national SynDRG catalogue, so both use one consistent case model.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..config import Config, DaycaseGroup, InpatientGroup
from ..rng import lognormal_from_median
from .population import sample_age
from .risk import ComorbiditySampler, RiskModel, SecondaryDx

ICU_SIGMA = 0.6
TRANSFER_SIGMA = 0.45


@dataclass
class CasePlan:
    group: str
    kind: str                    # inpatient | daycase
    dept: str
    icd10: str
    age: float
    sex: str
    secondary: SecondaryDx
    emergency: bool
    readmission: bool = False
    los_days: float = 0.0        # planned acute stay incl. ICU, excl. transfer ward
    icu_days: float = 0.0
    icu_at_start: bool = False   # medical ICU admission straight from the ED
    procedure: str | None = None
    transfer_days: float = 0.0
    dies: bool = False
    death_fraction: float = 1.0
    readmit: bool = False
    care_mean: float = 1.5

    @property
    def total_days(self) -> float:
        return self.los_days + self.transfer_days


class CaseModel:
    def __init__(self, cfg: Config, risk: RiskModel, sampler: ComorbiditySampler) -> None:
        self.cfg = cfg
        self.risk = risk
        self.sampler = sampler
        self.readm = cfg.simulation["process"]["readmission"]

    # -- inpatients -------------------------------------------------------------

    def inpatient(
        self,
        rng: np.random.Generator,
        g: InpatientGroup,
        emergency: bool,
        readmission: bool = False,
        age: float | None = None,
        sex: str | None = None,
    ) -> CasePlan:
        if age is None:
            age = sample_age(rng, g.age.mean, g.age.sd, g.age.min, g.age.max)
        if sex is None:
            sex = "F" if rng.random() < g.female else "M"
        sec = self.sampler.sample(rng, age, g.comorb, exclude=g.icd10)
        r = sec.cc_sum

        los = float(lognormal_from_median(rng, g.los.median, g.los.sigma)) * self.risk.multiplier(g.key, "los", r)
        if readmission:
            los *= self.readm["los_factor"]
        los = max(los, 0.3)

        icu_days = 0.0
        if g.icu:
            p_icu = min(0.9, g.icu.prob * self.risk.multiplier(g.key, "icu", r))
            if rng.random() < p_icu:
                icu_days = min(float(lognormal_from_median(rng, g.icu.median_days, ICU_SIGMA)), 0.85 * los)
                icu_days = max(icu_days, 0.3)

        procedure = None
        if g.procedure:
            p_proc = g.procedure.prob * (self.readm["procedure_factor"] if readmission else 1.0)
            if rng.random() < p_proc:
                procedure = g.procedure.key
        # Medical ICU admissions go to ICU from the ED; surgical ones after the operation.
        icu_at_start = icu_days > 0 and (procedure is None or self.cfg.procedures[procedure].resource in ("WARD", "ENDO"))

        transfer_days = 0.0
        if g.transfer and rng.random() < g.transfer.prob:
            transfer_days = float(lognormal_from_median(rng, g.transfer.median_days, TRANSFER_SIGMA))

        p_die = min(0.95, g.mortality * self.risk.multiplier(g.key, "mortality", r))
        dies = rng.random() < p_die
        death_fraction = float(rng.uniform(0.15, 1.0)) if dies else 1.0
        if dies:
            transfer_days = 0.0
        p_readmit = min(0.9, g.readmit30 * self.risk.multiplier(g.key, "readmission", r))
        # Readmissions after childbirth are not modelled (they would need their own groups).
        readmit = (not dies) and (not g.maternity) and rng.random() < p_readmit

        return CasePlan(
            group=g.key, kind="inpatient", dept=g.dept, icd10=g.icd10, age=age, sex=sex,
            secondary=sec, emergency=emergency, readmission=readmission, los_days=los,
            icu_days=icu_days, icu_at_start=icu_at_start, procedure=procedure,
            transfer_days=transfer_days, dies=dies, death_fraction=death_fraction,
            readmit=readmit, care_mean=g.care,
        )

    # -- day cases ---------------------------------------------------------------

    def daycase(
        self,
        rng: np.random.Generator,
        g: DaycaseGroup,
        age: float | None = None,
        sex: str | None = None,
    ) -> CasePlan:
        if age is None:
            age = sample_age(rng, g.age.mean, g.age.sd, g.age.min, g.age.max)
        if sex is None:
            sex = "F" if rng.random() < g.female else "M"
        sec = self.sampler.sample(rng, age, 0.6, exclude=g.icd10)
        procedure = g.procedure.key if rng.random() < g.procedure.prob else None
        return CasePlan(
            group=g.key, kind="daycase", dept=g.dept, icd10=g.icd10, age=age, sex=sex,
            secondary=sec, emergency=False, procedure=procedure, care_mean=1.0,
        )
