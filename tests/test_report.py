"""The page, end to end, on invented fleets. No real data (SC-04)."""
import csv
import json
import re
import shutil
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from presence import files, fuel, report
from presence.engine import NO_READING, PRESENT, Ambulance, Reading, Rules, outcomes_at
from presence.fleet import EXTRA_COLUMNS

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"

# vehicle_no, service, district, taluka, base, lat, lon, road status, placed, type, area, gps, taluka source,
# off-road reason
FLEET = [
    ["MH00AA0001", "102", "Exampur", "North", "PHC Alpha", 19.10, 75.20, "ON_ROAD", "place", "Ambulance", "", "YES", "list", ""],
    ["MH00AA0002", "102", "Exampur", "North", "PHC Alpha", 19.10, 75.20, "OFF_ROAD", "place", "Ambulance", "", "NO", "list", "Under repair"],
    ["MH00AA0003", "102", "Exampur", "South", "PHC Beta", 18.90, 75.10, "OFF_ROAD", "taluka", "Ambulance", "", "UNKNOWN", "list", "Accident"],
    ["MH00AA0004", "108", "Exampur", "North", "Alpha Rural Hospital", 19.12, 75.22, "UNKNOWN", "place", "BLS", "Rural", "", "list", ""],
    ["MH00AA0005", "102", "Otherpur", "East", "PHC Gamma", 20.50, 77.00, "ON_ROAD", "place", "Ambulance", "", "YES", "list", ""],
    ["MH00AA0006", "102", "Otherpur", "East", "PHC Delta", 20.52, 77.02, "OFF_ROAD", "place", "Ambulance", "", "YES", "list", ""],
]


def embedded(page: Path) -> dict:
    return json.loads(re.search(r"const DATA = (\{.*?\});\n", page.read_text(encoding="utf-8"), re.S).group(1))


class FleetOnlyTest(unittest.TestCase):
    """The department's lists alone: road status is shown, presence is not."""

    def setUp(self):
        self.output = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.output, ignore_errors=True)
        files.write_rows(self.output / "fleet.csv", files.FLEET_COLUMNS + EXTRA_COLUMNS, FLEET)
        files.write_rows(self.output / "fuel_by_vehicle.csv", fuel.FUEL_COLUMNS, [
            ["MH00AA0001", 2, 60.0, "2026-11-02T09:00:00", "2026-11-06T09:00:00", 400, 100.0],
            ["MH00AA0005", 1, 30.0, "2026-11-10T09:00:00", "2026-11-10T09:00:00", "", ""],
            ["MH00ZZ9999", 1, 30.0, "2026-11-01T09:00:00", "2026-11-15T09:00:00", "", ""],  # not an ambulance
        ])
        self.text = report.build(self.output / "fleet.csv", None, self.output, Rules())
        self.data = embedded(self.output / "index.html")

    def test_no_presence_figure_is_produced_without_readings(self):
        self.assertFalse(self.data["live"])
        self.assertIn("data awaited", self.text)
        self.assertEqual(self.data["states"], report.FLEET_STATES)
        self.assertNotIn("share", self.data["talukas"][0])

    def test_state_and_district_counts_come_from_the_inventory(self):
        self.assertEqual(self.data["state"]["n"], [5, 1, 0])
        self.assertEqual(self.data["state"]["k"], [2, 3, 1])  # on road, off road, not reported
        exampur = next(d for d in self.data["districts"] if d["name"] == "Exampur")
        self.assertEqual((exampur["n"], exampur["k"], exampur["talukas"]), ([3, 1, 0], [1, 2, 1], 2))
        self.assertEqual(exampur["ks"], {"102": [1, 2, 0], "108": [0, 0, 1]})
        self.assertEqual(exampur["gps"], [1, 1, 1])
        self.assertEqual(exampur["kinds"], [["BLS", 1]])

    def test_each_base_and_service_is_one_geofence_coloured_by_road_status(self):
        colours = {site[3]: (site[5], site[6], site[7]) for site in self.data["sites"]}
        self.assertEqual(colours["PHC Alpha"], ("102", [1, 1, 0], 1))  # one of two off road
        self.assertEqual(colours["PHC Beta"], ("102", [0, 1, 0], 2))  # all off road
        self.assertEqual(colours["PHC Gamma"], ("102", [1, 0, 0], 0))  # all on road
        self.assertEqual(colours["Alpha Rural Hospital"], ("108", [0, 0, 1], 3))  # not reported
        self.assertEqual(self.data["rules"]["ringKm"], 30.8)

    def test_talukas_and_districts_carry_a_colour_and_a_position_for_their_map_circle(self):
        by_name = {t["t"]: t for t in self.data["talukas"]}
        self.assertEqual((by_name["North"]["c"], by_name["South"]["c"], by_name["East"]["c"]), (1, 2, 1))
        self.assertEqual({d["name"]: d["c"] for d in self.data["districts"]}, {"Exampur": 1, "Otherpur": 1})
        self.assertEqual((by_name["East"]["lat"], by_name["East"]["lon"]), (20.51, 77.01))
        self.assertEqual(self.data["talukaLegend"], report.FLEET_LEGEND)

    def test_off_road_reasons_are_counted_at_every_level(self):
        # An off-road ambulance with no reason in the inventory is counted as "Reason not stated", never dropped.
        self.assertEqual(self.data["state"]["why"], [["Accident", 1], ["Reason not stated", 1], ["Under repair", 1]])
        exampur = next(d for d in self.data["districts"] if d["name"] == "Exampur")
        self.assertEqual(exampur["why"], [["Accident", 1], ["Under repair", 1]])
        by_name = {t["t"]: t for t in self.data["talukas"]}
        self.assertEqual((by_name["North"]["why"], by_name["South"]["why"]), ([["Under repair", 1]], [["Accident", 1]]))
        reasons = {site[3]: site[8] for site in self.data["sites"]}
        self.assertEqual(reasons["PHC Alpha"], [["Under repair", 1]])
        self.assertEqual(reasons["PHC Gamma"], [])
        for group in [self.data["state"], *self.data["districts"], *self.data["talukas"]]:
            self.assertEqual(sum(count for _, count in group["why"]), group["k"][1])  # every off-road ambulance has one

    def test_each_base_carries_what_is_known_of_the_facility(self):
        facility = {site[3]: site[9] for site in self.data["sites"]}
        # kind, vehicle types, GPS fitted (yes, no, not stated), area, ambulances that used the fuel card,
        # and the end of each ambulance's number with its state
        self.assertEqual(facility["PHC Alpha"], ["", [["Ambulance", 2]], [1, 1, 0], "", 1, [["0001", 0], ["0002", 1]]])
        self.assertEqual(facility["Alpha Rural Hospital"], ["", [["BLS", 1]], [0, 0, 0], "Rural", 0, [["0004", 2]]])
        self.assertEqual(report.facility_kind("PHC, Aina"), "Primary Health Centre")
        self.assertEqual(report.facility_kind("sdh, Jawhar"), "Sub District Hospital")
        self.assertEqual(report.facility_kind("Civil Hospital, Thane"), "")  # already in words
        self.assertEqual(report.facility_kind("XYZ, Somewhere"), "")  # an unknown short form is not guessed

    def test_names_are_tidied_for_the_page_only_where_the_meaning_is_certain(self):
        self.assertEqual(report.shown_taluka("Exampur(Urban)"), "Exampur (Urban)")
        self.assertEqual(report.shown_taluka("Exampur (Rural)"), "Exampur (Rural)")
        self.assertEqual(report.shown_base("PHC, ALPHA NAGAR"), "PHC, Alpha Nagar")
        self.assertEqual(report.shown_base("PHC, Alpha"), "PHC, Alpha")
        # Without a comma the capitals may be a short form, and three letters may be one too.
        self.assertEqual(report.shown_base("ALPHA PHC"), "ALPHA PHC")
        self.assertEqual(report.shown_base("RH, ABC"), "RH, ABC")

    def test_the_page_has_the_header_with_its_logo_and_a_footer(self):
        page = (self.output / "index.html").read_text(encoding="utf-8")
        self.assertIn('alt="National Health Mission"', page)
        self.assertIn('src="data:image/png;base64,', page)  # the logo travels inside the page
        self.assertNotIn("/*LOGO*/", page)
        self.assertIn("National Health Mission, Government of Maharashtra", page)
        self.assertIn('<footer class="band colophon">', page)
        self.assertNotIn('id="other-view"', page)  # the link to the demonstration lives in the footer now

    def test_the_status_month_is_shown_only_when_the_prepare_step_recorded_it(self):
        self.assertIsNone(self.data["statusAsOf"])
        (self.output / "sources.json").write_text('{"road_status_as_of": "November 2026"}', encoding="utf-8")
        report.build(self.output / "fleet.csv", None, self.output, Rules())
        self.assertEqual(embedded(self.output / "index.html")["statusAsOf"], "November 2026")

    def test_fuel_is_counted_for_fleet_vehicles_only(self):
        self.assertEqual(self.data["state"]["fuel"], [2, 0, 0])
        self.assertEqual(self.data["state"]["n"][0], 5)
        self.assertEqual(self.data["fuelPeriod"], "1 to 15 Nov 2026")  # the period of the whole file
        self.assertIsNone(self.data["state"]["kmDay"])  # one distance is too few for a median

    def test_a_vehicle_number_reaches_the_page_only_as_its_last_four_characters(self):
        page = (self.output / "index.html").read_text(encoding="utf-8")
        self.assertNotRegex(page, r"MH00[A-Z]{2}\d{4}")
        for row in FLEET:
            self.assertNotIn(row[0], page)
            self.assertNotIn(row[0][:-4], page)  # nor the part that is hidden
        self.assertEqual(report.number_ending("MH-14 cl 0423"), "0423")
        self.assertEqual(report.number_ending("108-0007"), "")  # made up by the prepare step, not a registration
        self.assertEqual(report.number_ending("MH1234"), "")  # too short to hide most of it
        self.assertEqual(report.number_ending("MH14A423"), "423")  # an older number with three digits
        self.assertEqual(report.number_ending("MH14CL0423 not in use"), "0423")  # a note typed after the number
        self.assertEqual(report.number_ending("Not allotted"), "")  # not a registration at all
        self.assertEqual(report.number_ending(""), "")

    def test_the_taluka_file_matches_the_page(self):
        with open(self.output / "taluka_summary.csv", newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        north = next(row for row in rows if row["taluka"] == "North")
        self.assertEqual((north["ambulances_102"], north["on_road"], north["off_road"], north["status_not_reported"]),
                         ("2", "1", "1", "1"))
        self.assertEqual(north["off_road_reasons"], "Under repair: 1")


class WithReadingsTest(unittest.TestCase):
    """Hourly readings supplied: the page shows the latest hourly check."""

    def setUp(self):
        self.output = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.output, ignore_errors=True)

    def test_status_is_the_latest_hourly_check(self):
        text = report.build(TEMPLATES / "fleet_template.csv", TEMPLATES / "readings_template.csv", self.output,
                            Rules(), simulated=True)
        data = embedded(self.output / "index.html")
        self.assertIn("SIMULATED", text)
        self.assertTrue(data["live"] and data["simulated"])
        self.assertEqual((data["checks"], data["check"]), (2, "Mon 23 Nov 2026, 11:00"))
        # At 11:00 the 108 ambulance is on a case 24 km by road from its base; the other two sent nothing
        # in the hour before the check.
        self.assertEqual(data["state"]["k"], [0, 1, 0, 0, 2])
        north = next(t for t in data["talukas"] if t["t"] == "North Taluka")
        self.assertEqual((north["share"], north["met"], north["met108"]), (0.0, False, False))
        self.assertEqual((north["c"], data["talukaLegend"][2]), (2, "Below the pooled floor"))
        south = next(t for t in data["talukas"] if t["t"] == "South Taluka")
        self.assertEqual(south["c"], 3)  # nothing heard from its only ambulance
        # Reasons come from the inventory; with readings the inventory is not the status source.
        self.assertEqual((data["state"]["why"], data["statusAsOf"]), ([], None))

    def test_the_real_page_and_the_simulated_demonstration_link_to_each_other(self):
        real = lambda: report.build(TEMPLATES / "fleet_template.csv", None, self.output, Rules())
        real()
        self.assertIsNone(embedded(self.output / "index.html")["otherView"])  # no demonstration built yet
        report.build(TEMPLATES / "fleet_template.csv", TEMPLATES / "readings_template.csv", self.output / "demo",
                     Rules(), simulated=True)
        self.assertEqual(embedded(self.output / "demo" / "index.html")["otherView"], "../index.html")
        real()
        self.assertEqual(embedded(self.output / "index.html")["otherView"], "demo/index.html")

    def test_outcomes_at_gives_each_ambulance_its_state_at_one_check(self):
        fleet = [Ambulance("A", "108", "D", "T", "Base", 19.0, 75.0), Ambulance("B", "102", "D", "T", "Base", 19.0, 75.0)]
        readings = [Reading("A", datetime(2026, 11, 23, 9, 30), 19.0, 75.0, "FREE"),
                    Reading("B", datetime(2026, 11, 23, 7, 0), 19.0, 75.0, "FREE")]  # too old for the 10:00 check
        self.assertEqual(outcomes_at(fleet, readings, datetime(2026, 11, 23, 10, 0)), {"A": PRESENT, "B": NO_READING})


class FuelTest(unittest.TestCase):
    def test_distance_needs_two_odometer_entries_a_day_apart(self):
        day = lambda d, h=9: datetime(2026, 11, d, h)
        rows = {row[0]: row for row in fuel.summarise([
            ("GOOD", day(2), 30.0, 1000.0), ("GOOD", day(6), 30.0, 1400.0),
            ("SAMEDAY", day(2), 30.0, 1000.0), ("SAMEDAY", day(2, 18), 30.0, 1200.0),
            ("BACKWARDS", day(2), 30.0, 5000.0), ("BACKWARDS", day(6), 30.0, 4000.0),
            ("TYPO", day(2), 30.0, 1000.0), ("TYPO", day(4), 30.0, 91000.0),
            ("ONCE", day(2), 30.0, None),
        ])}
        self.assertEqual(rows["GOOD"][1:3] + rows["GOOD"][5:], [2, 60.0, 400, 100.0])
        for vehicle in ("SAMEDAY", "BACKWARDS", "TYPO", "ONCE"):
            self.assertEqual(rows[vehicle][5:], ["", ""], vehicle)


if __name__ == "__main__":
    unittest.main()
