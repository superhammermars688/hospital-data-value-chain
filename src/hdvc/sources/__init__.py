"""Layer L2: thirteen source-system emulators (the mini-HIS)."""

from __future__ import annotations

import pandas as pd

from ..config import Config
from ..rng import Streams
from ..simulation.run import Truth
from ..timeutil import wall_clock
from . import (
    coding,
    cpoe,
    epr,
    erp,
    facilities,
    hr,
    lis,
    materials,
    nursing,
    pas,
    pharmacy,
    ris,
    theatre,
)
from .base import Context, DefectLog

# Order matters: identifiers flow from PAS to the clinical systems, and coding reads
# what the other systems recorded.
SYSTEMS = [
    ("pas", pas, "Patient administration (PAS/ADT)"),
    ("epr", epr, "Electronic patient record (EPR)"),
    ("cpoe", cpoe, "Order entry (CPOE)"),
    ("lis", lis, "Laboratory information system (LIS)"),
    ("ris", ris, "Radiology information system and PACS (RIS/PACS)"),
    ("pharmacy", pharmacy, "Pharmacy"),
    ("theatre", theatre, "Operating theatre and interventional suites"),
    ("nursing", nursing, "Nursing documentation"),
    ("materials", materials, "Materials management (SPD)"),
    ("coding", coding, "Clinical coding and billing"),
    ("hr", hr, "Human resources, payroll and rostering"),
    ("erp", erp, "Finance ledger (ERP)"),
    ("facilities", facilities, "Facilities and energy"),
]


def _wall_clock(tables: dict[str, pd.DataFrame], tz: str) -> None:
    """Local time columns (naive datetimes not named *_utc) read as the system's clock shows them."""
    for df in tables.values():
        for col in df.columns:
            s = df[col]
            if pd.api.types.is_datetime64_dtype(s) and not col.endswith("_utc"):
                df[col] = wall_clock(s, tz)


def run_all(cfg: Config, truth: Truth, log=print) -> tuple[dict[str, dict[str, pd.DataFrame]], pd.DataFrame]:
    ctx = Context(cfg=cfg, truth=truth, streams=Streams(cfg.simulation["seed"]), defects=DefectLog(),
                  extract_at=truth.clock.extract_at, tz=truth.clock.timezone, rates=cfg.simulation["defects"])
    for name, module, label in SYSTEMS:
        module.build(ctx)
        _wall_clock(ctx.out[name], ctx.tz)
        n = sum(len(df) for df in ctx.out[name].values())
        log(f"  {label}: {len(ctx.out[name])} tables, {n:,} records")
    return ctx.out, ctx.defects.frame()
