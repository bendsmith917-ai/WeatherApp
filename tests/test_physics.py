import unittest

from iceweather import physics as p


def frost(degree_days, t=-5.0):
    return [t] * round(degree_days * 24 / -t)


class GrowthTest(unittest.TestCase):
    def test_no_frost_no_ice(self):
        self.assertEqual(p.thickness_range([3.0] * 48), {"low": 0.0, "high": 0.0, "ceiling": 0.0})

    def test_sheet_depends_on_degree_days_not_on_how_cold_each_hour_was(self):
        self.assertAlmostEqual(p.sheet(frost(60, -5), 20), p.sheet(frost(60, -15), 20), places=9)

    def test_sheet_slows_down_but_wet_surface_does_not(self):
        self.assertLess(p.sheet(frost(60), 20), 2 * p.sheet(frost(30), 20))
        self.assertAlmostEqual(p.wet_surface(frost(60), 20), 2 * p.wet_surface(frost(30), 20))

    def test_long_growth_approaches_the_stefan_law(self):
        stefan = (2 * p.CONDUCTIVITY * 1000 * 86400 / (p.DENSITY * p.LATENT)) ** 0.5
        self.assertAlmostEqual(p.sheet(frost(1000), 1e6), stefan, places=4)

    def test_sheet_matches_small_steps_of_the_rate(self):
        thickness, steps = 0.0, 100
        for _ in range(48 * steps):
            thickness += p._rate(-8, thickness, 20) * p.HOUR / steps
        self.assertAlmostEqual(p.sheet([-8] * 48, 20), thickness, places=4)

    def test_range_is_ordered_after_a_thaw(self):
        r = p.thickness_range(frost(30) + [6.0] * 48)
        self.assertLessEqual(r["low"], r["high"])

    def test_thaw_undoes_frost_faster_on_thick_ice(self):
        self.assertAlmostEqual(p.thaw_weight(0, 20), 1)
        self.assertAlmostEqual(p.thaw_weight(0.111, 20), 2)


class QualityTest(unittest.TestCase):
    def test_mild_cold_is_clear_and_hard_cold_on_thin_windy_ice_is_not(self):
        self.assertEqual(p.bubbles(-5, 0.05, p.CALM), "clear")
        self.assertEqual(p.bubbles(-20, 0.0, p.WINDY), "mixed")
        self.assertEqual(p.bubbles(-40, 0.0, p.WINDY), "bubbly")
        self.assertIsNone(p.bubbles(1, 0.05, p.CALM))

    def test_ice_trails_the_air_and_never_passes_zero(self):
        inside = p.ice_temperature([5.0] * 10 + [-12.0] * 8)
        self.assertEqual(inside[9], 0)
        self.assertAlmostEqual(inside[-1], -12 * (1 - 1 / 2.718281828), places=6)

    def test_cooling_uses_the_window_and_the_order(self):
        self.assertEqual(p.cooling([6, -9]), {"drop": 15, "seen": "collapse"})
        self.assertEqual(p.cooling([4, -3])["seen"], "crack")
        self.assertIsNone(p.cooling([-9, 6])["seen"])
        self.assertIsNone(p.cooling([0] + [-5] * 30 + [-10], hours=24)["seen"])

    def test_brittle_cooling_and_rain(self):
        self.assertAlmostEqual(p.BRITTLE_COOLING, 6.79, places=2)
        self.assertLess(p.rain_melt(10, 3), 0.5)


if __name__ == "__main__":
    unittest.main()
