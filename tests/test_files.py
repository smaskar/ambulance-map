"""Input files: bad rows are reported, templates stay loadable, taluka spellings merge safely."""
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from presence import files
from presence.engine import Rules, evaluate, hourly_checks
from presence.fleet import district_name, invented_base_position, taluka_names
from presence.simulate import simulate

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"


def write(text: str) -> Path:
    handle = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8")
    handle.write(text)
    handle.close()
    return Path(handle.name)


class LoadTest(unittest.TestCase):
    def test_templates_load_without_errors(self):
        fleet, fleet_errors = files.load_fleet(TEMPLATES / "fleet_template.csv")
        readings, reading_errors = files.load_readings(TEMPLATES / "readings_template.csv")
        self.assertEqual((len(fleet), fleet_errors), (3, []))
        self.assertEqual((len(readings), reading_errors), (4, []))

    def test_bad_fleet_rows_are_reported_not_dropped(self):
        path = write("vehicle_no,service,district,taluka,base_name,base_lat,base_lon\n"
                     "A1,108,D,T,B,19.0,75.0\n"
                     "A1,108,D,T,B,19.0,75.0\n"  # duplicate
                     "A2,109,D,T,B,19.0,75.0\n"  # unknown service
                     "A3,102,D,,B,19.0,75.0\n"  # no taluka
                     "A4,102,D,T,B,north,75.0\n"  # not a number
                     "A5,102,D,T,B,190.0,75.0\n")  # out of range
        fleet, errors = files.load_fleet(path)
        self.assertEqual([a.vehicle_no for a in fleet], ["A1"])
        self.assertEqual([e.row for e in errors], [3, 4, 5, 6, 7])

    def test_bad_reading_rows_are_reported_not_dropped(self):
        path = write("vehicle_no,at,lat,lon,status\n"
                     "A1,2026-11-23T10:00:00,19.0,75.0,free\n"  # lower case is accepted
                     "A1,yesterday,19.0,75.0,FREE\n"
                     "A1,2026-11-23T11:00:00,19.0,75.0,RESTING\n"
                     ",2026-11-23T11:00:00,19.0,75.0,FREE\n")
        readings, errors = files.load_readings(path)
        self.assertEqual(len(readings), 1)
        self.assertEqual(readings[0].status, "FREE")
        self.assertEqual([e.row for e in errors], [3, 4, 5])


class FleetNamesTest(unittest.TestCase):
    def test_old_and_new_district_names_resolve_to_one(self):
        self.assertEqual(district_name("AHMEDNAGAR"), "Ahilyanagar")
        self.assertEqual(district_name(" ahilyanagar "), "Ahilyanagar")
        self.assertIsNone(district_name("Atlantis"))

    def test_close_spellings_merge_to_the_commonest(self):
        names = taluka_names(Counter({"AKOT": 5, "AAKOT": 1, "TELHARA": 3}))
        self.assertEqual(names, {"AKOT": "AKOT", "AAKOT": "AKOT", "TELHARA": "TELHARA"})

    def test_different_talukas_with_similar_names_stay_apart(self):
        names = taluka_names(Counter({"MUKHED": 4, "MUDKHED": 3, "CHANDUR BAZAR": 2, "CHANDUR RAILWAY": 2}))
        self.assertEqual(len(set(names.values())), 4)

    def test_invented_positions_are_stable(self):
        self.assertEqual(invented_base_position("Pune", "Haveli", "PHC X"),
                         invented_base_position("Pune", "Haveli", "PHC X"))


class SimulationTest(unittest.TestCase):
    def test_same_seed_gives_the_same_week_and_off_road_never_counts(self):
        fleet, _ = files.load_fleet(TEMPLATES / "fleet_template.csv")
        first = simulate(fleet, {"MH00XX0002"}, hours=48)
        self.assertEqual(first, simulate(fleet, {"MH00XX0002"}, hours=48))
        path = write("vehicle_no,at,lat,lon,status\n" + "\n".join(",".join(map(str, row)) for row in first) + "\n")
        readings, errors = files.load_readings(path)
        self.assertEqual(errors, [])
        rows = evaluate(fleet, readings, hourly_checks(readings[0].at, 48), Rules())
        self.assertTrue(all(row.present.get("102", 0) == 0 for row in rows))


if __name__ == "__main__":
    unittest.main()
