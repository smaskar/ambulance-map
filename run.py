"""Ambulance presence pilot: proof of concept on the department's own data.

    python3 run.py all        everything below, in order
    python3 run.py gazetteer  output/places.csv: public place names, downloaded once (needs the internet)
    python3 run.py prepare    output/fleet.csv: the 102 and 108 fleets, bases placed by village name
    python3 run.py fuel       output/fuel_by_vehicle.csv: fuel-card activity per vehicle
    python3 run.py report     output/index.html (the map and district status) and taluka_summary.csv

The hourly presence check needs hourly position and status, which no department file holds yet.
When the operators supply it (formats in templates/):
    python3 run.py report --readings real_readings.csv --measured

To see the hourly check working on invented movement (a demonstration, clearly marked, written
to output/demo/ so it never replaces the page on real data):
    python3 run.py simulate
    python3 run.py report --readings output/demo/simulated_readings.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

from presence import files, fleet as fleet_builder, simulate as simulator
from presence.engine import Rules

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / "output"  # git-ignored by the repository's own rules
# The department's files: a Doc/ folder beside this script, else the Doc/ folder of the dashboard repository
# this pilot started in. Either way the folder is git-ignored and never committed.
DOC = HERE / "Doc" if (HERE / "Doc").exists() else HERE.parent.parent / "Doc"


def _one(pattern: str) -> Path:
    matches = sorted(DOC.glob(pattern))
    if len(matches) != 1:
        sys.exit(f"Expected one file matching Doc/{pattern}, found {len(matches)}.")
    return matches[0]


def _month_in(file_name: str) -> str:
    """'November 2026' from a name such as '102 Ambulance Inventory Nov.2026.xlsx'; empty when it has no month."""
    months = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
              "November", "December"]
    found = re.search(r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[ ._-]*((?:19|20)\d{2})", file_name, re.I)
    if not found:
        return ""
    return f"{next(m for m in months if m.lower().startswith(found.group(1).lower()))} {found.group(2)}"


def gazetteer(_args) -> None:
    """Download two public place lists once and combine them. No fleet data is sent anywhere."""
    import urllib.parse
    import urllib.request
    import zipfile

    from presence import geocode

    def fetch(url: str, target: Path, data: bytes | None = None) -> None:
        if target.exists():
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(url, data=data, headers={"User-Agent": "geocode-poc/0.1", "Accept": "*/*"})
        with urllib.request.urlopen(request, timeout=400) as response:
            target.write_bytes(response.read())
        print(f"  downloaded {target.name}")

    geonames, osm = OUTPUT / "geonames", OUTPUT / "osm"
    fetch("https://download.geonames.org/export/dump/IN.zip", geonames / "IN.zip")
    fetch("https://download.geonames.org/export/dump/admin2Codes.txt", geonames / "admin2Codes.txt")
    if not (geonames / "IN.txt").exists():
        with zipfile.ZipFile(geonames / "IN.zip") as archive:
            archive.extract("IN.txt", geonames)
    query = ('[out:csv(::id,::lat,::lon,name,"name:en",place;true;"\\t")][timeout:300];'
             'area["ISO3166-2"="IN-MH"]->.a;node["place"~"^(city|town|village|hamlet|suburb)$"](area.a);out;')
    fetch("https://overpass-api.de/api/interpreter", osm / "places_mh.csv",
          urllib.parse.urlencode({"data": query}).encode())
    rows = geocode.build_places(osm / "places_mh.csv", geonames / "IN.txt", geonames / "admin2Codes.txt")
    files.write_rows(OUTPUT / "places.csv", geocode.PLACE_COLUMNS, rows)
    print(f"places.csv: {len(rows)} place names for Maharashtra")


def prepare(_args) -> None:
    from presence import geocode

    geocoder = None
    if (OUTPUT / "places.csv").exists():
        geocoder = geocode.Geocoder(geocode.load_places(OUTPUT / "places.csv"), fleet_builder.DISTRICT_ANCHORS)
    else:
        print("No places.csv: base positions will be invented. Run 'python3 run.py gazetteer' first to geocode.")
    drive = DOC / "drive-transport"
    if (drive / "102 Ambulance Inventory Nov.2026.xlsx").exists() and (drive / "108 ambulance data.xlsx").exists():
        print("Fleet source: the shared Transport folder (November inventory, 108 vehicle file).")
        sources = {"road_status_as_of": _month_in("102 Ambulance Inventory Nov.2026.xlsx")}
        rows, notes = fleet_builder.build_fleet_from_drive(drive / "102 Ambulance Inventory Nov.2026.xlsx",
                                                           drive / "108 ambulance data.xlsx",
                                                           _one("Taluka*937*.xlsx"), geocoder)
    else:
        print("Fleet source: the older lists in Doc/ (no 108 vehicle numbers; ids are invented).")
        sources = {"road_status_as_of": ""}
        rows, notes = fleet_builder.build_fleet(_one("1)*working*Ambulance*.xlsx"), _one("Taluka*937*.xlsx"),
                                                geocoder)
    files.write_rows(OUTPUT / "fleet.csv", files.FLEET_COLUMNS + fleet_builder.EXTRA_COLUMNS, rows)
    if notes["taluka_by_nearest"]:
        print(f"  108 bases not in the base list, taluka taken from the nearest taluka HQ: {notes['taluka_by_nearest']}")
    files.write_rows(OUTPUT / "geocode_audit.csv",
                     ["service", "district", "taluka", "base", "level", "matched_place", "similarity"], notes["audit"])
    print(f"fleet.csv: {notes['counts']} in {notes['talukas']} talukas")
    print(f"  positions: {dict(sorted(notes['levels'].items()))}")
    print(f"  skipped: {notes['skipped'] or 'none'}")
    print(f"  taluka spellings merged: {len(notes['merged_spellings'])}")
    unmatched = [row for row in notes["taluka_matching"] if row[5] == "unmatched"]
    if unmatched:
        print(f"  taluka spellings not found in the public taluka list: {len(unmatched)} (see taluka_matching.csv)")
    files.write_rows(OUTPUT / "taluka_matching.csv",
                     ["district", "spelling", "ambulances", "treated_as", "official_name", "how"],
                     notes["taluka_matching"])
    (OUTPUT / "merged_taluka_spellings.csv").unlink(missing_ok=True)  # replaced by taluka_matching.csv
    (OUTPUT / "sources.json").write_text(json.dumps(sources, indent=1), encoding="utf-8")


def fuel(_args) -> None:
    """output/fuel_by_vehicle.csv from the fuel-card export, when it is in Doc/drive-transport."""
    from presence import fuel as fuel_reader

    source = DOC / "drive-transport" / "1-15 Nov 26.xlsx"
    if not source.exists():
        print("No fuel-card export found; skipping.")
        return
    transactions, _period = fuel_reader.read_transactions(source)
    rows = fuel_reader.summarise(transactions)
    files.write_rows(OUTPUT / "fuel_by_vehicle.csv", fuel_reader.FUEL_COLUMNS, rows)
    days = sorted(at.date() for _vehicle, at, _litres, _odometer in transactions)
    print(f"fuel_by_vehicle.csv: {len(transactions)} transactions, {len(rows)} vehicles, {days[0]} to {days[-1]}")


def simulate(_args) -> None:
    """Demonstration only: invent a week of hourly readings. Never part of 'all'."""
    fleet, errors = files.load_fleet(OUTPUT / "fleet.csv")
    if errors:
        sys.exit(f"fleet.csv has {len(errors)} bad rows; first: {errors[0]}")
    with open(OUTPUT / "fleet.csv", newline="", encoding="utf-8") as handle:
        off_road = {row["vehicle_no"] for row in csv.DictReader(handle) if row["inventory_status"] == "OFF_ROAD"}
    rows = simulator.simulate(fleet, off_road)
    target = OUTPUT / "demo" / "simulated_readings.csv"
    files.write_rows(target, files.READING_COLUMNS, rows)
    print(f"{target.relative_to(HERE)}: {len(rows)} INVENTED readings for {len(fleet)} ambulances")
    print("To see the hourly check on them (written to output/demo/, apart from the real page):")
    print("  python3 run.py report --readings output/demo/simulated_readings.csv")


def report(args) -> None:
    from presence import report as reporter

    rules = Rules(service_floors=(("108", args.floor_108),))
    readings = Path(args.readings) if args.readings else None
    simulated = bool(readings) and not args.measured
    # Anything not measured is written apart, so the page on real data is never overwritten by a demonstration.
    target = OUTPUT / "demo" if simulated else OUTPUT
    print(reporter.build(Path(args.fleet), readings, target, rules, simulated=simulated))
    print(f"  written to {target.relative_to(HERE)}/index.html")


def everything(args) -> None:
    gazetteer(args)
    prepare(args)
    fuel(args)
    report(args)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=["all", "gazetteer", "prepare", "fuel", "simulate", "report"])
    parser.add_argument("--fleet", default=str(OUTPUT / "fleet.csv"))
    parser.add_argument("--readings", default=None,
                        help="hourly readings file; without it the report shows fleet data only")
    parser.add_argument("--floor-108", type=float, default=0.50, help="108 floor as a fraction (default 0.50)")
    parser.add_argument("--measured", action="store_true",
                        help="the readings are real tracking data; removes the 'simulated' warning")
    args = parser.parse_args()
    steps = {"all": everything, "gazetteer": gazetteer, "prepare": prepare, "fuel": fuel, "simulate": simulate,
             "report": report}
    steps[args.step](args)


if __name__ == "__main__":
    main()
