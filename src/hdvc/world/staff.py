"""Synthetic staff register.

Employees are generated from the FTE plan in `hospital.yaml`. They have an employee
number, a staff group, a home cost centre, a contracted FTE and an annual employer
cost; no names. Department physicians are employed by the department and booked by
payroll to the department's first ward, while rostering records where they actually
work (wards, clinics, theatres). Costing must later move that cost, as in practice.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import Config

FTE_CHOICES = {
    "physician": ([1.0, 0.8, 0.5], [0.75, 0.15, 0.10]),
    "nursing": ([1.0, 0.8, 0.75, 0.5], [0.45, 0.25, 0.10, 0.20]),
    "default": ([1.0, 0.8, 0.5], [0.60, 0.20, 0.20]),
}
PREFIX = {"physician": "MD", "nursing": "RN", "functional": "FS", "admin": "AD", "service": "SV"}


def _draw_fte(rng: np.random.Generator, group: str, target: float) -> list[float]:
    values, probs = FTE_CHOICES.get(group, FTE_CHOICES["default"])
    out: list[float] = []
    total = 0.0
    while total < target - 1e-9:
        f = float(rng.choice(values, p=probs))
        if total + f > target:
            f = round(target - total, 2)
        if f <= 0:
            break
        out.append(f)
        total += f
    return out


def build_staff(cfg: Config, rng: np.random.Generator) -> pd.DataFrame:
    fin = cfg.finance
    sd = float(fin["salary_dispersion_sd"])
    plans: list[tuple[str, str, str | None, float]] = []  # (group, home_cc, dept, fte)
    for cc, mix in cfg.hospital["staffing"].items():
        for group, fte in mix.items():
            if fte > 0:
                plans.append((group, cc, None, float(fte)))
    for dept, fte in cfg.hospital["department_physicians"].items():
        plans.append(("physician", cfg.home_ward(dept), dept, float(fte)))

    rows = []
    n = 0
    for group, cc, dept, target in plans:
        unit = dept or cc
        for k, fte in enumerate(_draw_fte(rng, group, target), start=1):
            n += 1
            cost = fin["staff_groups"][group]["annual_cost"] * fte * float(np.exp(rng.normal(0.0, sd) - sd**2 / 2))
            rows.append({
                "employee_id": f"EMP{100000 + n * 7:06d}",
                "role_code": f"{PREFIX[group]}-{unit}-{k:03d}",
                "staff_group": group,
                "home_cost_centre": cc,
                "department": dept,
                "fte": round(fte, 2),
                "annual_employer_cost": round(cost, 2),
            })
    return pd.DataFrame(rows)
