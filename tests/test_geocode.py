"""Geocoding by village name, on an invented place list. No real data (SC-04)."""
import unittest

from presence.engine import straight_km
from presence.geocode import Geocoder, Place, name_key, place_from_base_name

ANCHORS = {"Testpur": (19.00, 75.00), "Otherpur": (21.00, 79.00)}


def place(name, lat, lon, kind="village", district=""):
    return Place(name, name_key(name), lat, lon, kind, district)


PLACES = [
    place("Alphanagar", 19.30, 75.30, "town"),  # taluka headquarters, about 46 km from the district HQ
    place("Shendurni", 19.35, 75.35),
    place("Kasola", 19.25, 75.20),
    place("Kasola", 21.10, 79.10),  # same name in another district
    place("Wadgaon", 19.40, 75.25),
    place("Farville", 19.90, 76.20),  # same district, but 100+ km from Alphanagar
    place("Betagaon", 19.05, 74.70, "adm3", "Testpur"),
    place("Jalgaon Road", 19.33, 75.31, "hamlet"),
]


class NameTest(unittest.TestCase):
    def test_common_spelling_differences_give_the_same_key(self):
        self.assertEqual(name_key("Akkalkuwa"), name_key("AKKALKUVA"))
        self.assertEqual(name_key("Phulambri"), name_key("Fulambri"))
        self.assertEqual(name_key("Chandur Rly"), name_key("Chandur Railway"))
        self.assertEqual(name_key("Wadgav"), name_key("Vadgaon"))

    def test_the_place_is_the_words_before_the_facility_type(self):
        self.assertEqual(place_from_base_name("Khodala Primary Health Center"), ["Khodala"])
        self.assertEqual(place_from_base_name("Mohit Wadgaon Rural Hospital"), ["Mohit Wadgaon", "Mohit"])
        self.assertEqual(place_from_base_name("Rural Hospital"), [])


class LocateTest(unittest.TestCase):
    def setUp(self):
        self.geocoder = Geocoder(PLACES, ANCHORS)

    def test_village_found_by_name_near_its_taluka(self):
        found = self.geocoder.locate("Testpur", "Alphanagar", ["Shendurni"])
        self.assertEqual((found.level, found.lat, found.lon), ("place", 19.35, 75.35))

    def test_a_close_spelling_is_accepted(self):
        found = self.geocoder.locate("Testpur", "Alphanagar", ["Shendurani"])
        self.assertEqual((found.level, found.matched), ("place", "Shendurni"))
        self.assertLess(found.similarity, 1.0)

    def test_the_same_village_name_in_another_district_is_not_used(self):
        found = self.geocoder.locate("Testpur", "Alphanagar", ["Kasola"])
        self.assertLess(straight_km(found.lat, found.lon, 19.25, 75.20), 0.1)

    def test_a_village_far_from_the_taluka_is_not_used(self):
        found = self.geocoder.locate("Testpur", "Alphanagar", ["Farville"])
        self.assertEqual((found.level, found.matched), ("taluka", "Alphanagar"))

    def test_unknown_village_falls_back_to_the_taluka_headquarters(self):
        found = self.geocoder.locate("Testpur", "Alphanagar", ["Nowhere Khurd"])
        self.assertEqual((found.level, found.lat, found.lon), ("taluka", 19.30, 75.30))

    def test_unknown_taluka_and_village_fall_back_to_the_district(self):
        found = self.geocoder.locate("Testpur", "Zetapur", ["Nowhere Khurd"])
        self.assertEqual((found.level, (found.lat, found.lon)), ("district", ANCHORS["Testpur"]))

    def test_a_base_in_the_taluka_town_sits_on_the_taluka_headquarters(self):
        found = self.geocoder.locate("Testpur", "Alphanagar", ["ALPHANAGAR"])
        self.assertEqual((found.level, found.lat, found.lon), ("place", 19.30, 75.30))

    def test_a_shortened_name_must_match_exactly(self):
        # "Wadgaonkar Peth" is not found; the shortened "Wadgaonkar" is close to "Wadgaon" but not equal.
        found = self.geocoder.locate("Testpur", "Alphanagar", ["Wadgaonkar Peth", "Wadgaonkar"])
        self.assertEqual(found.level, "taluka")
        found = self.geocoder.locate("Testpur", "Alphanagar", ["Wadgaon Peth Extension", "Wadgaon"])
        self.assertEqual((found.level, found.matched), ("place", "Wadgaon"))

    def test_taluka_named_after_the_district_uses_the_district_headquarters(self):
        found = self.geocoder.taluka_point("Testpur", "Testpur (Rural)")
        self.assertEqual((found.lat, found.lon), ANCHORS["Testpur"])

    def test_taluka_record_with_a_district_is_used_inside_that_district_only(self):
        self.assertEqual(self.geocoder.taluka_point("Testpur", "Betagaon").matched, "Betagaon")
        self.assertIsNone(self.geocoder.taluka_point("Otherpur", "Betagaon"))


if __name__ == "__main__":
    unittest.main()
