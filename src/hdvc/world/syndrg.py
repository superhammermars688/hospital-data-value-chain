"""SynDRG: a fictional diagnosis-related group system.

Grouping follows the logic shared by published DRG systems (Fetter et al., 1980;
Busse et al., 2011):

1. the principal diagnosis (and, where needed, the age) selects the base group and its
   major diagnostic category (MDC);
2. a major procedure (`or_class`) moves the case into the surgical partition;
3. a severity level from secondary diagnoses, age and ICU hours splits the base group.

The grouper works from coded data only (diagnosis codes, age, procedures, ICU hours),
so later layers can regroup cases from the coding system's records.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ..config import Config, DrgSpec
from ..rng import Streams, lognormal_from_median
from .casemodel import CaseModel

CHILD_AGE = 16.0

SPLIT_TEXT = {
    "A": "with major complications or comorbidities",
    "B": "with complications or comorbidities",
    "C": "without complications or comorbidities",
    "Z": "",
}


@dataclass(frozen=True)
class GroupResult:
    drg: str
    mdc: int | None
    partition: str          # O = operative (surgical), M = medical, E = error
    severity_score: float
    severity_level: int


@dataclass(frozen=True)
class _Entry:
    age_lo: float
    age_hi: float
    spec: DrgSpec
    label: str


class Grouper:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        s = cfg.syndrg
        self.decay = float(s["severity"]["decay"])
        self.age_points = sorted(((p["min_age"], p["points"]) for p in s["severity"]["age_points"]), reverse=True)
        self.icu_points = sorted(((p["min_hours"], p["points"]) for p in s["severity"]["icu_points"]), reverse=True)
        self.levels = list(s["severity"]["levels"])
        self.split_a = int(s["splits"]["A"])
        self.split_b = int(s["splits"]["B"])
        self.error_code = s["error_drg"]["code"]
        self.error_label = s["error_drg"]["label"]
        self.cc = {r["code"]: int(r["cc"]) for r in cfg.catalogues["secondary_diagnoses"]}
        self.major = {p.code for p in cfg.procedures.values() if p.or_class}

        self.table: dict[str, list[_Entry]] = {}
        for g in list(cfg.inpatient_groups.values()) + list(cfg.daycase_groups.values()):
            lo, hi = g.age.min, g.age.max
            # Paediatric groups apply below 16, adult groups from 16 (when a code is shared).
            entry = _Entry(lo, hi, g.drg, g.label)
            existing = self.table.setdefault(g.icd10, [])
            if not any(e.spec == g.drg for e in existing):
                existing.append(entry)
        self.labels = self._build_labels()

    # -- severity ----------------------------------------------------------------

    def severity(self, secondary_codes: list[str], age: float, icu_hours: float) -> tuple[float, int]:
        ccs = sorted((self.cc.get(c, 0) for c in secondary_codes), reverse=True)
        score = sum(c * self.decay**i for i, c in enumerate(ccs))
        score += next((p for a, p in self.age_points if age >= a), 0.0)
        score += next((p for h, p in self.icu_points if icu_hours >= h), 0.0)
        level = sum(score >= t for t in self.levels)
        return round(float(score), 4), int(level)

    # -- grouping ----------------------------------------------------------------

    def _entry(self, principal: str | None, age: float) -> _Entry | None:
        if not principal or principal not in self.table:
            return None
        entries = self.table[principal]
        if len(entries) == 1:
            return entries[0]
        child = age < CHILD_AGE
        for e in entries:
            if child == (e.age_hi < CHILD_AGE):
                return e
        return entries[0]

    def group(
        self,
        principal: str | None,
        age: float,
        secondary_codes: list[str],
        icu_hours: float,
        procedure_codes: list[str],
    ) -> GroupResult:
        score, level = self.severity(secondary_codes, age, icu_hours)
        entry = self._entry(principal, age)
        if entry is None:
            return GroupResult(self.error_code, None, "E", score, level)
        spec = entry.spec
        surgical = spec.surgical is not None and any(c in self.major for c in procedure_codes)
        base = spec.surgical if surgical else spec.medical
        if spec.split:
            letter = "A" if level >= self.split_a else ("B" if level >= self.split_b else "C")
        else:
            letter = "Z"
        return GroupResult(f"S{spec.mdc:02d}{base:02d}{letter}", spec.mdc, "O" if surgical else "M", score, level)

    # -- labels --------------------------------------------------------------------

    def _build_labels(self) -> dict[str, str]:
        labels: dict[str, str] = {self.error_code: self.error_label}
        for entries in self.table.values():
            for e in entries:
                stem = e.label.split(" (")[0]
                for surgical in (False, True):
                    base = e.spec.surgical if surgical else e.spec.medical
                    if base is None:
                        continue
                    part = "with major procedure" if surgical else "without major procedure"
                    letters = ["A", "B", "C"] if e.spec.split else ["Z"]
                    for letter in letters:
                        code = f"S{e.spec.mdc:02d}{base:02d}{letter}"
                        text = f"{stem}, {part}"
                        if SPLIT_TEXT[letter]:
                            text += f", {SPLIT_TEXT[letter]}"
                        labels.setdefault(code, text)
        return labels


# ------------------------------------------------------------------ national catalogue


def build_catalogue(cfg: Config, case_model: CaseModel, grouper: Grouper, streams: Streams) -> pd.DataFrame:
    """Monte Carlo reference population -> mean reference cost per DRG -> relative weights."""
    cat = cfg.syndrg["catalogue"]
    uc = cat["unit_costs"]
    n = int(cat["reference_cases_per_group"])
    rng = streams.get("syndrg.catalogue")
    materials = cfg.catalogues["materials"]
    labour = cfg.simulation["process"]["labour_minutes"]

    rows = []
    # Reference populations: (group, kind, expected annual cases, cases drawn,
    # readmission?, procedure withheld?).
    groups = [(g, "inpatient", g.annual, n, False, False) for g in cfg.inpatient_groups.values()]
    groups += [(g, "daycase", g.annual, n, False, False) for g in cfg.daycase_groups.values()]
    # Emergency readmissions are part of every national cost sample. They matter most
    # for elective groups: a readmitted hip-replacement patient rarely has the
    # operation again, so the case falls into the medical partition, which elective
    # first admissions alone would never fill.
    groups += [(g, "inpatient", g.annual * g.readmit30, n, True, False) for g in cfg.inpatient_groups.values()
               if g.readmit30 > 0 and not getattr(g, "maternity", False)]
    # A few patients admitted for a procedure do not have it (the patient is unfit on
    # the day, or the plan changes). They fill the medical partition of every group
    # that has a surgical one.
    withheld = float(cat["procedure_not_done_share"])
    n_small = max(n // 4, 1)
    groups += [(g, kind, g.annual * withheld, n_small, False, True)
               for kind, pool in (("inpatient", cfg.inpatient_groups), ("daycase", cfg.daycase_groups))
               for g in pool.values() if g.procedure is not None and g.drg.surgical is not None]
    for g, kind, annual, draws, readmission, no_procedure in groups:
        weight = annual / draws  # each reference case stands for this many expected cases
        for _ in range(draws):
            if kind == "inpatient":
                emergency = readmission or rng.random() < g.emergency
                plan = case_model.inpatient(rng, g, emergency, readmission=readmission)
                if plan.dies:
                    plan.los_days *= plan.death_fraction
                    plan.icu_days = min(plan.icu_days, plan.los_days)
            else:
                plan = case_model.daycase(rng, g)
            cost = 0.0
            if kind == "inpatient":
                home = cfg.wards[cfg.home_ward(g.dept)]
                ward_days = max(plan.los_days - plan.icu_days, 0.3) + plan.transfer_days
                cost += ward_days * uc["ward_day"][home.bed_class] + plan.icu_days * uc["icu_day"]
                if plan.emergency and not getattr(g, "maternity", False):
                    cost += uc["ed_visit"]
                if getattr(g, "maternity", False):
                    cost += float(lognormal_from_median(rng, labour["median"], labour["sigma"])) * uc["procedure_minute"]["DEL"]
            else:
                cost += uc["daycase_place"]
            proc_codes = []
            if plan.procedure and not no_procedure:
                p = cfg.procedures[plan.procedure]
                minutes = float(lognormal_from_median(rng, p.minutes, 0.25))
                cost += minutes * uc["procedure_minute"][p.resource]
                if p.anaesthesia:
                    cost += (minutes + 25) * uc["anaesthesia_minute"]
                if p.set:
                    cost += materials[p.set]["price"]
                if p.implant:
                    qty = 1 + rng.poisson(max(p.implant["qty_mean"] - 1.0, 0.0))
                    cost += qty * materials[p.implant["item"]]["price"]
                proc_codes.append(p.code)
            res = grouper.group(plan.icd10, plan.age, list(plan.secondary.codes), plan.icu_days * 24, proc_codes)
            los = plan.los_days + plan.transfer_days if kind == "inpatient" else 0.0
            rows.append((res.drg, res.mdc, res.partition, cost, los, weight))

    df = pd.DataFrame(rows, columns=["drg", "mdc", "partition", "cost", "los", "w"])
    df["cw"] = df["cost"] * df["w"]
    df["lw"] = df["los"] * df["w"]
    agg = df.groupby("drg", sort=True).agg(mdc=("mdc", "first"), partition=("partition", "first"),
                                           cw=("cw", "sum"), lw=("lw", "sum"), w=("w", "sum"),
                                           reference_cases=("w", "size"))
    agg["mean_cost"] = agg["cw"] / agg["w"]
    agg["mean_los"] = agg["lw"] / agg["w"]
    overall = df["cw"].sum() / df["w"].sum()
    agg["relative_weight"] = (agg["mean_cost"] / overall).round(3)
    agg["expected_share"] = agg["w"] / agg["w"].sum()
    out = agg.reset_index()[["drg", "mdc", "partition", "relative_weight", "mean_los", "expected_share",
                             "reference_cases"]]
    out["mean_los"] = out["mean_los"].round(1)
    out = pd.concat([out, _impute_missing_splits(out, grouper)], ignore_index=True)
    out = out.sort_values("drg", kind="stable").reset_index(drop=True)
    out["label"] = out["drg"].map(grouper.labels)
    err = pd.DataFrame([{"drg": grouper.error_code, "mdc": None, "partition": "E", "relative_weight": 0.0,
                         "mean_los": None, "expected_share": 0.0, "reference_cases": 0,
                         "label": grouper.error_label}])
    out = pd.concat([out, err], ignore_index=True)
    out["reference_cases"] = out["reference_cases"].astype("int64")
    out["base_rate"] = float(cat["base_rate"])
    return out[["drg", "label", "mdc", "partition", "relative_weight", "mean_los", "expected_share",
                "reference_cases", "base_rate"]]


# A severity split with no reference case takes the values of the nearest split of the
# same base group, in this order. National catalogues handle thin groups in a similar
# way, by merging them with a neighbour (InEK, 2016; Busse et al., 2011).
_NEIGHBOURS = {"A": "BC", "B": "CA", "C": "BA"}


def _impute_missing_splits(found: pd.DataFrame, grouper: Grouper) -> pd.DataFrame:
    """Rows for every possible SynDRG code that the reference population did not reach.

    Imputed rows carry `reference_cases = 0`, so they stay visible as such.
    """
    have = found.set_index("drg")
    rows = []
    for code in sorted(grouper.labels):
        if code == grouper.error_code or code in have.index:
            continue
        stem, letter = code[:-1], code[-1]
        donor = next((stem + x for x in _NEIGHBOURS.get(letter, "") if stem + x in have.index), None)
        if donor is None:
            raise ValueError(f"SynDRG catalogue: no reference cases for any split of {stem}")
        d = have.loc[donor]
        rows.append({"drg": code, "mdc": d["mdc"], "partition": d["partition"],
                     "relative_weight": d["relative_weight"], "mean_los": d["mean_los"],
                     "expected_share": 0.0, "reference_cases": 0})
    return pd.DataFrame(rows, columns=found.columns)
