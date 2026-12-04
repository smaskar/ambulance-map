"""Recomputes the rule by hand on small synthetic fleets. No real data (SC-04)."""
import math
import unittest
from datetime import datetime, timedelta

from presence.engine import (AWAY_BUSY, AWAY_FREE, BUSY, BUSY_NEAR, FREE, NO_READING, OFF_ROAD, OFF_ROAD_OUT,
                             PRESENT, Ambulance, Reading, Rules, classify, evaluate, hourly_checks, straight_km,
                             summarise)

NOON = datetime(2026, 11, 23, 12, 0)
BASE = (19.0, 75.0)
KM_PER_DEGREE_LAT = 111.195


def ambulance(number, service="102", taluka="Alpha", district="Testpur"):
    return Ambulance(number, service, district, taluka, "Base " + number, *BASE)


def reading(number, status=FREE, straight=0.0, at=NOON):
    """A reading ``straight`` km due north of the base."""
    return Reading(number, at, BASE[0] + straight / KM_PER_DEGREE_LAT, BASE[1], status)


class DistanceTest(unittest.TestCase):
    def test_haversine_matches_a_known_distance(self):
        # Pune to Mumbai is about 120 km in a straight line.
        self.assertAlmostEqual(straight_km(18.5204, 73.8567, 19.0760, 72.8777), 120, delta=3)

    def test_road_distance_is_straight_line_times_the_factor(self):
        rules = Rules()
        # 30 km straight is 39 km by road: inside. 31 km straight is 40.3 km by road: outside.
        self.assertEqual(classify(ambulance("A"), reading("A", straight=30), rules), PRESENT)
        self.assertEqual(classify(ambulance("A"), reading("A", straight=31), rules), AWAY_FREE)

    def test_a_different_road_factor_moves_the_boundary(self):
        self.assertEqual(classify(ambulance("A"), reading("A", straight=31), Rules(road_factor=1.0)), PRESENT)


class ClassifyTest(unittest.TestCase):
    def test_every_outcome(self):
        rules, amb = Rules(), ambulance("A")
        self.assertEqual(classify(amb, reading("A", FREE, 5), rules), PRESENT)
        self.assertEqual(classify(amb, reading("A", BUSY, 5), rules), BUSY_NEAR)
        self.assertEqual(classify(amb, reading("A", FREE, 60), rules), AWAY_FREE)
        self.assertEqual(classify(amb, reading("A", BUSY, 60), rules), AWAY_BUSY)
        self.assertEqual(classify(amb, reading("A", OFF_ROAD, 0), rules), OFF_ROAD_OUT)
        self.assertEqual(classify(amb, None, rules), NO_READING)

    def test_an_unknown_status_is_never_present(self):
        self.assertEqual(classify(ambulance("A"), reading("A", "CREW_BREAK", 0), Rules()), BUSY_NEAR)


class PooledRuleTest(unittest.TestCase):
    def fleet(self):
        # Ten ambulances in one taluka: six on 102, three on 108, one on 104.
        return ([ambulance(f"102-{n}", "102") for n in range(6)]
                + [ambulance(f"108-{n}", "108") for n in range(3)]
                + [ambulance("104-0", "104")])

    def test_three_of_ten_present_meets_thirty_percent_exactly(self):
        readings = [reading("102-0"), reading("102-1"), reading("104-0")]
        readings += [reading(f"102-{n}", BUSY) for n in range(2, 6)]
        readings += [reading(f"108-{n}", BUSY) for n in range(3)]
        (row,) = evaluate(self.fleet(), readings, [NOON])
        self.assertEqual(row.assigned, {"102": 6, "108": 3, "104": 1})
        self.assertEqual(row.present, {"102": 2, "104": 1})
        self.assertAlmostEqual(row.share(), 0.30)
        self.assertTrue(row.met(Rules()))
        # No 108 ambulance is present, so the 108 check fails even though the pooled check passes.
        self.assertEqual(row.share("108"), 0.0)
        self.assertFalse(row.met(Rules(), "108"))

    def test_two_of_ten_present_fails(self):
        readings = [reading("102-0"), reading("108-0")]
        (row,) = evaluate(self.fleet(), readings, [NOON])
        self.assertAlmostEqual(row.share(), 0.20)
        self.assertFalse(row.met(Rules()))

    def test_off_road_and_silent_ambulances_stay_in_the_total(self):
        # Four present, three off road, three with no reading at all: 4 of 10, not 4 of 4.
        readings = [reading(f"102-{n}") for n in range(4)]
        readings += [reading(f"108-{n}", OFF_ROAD) for n in range(3)]
        (row,) = evaluate(self.fleet(), readings, [NOON])
        self.assertAlmostEqual(row.share(), 0.40)
        self.assertEqual(row.outcomes[("108", OFF_ROAD_OUT)], 3)
        self.assertEqual(row.outcomes[("102", NO_READING)], 2)
        self.assertEqual(row.outcomes[("104", NO_READING)], 1)

    def test_free_but_far_and_near_but_busy_do_not_count(self):
        readings = [reading("102-0", FREE, 60), reading("102-1", BUSY, 2), reading("102-2", FREE, 2)]
        (row,) = evaluate(self.fleet(), readings, [NOON])
        self.assertEqual(row.present, {"102": 1})


class Service108RuleTest(unittest.TestCase):
    def test_floor_of_half_on_two_and_three_ambulances(self):
        rules = Rules()
        two = [ambulance("a", "108", "Two"), ambulance("b", "108", "Two")]
        three = [ambulance(x, "108", "Three") for x in "cde"]
        rows = evaluate(two + three, [reading("a"), reading("c")], [NOON], rules)
        by_taluka = {row.taluka: row for row in rows}
        self.assertTrue(by_taluka["Two"].met(rules, "108"))  # 1 of 2 = 50%
        self.assertFalse(by_taluka["Three"].met(rules, "108"))  # 1 of 3 = 33%

    def test_single_ambulance_taluka_fails_whenever_it_is_on_a_case(self):
        fleet = [ambulance("solo", "108", "Solo")]
        checks = hourly_checks(NOON, 4)
        readings = [reading("solo", FREE, at=checks[0]), reading("solo", BUSY, at=checks[1]),
                    reading("solo", BUSY, at=checks[2]), reading("solo", FREE, at=checks[3])]
        (summary,) = summarise(evaluate(fleet, readings, checks))
        self.assertEqual(summary.services["108"].met, 2)
        self.assertEqual(summary.services["108"].checks, 4)
        self.assertAlmostEqual(summary.services["108"].met_share, 0.5)
        self.assertFalse(summary.services["108"].always_met)

    def test_a_taluka_without_108_has_no_108_check(self):
        rows = evaluate([ambulance("a", "102")], [reading("a")], [NOON])
        self.assertIsNone(rows[0].met(Rules(), "108"))
        self.assertEqual(summarise(rows)[0].services, {})

    def test_the_108_floor_is_a_setting(self):
        fleet = [ambulance(x, "108") for x in "abc"]
        (row,) = evaluate(fleet, [reading("a")], [NOON])
        self.assertFalse(row.met(Rules(), "108"))
        self.assertTrue(row.met(Rules(service_floors=(("108", 0.33),)), "108"))


class GroupingAndTimeTest(unittest.TestCase):
    def test_talukas_are_checked_separately(self):
        fleet = [ambulance("a", taluka="Alpha"), ambulance("b", taluka="Beta")]
        rows = evaluate(fleet, [reading("a")], [NOON])
        self.assertEqual({row.taluka: row.share() for row in rows}, {"Alpha": 1.0, "Beta": 0.0})

    def test_same_taluka_name_in_two_districts_is_two_talukas(self):
        fleet = [ambulance("a", district="East"), ambulance("b", district="West")]
        self.assertEqual(len(evaluate(fleet, [], [NOON])), 2)

    def test_a_check_uses_the_latest_reading_of_the_past_hour(self):
        fleet = [ambulance("a")]
        early = reading("a", BUSY, at=NOON - timedelta(minutes=50))
        late = reading("a", FREE, at=NOON - timedelta(minutes=5))
        self.assertEqual(evaluate(fleet, [late, early], [NOON])[0].present, {"102": 1})

    def test_a_stale_or_future_reading_is_not_used(self):
        fleet = [ambulance("a")]
        stale = reading("a", FREE, at=NOON - timedelta(hours=1))
        future = reading("a", FREE, at=NOON + timedelta(minutes=1))
        (row,) = evaluate(fleet, [stale, future], [NOON])
        self.assertEqual(row.outcomes, {("102", NO_READING): 1})

    def test_readings_for_unknown_vehicles_are_ignored(self):
        (row,) = evaluate([ambulance("a")], [reading("ghost")], [NOON])
        self.assertEqual(row.share(), 0.0)


class SummaryTest(unittest.TestCase):
    def test_summary_recomputes_from_hourly_rows(self):
        fleet = [ambulance(str(n)) for n in range(4)]
        checks = hourly_checks(NOON, 3)
        # Hour 0: 4 present. Hour 1: 2 present. Hour 2: 1 present (25%, below the floor).
        readings = [reading(str(n), at=checks[0]) for n in range(4)]
        readings += [reading(str(n), at=checks[1]) for n in range(2)]
        readings += [reading("0", at=checks[2])]
        (summary,) = summarise(evaluate(fleet, readings, checks))
        self.assertEqual((summary.pooled.checks, summary.pooled.met), (3, 2))
        self.assertAlmostEqual(summary.pooled.worst_share, 0.25)
        self.assertTrue(math.isclose(summary.pooled.mean_share, (1.0 + 0.5 + 0.25) / 3))


if __name__ == "__main__":
    unittest.main()
