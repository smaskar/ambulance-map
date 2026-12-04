"""Build the pilot fleet list from the department's ambulance lists.

From the lists: registration number, district, taluka, base name, vehicle type and road status.
Worked out here: the coordinates of each base, by village name (README, assumption A1), and the
taluka of a 108 base (README, assumption A4). The older lists carry no 108 vehicle numbers; for
those, ``build_fleet`` invents ids.

Reads only the columns named below. It never reads "Vehicle User Name" or any staff column (SC-04).
"""
from __future__ import annotations

import hashlib
import math
import random
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

# Approximate district headquarters, used only to give invented bases a plausible position.
DISTRICT_ANCHORS = {
    "Ahilyanagar": (19.09, 74.74), "Akola": (20.70, 77.00), "Amravati": (20.93, 77.75), "Beed": (18.99, 75.76),
    "Bhandara": (21.17, 79.65), "Buldhana": (20.53, 76.18), "Ch. Sambhajinagar": (19.88, 75.34),
    "Chandrapur": (19.96, 79.30), "Dharashiv": (18.18, 76.04), "Dhule": (20.90, 74.77),
    "Gadchiroli": (20.18, 80.00), "Gondia": (21.46, 80.19), "Hingoli": (19.72, 77.15), "Jalgaon": (21.00, 75.56),
    "Jalna": (19.84, 75.88), "Kolhapur": (16.70, 74.24), "Latur": (18.40, 76.58), "Mumbai": (19.07, 72.87),
    "Nagpur": (21.15, 79.09), "Nanded": (19.16, 77.32), "Nandurbar": (21.37, 74.24), "Nashik": (20.00, 73.79),
    "Palghar": (19.70, 72.77), "Parbhani": (19.27, 76.77), "Pune": (18.52, 73.86), "Raigad": (18.64, 72.87),
    "Ratnagiri": (16.99, 73.30), "Sangli": (16.85, 74.58), "Satara": (17.68, 74.00), "Sindhudurg": (16.11, 73.69),
    "Solapur": (17.66, 75.91), "Thane": (19.22, 72.98), "Wardha": (20.75, 78.60), "Washim": (20.11, 77.13),
    "Yavatmal": (20.39, 78.13),
}
# Older spellings in the 108 list. In the app this is the district_alias table.
DISTRICT_ALIASES = {"AHMEDNAGAR": "Ahilyanagar", "AURANGABAD": "Ch. Sambhajinagar", "OSMANABAD": "Dharashiv",
                    "SINDHUDURGA": "Sindhudurg"}
_DISTRICT_BY_KEY = {name.upper(): name for name in DISTRICT_ANCHORS} | DISTRICT_ALIASES

TALUKA_MATCH = 0.85  # two spellings in one district this similar are treated as one taluka (README, assumption A3)
# Real, separate talukas whose names are similar enough to be merged by mistake.
NEVER_MERGE = {frozenset({"MUDKHED", "MUKHED"})}


def _text(value) -> str:
    return " ".join(str(value or "").split())


def _letters(value: str) -> str:
    return re.sub(r"[^A-Z]", "", value.upper())


def district_name(raw) -> str | None:
    return _DISTRICT_BY_KEY.get(_text(raw).upper())


def taluka_names(spellings: Counter) -> dict[str, str]:
    """Map every spelling seen in one district to one name. The commonest spelling wins."""
    canonical: list[str] = []
    mapping: dict[str, str] = {}
    for spelling, _count in sorted(spellings.items(), key=lambda item: (-item[1], item[0])):
        key = _letters(spelling)
        match = next((name for name in canonical
                      if frozenset({key, _letters(name)}) not in NEVER_MERGE
                      and SequenceMatcher(None, key, _letters(name)).ratio() >= TALUKA_MATCH), None)
        if match is None:
            canonical.append(spelling)
            match = spelling
        mapping[spelling] = match
    return mapping


def _offset(lat: float, lon: float, km: float, bearing_degrees: float) -> tuple[float, float]:
    bearing = math.radians(bearing_degrees)
    new_lat = lat + (km * math.cos(bearing)) / 111.195
    new_lon = lon + (km * math.sin(bearing)) / (111.195 * math.cos(math.radians(lat)))
    return round(new_lat, 5), round(new_lon, 5)


def _seeded(*parts: str) -> random.Random:
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def invented_base_position(district: str, taluka: str, base: str) -> tuple[float, float]:
    """Stable invented position: the taluka sits 5-55 km from the district HQ, the base 0-12 km from that."""
    anchor = DISTRICT_ANCHORS[district]
    spread = 14.0 if district == "Mumbai" else 55.0
    rng = _seeded(district, taluka)
    centre = _offset(*anchor, rng.uniform(5.0, spread), rng.uniform(0, 360))
    rng = _seeded(district, taluka, base)
    return _offset(*centre, rng.uniform(0.0, 12.0), rng.uniform(0, 360))


EXTRA_COLUMNS = ["inventory_status", "position_level", "vehicle_type", "area", "gps_fitted", "taluka_source",
                 "off_road_reason"]


def _registration(value) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def _gps(value) -> str:
    """The inventory's 'GPS fitted as per 102 software' answer: YES, NO, or UNKNOWN when blank or unclear."""
    text = _text(value).upper()
    if text.startswith(("YES", "TES")) or text == "Y":
        return "YES"
    if text.startswith("NO") or text == "N":
        return "NO"
    return "UNKNOWN"


def _road_status(value) -> str:
    return "OFF_ROAD" if "OFF" in _text(value).upper() else "ON_ROAD"


def _off_road_reason(status, reason) -> str:
    """The inventory's 'Off Road Reason', in one spelling. Empty for an ambulance that is on road."""
    if _road_status(status) != "OFF_ROAD":
        return ""
    text = _text(reason).lower()
    if "repair" in text:
        return "Under repair"
    if "accident" in text:
        return "Accident"
    if text in ("fc", "f.c.", "f.c") or "fitness" in text:
        return "Fitness certificate"
    return text.capitalize() if text else "Reason not stated"


def settle_talukas(spellings: dict[str, Counter], geocoder) -> tuple[dict[str, dict[str, str]], list[list]]:
    """One name for every taluka spelling in the department's lists.

    Each spelling is matched to the public list of talukas (README, assumption A3). Spellings that mean the same
    official taluka share one name: the department's own commonest spelling of it. A spelling that matches no
    official taluka is kept as it is and reported, so it can be looked at.
    Returns district -> spelling -> name, one review row per spelling, and district -> the name of the taluka
    of the district town (used for a city base whose taluka nothing else gives).
    """
    names: dict[str, dict[str, str]] = {}
    review: list[list] = []
    district_town: dict[str, str] = {}
    for district, counter in sorted(spellings.items()):
        matched = {spelling: geocoder.match_taluka(district, spelling) for spelling in counter}
        groups: dict[object, list[str]] = defaultdict(list)
        for spelling, (taluka, _how) in matched.items():
            groups[taluka if taluka is not None else spelling].append(spelling)
        names[district] = {}
        town = geocoder.district_town_taluka(district)
        if town is not None:
            district_town[district] = town.names[0].title()
            if town not in groups:
                geocoder.set_taluka_point(district, district_town[district], town)
        for taluka, members in groups.items():
            # The name shown: an exactly official spelling if the lists use one, else the commonest.
            shown = min(members, key=lambda item: (matched[item][1] != "exact", -counter[item], item))
            for spelling in members:
                names[district][spelling] = shown
            if not isinstance(taluka, str):
                geocoder.set_taluka_point(district, shown.title(), taluka)
                if taluka == town:
                    district_town[district] = shown.title()
        for spelling in sorted(counter):
            taluka, how = matched[spelling]
            review.append([district, spelling.title(), counter[spelling], names[district][spelling].title(),
                           taluka.names[0] if taluka is not None else "", how])
    return names, review, district_town


def _finish(raw: list[dict], skipped: Counter, geocoder) -> tuple[list[list], dict]:
    """Shared tail: settle taluka spellings, place every base, and number vehicles that have no number."""
    spellings: dict[str, Counter] = defaultdict(Counter)
    for record in raw:
        if record["taluka"]:
            spellings[record["district"]][record["taluka"]] += 1
    if geocoder is None:  # no public list to match against: merge spellings that are alike
        names, review = {district: taluka_names(counter) for district, counter in spellings.items()}, []
        district_town = {}
    else:
        names, review, district_town = settle_talukas(spellings, geocoder)
    merged = sorted((district, spelling, name) for district, mapping in names.items()
                    for spelling, name in mapping.items() if spelling != name)

    rows, audit, counters, levels = [], [], Counter(), Counter()
    for record in raw:
        service, district, base = record["service"], record["district"], record["base"]
        counters[service] += 1
        taluka_source = "list"
        if record["taluka"]:
            name = names[district][record["taluka"]].title()
        else:
            # No taluka on record: use the taluka whose headquarters is nearest to where the base is found.
            name, taluka_source = _nearest_taluka(geocoder, district, record["names"], names[district]), "nearest"
            if name == "Not Stated" and district in district_town:
                # A city base found on no list: it is taken to be in the taluka of the district town.
                name, taluka_source = district_town[district], "district town"
        if geocoder is None:
            (lat, lon), level = invented_base_position(district, name, base), "invented"
        else:
            located = geocoder.locate(district, name, record["names"])
            lat, lon, level = located.lat, located.lon, located.level
            if level != "place":
                # Several bases share a taluka or district point. Spread them up to 2 km so each can be seen.
                rng = _seeded(district, name, base)
                lat, lon = _offset(lat, lon, rng.uniform(0.3, 2.0), rng.uniform(0, 360))
            audit.append([service, district, name, base, level, located.matched, round(located.similarity, 2)])
        levels[(service, level)] += 1
        vehicle_no = record.get("vehicle_no") or f"{service}-{counters[service]:04d}"
        rows.append([vehicle_no, service, district, name, base, round(lat, 5), round(lon, 5), record["status"], level,
                     record.get("vehicle_type", ""), record.get("area", ""), record.get("gps", ""), taluka_source,
                     record.get("reason", "")])

    notes = {"counts": dict(counters), "skipped": dict(skipped), "merged_spellings": merged,
             "talukas": len({(row[2], row[3]) for row in rows}), "levels": dict(levels), "audit": audit,
             "taluka_matching": review,
             "taluka_by_nearest": sum(1 for row in rows if row[-2] == "nearest")}
    return rows, notes


def _nearest_taluka(geocoder, district: str, place_names: list[str], names: dict[str, str]) -> str:
    talukas = sorted({name.title() for name in names.values()})
    if geocoder is None or not talukas:
        return "Not Stated"
    from .engine import straight_km

    found = geocoder.locate(district, "", place_names)
    points = [(taluka, geocoder.taluka_point(district, taluka)) for taluka in talukas]
    points = [(taluka, point) for taluka, point in points if point is not None]
    if found.level != "place" or not points:
        return "Not Stated"
    return min(points, key=lambda item: straight_km(found.lat, found.lon, item[1].lat, item[1].lon))[0]


def build_fleet(inventory_xlsx: Path, list_108_xlsx: Path, geocoder=None) -> tuple[list[list], dict]:
    """Fleet from the two older lists, which hold no 108 vehicle numbers (ids are then invented).

    Returns fleet rows (FLEET_COLUMNS + EXTRA_COLUMNS) and notes on what was assumed.
    With a ``geocoder`` each base is placed by its village or town name. Without one, positions are invented.
    """
    from openpyxl import load_workbook  # only this step needs the spreadsheet library

    from .geocode import place_from_base_name

    raw, skipped = [], Counter()
    sheet = load_workbook(inventory_xlsx, read_only=True, data_only=True).worksheets[0]
    # Columns: 1 District, 2 Taluka, 4 Institute Name, 5 Location, 6 Vehicle Number, 15 Status.
    for row in sheet.iter_rows(min_row=3, values_only=True):
        if not row or not row[6]:
            continue
        district = district_name(row[1])
        if district is None or not _text(row[2]):
            skipped["102 rows with unknown district or empty taluka"] += 1
            continue
        base = ", ".join(part for part in (_text(row[4]), _text(row[5])) if part)
        raw.append({"service": "102", "district": district, "taluka": _text(row[2]).upper(), "base": base,
                    "status": _road_status(row[15]), "names": [_text(row[5])]})  # Location = village

    sheet = load_workbook(list_108_xlsx, read_only=True, data_only=True).worksheets[0]
    # Columns: 1 District, 2 Taluka, 3 Name Of Base Location. One row is one ambulance.
    for row in sheet.iter_rows(min_row=2, values_only=True):
        if not row or not row[1]:
            continue
        district = district_name(row[1])
        if district is None or not _text(row[2]):
            skipped["108 rows with unknown district or empty taluka"] += 1
            continue
        raw.append({"service": "108", "district": district, "taluka": _text(row[2]).upper(), "base": _text(row[3]),
                    "status": "UNKNOWN", "names": place_from_base_name(_text(row[3]))})
    return _finish(raw, skipped, geocoder)


def build_fleet_from_drive(inventory_nov_xlsx: Path, data_108_xlsx: Path, list_108_xlsx: Path,
                           geocoder=None) -> tuple[list[list], dict]:
    """Fleet from the department's shared Transport folder: real vehicle numbers for both services.

    102: the 'Ambulances' sheet of the November inventory (district, taluka, institute, location, vehicle
         number, type, road status and reason, GPS fitted). 'Vehicle User Name' and every other column are not read (SC-04).
    108: the vehicle file (reg_no, district, base_location, type, area). It has no taluka, so the taluka comes
         from the 937 base-location list by base name; where the name is not found, from the nearest taluka HQ.
    """
    from difflib import SequenceMatcher

    from openpyxl import load_workbook

    from .geocode import place_from_base_name

    raw, skipped, seen = [], Counter(), set()
    workbook = load_workbook(inventory_nov_xlsx, read_only=True, data_only=True)
    sheet = next(ws for ws in workbook.worksheets if ws.title.strip().upper().startswith("AMBULANCES"))
    # Columns: 3 District, 4 Taluka, 6 Institute Name, 7 Location, 8 Vehicle Number, 11 Type, 21 Status,
    # 22 Off Road Reason, 23 GPS.
    for row in sheet.iter_rows(values_only=True):
        if not row or len(row) < 22 or not re.search(r"\d", str(row[8] or "")):
            continue  # header and blank rows
        if "VEHICLE" in str(row[8]).upper():
            continue  # the header gives an example number
        district, vehicle_no = district_name(row[3]), _registration(row[8])
        if district is None or not _text(row[4]):
            skipped["102 rows with unknown district or empty taluka"] += 1
            continue
        if vehicle_no in seen:
            skipped["102 rows repeating a vehicle number"] += 1
            continue
        seen.add(vehicle_no)
        base = ", ".join(part for part in (_text(row[6]), _text(row[7])) if part)
        raw.append({"service": "102", "district": district, "taluka": _text(row[4]).upper(), "base": base,
                    "status": _road_status(row[21]), "names": [_text(row[7])], "vehicle_no": vehicle_no,
                    "vehicle_type": _text(row[11]), "gps": _gps(row[23] if len(row) > 23 else None),
                    "reason": _off_road_reason(row[21], row[22] if len(row) > 22 else None)})

    key = lambda value: re.sub(r"[^A-Z0-9]", "", _text(value).upper())
    talukas_by_base: dict[str, dict[str, str]] = defaultdict(dict)
    sheet = load_workbook(list_108_xlsx, read_only=True, data_only=True).worksheets[0]
    for row in sheet.iter_rows(min_row=2, values_only=True):
        if row and row[1] and district_name(row[1]) and _text(row[2]):
            talukas_by_base[district_name(row[1])][key(row[3])] = _text(row[2]).upper()

    sheet = load_workbook(data_108_xlsx, read_only=True, data_only=True).worksheets[0]
    # Columns: 0 reg_no, 1 district, 2 base_location, 5 type (ALS/BLS), 6 area (Rural/Urban).
    for row in sheet.iter_rows(min_row=2, values_only=True):
        if not row or not row[0]:
            continue
        district, vehicle_no = district_name(row[1]), _registration(row[0])
        if district is None:
            skipped["108 rows with unknown district"] += 1
            continue
        if vehicle_no in seen:
            skipped["108 rows repeating a vehicle number"] += 1
            continue
        seen.add(vehicle_no)
        known = talukas_by_base.get(district, {})
        base_key = key(row[2])
        taluka = known.get(base_key, "")
        if not taluka and known:
            best = max(known, key=lambda other: SequenceMatcher(None, base_key, other).ratio())
            if SequenceMatcher(None, base_key, best).ratio() >= 0.85:
                taluka = known[best]
        raw.append({"service": "108", "district": district, "taluka": taluka, "base": _text(row[2]),
                    "status": "UNKNOWN", "names": place_from_base_name(_text(row[2])), "vehicle_no": vehicle_no,
                    "vehicle_type": _text(row[5]).upper(), "area": _text(row[6]).title()})
    return _finish(raw, skipped, geocoder)
