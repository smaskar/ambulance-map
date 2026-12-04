"""Build the one page the pilot is read from: the geofence map and the status of each district.

Two modes, decided by what is supplied:
  fleet only   the department's lists. Status = road status from the inventory. Live presence is
               shown as "Data awaited", never as a figure.
  with readings  hourly position and status. Status = what each ambulance was doing at the latest
               hourly check, and whether each taluka met the rule at that check.

Registration numbers stay in the CSV files. The page carries counts and base names only.
"""
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median

from . import files
from .engine import (AWAY_BUSY, AWAY_FREE, BUSY_NEAR, NO_READING, OFF_ROAD_OUT, PRESENT, SERVICES, Rules, evaluate,
                     outcomes_at, summarise)

TEMPLATE = Path(__file__).with_name("page_template.html")

# What an ambulance counts as on the page. One list per mode; a site's counts follow this order.
FLEET_STATES = ["On road", "Off road", "Status not reported"]
CHECK_STATES = ["Inside 40 km and free", "Inside 40 km, on a case", "Outside 40 km", "Off road", "No reading"]
CHECK_STATE_OF = {PRESENT: 0, BUSY_NEAR: 1, AWAY_FREE: 2, AWAY_BUSY: 2, OFF_ROAD_OUT: 3, NO_READING: 4}

# The colour of a geofence: 0 good, 1 partly, 2 bad, 3 not known.
FLEET_LEGEND = ["Every ambulance on road", "Some off road", "All off road", "Road status not reported"]
CHECK_LEGEND = ["Every ambulance inside and free", "Some inside and free", "None inside and free", "No reading"]

# The colour of a taluka or district circle, when hourly readings are supplied.
CHECK_TALUKA_LEGEND = ["Meets both floors", "Meets the pooled floor, 108 below its floor", "Below the pooled floor",
                       "No reading"]
CHECK_DISTRICT_LEGEND = ["Every taluka meets the floors", "Some talukas short", "Every taluka short", "No reading"]


def _taluka_colour(row: dict, live: bool) -> int:
    if not live:
        return _colour(row["k"], False)
    if sum(row["k"]) == row["k"][4]:
        return 3
    if not row["met"]:
        return 2
    return 1 if row["met108"] is False else 0


def _district_colour(row: dict, talukas: list[dict], live: bool) -> int:
    if not live:
        return _colour(row["k"], False)
    colours = {t["c"] for t in talukas}
    return colours.pop() if len(colours) == 1 else 1

MIN_FOR_MEDIAN = 5  # a median distance from fewer ambulances than this says little


def _checks(readings) -> list[datetime]:
    first, last = min(r.at for r in readings), max(r.at for r in readings)
    start = first.replace(minute=0, second=0, microsecond=0)
    if start < first:
        start += timedelta(hours=1)
    checks = []
    while start <= last:
        checks.append(start)
        start += timedelta(hours=1)
    return checks or [last]


def _extras(fleet_path: Path) -> dict[str, dict]:
    """The optional columns of the fleet file, by vehicle number."""
    with open(fleet_path, newline="", encoding="utf-8") as handle:
        return {(row.get("vehicle_no") or "").strip().upper(): row for row in csv.DictReader(handle)}


def _fuel(path: Path) -> tuple[dict[str, float | None], str]:
    """Vehicle number -> km a day between fills (None when it cannot be worked out), and the period."""
    if not path.exists():
        return {}, ""
    activity, days = {}, []
    with open(path, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            activity[row["vehicle_no"]] = float(row["km_per_day"]) if row["km_per_day"] else None
            days += [row["first_fill"][:10], row["last_fill"][:10]]
    first, last = datetime.fromisoformat(min(days)), datetime.fromisoformat(max(days))
    return activity, f"{first.day} to {last.strftime('%-d %b %Y')}"


def _fleet_state(extra: dict) -> int:
    return {"ON_ROAD": 0, "OFF_ROAD": 1}.get((extra.get("inventory_status") or "").upper(), 2)


def _colour(counts: list[int], readings: bool) -> int:
    """The colour of a geofence, or of a taluka, from the counts of its ambulances."""
    if readings:
        heard = sum(counts) - counts[4]
        if heard == 0:
            return 3
        return 0 if counts[0] == sum(counts) else 1 if counts[0] else 2
    known = counts[0] + counts[1]
    if known == 0:
        return 3
    return 0 if counts[1] == 0 else 1 if counts[0] else 2


def _ranked(counts: Counter) -> list[list]:
    """Most common first; ties in alphabetical order, so the page reads the same on every build."""
    return [[name, count] for name, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))]


def _as_of(fleet_path: Path) -> str | None:
    """The month the road status was recorded, written by the prepare step beside the fleet file."""
    path = fleet_path.with_name("sources.json")
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8")).get("road_status_as_of") or None


def _other_view(output: Path, simulated: bool) -> str | None:
    """A link between the page on real lists and the demonstration on simulated movement, when both are built."""
    if simulated:
        return "../index.html" if (output.parent / "index.html").exists() else None
    return "demo/index.html" if (output / "demo" / "index.html").exists() else None


class _Group:
    """Counts for one taluka, one district or the state."""

    def __init__(self, states: int):
        self.n = Counter()  # service -> ambulances
        self.k = [0] * states  # ambulances in each state
        self.k_service: dict[str, list[int]] = defaultdict(lambda: [0] * states)
        self.gps = Counter()
        self.kinds = Counter()
        self.areas = Counter()
        self.fuelled = Counter()
        self.km_per_day: list[float] = []
        self.why = Counter()  # reason an ambulance is off road, as the inventory gives it
        self.lat = self.lon = 0.0

    def add(self, ambulance, state: int, extra: dict, fuel: dict, reason: str = "") -> None:
        if reason:
            self.why[reason] += 1
        self.n[ambulance.service] += 1
        self.k[state] += 1
        self.k_service[ambulance.service][state] += 1
        self.lat += ambulance.base_lat
        self.lon += ambulance.base_lon
        if extra.get("gps_fitted"):
            self.gps[extra["gps_fitted"]] += 1
        if ambulance.service == "108" and extra.get("vehicle_type"):
            self.kinds[extra["vehicle_type"]] += 1
        if extra.get("area"):
            self.areas[extra["area"]] += 1
        if ambulance.vehicle_no in fuel:
            self.fuelled[ambulance.service] += 1
            if fuel[ambulance.vehicle_no] is not None:
                self.km_per_day.append(fuel[ambulance.vehicle_no])

    def as_dict(self) -> dict:
        total = sum(self.n.values())
        return {
            "n": [self.n[s] for s in SERVICES], "k": self.k,
            "ks": {s: self.k_service[s] for s in SERVICES if self.n[s]},
            "gps": [self.gps["YES"], self.gps["NO"], self.gps["UNKNOWN"]],
            "kinds": sorted(self.kinds.items(), key=lambda item: -item[1]), "areas": sorted(self.areas.items()),
            "fuel": [self.fuelled[s] for s in SERVICES],
            "kmDay": [round(median(self.km_per_day)), len(self.km_per_day)]
            if len(self.km_per_day) >= MIN_FOR_MEDIAN else None,
            "why": _ranked(self.why),
            "lat": round(self.lat / total, 4), "lon": round(self.lon / total, 4),
        }


def build(fleet_path: Path, readings_path: Path | None, output: Path, rules: Rules, simulated: bool = False,
          fuel_path: Path | None = None) -> str:
    fleet, fleet_errors = files.load_fleet(fleet_path)
    if not fleet:
        raise SystemExit("Nothing to report: the fleet file has no usable rows.")
    readings, reading_errors = files.load_readings(readings_path) if readings_path else ([], [])
    if readings_path and not readings:
        raise SystemExit("The readings file has no usable rows.")
    live = bool(readings)
    extras = _extras(fleet_path)
    fuel, fuel_period = _fuel(fuel_path or fleet_path.with_name("fuel_by_vehicle.csv"))
    states = CHECK_STATES if live else FLEET_STATES

    checks, hours, scores, now = [], {}, {}, {}
    if live:
        checks = _checks(readings)
        rows = evaluate(fleet, readings, checks, rules)
        hours = {(row.district, row.taluka): row for row in rows if row.at == checks[-1]}
        scores = {(s.district, s.taluka): s for s in summarise(rows, rules)}
        now = outcomes_at(fleet, readings, checks[-1], rules)

    def state_of(ambulance) -> int:
        if live:
            return CHECK_STATE_OF[now[ambulance.vehicle_no]]
        return _fleet_state(extras.get(ambulance.vehicle_no, {}))

    district_names = sorted({a.district for a in fleet})
    taluka_keys = sorted({(a.district, a.taluka) for a in fleet})
    district_index = {name: index for index, name in enumerate(district_names)}
    taluka_index = {key: index for index, key in enumerate(taluka_keys)}
    whole = _Group(len(states))
    by_district = {name: _Group(len(states)) for name in district_names}
    by_taluka = {key: _Group(len(states)) for key in taluka_keys}
    sites: dict[tuple, dict] = {}
    for ambulance in fleet:
        extra, state = extras.get(ambulance.vehicle_no, {}), state_of(ambulance)
        key = (ambulance.district, ambulance.taluka)
        # The reason comes from the inventory, so it is shown only while the inventory is the status source.
        reason = (extra.get("off_road_reason") or "Reason not stated") if not live and state == 1 else ""
        for group in (whole, by_district[ambulance.district], by_taluka[key]):
            group.add(ambulance, state, extra, fuel, reason)
        place = (key, ambulance.base_name, round(ambulance.base_lat, 4), round(ambulance.base_lon, 4),
                 ambulance.service)
        site = sites.setdefault(place, {"k": [0] * len(states), "level": extra.get("position_level") or "given",
                                        "why": Counter()})
        site["k"][state] += 1
        if reason:
            site["why"][reason] += 1

    floor_108 = rules.floor_for("108")
    talukas = []
    for key in taluka_keys:
        row = {"d": district_index[key[0]], "t": key[1], **by_taluka[key].as_dict()}
        if live:
            hour, score = hours[key], scores[key]
            s108 = score.services.get("108")
            row.update({"share": hour.share(), "met": hour.met(rules), "share108": hour.share("108"),
                        "met108": hour.met(rules, "108"), "hoursMet": score.pooled.met_share,
                        "hoursMet108": s108.met_share if s108 else None})
        row["c"] = _taluka_colour(row, live)
        talukas.append(row)
    districts = []
    for name in district_names:
        row = {"name": name, **by_district[name].as_dict()}
        mine = [t for t in talukas if t["d"] == district_index[name]]
        row["talukas"] = len(mine)
        row["c"] = _district_colour(row, mine, live)
        if live:
            row["met"] = sum(1 for t in mine if t["met"])
            row["with108"] = sum(1 for t in mine if t["met108"] is not None)
            row["met108"] = sum(1 for t in mine if t["met108"])
        districts.append(row)
    state = {"name": "All districts", **whole.as_dict(), "talukas": len(talukas)}
    if live:
        state["met"] = sum(d["met"] for d in districts)
        state["with108"] = sum(d["with108"] for d in districts)
        state["met108"] = sum(d["met108"] for d in districts)

    data = {
        "live": live, "simulated": simulated, "generated": datetime.now().strftime("%-d %b %Y"),
        "check": checks[-1].strftime("%a %-d %b %Y, %H:00") if live else None, "checks": len(checks),
        "fuelPeriod": fuel_period, "statusAsOf": None if live else _as_of(fleet_path),
        "otherView": _other_view(output, simulated),
        "rules": {"radius": rules.radius_km, "factor": rules.road_factor, "pooled": rules.pooled_floor,
                  "floor108": floor_108, "ringKm": round(rules.radius_km / rules.road_factor, 1)},
        "states": states, "legend": CHECK_LEGEND if live else FLEET_LEGEND,
        "talukaLegend": CHECK_TALUKA_LEGEND if live else FLEET_LEGEND,
        "districtLegend": CHECK_DISTRICT_LEGEND if live else FLEET_LEGEND,
        "state": state, "districts": districts, "talukas": talukas,
        # One per base and service: lat, lon, taluka, base name, how it was placed, service, ambulances by
        # state, colour, off-road reasons.
        "sites": [[place[2], place[3], taluka_index[place[0]], place[1], site["level"], place[4], site["k"],
                   _colour(site["k"], live), _ranked(site["why"])]
                  for place, site in sorted(sites.items(), key=lambda item: item[0][:2])],
        "placed": dict(Counter(site["level"] for site in sites.values())),
        "badRows": len(fleet_errors) + len(reading_errors),
    }

    output.mkdir(parents=True, exist_ok=True)
    header = ["district", "taluka", "ambulances_102", "ambulances_108", "ambulances_104"]
    header += [name.lower().replace(",", "").replace(" ", "_") for name in states]
    header += ["gps_fitted_102", "fuelled_in_period"]
    lines = [[district_names[t["d"]], t["t"], *t["n"], *t["k"], t["gps"][0], sum(t["fuel"])] for t in talukas]
    if not live:
        header.append("off_road_reasons")
        for line, t in zip(lines, talukas):
            line.append("; ".join(f"{name}: {count}" for name, count in t["why"]))
    if live:
        header += ["pooled_share_at_check", "pooled_met_at_check", "108_share_at_check", "108_met_at_check",
                   "pooled_hours_met_share", "108_hours_met_share", "simulated"]
        blank = lambda value: "" if value is None else round(value, 4) if isinstance(value, float) else value
        for line, t in zip(lines, talukas):
            line += [blank(t["share"]), blank(t["met"]), blank(t["share108"]), blank(t["met108"]),
                     blank(t["hoursMet"]), blank(t["hoursMet108"]), "yes" if simulated else "no"]
    files.write_rows(output / "taluka_summary.csv", header, lines)
    files.write_rows(output / "rejected_rows.csv", ["file", "row", "reason"],
                     [[e.file, e.row, e.reason] for e in fleet_errors + reading_errors])

    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = TEMPLATE.read_text(encoding="utf-8").replace("/*DATA*/null", payload)
    (output / "index.html").write_text(html, encoding="utf-8")

    n = state["n"]
    text = [f"index.html: {len(fleet)} ambulances (102: {n[0]}, 108: {n[1]}, 104: {n[2]}) at {len(sites)} bases, "
            f"{len(talukas)} talukas, {len(districts)} districts"]
    if live:
        text.append(f"  status at {data['check']}{' (SIMULATED readings)' if simulated else ''}: "
                    f"{state['k'][0]} inside 40 km and free; {state['met']} of {len(talukas)} talukas at "
                    f"{rules.pooled_floor:.0%} or more; 108 at {floor_108:.0%} or more in {state['met108']} of "
                    f"{state['with108']} talukas")
    else:
        text.append(f"  road status from the inventory: {state['k'][0]} on road, {state['k'][1]} off road, "
                    f"{state['k'][2]} not reported")
        text.append("  no hourly readings supplied: presence inside 40 km is shown as data awaited")
    text.append(f"  rejected rows: {data['badRows']}")
    return "\n".join(text)
