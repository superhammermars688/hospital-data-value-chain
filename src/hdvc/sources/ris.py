"""Radiology information system and picture archive (RIS / PACS).

Imaging exams with accession numbers, DICOM-style study instance UIDs (the 2.25.<uuid>
form of DICOM PS3.5, Annex B.2), modality and room, and the time the report was signed.
No images are produced.

Clock: ISO 8601 strings with the UTC offset (e.g. 2025-03-01T10:15:00+01:00).
"""

from __future__ import annotations

import pandas as pd

from ..timeutil import to_offset_string
from .base import Context, sequential_ids

SYSTEM = "ris"


def build(ctx: Context) -> None:
    rng = ctx.rng(SYSTEM)
    vn, mrn, placer = ctx.ids["visit_no"], ctx.ids["mrn"], ctx.ids["placer"]
    im = ctx.t["imaging_exams"]
    im = im[im["exam_id"].isin(placer) & ctx.visible(im["performed_at"])].reset_index(drop=True)
    tz = ctx.tz
    uids = [f"2.25.{int.from_bytes(rng.bytes(16), 'big')}" for _ in range(len(im))]
    reported = ctx.mask_future(im["reported_at"].dt.round("s"))
    out = pd.DataFrame({
        "accession_no": sequential_ids("ACC", len(im), 9, 7_000_001),
        "placer_order_no": im["exam_id"].map(placer), "visit_no": im["encounter_id"].map(vn),
        "mrn": im["encounter_id"].map(mrn), "exam_code": im["exam_code"], "modality": im["modality"],
        "room": im["room"], "priority": im["priority"].map({0: "STAT", 1: "URGENT", 2: "ROUTINE"}),
        "contrast": im["contrast"].map({True: "Y", False: "N"}),
        "study_instance_uid": uids,
        "exam_start": to_offset_string(im["performed_at"].dt.round("s"), tz),
        "exam_end": to_offset_string(im["completed_at"].dt.round("s"), tz),
        "report_signed": to_offset_string(reported, tz).where(reported.notna()),
        "status": reported.notna().map({True: "FINAL", False: "PERFORMED"}),
    })
    ctx.put(SYSTEM, "exams", out)
