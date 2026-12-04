"""Hourly presence check for the ambulance pilot.

Pure calculation: no files, no database, no clock. Everything the rule depends on is in
``Rules`` so that a changed assumption is a changed number, not changed code.

The rule (agreed with the project owner, 4 Dec 2026):
  Every hour, in every taluka, count the ambulances that are within 40 km by road of their
  own base AND free to take a call. Divide by all ambulances assigned to the taluka.
  - Pooled check: 102, 108 and 104 together must reach 30%.
  - 108 check: 108 alone must reach a higher floor (assumed 50% until a number is given).
"""
from __future__ import annotations

import math
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

SERVICES = ("102", "108", "104")

FREE, BUSY, OFF_ROAD = "FREE", "BUSY", "OFF_ROAD"
STATUSES = (FREE, BUSY, OFF_ROAD)

# What one ambulance was doing at one hourly check. Only PRESENT counts towards the rule.
PRESENT = "PRESENT"  # free and within the radius
BUSY_NEAR = "BUSY_NEAR"  # within the radius but on a case
AWAY_FREE = "AWAY_FREE"  # free but outside the radius
AWAY_BUSY = "AWAY_BUSY"  # on a case outside the radius
OFF_ROAD_OUT = "OFF_ROAD"  # under repair, accident, fitness or condemnation
NO_READING = "NO_READING"  # the tracking system sent nothing for this hour
OUTCOMES = (PRESENT, BUSY_NEAR, AWAY_FREE, AWAY_BUSY, OFF_ROAD_OUT, NO_READING)

EARTH_RADIUS_KM = 6371.0088


@dataclass(frozen=True)
class Rules:
    radius_km: float = 40.0
    # README, assumption A2: road distance = straight-line distance x 1.3 until a routing source is approved.
    road_factor: float = 1.3
    pooled_floor: float = 0.30
    # README, assumption A9: 108 floor. Pairs of (service, floor); a service without a floor has no own check.
    service_floors: tuple[tuple[str, float], ...] = (("108", 0.50),)
    # README, assumption A7: a check uses the latest reading from the hour before it. Older readings are stale.
    reading_window: timedelta = timedelta(hours=1)

    def floor_for(self, service: str) -> float | None:
        return dict(self.service_floors).get(service)


@dataclass(frozen=True)
class Ambulance:
    vehicle_no: str
    service: str
    district: str
    taluka: str
    base_name: str
    base_lat: float
    base_lon: float


@dataclass(frozen=True)
class Reading:
    vehicle_no: str
    at: datetime
    lat: float
    lon: float
    status: str


def straight_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance (haversine)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def road_km(ambulance: Ambulance, reading: Reading, rules: Rules) -> float:
    return rules.road_factor * straight_km(ambulance.base_lat, ambulance.base_lon, reading.lat, reading.lon)


def classify(ambulance: Ambulance, reading: Reading | None, rules: Rules) -> str:
    """Why an ambulance does or does not count at one check."""
    if reading is None:
        return NO_READING  # unknown is counted as absent: the rule is about assured presence
    if reading.status == OFF_ROAD:
        return OFF_ROAD_OUT
    near = road_km(ambulance, reading, rules) <= rules.radius_km
    if reading.status == FREE:
        return PRESENT if near else AWAY_FREE
    return BUSY_NEAR if near else AWAY_BUSY  # any status other than FREE is treated as not free


@dataclass(frozen=True)
class TalukaHour:
    district: str
    taluka: str
    at: datetime
    assigned: dict[str, int]  # service -> ambulances assigned (all of them, on road or not)
    present: dict[str, int]  # service -> ambulances present
    outcomes: dict[tuple[str, str], int]  # (service, outcome) -> ambulances

    def share(self, service: str | None = None) -> float | None:
        """Present / assigned. ``None`` service means pooled. ``None`` result means nothing assigned."""
        assigned = sum(self.assigned.values()) if service is None else self.assigned.get(service, 0)
        if assigned == 0:
            return None
        present = sum(self.present.values()) if service is None else self.present.get(service, 0)
        return present / assigned

    def met(self, rules: Rules, service: str | None = None) -> bool | None:
        floor = rules.pooled_floor if service is None else rules.floor_for(service)
        share = self.share(service)
        if floor is None or share is None:
            return None
        return share >= floor - 1e-9


def hourly_checks(start: datetime, hours: int) -> list[datetime]:
    return [start + timedelta(hours=n) for n in range(hours)]


class _Latest:
    """The latest reading of each vehicle that is still inside the reading window."""

    def __init__(self, readings: list[Reading], rules: Rules):
        self._window = rules.reading_window
        self._rows: dict[str, list[Reading]] = defaultdict(list)
        for reading in readings:
            self._rows[reading.vehicle_no].append(reading)
        self._times: dict[str, list[datetime]] = {}
        for vehicle_no, rows in self._rows.items():
            rows.sort(key=lambda r: r.at)
            self._times[vehicle_no] = [r.at for r in rows]

    def at(self, vehicle_no: str, at: datetime) -> Reading | None:
        rows = self._rows.get(vehicle_no)
        if not rows:
            return None
        index = bisect_right(self._times[vehicle_no], at) - 1
        if index < 0 or rows[index].at <= at - self._window:
            return None
        return rows[index]


def outcomes_at(fleet: list[Ambulance], readings: list[Reading], at: datetime,
                rules: Rules = Rules()) -> dict[str, str]:
    """Vehicle number -> outcome at one check. This is the 'status now' of each ambulance."""
    latest = _Latest(readings, rules)
    return {a.vehicle_no: classify(a, latest.at(a.vehicle_no, at), rules) for a in fleet}


def evaluate(fleet: list[Ambulance], readings: list[Reading], checks: list[datetime],
             rules: Rules = Rules(), present_checks: dict[str, int] | None = None) -> list[TalukaHour]:
    """One row per taluka per check, talukas in name order and checks in the order given.

    Readings for vehicles not in the fleet are ignored. Pass a dict as ``present_checks`` to also
    receive, per vehicle, the number of checks at which it was present.
    """
    reading_at = _Latest(readings, rules).at

    talukas: dict[tuple[str, str], list[Ambulance]] = defaultdict(list)
    for ambulance in fleet:
        talukas[(ambulance.district, ambulance.taluka)].append(ambulance)

    results: list[TalukaHour] = []
    for (district, taluka) in sorted(talukas):
        members = talukas[(district, taluka)]
        assigned = dict(Counter(a.service for a in members))
        for at in checks:
            present: Counter[str] = Counter()
            outcomes: Counter[tuple[str, str]] = Counter()
            for ambulance in members:
                outcome = classify(ambulance, reading_at(ambulance.vehicle_no, at), rules)
                outcomes[(ambulance.service, outcome)] += 1
                if outcome == PRESENT:
                    present[ambulance.service] += 1
                    if present_checks is not None:
                        present_checks[ambulance.vehicle_no] = present_checks.get(ambulance.vehicle_no, 0) + 1
            results.append(TalukaHour(district, taluka, at, assigned, dict(present), dict(outcomes)))
    return results


@dataclass(frozen=True)
class Score:
    """How one check (pooled, or one service) went in one taluka over the period."""
    checks: int
    met: int
    worst_share: float
    mean_share: float

    @property
    def met_share(self) -> float:
        return self.met / self.checks if self.checks else 0.0

    @property
    def always_met(self) -> bool:
        return self.checks > 0 and self.met == self.checks


@dataclass(frozen=True)
class TalukaSummary:
    district: str
    taluka: str
    assigned: dict[str, int]
    pooled: Score
    services: dict[str, Score]  # only services that have their own floor and ambulances here


def _score(rows: list[TalukaHour], rules: Rules, service: str | None) -> Score | None:
    shares = [row.share(service) for row in rows]
    if not shares or shares[0] is None:
        return None
    met = sum(1 for row in rows if row.met(rules, service))
    return Score(len(rows), met, min(shares), sum(shares) / len(shares))


def summarise(taluka_hours: list[TalukaHour], rules: Rules = Rules()) -> list[TalukaSummary]:
    grouped: dict[tuple[str, str], list[TalukaHour]] = defaultdict(list)
    for row in taluka_hours:
        grouped[(row.district, row.taluka)].append(row)
    summaries = []
    for (district, taluka), rows in sorted(grouped.items()):
        services = {}
        for service, _floor in rules.service_floors:
            score = _score(rows, rules, service)
            if score is not None:
                services[service] = score
        summaries.append(TalukaSummary(district, taluka, rows[0].assigned, _score(rows, rules, None), services))
    return summaries
