"""Geocoding by village name, on an invented place list. No real data (SC-04)."""
import unittest

from collections import Counter

from presence.engine import straight_km
from presence.fleet import settle_talukas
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


# An invented district with four official talukas. "Vasapur" is listed under two spellings at one position.
TALUKAS = [
    place("Vasapur", 19.40, 72.80, "adm3", "Coastpur"),
    place("Wasapur", 19.40, 72.80, "adm3", "Coastpur"),
    place("Dahapur", 19.97, 72.73, "adm3", "Coastpur"),
    place("Dahegaon", 19.60, 73.20, "adm3", "Coastpur"),
    place("Coastpur", 19.70, 72.77, "adm3", "Coastpur"),
    place("Nalgaon", 19.42, 72.82),  # a town inside Vasapur taluka
    place("Vasapur", 21.00, 79.00, "adm3", "Otherpur"),  # the same name in another district
]
TALUKA_ANCHORS = {"Coastpur": (19.70, 72.77), "Otherpur": (21.00, 79.00)}


class TalukaMatchTest(unittest.TestCase):
    """Department spellings of a taluka are matched to the public taluka list (README, assumption A3)."""

    def setUp(self):
        self.geocoder = Geocoder(TALUKAS, TALUKA_ANCHORS)

    def matched(self, spelling):
        taluka, how = self.geocoder.match_taluka("Coastpur", spelling)
        return (taluka.names if taluka else None), how

    def test_spellings_at_one_position_are_one_official_taluka(self):
        self.assertEqual([t.names for t in self.geocoder.official_talukas("Coastpur")],
                         [("Vasapur", "Wasapur"), ("Dahegaon",), ("Coastpur",), ("Dahapur",)])

    def test_an_official_spelling_is_exact(self):
        self.assertEqual(self.matched("WASAPUR"), (("Vasapur", "Wasapur"), "exact"))
        self.assertEqual(self.matched("Vasapoor"), (("Vasapur", "Wasapur"), "exact"))  # oo and u are one sound

    def test_a_few_letters_out_is_close(self):
        self.assertEqual(self.matched("Vasapor"), (("Vasapur", "Wasapur"), "close"))

    def test_an_added_word_is_part(self):
        self.assertEqual(self.matched("Vasapur Virar"), (("Vasapur", "Wasapur"), "part"))

    def test_the_districts_own_name_is_the_taluka_of_the_district_town(self):
        self.assertEqual(self.matched("Coastpur HQ")[0], ("Coastpur",))
        self.assertEqual(self.geocoder.district_town_taluka("Coastpur").names, ("Coastpur",))

    def test_a_town_is_put_in_the_nearest_taluka(self):
        self.assertEqual(self.matched("Nalgaon"), (("Vasapur", "Wasapur"), "nearby"))

    def test_a_spelling_between_two_talukas_is_not_guessed(self):
        # One letter from each of two talukas: it must not be given to either.
        geocoder = Geocoder([place("Ramapur", 19.1, 75.1, "adm3", "Testpur"),
                             place("Ramadur", 19.4, 75.4, "adm3", "Testpur")], ANCHORS)
        self.assertEqual(geocoder.match_taluka("Testpur", "Ramaxur"), (None, "unmatched"))
        self.assertEqual(geocoder.match_taluka("Testpur", "Ramapurr")[1], "close")

    def test_an_unknown_name_is_reported_unmatched(self):
        self.assertEqual(self.matched("Zzyzx"), (None, "unmatched"))

    def test_spellings_of_one_taluka_share_one_name_and_every_spelling_is_reported(self):
        spellings = {"Coastpur": Counter({"VASAPOR": 5, "VASAPUR VIRAR": 2, "WASAPUR": 1, "DAHAPUR": 4, "ZZYZX": 1})}
        names, review, district_town = settle_talukas(spellings, self.geocoder)
        # The officially spelt name wins over the commoner misspelling.
        self.assertEqual({names["Coastpur"][s] for s in ("VASAPOR", "VASAPUR VIRAR", "WASAPUR")}, {"WASAPUR"})
        self.assertEqual(names["Coastpur"]["ZZYZX"], "ZZYZX")  # kept as it is, not dropped
        self.assertEqual(len(review), 5)
        self.assertEqual({row[1]: row[5] for row in review},
                         {"Vasapor": "close", "Vasapur Virar": "part", "Wasapur": "exact", "Dahapur": "exact",
                          "Zzyzx": "unmatched"})
        self.assertEqual(district_town["Coastpur"], "Coastpur")


if __name__ == "__main__":
    unittest.main()
