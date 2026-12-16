"""Load and validate the YAML configuration in `config/`.

The configuration is the single place where the fictional hospital is described.
Every cross-reference (procedure keys, lab profiles, drug codes, ICD-10 labels,
cost centres) is checked here, so that a typo fails early with a clear message.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

# --------------------------------------------------------------------------- models


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class LogNormalSpec(_Model):
    median: float = Field(gt=0)
    sigma: float = Field(ge=0)


class AgeSpec(_Model):
    mean: float
    sd: float = Field(ge=0)
    min: float = 0.0
    max: float = 105.0


class IcuSpec(_Model):
    prob: float = Field(ge=0, le=1)
    median_days: float = Field(gt=0)


class ProcedureChoice(_Model):
    key: str
    prob: float = Field(ge=0, le=1)


class ImagingChoice(_Model):
    exam: str
    prob: float = Field(ge=0, le=1)


class TransferSpec(_Model):
    to: str
    prob: float = Field(ge=0, le=1)
    median_days: float = Field(gt=0)


class DrgSpec(_Model):
    mdc: int
    medical: int
    surgical: int | None = None
    split: bool = False


class InpatientGroup(_Model):
    key: str
    icd10: str
    label: str
    dept: str
    annual: float = Field(gt=0)
    emergency: float = Field(ge=0, le=1)
    los: LogNormalSpec
    icu: IcuSpec | None = None
    procedure: ProcedureChoice | None = None
    age: AgeSpec
    female: float = Field(ge=0, le=1)
    mortality: float = Field(ge=0, le=1)
    readmit30: float = Field(ge=0, le=1)
    season: float = Field(ge=-0.5, le=1.0)
    comorb: float = Field(ge=0)
    lab: str
    drugs: list[str]
    imaging: list[ImagingChoice]
    care: float = Field(ge=1, le=4)
    transfer: TransferSpec | None = None
    maternity: bool = False
    drg: DrgSpec


class DaycaseGroup(_Model):
    key: str
    icd10: str
    label: str
    dept: str
    annual: float = Field(gt=0)
    procedure: ProcedureChoice
    age: AgeSpec
    female: float = Field(ge=0, le=1)
    lab: str
    drugs: list[str]
    repeat_patients: float = 1.0
    drg: DrgSpec


class EdOnlyGroup(_Model):
    key: str
    icd10: str
    label: str
    share: float = Field(gt=0)
    minutes: float = Field(gt=0)
    imaging: list[ImagingChoice]
    lab: float = Field(ge=0, le=1)
    age: AgeSpec
    female: float = Field(ge=0, le=1)


class OutpatientClinic(_Model):
    dept: str
    annual: float = Field(gt=0)
    new_share: float = Field(ge=0, le=1)
    minutes: float = Field(gt=0)
    lab: float = Field(ge=0, le=1)
    imaging: list[ImagingChoice]
    reasons: list[str]
    age: AgeSpec
    female: float = Field(ge=0, le=1)


class Procedure(_Model):
    code: str
    label: str
    resource: str
    minutes: float = Field(gt=0)
    turnover: float = Field(ge=0)
    or_class: bool
    set: str | None = None
    implant: dict[str, Any] | None = None
    anaesthesia: str | None = None

    @field_validator("resource")
    @classmethod
    def _resource_known(cls, v: str) -> str:
        allowed = {"OR", "CATH", "ENDO", "DEL", "DCU", "WARD"}
        if v not in allowed:
            raise ValueError(f"unknown procedure resource {v!r}; expected one of {sorted(allowed)}")
        return v


class CostCentre(_Model):
    code: str
    finance_code: str
    name: str
    kind: str
    department: str | None = None
    beds: int | None = None
    bed_class: str | None = None
    inek_group: str | None = None
    area_m2: float = Field(gt=0)


# ----------------------------------------------------------------------- container


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


@dataclass(frozen=True)
class Config:
    """All configuration of one model run."""

    root: Path
    hospital: dict[str, Any]
    casemix: dict[str, Any]
    catalogues: dict[str, Any]
    simulation: dict[str, Any]
    finance: dict[str, Any]
    syndrg: dict[str, Any]
    calibration: dict[str, Any]
    interfaces: dict[str, Any] = field(default_factory=dict)
    platform: dict[str, Any] = field(default_factory=dict)
    costing: dict[str, Any] = field(default_factory=dict)
    decision: dict[str, Any] = field(default_factory=dict)
    _cache: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)

    # ---- typed views -----------------------------------------------------------

    @cached_property
    def cost_centres(self) -> dict[str, CostCentre]:
        return {c["code"]: CostCentre(**c) for c in self.hospital["cost_centres"]}

    @cached_property
    def wards(self) -> dict[str, CostCentre]:
        return {k: v for k, v in self.cost_centres.items() if v.kind == "ward"}

    @cached_property
    def departments(self) -> dict[str, str]:
        return {d["code"]: d["name"] for d in self.hospital["departments"]}

    @cached_property
    def inpatient_groups(self) -> dict[str, InpatientGroup]:
        return {g["key"]: InpatientGroup(**g) for g in self.casemix["inpatient"]}

    @cached_property
    def daycase_groups(self) -> dict[str, DaycaseGroup]:
        return {g["key"]: DaycaseGroup(**g) for g in self.casemix["daycase"]}

    @cached_property
    def ed_only_groups(self) -> dict[str, EdOnlyGroup]:
        return {g["key"]: EdOnlyGroup(**g) for g in self.casemix["ed_only"]}

    @cached_property
    def outpatient_clinics(self) -> dict[str, OutpatientClinic]:
        return {c["dept"]: OutpatientClinic(**c) for c in self.casemix["outpatient"]}

    @cached_property
    def procedures(self) -> dict[str, Procedure]:
        return {k: Procedure(**v) for k, v in self.catalogues["procedures"].items()}

    def wards_of(self, dept: str) -> list[str]:
        return [code for code, w in self.wards.items() if w.department == dept]

    def home_ward(self, dept: str) -> str:
        wards = self.wards_of(dept)
        if not wards:
            raise KeyError(f"department {dept} has no ward")
        return wards[0]

    # ---- validation ------------------------------------------------------------

    def validate(self) -> None:
        """Check every cross-reference. Raises ValueError listing all problems."""
        problems: list[str] = []
        cat = self.catalogues
        labels = cat["diagnosis_labels"]
        lab_profiles = cat["lab_profiles"]
        drug_profiles = cat["drug_profiles"]
        exams = cat["imaging_exams"]
        drugs = cat["drugs"]
        materials = cat["materials"]

        def need(cond: bool, msg: str) -> None:
            if not cond:
                problems.append(msg)

        for g in self.inpatient_groups.values():
            need(g.dept in self.departments, f"{g.key}: unknown department {g.dept}")
            need(g.icd10 in labels, f"{g.key}: ICD-10 {g.icd10} has no label")
            need(g.lab in lab_profiles, f"{g.key}: unknown lab profile {g.lab}")
            for d in g.drugs:
                need(d in drug_profiles, f"{g.key}: unknown drug profile {d}")
            for im in g.imaging:
                need(im.exam in exams, f"{g.key}: unknown imaging exam {im.exam}")
            if g.procedure:
                need(g.procedure.key in self.procedures, f"{g.key}: unknown procedure {g.procedure.key}")
                major = g.procedure.key in self.procedures and self.procedures[g.procedure.key].or_class
                need(major == (g.drg.surgical is not None),
                     f"{g.key}: a surgical DRG base needs a major procedure, and a major procedure needs one")
            else:
                need(g.drg.surgical is None, f"{g.key}: surgical DRG base without a procedure")
            if g.transfer:
                need(g.transfer.to in self.wards, f"{g.key}: unknown transfer ward {g.transfer.to}")
            need(str(g.drg.mdc) in map(str, self.syndrg["mdc"]), f"{g.key}: unknown MDC {g.drg.mdc}")
            need(bool(self.wards_of(g.dept)), f"{g.key}: department {g.dept} has no ward")

        for g in self.daycase_groups.values():
            need(g.dept in self.departments, f"{g.key}: unknown department {g.dept}")
            need(g.icd10 in labels, f"{g.key}: ICD-10 {g.icd10} has no label")
            need(g.lab in lab_profiles, f"{g.key}: unknown lab profile {g.lab}")
            need(g.procedure.key in self.procedures, f"{g.key}: unknown procedure {g.procedure.key}")
            for d in g.drugs:
                need(d in drug_profiles, f"{g.key}: unknown drug profile {d}")

        for g in self.ed_only_groups.values():
            need(g.icd10 in labels, f"{g.key}: ICD-10 {g.icd10} has no label")
            for im in g.imaging:
                need(im.exam in exams, f"{g.key}: unknown imaging exam {im.exam}")

        for c in self.outpatient_clinics.values():
            need(c.dept in self.departments, f"outpatient {c.dept}: unknown department")
            for r in c.reasons:
                need(r in labels, f"outpatient {c.dept}: ICD-10 {r} has no label")
            for im in c.imaging:
                need(im.exam in exams, f"outpatient {c.dept}: unknown imaging exam {im.exam}")

        for sd in cat["secondary_diagnoses"]:
            need(sd["code"] in labels, f"secondary diagnosis {sd['code']} has no label")

        for name, prof in lab_profiles.items():
            for t in prof["first"] + prof["follow"]:
                need(t in cat["lab_tests"], f"lab profile {name}: unknown test {t}")

        # An unquoted comma in a YAML flow mapping splits a value into extra keys; catch it.
        allowed = {"materials": {"label", "category", "price"}, "drugs": {"inn", "dose", "cost", "route"},
                   "lab_tests": {"label", "unit", "normal", "abnormal", "ref", "floor", "cost", "categorical",
                                 "abnormal_share", "repeat_minutes"}}
        for table, keys in allowed.items():
            for code, entry in cat[table].items():
                extra = set(entry) - keys
                need(not extra, f"{table} {code}: unexpected keys {sorted(extra)} (unquoted comma?)")

        for name, prof in drug_profiles.items():
            for entry in prof:
                need(entry["drug"] in drugs, f"drug profile {name}: unknown drug {entry['drug']}")
        for kind, entries in cat["anaesthesia_drugs"].items():
            for entry in entries:
                need(entry["drug"] in drugs, f"anaesthesia {kind}: unknown drug {entry['drug']}")

        for key, p in self.procedures.items():
            if p.set:
                need(p.set in materials, f"procedure {key}: unknown set {p.set}")
            if p.implant:
                need(p.implant["item"] in materials, f"procedure {key}: unknown implant {p.implant['item']}")
            if p.anaesthesia:
                need(p.anaesthesia in cat["anaesthesia_drugs"], f"procedure {key}: unknown anaesthesia {p.anaesthesia}")

        for cls, rates in cat["ward_stock_rates"].items():
            for item in rates:
                need(item in materials, f"ward stock {cls}: unknown item {item}")

        staffing = self.hospital["staffing"]
        groups = set(self.finance["staff_groups"])
        for cc, mix in staffing.items():
            need(cc in self.cost_centres, f"staffing: unknown cost centre {cc}")
            for g in mix:
                need(g in groups, f"staffing {cc}: unknown staff group {g}")
        for dept, split in self.finance["physician_time_split"].items():
            need(dept in self.departments, f"physician split: unknown department {dept}")
            need(abs(sum(split.values()) - 1.0) < 1e-9, f"physician split {dept}: shares do not sum to 1")
            for cc in split:
                need(cc == "wards" or cc in self.cost_centres, f"physician split {dept}: unknown cost centre {cc}")

        reminders = self.simulation["planted"]["appointment_reminders"]
        for c in reminders["clinics"]:
            need(c in self.outpatient_clinics, f"appointment reminders: unknown clinic {c}")
        need(0.0 <= float(reminders["multiplier"]) <= 1.0, "appointment reminders: multiplier outside 0 to 1")

        shares = sum(g.share for g in self.ed_only_groups.values())
        need(abs(shares - 1.0) < 0.02, f"ED-only shares sum to {shares:.3f}, expected 1")

        self._validate_interfaces(need)

        if problems:
            raise ValueError("configuration problems:\n  - " + "\n  - ".join(problems))

    def _validate_interfaces(self, need) -> None:
        itf = self.interfaces
        if not itf:
            return
        apps = set(itf["applications"])
        ids = set()
        for ch in itf["channels"]:
            need(ch["id"] not in ids, f"interface {ch['id']}: duplicate id")
            ids.add(ch["id"])
            sources = ch["source"] if isinstance(ch["source"], list) else [ch["source"]]
            for s in sources:
                need(s in apps, f"interface {ch['id']}: unknown source system {s}")
            for d in ch["destinations"]:
                need(d["system"] in apps, f"interface {ch['id']}: unknown destination {d['system']}")
        for b in itf["batch"]:
            need(b["id"] not in ids, f"interface {b['id']}: duplicate id")
            ids.add(b["id"])
            need(b["period"] in ("day", "month"), f"interface {b['id']}: period must be day or month")
        dest = {(ch["id"], d["system"]) for ch in itf["channels"] for d in ch["destinations"]}
        for inc in itf["incidents"]:
            if inc["kind"] == "destination_down":
                need((inc["channel"], inc["destination"]) in dest,
                     f"incident {inc['id']}: no destination {inc['destination']} on {inc['channel']}")
            else:
                need(inc["kind"] == "engine_maintenance", f"incident {inc['id']}: unknown kind {inc['kind']}")


def find_root(start: Path | str | None = None) -> Path:
    """Find the project root (the folder that holds `config/hospital.yaml`)."""
    here = Path(start or Path.cwd()).resolve()
    for candidate in [here, *here.parents]:
        if (candidate / "config" / "hospital.yaml").exists():
            return candidate
    pkg_root = Path(__file__).resolve().parents[2]
    if (pkg_root / "config" / "hospital.yaml").exists():
        return pkg_root
    raise FileNotFoundError("could not find config/hospital.yaml above the current folder")


def load_config(root: Path | str | None = None) -> Config:
    root = find_root(root)
    cdir = root / "config"
    cfg = Config(
        root=root,
        hospital=_load_yaml(cdir / "hospital.yaml"),
        casemix=_load_yaml(cdir / "casemix.yaml"),
        catalogues=_load_yaml(cdir / "catalogues.yaml"),
        simulation=_load_yaml(cdir / "simulation.yaml"),
        finance=_load_yaml(cdir / "finance.yaml"),
        syndrg=_load_yaml(cdir / "syndrg.yaml"),
        calibration=_load_yaml(cdir / "calibration.yaml"),
        interfaces=_load_yaml(cdir / "interfaces.yaml"),
        platform=_load_yaml(cdir / "platform.yaml"),
        costing=_load_yaml(cdir / "costing.yaml"),
        decision=_load_yaml(cdir / "decision.yaml"),
    )
    cfg.validate()
    return cfg
