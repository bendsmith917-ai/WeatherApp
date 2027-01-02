"""Turn hourly history into daily numbers and an ice estimate for each climb.

Every statement carries what is behind it: a paper, a calculation from published
numbers, or a guess. The papers are in papers.json and the ice physics in physics.py.
None of this says that a climb is safe.
"""
from datetime import datetime, timedelta
from statistics import linear_regression, pstdev

from . import physics
from .sun import sun_by_hour

HISTORY_DAYS = 10
BORROW_HEIGHT = 200       # most metres between climbs that share a correction, a guess
LEARN_HOURS = 48          # hours of old backup forecast needed to correct a new one
FORECAST_DAYS = 5
STANDARD_LAPSE = -6.5 / 1000  # °C per metre, used when only one station reports
MAX_LAPSE = 15 / 1000         # reject steeper differences than this between stations
GAUGES = {1596: "Þingvellir", 1578: "Skrauthólar"}

# Upper limit of each temperature zone in °C. An hour exactly on a limit is in the colder zone.
ZONES = [("brittle", "−10 or colder", "forming, brittle", -10.0), ("cold", "−10 to −3", "forming", -3.0),
         ("mild", "−3 to 0", "forming slowly", 0.0), ("thaw", "0 to +3", "thawing", 3.0),
         ("warm", "above +3", "thawing fast", float("inf"))]

# Guesses with no study behind them. Tune these against what you find on the climbs.
SCREW = 10.0             # cm of ice, about the length of a short ice screw
TOO_THIN = 5.0           # cm in the middle of the range, below which the ice is likely thin
THAWING_HOURS = 12       # hours above zero in the last 24 that count as thawing now
SNOW_IN_ICE = 5.0        # cm of new snow while the ice was forming
REFREEZE_HOURS = 6       # hours of thaw that leave holes when the ice freezes again
VOID_HOURS = 12          # hours of thaw in the last 72 that open gaps in the ice
COLD_ICE = -5.0          # °C in the ice, where it starts to feel brittle
RAIN_SHOWN = 5.0         # mm of rain in 48 h worth mentioning

# From papers.
BRITTLE_ICE = -10.0      # °C, a working definition of cold ice and not a tested limit [weiss2011]
WARM_SPELL = 72          # hours above zero, nights included, that are plainly unfavourable [weiss2011]

LEVELS = ["Low", "Some", "Likely"]


def key(when):
    return when.strftime("%Y-%m-%dT%H:%M")


def zone_of(t):
    return next(name for name, _, _, limit in ZONES if t <= limit)


def at_elevation(low, high, z):
    """Temperature at height z from (temperature, height) of a low and a high station.

    Using both stations hour by hour follows inversions, which a fixed lapse rate misses.
    """
    if low and high:
        lapse = (high[0] - low[0]) / (high[1] - low[1])
        lapse = max(-MAX_LAPSE, min(MAX_LAPSE, lapse))
        return low[0] + (z - low[1]) * lapse
    one = low or high
    return one[0] + (z - one[1]) * STANDARD_LAPSE if one else None


def rain_share(t):
    """Part of the precipitation that falls as rain: none at 0 °C, all at +2 °C."""
    return max(0.0, min(1.0, t / 2))


def learn_line(pairs):
    """(start, slope) that turns forecast temperatures into station ones, or None if there is too little to learn from.

    A straight line fits better than one fixed shift, because the backup is much too cold at these climbs when it
    predicts hard frost and nearly right around zero.
    """
    if len(pairs) < LEARN_HOURS or pstdev(f for f, _ in pairs) < 1:
        return None
    line = linear_regression([f for f, _ in pairs], [t for _, t in pairs])
    slope = max(0.0, min(1.0, line.slope))
    mean_f, mean_t = (sum(p[i] for p in pairs) / len(pairs) for i in (0, 1))
    return mean_t - slope * mean_f, slope


def borrowed_line(store, site, sites, stations, now):
    """(line, name) from the climb closest in height that has enough saved forecasts, or (None, None).

    In late December 2026 a line learned at one climb worked as well at others of similar height, but not at one
    450 m higher.
    """
    def apart(other):
        return abs(other["elevation"] - site["elevation"])
    for other in sorted((s for s in sites if s["id"] != site["id"] and apart(s) <= BORROW_HEIGHT), key=apart):
        start, end = key(now - timedelta(days=HISTORY_DAYS)), key(now)
        low, high = ([(store.obs(s, start, end), stations[s]["elevation"]) for s in other[k]] for k in ("low", "high"))

        def first(group, time):
            return next(((obs[time]["t"], z) for obs, z in group if obs.get(time, {}).get("t") is not None), None)
        pairs = [(row["t"], at_elevation(first(low, time), first(high, time), other["elevation"]))
                 for time, row in store.backup(other["id"], start, end).items() if row["t"] is not None]
        line = learn_line([p for p in pairs if p[1] is not None])
        if line:
            return line, other["name"]
    return None, None


def hourly(store, site, stations, now, sites=()):
    """One row per hour from the start of the history to the end of the forecast.

    sites are the climbs whose saved backup forecasts can stand in when this one has too few of its own.
    """
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start = today - timedelta(days=HISTORY_DAYS)
    end = today + timedelta(days=FORECAST_DAYS + 1) - timedelta(hours=1)
    obs = {s: store.obs(s, key(start), key(now)) for s in {*site["low"], *site["high"], *GAUGES}}
    model = store.model(site["id"], key(start), key(end))
    # Hours after the last fetch hold what was expected then, not what the model later settled on.
    fetched = store.fetched("Open-Meteo")
    source, made, backup, line, lender = "Open-Meteo", fetched, {}, None, None
    if store.fetched("MET Norway") > fetched:
        source, made = "MET Norway", store.fetched("MET Norway")
        backup = store.backup(site["id"], key(start), key(end))

    def reading(group, time, field):
        for s in group:
            value = obs[s].get(time, {}).get(field)
            if value is not None:
                return value, stations[s]["elevation"]
        return None

    rows = []
    when = start
    while when <= end:
        time = key(when)
        old = when <= now and time > fetched
        m = {} if old else (backup if backup and when > now else model).get(time, {})
        row = {"when": when, "forecast": when > now, "source": None, "model_t": m.get("t"),
               "cloud": m.get("cloud"), "gust": m.get("gust")}
        if old:
            wind = reading(site["low"], time, "fg")
            row["gust"] = wind[0] if wind else None
        for field in ("t", "tx", "tn"):
            row[field] = None if when > now else at_elevation(
                reading(site["low"], time, field), reading(site["high"], time, field), site["elevation"])
        if row["t"] is not None:
            row["source"] = "stations"
            row["tx"] = max(row["t"], row["tx"] if row["tx"] is not None else row["t"])
            row["tn"] = min(row["t"], row["tn"] if row["tn"] is not None else row["t"])
        row["precip"], row["gauge"] = m.get("precip"), False
        if row["precip"] is None and when <= now:
            gauge = reading(GAUGES, time, "r")
            if gauge:
                row["precip"], row["gauge"] = gauge[0], True
        rows.append(row)
        when += timedelta(hours=1)

    # Shift the model by how far off it has been here in the last 48 hours.
    recent = [r["t"] - r["model_t"] for r in rows
              if r["t"] is not None and r["model_t"] is not None and now - r["when"] < timedelta(hours=48)]
    bias = max(-4.0, min(4.0, sum(recent) / len(recent))) if len(recent) >= 12 else 0.0
    if backup:
        measured = [r for r in rows if r["when"] <= now and r["t"] is not None]
        line = learn_line([(backup[key(r["when"])]["t"], r["t"]) for r in measured
                           if backup.get(key(r["when"]), {}).get("t") is not None])
        if not line:
            line, lender = borrowed_line(store, site, sites, stations, now)
        if line:
            for r in rows:
                if r["forecast"] and r["model_t"] is not None:
                    r["model_t"] = line[0] + line[1] * r["model_t"]
        # Start from the stations and fade over to the forecast in a day.
        there = backup.get(key(now), {}).get("t")
        if there is not None and line:
            there = line[0] + line[1] * there
        here = [r["t"] for r in measured if now - r["when"] < timedelta(hours=3)]
        bias = here[-1] - there if here and there is not None else 0.0
    for r in rows:
        if r["t"] is None and r["model_t"] is not None:
            fade = max(0.0, 1 - (r["when"] - now) / timedelta(hours=24)) if backup else 1.0
            r["t"] = r["tx"] = r["tn"] = r["model_t"] + bias * fade
            r["source"] = "model"
        t, p = r["t"], r["precip"]
        r["rain"] = r["snow"] = None
        if t is not None and p is not None:
            r["rain"] = p * rain_share(t)
            r["snow"] = (p - r["rain"]) * 0.7  # cm of new snow per mm of water, as in Open-Meteo
    return rows, {"bias": round(bias, 1), "source": source, "made": made, "corrected": bool(line), "lender": lender}


def total(rows, field):
    values = [r[field] for r in rows if r[field] is not None]
    return sum(values) if values else None


def daily(site, rows):
    days = {}
    for r in rows:
        days.setdefault(r["when"].date(), []).append(r)
    out = []
    for date, hours in days.items():
        known = [r for r in hours if r["t"] is not None]
        zones = {name: 0 for name, *_ in ZONES}
        for r in known:
            zones[zone_of(r["t"])] += 1
        sun = sun_by_hour(site, datetime(date.year, date.month, date.day))
        clouds = [r["cloud"] for r in hours]
        gusts = [r["gust"] for r in hours if r["gust"] is not None]
        out.append({
            "date": date.isoformat(), "forecast_hours": sum(r["forecast"] for r in hours),
            "hours": len(known), "zones": zones,
            "max": max((r["tx"] for r in known), default=None),
            "min": min((r["tn"] for r in known), default=None),
            "rain": total(hours, "rain"), "snow": total(hours, "snow"),
            "gust": max(gusts, default=None), "sun": sum(sun),
            "sun_likely": None if None in clouds else sum(s * (1 - c / 100) for s, c in zip(sun, clouds)),
        })
    return out


def claim(kind, text, *papers):
    """One statement on the page. `kind` says what is behind it: paper, derived or guess."""
    return {"kind": kind, "text": text, "papers": list(papers)}


def degrees(t):
    return f"{t:.0f} °C".replace("-", "−")


def airy(ice):
    """Level 0 to 2 and reasons, from the hours since the present ice started to form."""
    level, why = 0, []
    snow = sum(r["snow"] or 0 for r in ice if r["t"] <= 0)
    if snow >= SNOW_IN_ICE:
        level += 2 if snow >= 3 * SNOW_IN_ICE else 1
        why.append(claim("paper", "Snow frozen into wet ice traps air.", "montagnat2010"))
        why.append(claim("guess", f"{snow:.0f} cm fell while it was forming. How much it takes is a guess."))

    # How fast the front froze, in the windy case, as that is the most likely to trap bubbles.
    thickness, fast = 0.0, 0
    for r in ice:
        fast += physics.bubbles(r["t"], thickness, physics.WINDY) in ("mixed", "bubbly")
        thickness = physics.sheet([r["t"]], physics.WINDY, thickness)
    if fast:
        level += 1
        why.append(claim("derived", f"It could have frozen fast enough to trap bubbles for {fast} hours, "
                         "by a limit measured in water tanks.", "bari1974"))

    # Count a thaw only if frost came back after it.
    thaws, run = 0, 0
    for r in ice:
        if r["t"] > 0:
            run += 1
        else:
            thaws += run >= REFREEZE_HOURS
            run = 0
    if thaws:
        level += 1
        why.append(claim("guess", f"It thawed and froze again {'once' if thaws == 1 else f'{thaws} times'}, "
                         "which may leave holes. No study was found."))
    recent = sum(r["t"] > 0 for r in ice[-72:])
    if recent >= VOID_HOURS:
        level += 1
        why.append(claim("paper", "Warm spells can open gaps behind the ice.", "gauthier2013"))
        why.append(claim("guess", f"It thawed for {recent} of the last 72 hours. How long it takes is a guess."))
    return min(2, level), why or [claim("guess", "Little snow and no long thaw while it was forming.")]


def brittle(ice_day):
    """Level 0 to 2 and reasons, from the last 24 hours of temperature inside the ice."""
    coldest = min(ice_day)
    why = [claim("derived", f"The ice itself got down to about {degrees(coldest)} in the last 24 hours. "
                 "It follows the air with a delay, measured on one pillar.", "weiss2011")]
    if coldest <= BRITTLE_ICE:
        why.append(claim("paper", "Researchers call ice below −10 °C cold, and cracks from a tool spread more easily "
                         "in it. It is not a tested limit.", "weiss2011"))
        return 2, why
    if coldest <= COLD_ICE:
        why.append(claim("guess", "Counting ice from −5 to −10 °C as partly brittle is a guess."))
        return 1, why
    why.append(claim("paper", "Ice near 0 °C can stretch and absorb stress.", "weiss2011"))
    return 0, why


def thin(cm):
    middle = (cm["low"] + cm["high"]) / 2
    level = 2 if middle < TOO_THIN else 0 if cm["low"] >= SCREW else 1
    return level, [
        claim("derived", f"The cold could have made {cm['low']:.0f} to {cm['high']:.0f} cm since the start of this history, "
              "if water kept running behind the ice. Less water means less ice.", "gauthier2013", "oerlemans2023"),
        claim("guess", f"The heat loss to the wind behind that range, and the limits of {TOO_THIN:.0f} and {SCREW:.0f} cm, are guesses.")]


def assess(rows, when):
    """Ice estimate at `when`, from every hour before it. Returns status, numbers and reasons."""
    past = [r for r in rows if r["when"] <= when]
    known = [r for r in past if r["t"] is not None]

    def last(hours):
        return [r for r in known if when - r["when"] < timedelta(hours=hours)]

    def thawing(hours):
        return sum(r["t"] > 0 for r in hours)

    day, warm = last(24), last(WARM_SPELL)
    if len(past) < 72 or len(known) < 0.8 * len(past) or len(last(48)) < 40:
        return {"status": "unknown", "label": "Not enough data", "warnings": [], "character": [], "cm": None,
                "reasons": [claim("derived", "Too many hours are missing.")]}

    temps = [r["t"] for r in known]
    cm = physics.thickness_range(temps)
    # The present ice dates from the last hour when wind and warmth could have melted all of it.
    thickness, first = 0.0, 0
    for i, t in enumerate(temps):
        thickness = physics.sheet([t], physics.WINDY, thickness)
        if thickness == 0:
            first = i
    thin_level, thin_why = thin(cm)

    if len(warm) >= 60 and thawing(warm) >= 0.95 * len(warm):
        status, label = "bad", "Falling apart"
        reasons = [claim("paper", "Three days above freezing, nights included, are plainly unfavourable.", "weiss2011")]
    elif thawing(day) >= THAWING_HOURS:
        status, label = "poor", "Thawing"
        reasons = [claim("guess", f"Above freezing for {thawing(day)} of the last 24 hours. The limit of "
                         f"{THAWING_HOURS} is a guess.")]
    else:
        status, label = [("good", "Good freeze"), ("fair", "Building"), ("poor", "Too little frost")][thin_level]
        reasons = [claim("paper", "Air temperature is the main control on growth, but real ice also needs water.",
                         "gauthier2013")]

    days = {}
    for r in known:
        days.setdefault(r["when"].date(), []).append(r["t"])
    frosty = sum(sum(d) / len(d) < 0 for d in days.values())
    reasons.append(claim("paper", f"{frosty} of {len(days)} days averaged below freezing. On one climb in New Hampshire "
                         "the number of such days said more about the season than how cold they were.", "voorhis2023"))
    rain = total(last(48), "rain") or 0.0
    if rain >= RAIN_SHOWN:
        reasons.append(claim("paper", f"About {rain:.0f} mm of rain in the last 48 hours. Rain harms mostly by swelling the "
                             "water behind the ice.", "gauthier2013"))

    warnings = []
    # Two days, so that a fall from yesterday evening to this morning is seen whole.
    fall = physics.cooling([r["t"] for r in last(48)], ending=len(day))
    if fall["seen"] == "collapse":
        warnings.append(claim("paper", f"The air cools by {degrees(fall['drop'])} within 24 hours. Free-standing pillars have "
                              "collapsed after cooling of more than 10 °C.", "montagnat2010", "weiss2011"))
    elif fall["seen"] == "crack":
        warnings.append(claim("paper", f"The air cools by {degrees(fall['drop'])} within 24 hours. A pillar cracked after "
                              "a 7 °C drop overnight.", "weiss2011"))

    traits = [("Airy", *airy(known[first:])), ("Brittle", *brittle(physics.ice_temperature(temps)[-len(day):])),
              ("Thin", thin_level, thin_why)]
    return {"status": status, "label": label, "reasons": reasons, "warnings": warnings,
            "character": [{"name": n, "level": k, "label": LEVELS[k], "why": why} for n, k, why in traits],
            "forming": len(known) - thawing(known), "thawing": thawing(known),
            "cm": {k: round(v, 1) for k, v in cm.items()}}


def analyse(store, site, stations, now, sites=()):
    rows, forecast = hourly(store, site, stations, now, sites)
    days = daily(site, rows)
    for d in days:
        end = datetime.fromisoformat(d["date"]) + timedelta(hours=23)
        d["ice"] = assess(rows, end) if end > now else None
    past = [r for r in rows if not r["forecast"]]
    return {"site": {k: v for k, v in site.items() if k != "horizon"}, "now": assess(rows, now),
            "days": days, "forecast": forecast,
            "station_hours": sum(r["source"] == "stations" for r in past), "past_hours": len(past),
            "gauge_hours": sum(r["gauge"] for r in past),
            "hourly": [{"time": key(r["when"]), "forecast": r["forecast"], "source": r["source"],
                        "t": None if r["t"] is None else round(r["t"], 1)} for r in rows]}


def gauge_totals(store, now):
    start = now.replace(hour=0, minute=0) - timedelta(days=HISTORY_DAYS)
    out = []
    for station, name in GAUGES.items():
        rows = store.obs(station, key(start), key(now)).values()
        values = [r["r"] for r in rows if r["r"] is not None]
        out.append({"name": name, "mm": round(sum(values), 1) if values else None, "hours": len(values)})
    return out
