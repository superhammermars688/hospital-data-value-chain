"""Outpatient clinics.

Clinics run sessions on working days. Visits come from three sources:

* pre-assessment visits of elective surgical patients, 3 to 21 days before admission;
* follow-up visits of discharged inpatients, 3 to 8 weeks after discharge;
* outpatient-only patients, who come a few times a year (on average
  `outpatient_visits_per_patient` visits each).

Each clinic day is laid out on a slot template (visit length from the clinic's
configuration); patients arrive a little early, wait, are seen, and about 6% do not
attend. From 1 July 2025 some clinics send a text message before the appointment, and
fewer of their patients miss it: the planted effect that the decision layer has to find
(`planted.appointment_reminders`; docs/methods/L1_simulation.md). Volumes follow the same holiday
calendar as elective activity.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from ..config import Config
from ..timeutil import MIN_PER_DAY, Clock
from ..world.calendar import WorkCalendar
from ..world.population import PersonRegistry, sample_age

PAEDIATRIC_MAX_AGE = 17.5


def _hhmm(s: str) -> float:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def build_outpatients(cfg: Config, clock: Clock, cal: WorkCalendar, rng: np.random.Generator,
                      registry: PersonRegistry, encounters: pd.DataFrame, next_enc_id) -> pd.DataFrame:
    sim = cfg.simulation
    proc = sim["process"]
    pop = sim["population"]
    days = cal.working_days(clock.start, clock.analysis_end)
    day_min = np.array([clock.minutes(d) for d in days])
    year = clock.analysis_start.year
    ref = cal.working_days(pd.Timestamp(year=year, month=1, day=1), pd.Timestamp(year=year + 1, month=1, day=1))
    ref_mean = np.mean([cal.raw_factor(d) for d in ref])
    factors = np.array([cal.raw_factor(d) for d in days]) / ref_mean
    per_year = len(ref)

    def working_day_index(t: float) -> int | None:
        i = int(np.searchsorted(day_min, t - MIN_PER_DAY + 1))
        return i if i < len(days) else None

    visits: list[dict] = []

    # 1) linked visits -----------------------------------------------------------------
    stays = encounters[encounters["encounter_type"] == "inpatient"].sort_values("admit_at")
    lo, hi = sim["times"]["preop_visit_days_before"]
    for row in stays.itertuples(index=False):
        g = cfg.inpatient_groups[row.group]
        surgical_elective = row.admission_type == "elective" and g.procedure is not None
        if surgical_elective and rng.random() < proc["preop_visit_prob"]:
            t = row.admit_at - rng.uniform(lo, hi) * MIN_PER_DAY
            i = working_day_index(t)
            if i is not None and day_min[i] >= 0 and day_min[i] < row.admit_at - MIN_PER_DAY:
                visits.append({"person_id": row.person_id, "department": row.department, "day": i,
                               "visit_type": "pre-assessment", "reason_icd10": row.icd10,
                               "linked_encounter_id": row.encounter_id})
        if row.disposition == "home" and rng.random() < proc["outpatient_follow_up_prob"]:
            t = row.discharge_at + rng.uniform(21, 56) * MIN_PER_DAY
            i = working_day_index(t)
            if i is not None:
                visits.append({"person_id": row.person_id, "department": row.department, "day": i,
                               "visit_type": "follow-up", "reason_icd10": row.icd10,
                               "linked_encounter_id": row.encounter_id})

    linked = pd.DataFrame(visits)
    linked_count = linked.groupby("department").size() if len(linked) else pd.Series(dtype=int)

    # 2) outpatient-only patients -------------------------------------------------------
    w = factors / factors.sum()
    mean_visits = float(pop["outpatient_visits_per_patient"])
    for dept, clinic in cfg.outpatient_clinics.items():
        expected = clinic.annual / per_year * factors.sum()
        remaining = max(expected - float(linked_count.get(dept, 0)), 0.0)
        age_max = PAEDIATRIC_MAX_AGE if dept == "PAE" else clinic.age.max
        made = 0
        while made < remaining:
            age = sample_age(rng, clinic.age.mean, clinic.age.sd, max(clinic.age.min, 0.1), age_max)
            sex = "F" if rng.random() < clinic.female else "M"
            k = 1 + rng.poisson(mean_visits - 1)
            first = int(rng.choice(len(days), p=w))
            person = registry.new(sex, age, days[first])
            reason = clinic.reasons[int(rng.integers(len(clinic.reasons)))]
            i = first
            for n in range(k):
                visits.append({"person_id": person, "department": dept, "day": i,
                               "visit_type": "new" if n == 0 else "follow-up", "reason_icd10": reason,
                               "linked_encounter_id": None})
                made += 1
                t = day_min[i] + rng.uniform(28, 100) * MIN_PER_DAY
                nxt = working_day_index(t)
                if nxt is None or made >= remaining:
                    break
                i = nxt

    df = pd.DataFrame(visits)

    # 3) lay out clinic days on slot templates -----------------------------------------------
    s0 = _hhmm(cfg.hospital["resources"]["outpatient_session"]["start"])
    s1 = _hhmm(cfg.hospital["resources"]["outpatient_session"]["end"])
    session = s1 - s0
    missed = float(sim["times"]["outpatient_no_show"])
    reminders = sim["planted"]["appointment_reminders"]
    reminded, effect = set(reminders["clinics"]), float(reminders["multiplier"])
    reminded_from = clock.minutes(pd.Timestamp(reminders["start"]))
    df = df.sort_values(["department", "day", "person_id"], kind="stable").reset_index(drop=True)
    df["order"] = rng.permutation(len(df))
    df = df.sort_values(["department", "day", "order"], kind="stable").reset_index(drop=True)
    out = []
    for (dept, day), grp in df.groupby(["department", "day"], sort=True):
        minutes = cfg.outpatient_clinics[dept].minutes
        n = len(grp)
        rooms = max(1, math.ceil(n * minutes / session))
        base = day_min[day]
        p_missed = missed * (effect if dept in reminded and base >= reminded_from else 1.0)
        for j, r in enumerate(grp.itertuples(index=False)):
            slot = base + s0 + (j // rooms) * minutes
            no_show = rng.random() < p_missed
            booked = slot - rng.uniform(3, 60) * MIN_PER_DAY
            rec = {
                "encounter_id": None, "person_id": r.person_id, "department": dept,
                "visit_type": r.visit_type, "reason_icd10": r.reason_icd10,
                "linked_encounter_id": r.linked_encounter_id, "clinic_room": f"OPC-{dept}-{(j % rooms) + 1:02d}",
                "booked_at": booked, "appointment_at": slot,
                "status": "no_show" if no_show else "attended",
                "arrival_at": np.nan, "start_at": np.nan, "end_at": np.nan,
            }
            if not no_show:
                arrival = slot - rng.uniform(0, 20)
                start = max(arrival + 2, slot) + float(rng.lognormal(math.log(8), 0.8))
                rec.update(arrival_at=arrival, start_at=start,
                           end_at=start + float(rng.lognormal(math.log(minutes), 0.3)))
            out.append(rec)
    res = pd.DataFrame(out).sort_values(["appointment_at", "department", "clinic_room"], kind="stable")
    res = res.reset_index(drop=True)
    res["encounter_id"] = [next_enc_id() for _ in range(len(res))]
    res["encounter_type"] = "outpatient"
    return res
