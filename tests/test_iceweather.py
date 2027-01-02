import base64
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from iceweather import analysis, report, sources, sun
from iceweather.__main__ import load_config
from iceweather.store import Store

NOW = datetime(2026, 12, 22, 23)
STATIONS, SITES = load_config()


def rows(temps, rain=0.0, snow=0.0):
    start = NOW - timedelta(hours=len(temps) - 1)
    return [{"when": start + timedelta(hours=i), "t": t, "rain": rain, "snow": snow} for i, t in enumerate(temps)]


class StoreTest(unittest.TestCase):
    def test_saving_twice_updates_without_duplicates_or_lost_values(self):
        s = Store(":memory:")
        s.save_obs(1, [{"time": "2026-12-22T01:00", "t": -1, "r": 2.0}])
        s.save_obs(1, [{"time": "2026-12-22T01:00", "t": -2, "r": None}])
        got = s.obs(1, "2026-12-22T00:00", "2026-12-22T23:00")
        self.assertEqual(len(got), 1)
        self.assertEqual((got["2026-12-22T01:00"]["t"], got["2026-12-22T01:00"]["r"]), (-2, 2.0))


class SourceTest(unittest.TestCase):
    def test_vedur_null_rain_stays_missing(self):
        row = sources.parse_vedur([{"station": 1685, "time": "2026-12-22T23:00:00", "t": 2.2, "r": None}])[0]
        self.assertEqual((row["time"], row["t"], row["r"]), ("2026-12-22T23:00", 2.2, None))


    def test_met_norway_steps_become_hours(self):
        def entry(time, t, **ahead):
            return {"time": time, "data": {"instant": {"details": {"air_temperature": t}},
                                           **{k: {"details": {"precipitation_amount": v}} for k, v in ahead.items()}}}
        got = sources.parse_met_norway({"properties": {"timeseries": [
            entry("2026-12-25T11:00:00Z", 0, next_1_hours=1.5, next_6_hours=9),
            entry("2026-12-25T12:00:00Z", -1, next_6_hours=6.0),
            entry("2026-12-25T18:00:00Z", -7)]}})
        self.assertEqual([r["time"][11:13] for r in got], ["11", "12", "13", "14", "15", "16", "17", "18"])
        self.assertEqual([r["t"] for r in got][:4], [0, -1, -2, -3])
        self.assertEqual([r.get("precip") for r in got][:4], [None, 1.5, 1.0, 1.0])


class SunTest(unittest.TestCase):
    def test_reykjavik_noon_height(self):
        # Solar noon height is 90 - latitude + declination.
        best = max(sun.position(datetime(2026, 6, 21) + timedelta(minutes=m), 64.13, -21.9)
                   for m in range(0, 1440, 2))
        self.assertAlmostEqual(best[0], 90 - 64.13 + 23.44, delta=0.1)
        self.assertAlmostEqual(best[1], 180, delta=1)

    def test_north_faces_get_no_midwinter_sun_and_south_faces_get_more_in_march(self):
        site = {s["id"]: s for s in SITES}
        self.assertEqual(sum(sun.sun_by_hour(site["mulafjall"], datetime(2026, 12, 22))), 0)
        march = datetime(2027, 3, 15)
        self.assertGreater(sum(sun.sun_by_hour(site["brynjudalur-s"], march)),
                           sum(sun.sun_by_hour(site["brynjudalur-n"], march)) + 3)


class AnalysisTest(unittest.TestCase):
    def test_zone_limits(self):
        self.assertEqual([analysis.zone_of(t) for t in (-10, -9.9, -3, 0, 0.1, 3, 3.1)],
                         ["brittle", "cold", "cold", "mild", "thaw", "thaw", "warm"])

    def test_temperature_between_stations_follows_inversion(self):
        self.assertAlmostEqual(analysis.at_elevation((-8, 0), (-4, 800), 400), -6)
        self.assertAlmostEqual(analysis.at_elevation((0, 0), None, 1000), -6.5)
        self.assertIsNone(analysis.at_elevation(None, None, 100))

    def test_ice_states(self):
        def label(temps, rain=0.0):
            return analysis.assess(rows(temps, rain), NOW)["label"]
        self.assertEqual(label([-8] * 240), "Good freeze")
        self.assertEqual(label([2] * 120 + [-5] * 120), "Building")
        self.assertEqual(label([-5] * 200 + [2] * 14), "Thawing")
        self.assertEqual(label([-5] * 160 + [2] * 80), "Falling apart")
        self.assertEqual(label([-0.5] * 240), "Too little frost")
        self.assertEqual(label([-5] * 200 + [None] * 40), "Not enough data")

    def test_cooling_warning_has_two_strengths(self):
        def papers(temps):
            return [c["papers"] for c in analysis.assess(rows(temps), NOW)["warnings"]]
        self.assertEqual(papers([-1] * 230 + [-7] * 10), [])
        self.assertEqual(papers([-1] * 230 + [-9] * 10), [["weiss2011"]])
        self.assertEqual(papers([-1] * 230 + [-12] * 10), [["montagnat2010", "weiss2011"]])
        # A front that arrived in the night counts in full the evening after.
        self.assertEqual(papers([2] * 214 + [-4] * 3 + [-10] * 23), [["montagnat2010", "weiss2011"]])
        self.assertEqual(papers([2] * 190 + [-10] * 50), [])

    def test_character(self):
        def levels(temps, snow=0.0):
            return {c["name"]: c["level"] for c in analysis.assess(rows(temps, snow=snow), NOW)["character"]}
        self.assertEqual(levels([-4] * 240), {"Airy": 0, "Brittle": 0, "Thin": 1})
        # Two cold hours do not chill the ice, a cold day does.
        self.assertLess(levels([-4] * 238 + [-14] * 2)["Brittle"], 2)
        self.assertEqual(levels([-4] * 216 + [-14] * 24)["Brittle"], 2)
        self.assertEqual(levels([-4] * 240, snow=0.1)["Airy"], 2)
        self.assertEqual(levels([-4] * 140 + [1] * 8 + [-4] * 92)["Airy"], 1)
        self.assertEqual(levels([-4] * 200 + [1] * 20 + [-4] * 20)["Airy"], 2)
        # A thaw from before the present ice formed does not count.
        self.assertEqual(levels([-1] * 20 + [5] * 100 + [-4] * 100)["Airy"], 0)

    def test_every_statement_has_a_known_kind_and_source(self):
        papers = json.loads((Path(analysis.__file__).parent / "papers.json").read_text("utf-8"))
        used = set()
        for temps in ([-1] * 230 + [-14] * 24, [-8] * 240, [-5] * 160 + [2] * 80, [-20] * 240, [-5] * 200 + [1] * 14 + [-5] * 9):
            got = analysis.assess(rows(temps, rain=1, snow=1), NOW)
            for c in got["reasons"] + got["warnings"] + [w for t in got["character"] for w in t["why"]]:
                self.assertIn(c["kind"], ("paper", "derived", "guess"))
                if c["kind"] == "paper":
                    self.assertTrue(c["papers"], c["text"])
                used.update(c["papers"])
        self.assertLessEqual(used, set(papers))

    def test_guides_are_found_by_climb(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(report.load_guides(folder), {})
            for name in ("glymsgil.pdf", "glymsgil-2.jpg", "glymsgil-10.jpg", "brynjudalur-n-1.jpg"):
                (Path(folder) / name).write_bytes(name.encode())
            guides = report.load_guides(folder)
        self.assertEqual(set(guides), {"glymsgil", "brynjudalur-n"})
        self.assertEqual([base64.b64decode(p.partition(",")[2]) for p in guides["glymsgil"]], [b"glymsgil-2.jpg", b"glymsgil-10.jpg"])

    def test_climbs_are_inside_the_maps(self):
        west, south, east, north = report.load_maps()[0]["bounds"]
        for place in [*SITES, *STATIONS.values()]:
            self.assertTrue(west < place["lon"] < east and south < place["lat"] < north, place["name"])

    def test_full_run(self):
        store = Store(":memory:")
        start = datetime(2026, 12, 12)
        site = SITES[0]
        for h in range(16 * 24):
            time = analysis.key(start + timedelta(hours=h))
            if start + timedelta(hours=h) <= NOW:
                store.save_obs(1685, [{"time": time, "t": -2, "tx": -1, "tn": -3}])
                store.save_obs(1590, [{"time": time, "t": -6, "tx": -5, "tn": -7}])
            store.save_model(site["id"], [{"time": time, "t": -5, "precip": 0.1, "cloud": 50, "gust": 9}])
        store.set_fetched("Open-Meteo", analysis.key(NOW))
        got = analysis.analyse(store, site, STATIONS, NOW)
        first, future = got["days"][0], got["days"][-1]
        self.assertEqual(len(got["days"]), 16)
        self.assertEqual(sum(first["zones"].values()), 24)
        self.assertAlmostEqual(first["snow"], 24 * 0.1 * 0.7)
        self.assertEqual(first["rain"], 0)
        # Forecast is moved to match the stations: about -3 at this height, not -5.
        self.assertAlmostEqual(future["max"], -3, delta=0.1)
        page = report.render([got], STATIONS, analysis.gauge_totals(store, NOW), NOW, ["<b>x</b>"])
        self.assertNotIn("<b>x</b>", page)

    def test_backup_forecast_replaces_an_old_one(self):
        store, site = Store(":memory:"), SITES[0]
        start = NOW.replace(hour=0) - timedelta(days=10)
        for h in range(16 * 24):
            when = start + timedelta(hours=h)
            time = analysis.key(when)
            if when <= NOW:
                store.save_obs(1685, [{"time": time, "t": 0, "fg": 7}])
                store.save_obs(1596, [{"time": time, "r": 0.2}])
            store.save_model(site["id"], [{"time": time, "t": 9, "precip": 5, "cloud": 50, "gust": 30}])
            store.save_backup(site["id"], [{"time": time, "t": -8, "precip": 0.1, "cloud": 50}])
        store.set_fetched("Open-Meteo", analysis.key(NOW - timedelta(days=1)))
        store.set_fetched("MET Norway", analysis.key(NOW))
        got = analysis.analyse(store, site, STATIONS, NOW)
        self.assertEqual(got["forecast"]["source"], "MET Norway")
        self.assertAlmostEqual(got["days"][-1]["min"], -8)
        # The first forecast hour stays close to the stations.
        first = next(h for h in got["hourly"] if h["forecast"])
        self.assertGreater(first["t"], -2.5)
        # Today was only forecast by the old run, so it uses the gauge and the station's gusts.
        self.assertEqual(got["gauge_hours"], 24)
        self.assertEqual(got["days"][10]["gust"], 7)

    def test_backup_correction_is_learned_from_old_forecasts(self):
        self.assertIsNone(analysis.learn_line([(-10, -3)] * 10))
        start, slope = analysis.learn_line([(-t, 1 - 0.4 * t) for t in range(12)] * 5)
        self.assertAlmostEqual(start, 1)
        self.assertAlmostEqual(slope, 0.4)

    def test_new_climb_borrows_the_correction_of_a_climb_at_similar_height(self):
        store = Store(":memory:")
        old, new = SITES[0], {**SITES[0], "id": "new", "elevation": SITES[0]["elevation"] + 50}
        high = {**new, "elevation": SITES[0]["elevation"] + 500}
        for h in range(-100, 100):
            time = analysis.key(NOW + timedelta(hours=h))
            if h <= 0:
                store.save_obs(1685, [{"time": time, "t": h % 5 - 4}])
                store.save_obs(1590, [{"time": time, "t": h % 5 - 4}])
                store.save_backup(old["id"], [{"time": time, "t": 2 * (h % 5 - 4)}])
            else:
                store.save_backup("new", [{"time": time, "t": -8}])
        store.set_fetched("MET Norway", analysis.key(NOW))
        rows, forecast = analysis.hourly(store, new, STATIONS, NOW, [old, new])
        self.assertEqual(forecast["lender"], old["name"])
        self.assertAlmostEqual(next(r["model_t"] for r in rows if r["forecast"]), -4)
        self.assertIsNone(analysis.hourly(store, high, STATIONS, NOW, [old, high])[1]["lender"])

    def test_empty_history_is_unknown(self):
        got = analysis.analyse(Store(":memory:"), SITES[0], STATIONS, NOW)
        self.assertEqual(got["now"]["status"], "unknown")
        self.assertIsNone(got["days"][0]["max"])
        self.assertIsNone(got["days"][0]["rain"])


if __name__ == "__main__":
    unittest.main()
