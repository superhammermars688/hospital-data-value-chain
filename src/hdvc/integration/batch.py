"""Batch file transfers (SFTP) from source systems to the data platform.

Not every system sends messages: nursing, theatre, materials, coding, HR, finance and
facilities deliver scheduled extracts, as many hospitals still run them. Each extract
is one CSV file per period, written by the source at a fixed time and picked up by the
engine, which polls the inbound folder every few minutes and moves the file to the
platform's landing zone (`integration/landing/<interface>/`). The transfer log records
what each file contained (rows, bytes, SHA-256), so the platform can check that it
loaded the file completely.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import Config
from ..rng import Streams
from ..timeutil import to_utc

POLL_MINUTES = 5
BANDWIDTH_BYTES_S = 20e6


def _schedule(key: pd.Series, b: dict) -> pd.Series:
    """Local time at which the file for each period is written."""
    hh, mm = (int(x) for x in b["send_at"].split(":"))
    at = pd.Timedelta(hours=hh, minutes=mm)
    if b["period"] == "day":
        # An evening run sends the same day; a night run sends the day before.
        return key + at if hh >= 12 else key + pd.Timedelta(days=1) + at
    return key + pd.offsets.MonthBegin(1) + pd.Timedelta(days=int(b.get("lag_days", 0))) + at


def batch_transfers(cfg: Config, src: dict, tz: str, streams: Streams, extract_utc: pd.Timestamp,
                    windows: list[dict], landing: Path | None = None) -> pd.DataFrame:
    rows = []
    for b in cfg.interfaces["batch"]:
        df = src[b["source"]][b["table"]]
        col = df[b["date_column"]]
        if b["period"] == "day":
            key = pd.to_datetime(col).dt.normalize()
            freq, fmt = "D", "%Y%m%d"
        else:
            key = pd.to_datetime(col.astype(str).str.slice(0, 7) + "-01")
            freq, fmt = "MS", "%Y%m"
        ok = key.notna()
        groups = dict(iter(df[ok].groupby(key[ok], sort=True)))
        # A period without records still gets a file (header only), so that the receiver
        # can tell "nothing happened" from "file missing".
        for period in pd.date_range(min(groups), max(groups), freq=freq):
            g = groups.get(period, df.head(0))
            content = g.to_csv(index=False, lineterminator="\n").encode("utf-8")
            rows.append({"interface_id": b["id"], "source": b["source"], "table": b["table"],
                         "file_name": f"{b['source']}_{b['table']}_{period.strftime(fmt)}.csv", "period": b["period"],
                         "period_start": period, "records": len(g), "size_bytes": len(content),
                         "sha256": hashlib.sha256(content).hexdigest(),
                         "written_local": _schedule(pd.Series([period]), b).iloc[0], "content": content})
    out = pd.DataFrame(rows)
    written = to_utc(out["written_local"], tz)
    rng = streams.get("integration.batch")
    transfer = pd.to_timedelta(out["size_bytes"] / BANDWIDTH_BYTES_S + rng.uniform(1, 5, len(out)), unit="s")
    arrived = written + transfer
    # The engine polls the inbound folder every few minutes: a file waits for the next poll.
    wait = pd.Series(pd.to_timedelta(rng.uniform(0, POLL_MINUTES * 60, len(out)), unit="s"), index=out.index)
    picked = (arrived + wait).dt.round("s")
    for w in windows:
        if w["kind"] == "engine_maintenance":
            down = (picked >= w["start_utc"]) & (picked < w["end_utc"])
            picked[down] = (pd.Timestamp(w["end_utc"]) + wait[down]).dt.round("s")
    out["written_utc"] = written
    out["picked_up_utc"] = picked
    out["delay_s"] = ((picked - written) / pd.Timedelta(seconds=1)).round(1)
    out = out[out["written_utc"] <= extract_utc].copy()
    out["status"] = np.where(out["picked_up_utc"] <= extract_utc, "delivered", "in_transfer")
    if landing is not None:
        for r in out[out["status"] == "delivered"].itertuples(index=False):
            target = landing / r.interface_id / r.file_name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(r.content)
    return out.drop(columns=["written_local", "content"]).reset_index(drop=True)
