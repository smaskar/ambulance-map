"""Invent a week of hourly tracking readings, for the demonstration only.

Nothing here is measured. The rates below are guesses chosen to produce believable movement,
so that the calculation and the report can be shown end to end before real tracking data arrives.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime

from .engine import BUSY, FREE, OFF_ROAD, Ambulance, hourly_checks
from .fleet import DISTRICT_ANCHORS, _offset

SEED = 20261204
START = datetime(2026, 11, 23, 0, 0)  # a Monday
HOURS = 7 * 24


@dataclass(frozen=True)
class Behaviour:
    day_call_rate: float  # chance per free hour of starting a case, 07:00-21:59
    night_call_rate: float  # the same, 22:00-06:59
    referral_share: float  # share of cases that go to the district hospital
    off_road_share: float  # used only when the fleet list has no on-road / off-road flag


BEHAVIOUR = {
    "108": Behaviour(0.22, 0.10, 0.25, 0.03),
    "102": Behaviour(0.12, 0.04, 0.30, 0.00),
    "104": Behaviour(0.08, 0.02, 0.10, 0.03),
}
MISSING_READING_SHARE = 0.015  # device or network gaps


def simulate(fleet: list[Ambulance], off_road: set[str], start: datetime = START, hours: int = HOURS,
             seed: int = SEED) -> list[list]:
    """Returns reading rows: vehicle_no, at, lat, lon, status."""
    rng = random.Random(seed)
    checks = hourly_checks(start, hours)
    rows: list[list] = []
    for ambulance in fleet:
        behaviour = BEHAVIOUR[ambulance.service]
        base = (ambulance.base_lat, ambulance.base_lon)
        if ambulance.vehicle_no in off_road or rng.random() < behaviour.off_road_share:
            rows.extend([ambulance.vehicle_no, at.isoformat(), *base, OFF_ROAD] for at in checks)
            continue
        plan: list[tuple[str, tuple[float, float]]] = []  # hours already decided for the current trip
        for at in checks:
            if not plan:
                rate = behaviour.day_call_rate if 7 <= at.hour < 22 else behaviour.night_call_rate
                if rng.random() < rate:
                    plan = _trip(rng, ambulance, behaviour)
            if plan:
                status, position = plan.pop(0)
            else:
                status, position = FREE, _offset(*base, rng.uniform(0.0, 1.5), rng.uniform(0, 360))
            if rng.random() < MISSING_READING_SHARE:
                continue
            rows.append([ambulance.vehicle_no, at.isoformat(), position[0], position[1], status])
    return rows


def _trip(rng: random.Random, ambulance: Ambulance, behaviour: Behaviour) -> list[tuple[str, tuple[float, float]]]:
    base = (ambulance.base_lat, ambulance.base_lon)
    if rng.random() < behaviour.referral_share:
        # Referral to the district hospital: busy on the way and at the hospital, then free on the way back.
        anchor = DISTRICT_ANCHORS.get(ambulance.district)
        if anchor is None:  # a district this file does not know: put the hospital 20-60 km from the base
            anchor = _offset(*base, rng.uniform(20.0, 60.0), rng.uniform(0, 360))
        hospital = _offset(*anchor, rng.uniform(0.0, 3.0), rng.uniform(0, 360))
        halfway = ((base[0] + hospital[0]) / 2, (base[1] + hospital[1]) / 2)
        return [(BUSY, halfway), (BUSY, hospital), (FREE, hospital), (FREE, halfway)]
    # Local case: one or two busy hours within about 25 km.
    scene = _offset(*base, rng.uniform(3.0, 25.0), rng.uniform(0, 360))
    return [(BUSY, scene)] * rng.choice((1, 1, 2))
