"""Discrete-event simulation of patient journeys (layer L1).

Patients compete for scarce resources: ED cubicles, ward beds, ICU beds, operating
rooms, the cardiac catheter laboratory, endoscopy rooms, delivery rooms and day-care
places. The simulation records what really happened (the "truth"): every stay,
movement and procedure with exact times. Source systems (layer L2) later report this
truth imperfectly.

Design follows standard practice in hospital discrete-event simulation (Law, 2015;
Günal and Pidd, 2010): process interaction with SimPy, priority queues for urgent
work, and bed blocking when a downstream unit is full.
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import simpy

from ..config import Config
from ..rng import Streams, lognormal_from_median
from ..timeutil import MIN_PER_DAY, Clock
from ..world.calendar import WorkCalendar
from ..world.casemodel import CaseModel, CasePlan
from ..world.population import PersonRegistry, sample_age
from .arrivals import Arrival

INF = float("inf")
PRIO_EMERGENCY, PRIO_ELECTIVE, PRIO_DAYCASE, PRIO_BLOCK = 0, 1, 2, -1


def _hhmm(s: str) -> float:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


class Unit:
    """A SimPy resource plus named slots (beds, rooms) so records can say which one."""

    def __init__(self, env: simpy.Environment, code: str, capacity: int, priority: bool = False) -> None:
        self.code = code
        self.capacity = capacity
        self.res = simpy.PriorityResource(env, capacity) if priority else simpy.Resource(env, capacity)
        self._free = list(range(1, capacity + 1))
        heapq.heapify(self._free)

    def take(self, highest: bool = False) -> str:
        if highest:
            n = max(self._free)
            self._free.remove(n)
            heapq.heapify(self._free)
        else:
            n = heapq.heappop(self._free)
        return f"{self.code}-{n:02d}"

    def give(self, slot: str) -> None:
        heapq.heappush(self._free, int(slot.rsplit("-", 1)[1]))

    @property
    def available(self) -> int:
        return self.res.capacity - self.res.count - len(self.res.queue)


@dataclass
class Stay:
    enc: str
    person: str
    plan: CasePlan
    admit_at: float = INF
    death_at: float = INF
    discharge_at: float = INF
    disposition: str = "home"
    home_ward: str = ""
    cancellations: int = 0
    converted: bool = False
    readmission_of: str | None = None
    referral_at: float = float("nan")
    ed_enc: str | None = None
    unit: Unit | None = None
    slot: str | None = None
    req: object | None = None
    seg_start: float = 0.0
    seg_kind: str = ""
    outlier: bool = False
    procedures: list[str] = field(default_factory=list)
    last_out: float = -INF
    last_major: bool = False

    @property
    def dead(self) -> bool:
        return self.disposition == "died"


class Recorder:
    def __init__(self) -> None:
        self.encounters: list[dict] = []
        self.ed: list[dict] = []
        self.movements: list[tuple] = []
        self.procedures: list[dict] = []
        self.cancellations: list[tuple] = []
        self.diagnoses: list[tuple] = []
        self._n_enc = 0
        self._n_proc = 0

    def enc_id(self) -> str:
        self._n_enc += 1
        return f"ENC{self._n_enc:08d}"

    def proc_id(self) -> str:
        self._n_proc += 1
        return f"PRC{self._n_proc:08d}"


class HospitalSim:
    def __init__(self, cfg: Config, clock: Clock, calendar: WorkCalendar, streams: Streams,
                 case_model: CaseModel, registry: PersonRegistry) -> None:
        self.cfg = cfg
        self.clock = clock
        self.cal = calendar
        self.cm = case_model
        self.reg = registry
        self.env = simpy.Environment()
        self.rec = Recorder()
        self.rng = streams.get("sim.engine")
        self.rng_readmit = streams.get("sim.readmission")
        self.rng_ed = streams.get("sim.ed")

        h = cfg.hospital
        res = h["resources"]
        env = self.env
        self.ed = Unit(env, "ED", res["ed_cubicles"], priority=True)
        self.wards = {c: Unit(env, c, w.beds) for c, w in cfg.wards.items()}
        icu = next(c for c in cfg.cost_centres.values() if c.kind == "icu")
        self.icu = Unit(env, icu.code, icu.beds)
        self.or_ = Unit(env, "OR", res["or_rooms"], priority=True)
        self.cath = Unit(env, "CATH", res["cath_labs"], priority=True)
        self.endo = Unit(env, "ENDO", res["endoscopy_rooms"], priority=True)
        self.dele = Unit(env, "DEL", res["delivery_rooms"], priority=True)
        self.dcu = Unit(env, "DCU", res["day_care_places"])
        self.proc_units = {"OR": self.or_, "CATH": self.cath, "ENDO": self.endo, "DEL": self.dele}
        self.or_block = res["or_rooms"] - res["or_emergency_rooms_24h"]
        self.session = (_hhmm(res["or_session"]["start"]), _hhmm(res["or_session"]["end"]))

        sim = cfg.simulation
        self.p = sim["process"]
        self.t = sim["times"]
        self.ed_cfg = sim["ed"]
        self.latest_elective = _hhmm(self.p["or_latest_elective_start"])
        self.conversion_after = _hhmm(self.p["daycase_conversion_after"])
        dh = self.t["discharge_hour_weights"]
        self.dis_hours = np.array([int(k) for k in dh])
        self.dis_w = np.array(list(dh.values()), dtype=float)
        self.dis_w /= self.dis_w.sum()
        self.weekend_keep = {5: 0.75, 6: 0.55}

        # Triage levels: admitted patients are sicker; ED-only levels are solved so the
        # overall mix matches the configured shares.
        overall = np.array(self.ed_cfg["triage_shares"], dtype=float)
        adm = np.array(self.p["admitted_triage_shares"], dtype=float)
        n_adm = sum(g.annual * g.emergency for g in cfg.inpatient_groups.values() if not g.maternity)
        n_ed = float(sim["arrivals"]["ed_only_visits_per_year"])
        a = n_adm / (n_adm + n_ed)
        rest = np.clip(overall - a * adm, 0.001, None)
        self.triage_admitted = adm / adm.sum()
        self.triage_ed_only = rest / rest.sum()

        n_days = int((clock.extract_at - clock.start).days) + 200
        self.working = np.array([calendar.is_working_day(clock.start + pd.Timedelta(days=d)) for d in range(n_days)])

    # ------------------------------------------------------------------ time helpers

    def ts(self, t: float) -> pd.Timestamp:
        return self.clock.to_ts(t)

    @staticmethod
    def day_of(t: float) -> int:
        return int(t // MIN_PER_DAY)

    def minute_of_day(self, t: float) -> float:
        return t - self.day_of(t) * MIN_PER_DAY

    def is_working(self, day: int) -> bool:
        return bool(self.working[day]) if day < len(self.working) else (day % 7) < 5

    def next_working_at(self, t: float, minute: float, same_day_ok: bool = True) -> float:
        """The next time >= t that is `minute` past midnight on a working day."""
        d = self.day_of(t)
        if not (same_day_ok and self.is_working(d) and t <= d * MIN_PER_DAY + minute):
            d += 1
            while not self.is_working(d):
                d += 1
        return d * MIN_PER_DAY + minute

    def ln(self, median: float, sigma: float, rng: np.random.Generator | None = None) -> float:
        return float(lognormal_from_median(rng or self.rng, median, sigma))

    # ------------------------------------------------------------------ recording

    def _seg_open(self, s: Stay, unit: Unit, slot: str, req, kind: str, outlier: bool = False) -> None:
        s.unit, s.slot, s.req, s.seg_start, s.seg_kind, s.outlier = unit, slot, req, self.env.now, kind, outlier

    def _seg_close(self, s: Stay) -> None:
        if s.unit is None:
            return
        self.rec.movements.append((s.enc, s.unit.code, s.slot, s.seg_kind, s.seg_start, self.env.now, s.outlier))
        s.unit.give(s.slot)
        s.unit.res.release(s.req)
        s.unit = s.slot = s.req = None

    # ------------------------------------------------------------------ OR session blocker

    def or_blocker(self):
        """Outside elective session hours only the emergency room(s) stay open."""
        env = self.env
        while True:
            now = env.now
            d = self.day_of(now)
            start = d * MIN_PER_DAY + self.session[0]
            end = d * MIN_PER_DAY + self.session[1]
            if self.is_working(d) and start <= now < end:
                yield env.timeout(end - now)
                continue
            nxt = self.next_working_at(now, self.session[0])
            for _ in range(self.or_block):
                env.process(self._block_slot(nxt))
            yield env.timeout(nxt - now)

    def _block_slot(self, until: float):
        req = self.or_.res.request(priority=PRIO_BLOCK)
        yield req | self.env.timeout(max(until - self.env.now, 0))
        if req.triggered:
            room = self.or_.take(highest=True)
            if until > self.env.now:
                yield self.env.timeout(until - self.env.now)
            self.or_.give(room)
            self.or_.res.release(req)
        else:
            req.cancel()

    # ------------------------------------------------------------------ beds

    def _class_group(self, ward: str) -> str:
        cls = self.cfg.wards[ward].bed_class
        return "adult" if cls in ("medical", "surgical") else cls

    def _outlier_ward(self, ward: str) -> str | None:
        grp = self._class_group(ward)
        own_cls = self.cfg.wards[ward].bed_class
        cands = [(w.bed_class != own_cls, -self.wards[c].available, c)
                 for c, w in self.cfg.wards.items()
                 if c != ward and self._class_group(c) == grp and self.wards[c].available > 0]
        return min(cands)[2] if cands else None

    def _wait_for_bed(self, s: Stay, req, patience: float | None):
        """Wait for a bed request, at most `patience` minutes and never past the patient's death.

        Returns "bed", "timeout" or "died". A patient who dies while waiting (bed blocking
        on the ICU, for example) dies where they are: the request is withdrawn.
        """
        events = [req]
        if patience is not None:
            events.append(self.env.timeout(patience))
        if s.death_at < INF:
            events.append(self.env.timeout(max(s.death_at - self.env.now, 0.0)))
        yield req if len(events) == 1 else self.env.any_of(events)
        if s.death_at <= self.env.now:
            if req.triggered:
                req.resource.release(req)
            else:
                req.cancel()
            s.disposition = "died"
            return "died"
        return "bed" if req.triggered else "timeout"

    def acquire_ward_bed(self, s: Stay, ward: str, patience: float | None, outlier_ok: bool = True,
                         cancel_if_none: bool = False):
        """Request a bed on `ward`; after `patience` minutes use an outlier ward if one is free.

        Returns (unit, request, outlier). The unit is None when the request was abandoned
        (only with cancel_if_none) or the patient died while waiting. The caller still holds
        its previous place until it releases it.
        """
        unit = self.wards[ward]
        req = unit.res.request()
        got = yield from self._wait_for_bed(s, req, patience)
        if got == "died":
            return None, None, False
        if got == "bed":
            return unit, req, False
        alt = self._outlier_ward(ward) if outlier_ok else None
        if alt is not None:
            req.cancel()
            alt_unit = self.wards[alt]
            alt_req = alt_unit.res.request()
            got = yield from self._wait_for_bed(s, alt_req, None)
            return (alt_unit, alt_req, True) if got == "bed" else (None, None, False)
        if cancel_if_none:
            req.cancel()
            return None, None, False
        got = yield from self._wait_for_bed(s, req, None)
        return (unit, req, False) if got == "bed" else (None, None, False)

    def move_to_ward(self, s: Stay, ward: str, patience: float | None, outlier_ok: bool = True):
        """Move to a ward bed; a patient who dies while waiting stays in the current place."""
        unit, req, outlier = yield from self.acquire_ward_bed(s, ward, patience, outlier_ok)
        if unit is None:
            return
        self._seg_close(s)
        self._seg_open(s, unit, unit.take(), req, "ward", outlier)

    def home_ward(self, dept: str) -> str:
        wards = self.cfg.wards_of(dept)
        if len(wards) == 1:
            return wards[0]
        beds = np.array([self.cfg.wards[w].beds for w in wards], dtype=float)
        return wards[int(self.rng.choice(len(wards), p=beds / beds.sum()))]

    # ------------------------------------------------------------------ staying

    def stay_for(self, s: Stay, minutes: float):
        """Stay in the current place; returns early (and marks death) if the patient dies."""
        minutes = max(minutes, 0.0)
        until = self.env.now + minutes
        if s.death_at <= until:
            yield self.env.timeout(max(s.death_at - self.env.now, 0.0))
            s.disposition = "died"
            return
        yield self.env.timeout(minutes)

    def discharge_time(self, planned: float, earliest: float) -> float:
        d = self.day_of(planned)
        while True:
            wd = (self.clock.start + pd.Timedelta(days=d)).weekday()
            if wd in self.weekend_keep and self.rng.random() > self.weekend_keep[wd]:
                d += 1
                continue
            hour = float(self.rng.choice(self.dis_hours, p=self.dis_w)) + self.rng.random()
            t = d * MIN_PER_DAY + hour * 60
            if t >= earliest:
                return t
            d += 1

    # ------------------------------------------------------------------ procedures

    def do_procedure(self, s: Stay, key: str, urgency: str, ready_at: float, setting: str,
                     latest_start: float | None = None):
        """Carry out a procedure. Returns True if done, False if it had to be postponed."""
        env = self.env
        p = self.cfg.procedures[key]
        if env.now < ready_at:
            yield env.timeout(ready_at - env.now)
        prio = {"emergency": PRIO_EMERGENCY, "elective": PRIO_ELECTIVE, "daycase": PRIO_DAYCASE}[urgency]
        unit = self.proc_units.get(p.resource)
        rid = self.rec.proc_id()
        req = None
        room = None
        requested = env.now
        if unit is not None:
            req = unit.res.request(priority=prio) if isinstance(unit.res, simpy.PriorityResource) else unit.res.request()
            if latest_start is not None:
                yield req | env.timeout(max(latest_start - env.now, 0))
                if not req.triggered:
                    req.cancel()
                    self._cancel(s.enc, s.person, key, "procedure_not_started_in_session")
                    return False
            else:
                yield req
            room = unit.take()
        elif p.resource in ("DCU", "WARD"):
            room = s.slot
        in_room = env.now
        anaesthesia = p.anaesthesia
        induction = 0.0
        emergence = 0.0
        if anaesthesia:
            f = {"general": 1.0, "spinal": 0.7, "local": 0.3}[anaesthesia]
            induction = self.ln(self.t["anaesthesia_induction_minutes"] * f, 0.3)
            emergence = self.ln(self.t["anaesthesia_emergence_minutes"] * f, 0.3)
        elif p.resource in ("CATH", "ENDO"):
            induction = self.ln(6, 0.3)
            emergence = self.ln(5, 0.3)
        if key == "vaginal_delivery":
            labour = self.p["labour_minutes"]
            duration = self.ln(labour["median"], labour["sigma"])
        else:
            duration = self.ln(p.minutes, 0.25)
        yield env.timeout(induction)
        start = env.now
        yield env.timeout(duration)
        end = env.now
        yield env.timeout(emergence)
        out_room = env.now
        self.rec.procedures.append({
            "procedure_id": rid, "encounter_id": s.enc, "procedure_key": key, "procedure_code": p.code,
            "resource": p.resource, "room": room, "urgency": urgency, "setting": setting,
            "requested_at": requested, "in_room_at": in_room, "start_at": start, "end_at": end,
            "out_room_at": out_room, "turnover_minutes": p.turnover, "anaesthesia": anaesthesia,
        })
        s.procedures.append(p.code)
        s.last_out, s.last_major = out_room, p.or_class
        if unit is not None:
            env.process(self._turnover(unit, req, room, p.turnover))
        return True

    def _turnover(self, unit: Unit, req, room: str, minutes: float):
        yield self.env.timeout(self.ln(minutes, 0.3) if minutes > 0 else 0)
        unit.give(room)
        unit.res.release(req)

    # ------------------------------------------------------------------ ICU

    def icu_episode(self, s: Stay, days: float, return_ward: str):
        """ICU stay followed by a move to a ward bed (bed blocking if the ward is full)."""
        icu = self.icu
        req = icu.res.request()
        yield req | self.env.timeout(self.p["icu_patience_minutes"])
        if not req.triggered:
            req.cancel()
            self._cancel(s.enc, s.person, "ICU", "icu_bed_not_available")
            return False
        self._seg_close(s)
        self._seg_open(s, icu, icu.take(), req, "icu")
        yield from self.stay_for(s, days * MIN_PER_DAY)
        if s.dead:
            return True
        yield from self.move_to_ward(s, return_ward, self.ed_cfg["boarding_overflow_after_minutes"])
        return True

    # ------------------------------------------------------------------ ED

    def ed_visit(self, person: str, triage_level: int, treat_minutes: float, lwbs: bool):
        """ED attendance up to the end of treatment. Returns (record, cubicle request, slot)."""
        env = self.env
        enc = self.rec.enc_id()
        arrival = env.now
        yield env.timeout(self.ln(self.ed_cfg["triage_minutes"], 0.5, self.rng_ed))
        triage = env.now
        req = self.ed.res.request(priority=triage_level)
        rec = {"encounter_id": enc, "person_id": person, "arrival_at": arrival, "triage_at": triage,
               "triage_level": triage_level, "treatment_start_at": None, "decision_at": None,
               "departure_at": None, "disposition": None, "cubicle": None, "admitted_encounter_id": None}
        if lwbs:
            # Leaves before being seen: waits a while for a cubicle, then walks out.
            patience = float(self.rng_ed.uniform(20, 150))
            yield req | env.timeout(patience)
            if req.triggered:
                self.ed.res.release(req)
            else:
                req.cancel()
            rec.update(departure_at=env.now, disposition="left_without_being_seen")
            self.rec.ed.append(rec)
            return rec, None, None
        yield req
        slot = self.ed.take()
        rec["treatment_start_at"] = env.now
        rec["cubicle"] = slot
        yield env.timeout(treat_minutes)
        rec["decision_at"] = env.now
        return rec, req, slot

    def ed_release(self, rec: dict, req, slot: str, disposition: str) -> None:
        rec["departure_at"] = self.env.now
        rec["disposition"] = disposition
        self.ed.give(slot)
        self.ed.res.release(req)
        self.rec.ed.append(rec)

    def ed_only_patient(self, a: Arrival):
        g = self.cfg.ed_only_groups[a.group]
        rng = self.rng_ed
        age = sample_age(rng, g.age.mean, g.age.sd, g.age.min, g.age.max)
        sex = "F" if rng.random() < g.female else "M"
        person = self.reg.new(sex, age, self.ts(self.env.now))
        level = int(rng.choice(5, p=self.triage_ed_only)) + 1
        lwbs = level >= 3 and rng.random() < self.ed_cfg["left_without_being_seen"] / 0.88
        treat = self.ln(g.minutes, 0.5, rng)
        rec, req, slot = yield from self.ed_visit(person, level, treat, lwbs)
        rec["group"] = a.group
        rec["icd10"] = g.icd10
        if req is not None:
            self.ed_release(rec, req, slot, "discharged")
        else:
            rec["icd10"] = None

    # ------------------------------------------------------------------ inpatient pathways

    def _new_stay(self, plan: CasePlan, person: str | None, readmission_of: str | None = None) -> Stay:
        if person is None:
            person = self.reg.new(plan.sex, plan.age, self.ts(self.env.now))
        return Stay(enc=self.rec.enc_id(), person=person, plan=plan, readmission_of=readmission_of)

    def emergency_patient(self, a: Arrival, person: str | None = None, readmission_of: str | None = None,
                          age: float | None = None, sex: str | None = None):
        g = self.cfg.inpatient_groups[a.group]
        plan = self.cm.inpatient(self.rng, g, emergency=True, readmission=readmission_of is not None, age=age, sex=sex)
        if g.maternity:
            yield from self.labour_patient(plan, person)
            return
        if person is None:
            person = self.reg.new(plan.sex, plan.age, self.ts(self.env.now))
        level = int(self.rng_ed.choice(5, p=self.triage_admitted)) + 1
        if plan.icu_days > 0 and plan.icu_at_start:
            level = min(level, 2)
        treat = self.ln(self.ed_cfg["admitted_treatment_minutes"], 0.45, self.rng_ed)
        if plan.procedure == "thrombolysis":
            treat += self.ln(60, 0.2)
        rec, ed_req, ed_slot = yield from self.ed_visit(person, level, treat, lwbs=False)
        s = self._new_stay(plan, person, readmission_of)
        s.ed_enc = rec["encounter_id"]
        rec["admitted_encounter_id"] = s.enc
        rec["group"] = plan.group
        rec["icd10"] = plan.icd10
        s.home_ward = self.home_ward(plan.dept)
        boarding = self.ed_cfg["boarding_overflow_after_minutes"]

        if plan.procedure == "pci":
            # Door-to-balloon: from the ED straight to the catheter laboratory.
            self.ed_release(rec, ed_req, ed_slot, "admitted")
            s.admit_at = self.env.now
            self._set_death(s)
            yield from self.do_procedure(s, "pci", "emergency", self.env.now, "inpatient")
            if plan.icu_days > 0:
                ok = yield from self.icu_episode(s, plan.icu_days, s.home_ward)
                if not ok:
                    yield from self.move_to_ward(s, s.home_ward, boarding)
            else:
                yield from self.move_to_ward(s, s.home_ward, boarding)
        elif plan.icu_at_start:
            icu = self.icu
            req = icu.res.request()
            yield req | self.env.timeout(self.p["icu_patience_minutes"])
            if req.triggered:
                self.ed_release(rec, ed_req, ed_slot, "admitted")
                s.admit_at = self.env.now
                self._set_death(s)
                self._seg_open(s, icu, icu.take(), req, "icu")
                yield from self.stay_for(s, plan.icu_days * MIN_PER_DAY)
                if not s.dead:
                    yield from self.move_to_ward(s, s.home_ward, boarding)
            else:
                req.cancel()
                self._cancel(s.enc, s.person, "ICU", "icu_bed_not_available")
                unit, breq, outlier = yield from self.acquire_ward_bed(s, s.home_ward, boarding)
                self.ed_release(rec, ed_req, ed_slot, "admitted")
                s.admit_at = self.env.now
                self._set_death(s)
                self._seg_open(s, unit, unit.take(), breq, "ward", outlier)
        else:
            unit, breq, outlier = yield from self.acquire_ward_bed(s, s.home_ward, boarding)
            self.ed_release(rec, ed_req, ed_slot, "admitted")
            s.admit_at = self.env.now
            self._set_death(s)
            self._seg_open(s, unit, unit.take(), breq, "ward", outlier)
            if plan.procedure == "thrombolysis":
                self.rec.procedures.append({
                    "procedure_id": self.rec.proc_id(), "encounter_id": s.enc, "procedure_key": "thrombolysis",
                    "procedure_code": self.cfg.procedures["thrombolysis"].code, "resource": "WARD", "room": "ED",
                    "urgency": "emergency", "setting": "inpatient", "requested_at": rec["decision_at"] - 60,
                    "in_room_at": rec["decision_at"] - 60, "start_at": rec["decision_at"] - 55,
                    "end_at": rec["decision_at"], "out_room_at": rec["decision_at"], "turnover_minutes": 0,
                    "anaesthesia": None})
                s.procedures.append(self.cfg.procedures["thrombolysis"].code)

        if not s.dead and plan.procedure and plan.procedure not in ("pci", "thrombolysis"):
            delays = self.t["emergency_surgery_delay_hours"]
            delay = self.ln(delays.get(plan.procedure, delays["default"]) * 60, 0.5)
            ready = s.admit_at + delay
            if s.death_at > ready:
                yield from self.do_procedure(s, plan.procedure, "emergency", ready, "inpatient")
                if plan.icu_days > 0 and not plan.icu_at_start:
                    ok = yield from self.icu_episode(s, plan.icu_days, s.home_ward)
                    if not ok:
                        pass

        yield from self.finish_stay(s)

    def _set_death(self, s: Stay) -> None:
        if s.plan.dies:
            s.death_at = s.admit_at + s.plan.los_days * s.plan.death_fraction * MIN_PER_DAY

    def finish_stay(self, s: Stay):
        """Remaining ward stay, optional transfer, discharge or death, readmission."""
        env = self.env
        plan = s.plan
        if not s.dead:
            planned_end = s.admit_at + plan.los_days * MIN_PER_DAY
            if s.last_out > -INF:
                min_post = (1.0 if s.last_major else 0.25) * MIN_PER_DAY
                planned_end = max(planned_end, s.last_out + min_post)
            if s.death_at < INF:
                yield from self.stay_for(s, s.death_at - env.now)
            else:
                end = self.discharge_time(planned_end, env.now + 60)
                yield from self.stay_for(s, end - env.now)
        if not s.dead and plan.transfer_days > 0:
            target = self.cfg.inpatient_groups[plan.group].transfer.to
            unit, req, outlier = yield from self.acquire_ward_bed(s, target, self.p["transfer_patience_minutes"],
                                                                 outlier_ok=False, cancel_if_none=True)
            if unit is not None:
                self._seg_close(s)
                self._seg_open(s, unit, unit.take(), req, "ward", outlier)
                end = self.discharge_time(env.now + plan.transfer_days * MIN_PER_DAY, env.now + 60)
                yield from self.stay_for(s, end - env.now)
        s.discharge_at = env.now
        self._seg_close(s)
        self._record_stay(s)
        if plan.readmit and not s.dead:
            env.process(self.readmission(s))

    def readmission(self, s: Stay):
        mean = float(self.t["readmission_mean_days"])
        u = self.rng_readmit.random()
        gap_days = 0.5 - mean * math.log(1 - u * (1 - math.exp(-29.5 / mean)))
        t = self.env.now + gap_days * MIN_PER_DAY
        if t >= self.clock.end_minutes:
            return
        yield self.env.timeout(gap_days * MIN_PER_DAY)
        age = s.plan.age + (self.env.now - s.admit_at) / MIN_PER_DAY / 365.25
        a = Arrival(self.env.now, -1, "emergency", s.plan.group)
        yield from self.emergency_patient(a, person=s.person, readmission_of=s.enc, age=age, sex=s.plan.sex)

    def labour_patient(self, plan: CasePlan, person: str | None):
        env = self.env
        s = self._new_stay(plan, person)
        s.home_ward = self.home_ward(plan.dept)
        s.admit_at = env.now
        self._set_death(s)
        req = self.dele.res.request(priority=PRIO_EMERGENCY)
        yield req
        room = self.dele.take()
        self._seg_open(s, self.dele, room, req, "delivery")
        if plan.procedure == "vaginal_delivery" or plan.procedure is None:
            p = self.cfg.procedures["vaginal_delivery"]
            labour = self.p["labour_minutes"]
            start = env.now
            yield env.timeout(self.ln(labour["median"], labour["sigma"]))
            self.rec.procedures.append({
                "procedure_id": self.rec.proc_id(), "encounter_id": s.enc, "procedure_key": "vaginal_delivery",
                "procedure_code": p.code, "resource": "DEL", "room": room, "urgency": "emergency",
                "setting": "inpatient", "requested_at": start, "in_room_at": start, "start_at": start,
                "end_at": env.now, "out_room_at": env.now + 60, "turnover_minutes": p.turnover, "anaesthesia": None})
            s.procedures.append(p.code)
            s.last_out, s.last_major = env.now + 60, False
            yield env.timeout(60)  # observation after birth
        else:
            cs = self.p["emergency_caesarean_after_labour_minutes"]
            yield env.timeout(self.ln(cs["median"], cs["sigma"]))
            delays = self.t["emergency_surgery_delay_hours"]
            ready = env.now + self.ln(delays.get(plan.procedure, delays["default"]) * 60, 0.5)
            yield from self.do_procedure(s, plan.procedure, "emergency", ready, "inpatient")
        yield from self.move_to_ward(s, s.home_ward, None, outlier_ok=False)
        yield from self.finish_stay(s)

    def elective_patient(self, a: Arrival, person: str | None = None, plan: CasePlan | None = None,
                         cancellations: int = 0):
        env = self.env
        g = self.cfg.inpatient_groups[a.group]
        if plan is None:
            plan = self.cm.inpatient(self.rng, g, emergency=False)
        if person is None:
            person = self.reg.new(plan.sex, plan.age, self.ts(env.now))
        ward = self.home_ward(plan.dept)
        s = Stay(enc="", person=person, plan=plan, home_ward=ward, cancellations=cancellations,
                 referral_at=a.referral_at)
        give_up = cancellations < self.p["elective_max_cancellations"]
        unit, req, outlier = yield from self.acquire_ward_bed(
            s, ward, self.p["elective_bed_patience_minutes"], outlier_ok=True, cancel_if_none=give_up)
        if unit is None:
            self._cancel(None, person, a.group, "elective_admission_no_bed")
            env.process(self._reschedule_elective(a, person, plan, cancellations + 1))
            return
        s.enc = self.rec.enc_id()
        s.admit_at = env.now
        self._set_death(s)
        self._seg_open(s, unit, unit.take(), req, "ward", outlier)
        if plan.procedure:
            p = self.cfg.procedures[plan.procedure]
            ready = env.now + self.ln(60, 0.3)
            while True:
                if p.resource in ("OR", "CATH", "ENDO"):
                    ready = max(ready, self.next_working_at(ready, self.session[0]) if not self._in_session(ready) else ready)
                    latest = self.day_of(ready) * MIN_PER_DAY + self.latest_elective
                    done = yield from self.do_procedure(s, plan.procedure, "elective", ready, "inpatient", latest)
                else:
                    done = yield from self.do_procedure(s, plan.procedure, "elective", ready, "inpatient")
                if done:
                    break
                ready = self.next_working_at(env.now + 1, self.session[0], same_day_ok=False)
            if plan.icu_days > 0 and not s.dead:
                yield from self.icu_episode(s, plan.icu_days, s.home_ward)
        yield from self.finish_stay(s)

    def _in_session(self, t: float) -> bool:
        d = self.day_of(t)
        m = self.minute_of_day(t)
        return self.is_working(d) and self.session[0] <= m < self.latest_elective

    def _reschedule_elective(self, a: Arrival, person: str, plan: CasePlan, cancellations: int):
        days = self.p["elective_reschedule_days"]
        t = self.next_working_at(self.env.now + days * MIN_PER_DAY, 7 * 60 + self.rng.uniform(0, 120))
        yield self.env.timeout(t - self.env.now)
        yield from self.elective_patient(a, person=person, plan=plan, cancellations=cancellations)

    # ------------------------------------------------------------------ day cases

    def daycase_patient(self, a: Arrival, person: str | None = None, plan: CasePlan | None = None,
                        cancellations: int = 0):
        env = self.env
        g = self.cfg.daycase_groups[a.group]
        if plan is None:
            if a.series and a.series in self._series_person:
                person, age0, t0, sex = self._series_person[a.series]
                age = age0 + (env.now - t0) / MIN_PER_DAY / 365.25
                plan = self.cm.daycase(self.rng, g, age=age, sex=sex)
            else:
                plan = self.cm.daycase(self.rng, g)
        if person is None:
            person = self.reg.new(plan.sex, plan.age, self.ts(env.now))
            if a.series:
                self._series_person[a.series] = (person, plan.age, env.now, plan.sex)
        s = Stay(enc=self.rec.enc_id(), person=person, plan=plan, home_ward=self.home_ward(plan.dept),
                 cancellations=cancellations, referral_at=a.referral_at)
        req = self.dcu.res.request()
        yield req
        s.admit_at = env.now
        self._seg_open(s, self.dcu, self.dcu.take(), req, "daycare")
        if plan.procedure:
            p = self.cfg.procedures[plan.procedure]
            ready = env.now + self.ln(45, 0.3)
            if p.resource in ("OR", "CATH", "ENDO"):
                latest = self.day_of(ready) * MIN_PER_DAY + self.latest_elective
                done = yield from self.do_procedure(s, plan.procedure, "daycase", ready, "daycase", latest)
                if not done:
                    s.discharge_at = env.now
                    s.disposition = "cancelled"
                    self._seg_close(s)
                    self._record_stay(s)
                    if cancellations < self.p["elective_max_cancellations"]:
                        env.process(self._reschedule_daycase(a, person, plan, cancellations + 1))
                    return
            else:
                yield from self.do_procedure(s, plan.procedure, "daycase", ready, "daycase")
        rec_cfg = self.p["daycase_recovery_minutes"]
        yield env.timeout(self.ln(rec_cfg["median"], rec_cfg["sigma"]))
        if self.minute_of_day(env.now) > self.conversion_after or self.day_of(env.now) > self.day_of(s.admit_at):
            # Day case converted to an overnight stay.
            s.converted = True
            yield from self.move_to_ward(s, s.home_ward, 60)
            next_morning = (self.day_of(env.now) + 1) * MIN_PER_DAY + 60 * float(self.rng.uniform(9, 12))
            yield env.timeout(next_morning - env.now)
        s.discharge_at = env.now
        self._seg_close(s)
        self._record_stay(s)

    def _reschedule_daycase(self, a: Arrival, person: str, plan: CasePlan, cancellations: int):
        days = self.p["elective_reschedule_days"]
        t = self.next_working_at(self.env.now + days * MIN_PER_DAY, 7 * 60 + self.rng.uniform(0, 240))
        if t >= self.clock.end_minutes:
            return
        yield self.env.timeout(t - self.env.now)
        yield from self.daycase_patient(a, person=person, plan=plan, cancellations=cancellations)

    # ------------------------------------------------------------------ records

    def _admission_type(self, plan: CasePlan) -> str:
        if plan.kind == "daycase":
            return "daycase"
        if self.cfg.inpatient_groups[plan.group].maternity and plan.emergency:
            return "birth"
        return "emergency" if plan.emergency else "elective"

    def _cancel(self, enc: str | None, person: str, what: str, reason: str) -> None:
        self.rec.cancellations.append({"encounter_id": enc, "person_id": person, "item": what,
                                       "reason": reason, "at": self.env.now})

    def _record_stay(self, s: Stay) -> None:
        plan = s.plan
        self.rec.encounters.append({
            "encounter_id": s.enc, "person_id": s.person, "encounter_type": plan.kind, "group": plan.group,
            "department": plan.dept, "icd10": plan.icd10, "admission_type": self._admission_type(plan),
            "admit_at": s.admit_at, "discharge_at": s.discharge_at, "disposition": s.disposition,
            "home_ward": s.home_ward, "age_at_admission": round(plan.age, 2), "sex": plan.sex,
            "readmission_of": s.readmission_of, "referral_at": s.referral_at, "ed_encounter_id": s.ed_enc, "converted_daycase": s.converted,
            "cancellations_before": s.cancellations, "planned_los_days": round(plan.los_days, 3),
            "planned_icu_days": round(plan.icu_days, 3), "care_mean": plan.care_mean,
        })
        for i, (code, cc) in enumerate(zip(plan.secondary.codes, plan.secondary.ccs, strict=True), start=1):
            self.rec.diagnoses.append((s.enc, i, code, cc))

    # ------------------------------------------------------------------ run

    def source(self, arrivals: list[Arrival]):
        env = self.env
        handlers = {"emergency": self.emergency_patient, "labour": self.emergency_patient,
                    "elective": self.elective_patient, "daycase": self.daycase_patient,
                    "ed_only": self.ed_only_patient}
        for a in arrivals:
            if a.time > env.now:
                yield env.timeout(a.time - env.now)
            env.process(handlers[a.kind](a))

    def run(self, arrivals: list[Arrival]) -> Recorder:
        self._series_person: dict[int, tuple] = {}
        self.env.process(self.or_blocker())
        self.env.process(self.source(arrivals))
        self.env.run(until=self.clock.end_minutes + 150 * MIN_PER_DAY)
        return self.rec
