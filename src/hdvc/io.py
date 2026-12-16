"""Paths and table output.

Every Parquet file written by the model carries the synthetic-data notice in its
schema metadata, so the label travels with the file.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from . import SYNTHETIC_NOTICE, __version__


@dataclass(frozen=True)
class RunPaths:
    root: Path
    scale: str

    @property
    def base(self) -> Path:
        return self.root / "data" / self.scale

    @property
    def truth(self) -> Path:
        return self.base / "truth"

    @property
    def sources(self) -> Path:
        return self.base / "sources"

    @property
    def reports(self) -> Path:
        return self.base / "reports"

    @property
    def integration(self) -> Path:
        return self.base / "integration"

    @property
    def platform(self) -> Path:
        return self.base / "platform"

    def source(self, system: str) -> Path:
        return self.sources / system


def write_table(df: pd.DataFrame, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pandas(df, preserve_index=False)
    meta = dict(table.schema.metadata or {})
    meta[b"hdvc.notice"] = SYNTHETIC_NOTICE.encode()
    meta[b"hdvc.version"] = __version__.encode()
    table = table.replace_schema_metadata(meta)
    pq.write_table(table, path, compression="zstd")
    return path


def read_table(path: Path) -> pd.DataFrame:
    return pq.read_table(path).to_pandas()


def write_json(obj: Any, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"notice": SYNTHETIC_NOTICE, "version": __version__, **obj}
    path.write_text(json.dumps(payload, indent=2, default=str, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def write_tables(tables: dict[str, pd.DataFrame], folder: Path) -> list[Path]:
    return [write_table(df, folder / f"{name}.parquet") for name, df in tables.items()]


def read_tables(folder: Path) -> dict[str, pd.DataFrame]:
    return {p.stem: read_table(p) for p in sorted(folder.glob("*.parquet")) if not p.name.startswith("._")}
