"""Clinical detail of each encounter, added after the patient-flow simulation.

The discrete-event simulation fixes when each patient is where. This module adds
what happens to them there: laboratory panels and results, imaging exams (scheduled
on the scanners with opening hours and priorities), medication administrations,
daily nursing acuity, and consumption of materials.
"""

from __future__ import annotations

import heapq
import math
from collections import deque

import numpy as np
import pandas as pd

from ..config import Config
from ..rng import Streams
from ..timeutil import MIN_PER_DAY, Clock
from ..world.calendar import WorkCalendar


def _decimals(mean: float) -> int:
    return 3 if mean < 0.1 else 2 if mean < 2 else 1 if mean < 100 else 0


class Clinical:
    def __init__(self, cfg: Config, clock: Clock, cal: WorkCalendar, streams: Streams) -> None:
        self.cfg = cfg
        self.clock = clock
        self.cal = cal
        self.streams = streams
        self.cat = cfg.catalogues
        self.times = cfg.simulation["times"]

    # ------------------------------------------------------------------ helpers

    @staticmethod
    def _segments(movements: pd.DataFrame) -> dict[str, list[tuple]]:
        seg: dict[str, list[tuple]] = {}
        for r in movements.itertuples(index=False):
            seg.setdefault(r.encounter_id, []).append((r.start_at, r.end_at, r.unit, r.kind))
        for v in seg.values():
            v.sort()
        return seg

    @staticmethod
    def _unit_at(segs: list[tuple], t: float) -> tuple[str, str]:
        for s, e, unit, kind in segs:
            if s <= t < e:
                return unit, kind
        if segs:
            last = segs[-1] if t >= segs[-1][1] else segs[0]
            return last[2], last[3]
        return "UNKNOWN", "unknown"

    # ------------------------------------------------------------------ laboratory

    def labs(self, enc: pd.DataFrame, ed: pd.DataFrame, opd: pd.DataFrame, segs: dict) -> pd.DataFrame:
        rng = self.streams.get("clinical.lab")
        tests = self.cat["lab_tests"]
        profiles = self.cat["lab_profiles"]
        tat = self.times["lab_turnaround_minutes"]
        rows: list[tuple] = []
        n_order = 0

        def panel(enc_id: str, person: str, profile: str, t_order: float, follow: bool, urgent: bool,
                  unit: str, abn_scale: float = 1.0) -> None:
            nonlocal n_order
            prof = profiles[profile]
            codes = prof["follow"] if follow else prof["first"]
            if not codes:
                return
            n_order += 1
            order_id = f"LO{n_order:09d}"
            collected0 = t_order + rng.uniform(5, 40 if not urgent else 15)
            received0 = collected0 + rng.uniform(8, 45 if not urgent else 20)
            p_abn = min(prof["abnormal"] * abn_scale * (0.75 if follow else 1.0), 0.95)
            seen: dict[str, int] = {}
            for code in codes:
                test = tests[code]
                # A code listed twice is a serial test: the k-th draw comes `repeat_minutes`
                # after the one before (0 for a second blood-culture set from another site).
                k = seen.get(code, 0)
                seen[code] = k + 1
                shift = k * float(test.get("repeat_minutes", 0))
                collected, received = collected0 + shift, received0 + shift
                resulted = received + float(rng.lognormal(math.log(tat["urgent" if urgent else "routine"]), 0.35))
                if code == "600-7":
                    # Blood cultures take days; result reported after incubation.
                    resulted = received + float(rng.uniform(1.5, 3.0)) * MIN_PER_DAY
                    abnormal = rng.random() < test["abnormal_share"]
                    rows.append((order_id, enc_id, person, code, t_order, collected, received, resulted,
                                 np.nan, test["categorical"][1 if abnormal else 0], None, "A" if abnormal else "N",
                                 urgent, unit))
                    continue
                abnormal = rng.random() < p_abn
                mean, sd = test["abnormal" if abnormal else "normal"]
                value = max(float(rng.normal(mean, sd)), test["floor"])
                value = round(value, _decimals(test["normal"][0]))
                lo, hi = test["ref"]
                flag = "H" if value > hi else ("L" if value < lo else "N")
                rows.append((order_id, enc_id, person, code, t_order, collected, received, resulted,
                             value, None, test["unit"], flag, urgent, unit))

        ed_by_id = ed.set_index("encounter_id")
        for r in enc.itertuples(index=False):
            if r.disposition == "cancelled":
                continue
            if r.encounter_type == "inpatient":
                prof = self.cfg.inpatient_groups[r.group].lab
            else:
                prof = self.cfg.daycase_groups[r.group].lab
            if prof == "none":
                continue
            s = segs.get(r.encounter_id, [])
            if r.ed_encounter_id is not None and isinstance(r.ed_encounter_id, str):
                e = ed_by_id.loc[r.ed_encounter_id]
                panel(r.ed_encounter_id, r.person_id, prof, e.treatment_start_at + rng.uniform(5, 25), False, True, "ED", 1.2)
            else:
                unit, _ = self._unit_at(s, r.admit_at + 1)
                panel(r.encounter_id, r.person_id, prof, r.admit_at + rng.uniform(15, 90), False, False, unit)
            interval = profiles[prof]["interval"]
            if r.encounter_type != "inpatient":
                continue
            d0 = math.floor(r.admit_at / MIN_PER_DAY)
            d1 = math.floor(r.discharge_at / MIN_PER_DAY)
            for d in range(d0 + 1, d1 + 1):
                t = d * MIN_PER_DAY + 6 * 60 + rng.uniform(0, 90)
                if t >= r.discharge_at:
                    break
                unit, kind = self._unit_at(s, t)
                if kind == "icu" or (interval and (d - d0) % interval == 0):
                    panel(r.encounter_id, r.person_id, prof, t, True, kind == "icu", unit)

        for r in ed.itertuples(index=False):
            if r.admitted_encounter_id is not None and isinstance(r.admitted_encounter_id, str):
                continue
            if r.disposition != "discharged":
                continue
            g = self.cfg.ed_only_groups[r.group]
            if rng.random() < g.lab:
                panel(r.encounter_id, r.person_id, "ed", r.treatment_start_at + rng.uniform(5, 30), False, True, "ED")

        clinic_lab = {d: c.lab for d, c in self.cfg.outpatient_clinics.items()}
        for r in opd.itertuples(index=False):
            if r.status != "attended":
                continue
            if r.visit_type == "pre-assessment" or rng.random() < clinic_lab[r.department]:
                prof = "preop" if r.visit_type == "pre-assessment" else "outpatient"
                panel(r.encounter_id, r.person_id, prof, r.end_at - rng.uniform(0, 5), False, False, "OPC")

        cols = ["order_id", "encounter_id", "person_id", "loinc", "ordered_at", "collected_at", "received_at",
                "resulted_at", "value_numeric", "value_text", "unit", "flag", "urgent", "ordering_unit"]
        return pd.DataFrame(rows, columns=cols)

    # ------------------------------------------------------------------ imaging

    def imaging(self, enc: pd.DataFrame, ed: pd.DataFrame, opd: pd.DataFrame, segs: dict) -> pd.DataFrame:
        rng = self.streams.get("clinical.imaging")
        exams = self.cat["imaging_exams"]
        req: list[dict] = []

        def add(enc_id: str, person: str, exam: str, ready: float, prio: int, setting: str, unit: str) -> None:
            req.append({"encounter_id": enc_id, "person_id": person, "exam_code": exam,
                        "modality": exams[exam]["modality"], "ordered_at": ready, "priority": prio,
                        "setting": setting, "ordering_unit": unit})

        ed_by_id = ed.set_index("encounter_id")
        for r in enc[enc["encounter_type"] == "inpatient"].itertuples(index=False):
            g = self.cfg.inpatient_groups[r.group]
            s = segs.get(r.encounter_id, [])
            first = True
            for im in g.imaging:
                if rng.random() >= im.prob:
                    continue
                if first and isinstance(r.ed_encounter_id, str):
                    e = ed_by_id.loc[r.ed_encounter_id]
                    add(r.ed_encounter_id, r.person_id, im.exam, e.treatment_start_at + rng.uniform(10, 50), 0, "ed", "ED")
                else:
                    span = max(min(48 * 60, r.discharge_at - r.admit_at - 60), 30)
                    t = r.admit_at + rng.uniform(30, span)
                    unit, kind = self._unit_at(s, t)
                    add(r.encounter_id, r.person_id, im.exam, t, 0 if kind == "icu" else 1, "inpatient", unit)
                first = False
        for r in ed.itertuples(index=False):
            if isinstance(r.admitted_encounter_id, str) or r.disposition != "discharged":
                continue
            for im in self.cfg.ed_only_groups[r.group].imaging:
                if rng.random() < im.prob:
                    add(r.encounter_id, r.person_id, im.exam, r.treatment_start_at + rng.uniform(10, 40), 0, "ed", "ED")
        for r in opd.itertuples(index=False):
            if r.status != "attended":
                continue
            for im in self.cfg.outpatient_clinics[r.department].imaging:
                if rng.random() < im.prob:
                    mod = exams[im.exam]["modality"]
                    t = r.end_at + (rng.uniform(1, 21) * MIN_PER_DAY if mod in ("CT", "MR") else rng.uniform(5, 30))
                    add(r.encounter_id, r.person_id, im.exam, t, 2, "outpatient", "OPC")

        df = pd.DataFrame(req)
        df["duration"] = [float(rng.lognormal(math.log(exams[e]["minutes"]), 0.25)) for e in df["exam_code"]]
        df["contrast"] = [rng.random() < exams[e]["contrast"] for e in df["exam_code"]]
        df["performed_at"] = np.nan
        df["room"] = None
        machines = self.cfg.hospital["resources"]["imaging"]
        for mod, k in machines.items():
            idx = np.flatnonzero(df["modality"].to_numpy() == mod)
            if len(idx) == 0:
                continue
            start, rooms = self._schedule(mod, k, df["ordered_at"].to_numpy()[idx], df["priority"].to_numpy()[idx],
                                          df["duration"].to_numpy()[idx])
            df.loc[df.index[idx], "performed_at"] = start
            df.loc[df.index[idx], "room"] = [f"{mod}-{n:02d}" for n in rooms]
        rep = self.times["imaging_report_minutes"]
        df["completed_at"] = df["performed_at"] + df["duration"]
        df["reported_at"] = df["completed_at"] + [float(rng.lognormal(math.log(rep[s]), 0.5)) for s in df["setting"]]
        hours = self.times["report_signing_hours"]
        for setting, (h0, h1) in hours.items():
            m = (df["setting"] == setting).to_numpy()
            if not m.any():
                continue
            ts = pd.Series(self.clock.to_ts(df.loc[m, "reported_at"].to_numpy()), index=df.index[m])
            ts = self.cal.into_hours(ts, rng, h0, h1, working_days_only=(setting == "outpatient"),
                                     spread_minutes=(h1 - h0) * 60 / 2)
            df.loc[m, "reported_at"] = ((ts - self.clock.start) / pd.Timedelta(minutes=1)).to_numpy()
        df = df.sort_values(["ordered_at", "encounter_id", "exam_code"], kind="stable").reset_index(drop=True)
        df.insert(0, "exam_id", [f"IMG{i + 1:08d}" for i in range(len(df))])
        return df

    def _open(self, mod: str, prio: int, t: float) -> bool:
        if prio == 0:
            return True
        m = t % MIN_PER_DAY
        if prio == 1:
            return mod in ("CT", "DX") or 450 <= m < 1200
        day = self.clock.start + pd.Timedelta(days=int(t // MIN_PER_DAY))
        return self.cal.is_working_day(day) and 450 <= m < 1080

    def _next_open(self, mod: str, prio: int, t: float) -> float:
        step = 15.0
        x = math.ceil(t / step) * step
        while not self._open(mod, prio, x):
            x += step
        return x

    def _schedule(self, mod: str, k: int, ready: np.ndarray, prio: np.ndarray, dur: np.ndarray):
        """Non-preemptive priority scheduling on k machines with opening hours per priority class."""
        n = len(ready)
        order = np.argsort(ready, kind="stable")
        start = np.full(n, np.nan)
        room = np.zeros(n, dtype=int)
        queues = {0: deque(), 1: deque(), 2: deque()}
        free = [(float(ready.min()), m + 1) for m in range(k)]
        heapq.heapify(free)
        i = 0
        while i < n or any(queues.values()):
            t, m = free[0]
            while i < n and ready[order[i]] <= t:
                j = order[i]
                queues[int(prio[j])].append(j)
                i += 1
            chosen = None
            for p in (0, 1, 2):
                if queues[p] and self._open(mod, p, t):
                    chosen = queues[p].popleft()
                    break
            if chosen is None:
                cands = [ready[order[i]]] if i < n else []
                cands += [self._next_open(mod, p, t) for p in (1, 2) if queues[p]]
                heapq.heapreplace(free, (max(min(cands), t + 1e-6), m))
                continue
            heapq.heappop(free)
            start[chosen] = t
            room[chosen] = m
            heapq.heappush(free, (t + dur[chosen], m))
        return start, room

    # ------------------------------------------------------------------ medication

    def medication(self, enc: pd.DataFrame, procedures: pd.DataFrame, segs: dict) -> pd.DataFrame:
        rng = self.streams.get("clinical.medication")
        profiles = self.cat["drug_profiles"]
        rows: list[tuple] = []
        for r in enc.itertuples(index=False):
            if r.disposition == "cancelled":
                continue
            if r.encounter_type == "inpatient":
                drug_profiles = self.cfg.inpatient_groups[r.group].drugs
            else:
                drug_profiles = self.cfg.daycase_groups[r.group].drugs
            s = segs.get(r.encounter_id, [])
            d0 = math.floor(r.admit_at / MIN_PER_DAY)
            d1 = math.floor(r.discharge_at / MIN_PER_DAY)
            n_days = d1 - d0 + 1
            late = (r.admit_at % MIN_PER_DAY) > 18 * 60
            for name in drug_profiles:
                for entry in profiles[name]:
                    if rng.random() >= entry["prob"]:
                        continue
                    days = entry["days"]
                    if days == "once":
                        span = [0]
                    elif days == "stay":
                        span = range(n_days)
                    else:
                        span = range(min(int(days), n_days))
                    for k in span:
                        doses = entry.get("qty", entry["per_day"]) if days == "once" else entry["per_day"]
                        if k == 0 and late and days != "once":
                            doses = max(1, math.ceil(doses / 2))
                        t = max((d0 + k) * MIN_PER_DAY + 12 * 60, r.admit_at + 1) if k else r.admit_at + 30
                        t = min(t, r.discharge_at - 1) if r.discharge_at > r.admit_at + 2 else r.admit_at
                        unit, _ = self._unit_at(s, t)
                        rows.append((r.encounter_id, r.person_id, d0 + k, entry["drug"], float(doses), unit, "ward"))
        an = self.cat["anaesthesia_drugs"]
        for p in procedures.itertuples(index=False):
            if not isinstance(p.anaesthesia, str):
                continue
            hours = max((p.out_room_at - p.in_room_at) / 60, 0.5)
            for entry in an[p.anaesthesia]:
                qty = entry.get("qty", 0) or math.ceil(entry.get("qty_per_hour", 0) * hours)
                rows.append((p.encounter_id, p.person_id, math.floor(p.in_room_at / MIN_PER_DAY), entry["drug"],
                             float(qty), "ANA", "anaesthesia"))
        df = pd.DataFrame(rows, columns=["encounter_id", "person_id", "day", "drug_code", "doses", "unit", "context"])
        df = df.groupby(["encounter_id", "person_id", "day", "drug_code", "unit", "context"], as_index=False,
                        sort=True)["doses"].sum()
        df["date"] = self.clock.start + pd.to_timedelta(df["day"], unit="D")
        return df

    # ------------------------------------------------------------------ nursing

    def nursing(self, enc: pd.DataFrame, movements: pd.DataFrame, procedures: pd.DataFrame) -> pd.DataFrame:
        rng = self.streams.get("clinical.nursing")
        minutes = {int(k): v for k, v in self.cfg.simulation["nursing_minutes_per_day"].items()}
        care = enc.set_index("encounter_id")["care_mean"].to_dict()
        surgery_days = set(zip(procedures["encounter_id"], (procedures["end_at"] // MIN_PER_DAY).astype(int), strict=True))
        rows = []
        for m in movements.itertuples(index=False):
            if m.kind not in ("ward", "icu"):
                continue
            d0 = math.floor(m.start_at / MIN_PER_DAY)
            d1 = math.floor((m.end_at - 1e-6) / MIN_PER_DAY)
            for d in range(d0, d1 + 1):
                lo = max(m.start_at, d * MIN_PER_DAY)
                hi = min(m.end_at, (d + 1) * MIN_PER_DAY)
                frac = (hi - lo) / MIN_PER_DAY
                if frac <= 0:
                    continue
                if m.kind == "icu":
                    score = int(np.clip(round(rng.normal(28, 7)), 8, 60))
                    rows.append((m.encounter_id, d, m.unit, None, score, round(720 * max(frac, 0.25), 1)))
                    continue
                base = care.get(m.encounter_id, 2.0)
                if d == d0:
                    base += 0.3
                if (m.encounter_id, d) in surgery_days or (m.encounter_id, d - 1) in surgery_days:
                    base += 0.5
                level = int(np.clip(round(base + rng.normal(0, 0.6)), 1, 4))
                rows.append((m.encounter_id, d, m.unit, level, None, round(minutes[level] * max(frac, 0.5), 1)))
        df = pd.DataFrame(rows, columns=["encounter_id", "day", "unit", "care_level", "icu_score", "care_minutes"])
        df = df.groupby(["encounter_id", "day", "unit"], as_index=False, sort=True).agg(
            care_level=("care_level", "max"), icu_score=("icu_score", "max"), care_minutes=("care_minutes", "sum"))
        df["date"] = self.clock.start + pd.to_timedelta(df["day"], unit="D")
        return df

    # ------------------------------------------------------------------ census and materials

    def census(self, movements: pd.DataFrame) -> pd.DataFrame:
        """Occupied bed-days per unit and day (time-weighted), for wards, ICU and day care."""
        rows = []
        for m in movements.itertuples(index=False):
            if m.kind not in ("ward", "icu", "daycare"):
                continue
            d0 = math.floor(m.start_at / MIN_PER_DAY)
            d1 = math.floor((m.end_at - 1e-6) / MIN_PER_DAY)
            for d in range(d0, d1 + 1):
                lo = max(m.start_at, d * MIN_PER_DAY)
                hi = min(m.end_at, (d + 1) * MIN_PER_DAY)
                if hi > lo:
                    midnight = 1 if lo <= (d + 1) * MIN_PER_DAY - 1e-6 < hi or hi >= (d + 1) * MIN_PER_DAY else 0
                    rows.append((m.unit, d, (hi - lo) / MIN_PER_DAY, midnight))
        df = pd.DataFrame(rows, columns=["unit", "day", "bed_days", "midnight"])
        df = df.groupby(["unit", "day"], as_index=False, sort=True).agg(bed_days=("bed_days", "sum"),
                                                                       midnight_census=("midnight", "sum"))
        df["date"] = self.clock.start + pd.to_timedelta(df["day"], unit="D")
        return df

    def ward_drugs(self, census: pd.DataFrame, ed: pd.DataFrame, enc: pd.DataFrame) -> pd.DataFrame:
        """Ward-stock medicines issued by value (drug D050) per bed-day, ED visit and day case."""
        rng = self.streams.get("clinical.ward_drugs")
        wsd = self.cat["ward_stock_drugs"]
        shape = 15.0
        rows = []
        for r in census.itertuples(index=False):
            if r.unit == "DCU":
                continue
            cls = "icu" if r.unit not in self.cfg.wards else self.cfg.wards[r.unit].bed_class
            mu = wsd["per_bed_day"][cls] * r.bed_days
            rows.append((r.unit, r.day, "D050", round(float(rng.gamma(shape, mu / shape)), 2)))
        dc = enc[(enc["encounter_type"] == "daycase") & (enc["disposition"] != "cancelled")]
        for unit, times in (("ED", ed["arrival_at"]), ("DCU", dc["admit_at"])):
            counts = (times // MIN_PER_DAY).astype(int).value_counts().sort_index()
            for d, n in counts.items():
                mu = wsd["per_visit"][unit] * n
                rows.append((unit, int(d), "D050", round(float(rng.gamma(shape, mu / shape)), 2)))
        df = pd.DataFrame(rows, columns=["cost_centre", "day", "drug_code", "quantity"])
        df["date"] = self.clock.start + pd.to_timedelta(df["day"], unit="D")
        return df

    def materials(self, census: pd.DataFrame, procedures: pd.DataFrame, imaging: pd.DataFrame,
                  ed: pd.DataFrame, enc: pd.DataFrame, opd: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
        """Returns (material use per cost centre, day and item; implant register)."""
        rng = self.streams.get("clinical.materials")
        cat = self.cat
        rates = cat["ward_stock_rates"]
        shape = 20.0  # gamma noise around the expected daily use (coefficient of variation ~0.22)
        rows: list[tuple] = []
        for r in census.itertuples(index=False):
            if r.unit == "DCU":
                continue
            cls = "icu" if r.unit not in self.cfg.wards else self.cfg.wards[r.unit].bed_class
            for item, rate in rates[cls].items():
                mu = rate * r.bed_days
                if mu <= 0:
                    continue
                qty = float(rng.gamma(shape, mu / shape))
                rows.append((r.unit, r.day, item, qty, "ward_stock", None, None))

        def per_visit(unit: str, days: np.ndarray) -> None:
            counts = pd.Series(days).value_counts().sort_index()
            for item, rate in cat["service_stock_rates"][unit].items():
                for d, n in counts.items():
                    mu = rate * n
                    rows.append((unit, int(d), item, float(rng.gamma(shape, mu / shape)), "service_stock", None, None))

        per_visit("ED", (ed["arrival_at"] // MIN_PER_DAY).astype(int).to_numpy())
        dc = enc[(enc["encounter_type"] == "daycase") & (enc["disposition"] != "cancelled")]
        per_visit("DCU", (dc["admit_at"] // MIN_PER_DAY).astype(int).to_numpy())
        att = opd[opd["status"] == "attended"]
        per_visit("OPC", (att["start_at"] // MIN_PER_DAY).astype(int).to_numpy())

        implants = []
        materials = cat["materials"]
        n_impl = 0
        for p in procedures.itertuples(index=False):
            proc = self.cfg.procedures[p.procedure_key]
            cc = {"OR": "OR", "CATH": "CATH", "ENDO": "ENDO", "DEL": "DEL", "DCU": "DCU", "WARD": None}[proc.resource]
            day = int(p.start_at // MIN_PER_DAY)
            if proc.set and cc:
                rows.append((cc, day, proc.set, 1.0, "procedure_set", p.encounter_id, p.procedure_id))
            if proc.implant and cc:
                qty = 1 + int(rng.poisson(max(proc.implant["qty_mean"] - 1.0, 0.0)))
                item = proc.implant["item"]
                rows.append((cc, day, item, float(qty), "implant", p.encounter_id, p.procedure_id))
                for _ in range(qty):
                    n_impl += 1
                    implants.append({"implant_id": f"IMP{n_impl:07d}", "procedure_id": p.procedure_id,
                                     "encounter_id": p.encounter_id, "item_code": item,
                                     "lot": f"L{int(rng.integers(10000, 99999))}", "implanted_at": p.start_at + 10,
                                     "label": materials[item]["label"]})
        img_days = (imaging["performed_at"] // MIN_PER_DAY).astype(int)
        for d, n in img_days.value_counts().sort_index().items():
            rows.append(("RAD", int(d), "M2702", float(n), "imaging", None, None))
        con = imaging[imaging["contrast"]]
        for d, n in (con["performed_at"] // MIN_PER_DAY).astype(int).value_counts().sort_index().items():
            rows.append(("RAD", int(d), "M2701", float(n), "imaging", None, None))

        df = pd.DataFrame(rows, columns=["cost_centre", "day", "item_code", "quantity", "use_type",
                                         "encounter_id", "procedure_id"])
        df["quantity"] = df["quantity"].round(3)
        df["date"] = self.clock.start + pd.to_timedelta(df["day"], unit="D")
        df["unit_price"] = df["item_code"].map(lambda c: materials[c]["price"])
        return df, pd.DataFrame(implants)
