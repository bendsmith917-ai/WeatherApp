"""Turn hourly history into daily numbers and an ice estimate for each climb.

What comes from research, and what is my own rule of thumb, is marked below and
explained in the README. None of this says that a climb is safe.
"""
from datetime import datetime, timedelta

from .sun import sun_by_hour

HISTORY_DAYS = 10
FORECAST_DAYS = 5
STANDARD_LAPSE = -6.5 / 1000  # °C per metre, used when only one station reports
MAX_LAPSE = 15 / 1000         # reject steeper differences than this between stations
GAUGES = {1596: "Þingvellir", 1578: "Skrauthólar"}

# Upper limit of each temperature zone in °C. An hour exactly on a limit is in the colder zone.
ZONES = [("brittle", "−10 or colder", "forming, brittle", -10.0), ("cold", "−10 to −3", "forming", -3.0),
         ("mild", "−3 to 0", "forming slowly", 0.0), ("thaw", "0 to +3", "thawing", 3.0),
         ("warm", "above +3", "thawing fast", float("inf"))]

# Rules of thumb: tune these against what you find on the climbs.
MELT_FACTOR = 2.0        # one degree day of thaw undoes two of frost
BUILDING, GOOD = 10, 30  # freeze balance in degree days
RAIN_LIMIT = 5.0         # mm of rain in 48 h that counts against the ice
SNOW_IN_ICE = 5.0        # cm of new snow while the ice was forming
COOLING = 7              # °C of cooling within 24 h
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


def hourly(store, site, stations, now):
    """One row per hour from the start of the history to the end of the forecast."""
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start = today - timedelta(days=HISTORY_DAYS)
    end = today + timedelta(days=FORECAST_DAYS + 1) - timedelta(hours=1)
    obs = {s: store.obs(s, key(start), key(now)) for s in {*site["low"], *site["high"], *GAUGES}}
    model = store.model(site["id"], key(start), key(end))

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
        m = model.get(time, {})
        row = {"when": when, "forecast": when > now, "source": None, "model_t": m.get("t"),
               "cloud": m.get("cloud"), "gust": m.get("gust")}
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
    for r in rows:
        if r["t"] is None and r["model_t"] is not None:
            r["t"] = r["tx"] = r["tn"] = r["model_t"] + bias
            r["source"] = "model"
        t, p = r["t"], r["precip"]
        r["rain"] = r["snow"] = None
        if t is not None and p is not None:
            r["rain"] = p * rain_share(t)
            r["snow"] = (p - r["rain"]) * 0.7  # cm of new snow per mm of water, as in Open-Meteo
    return rows, bias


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


def character(known, day, balance, since, drop):
    """How airy, brittle and thin the ice may be, from the hours when it formed and thawed.

    `since` is the hour the present ice started to form. Each answer is a level 0 to 2 with its reasons.
    """
    ice = [r for r in known if r["when"] >= since]
    snow = sum(r["snow"] or 0 for r in ice if r["t"] <= 0)
    # Count a thaw once it has lasted six hours, and only if frost came back after it.
    thaws, run, pending = 0, 0, False
    for r in ice:
        if r["t"] > 0:
            run += 1
            pending = pending or run >= 6
        else:
            thaws += pending
            run, pending = 0, False
    recent = sum(r["t"] > 0 for r in ice[-72:])

    airy, why = 0, []
    if snow >= SNOW_IN_ICE:
        airy += 2 if snow >= 3 * SNOW_IN_ICE else 1
        why.append(f"{snow:.0f} cm of snow fell while it was forming, and snow frozen into ice traps air")
    if thaws:
        airy += 1
        why.append(f"it thawed and froze again {thaws} time{'s' if thaws > 1 else ''}")
    if recent >= 12:
        airy += 1
        why.append(f"it thawed for {recent} of the last 72 hours, which opens holes")

    coldest = min(r["t"] for r in day)
    mean = sum(r["t"] for r in day) / len(day)
    if coldest < -10 or drop >= COOLING:
        brittle = 2
        because = (f"it was {coldest:.0f} °C in the last 24 hours" if coldest < -10
                   else f"it cooled {drop:.0f} °C within 24 hours")
    elif mean <= -5:
        brittle, because = 1, f"the last 24 hours averaged {mean:.0f} °C"
    else:
        brittle, because = 0, "the last 24 hours were mild, so the ice should be softer"

    thin = 2 if balance < BUILDING else 1 if balance < GOOD else 0
    thin_why = f"freeze balance is {balance:.0f}, and {GOOD} counts as a good freeze"
    if sum(r["t"] > 0 for r in day) >= 12:
        thin = min(2, thin + 1)
        thin_why += ", and it is thawing now"
    return [{"name": name, "level": level, "label": LEVELS[level], "why": text[0].upper() + text[1:] + "."}
            for name, level, text in (
                ("Airy", min(2, airy), "; ".join(why) or "little snow and no thaw while it was forming"),
                ("Brittle", brittle, because), ("Thin", thin, thin_why))]


def assess(rows, when):
    """Ice estimate at `when`, from every hour before it. Returns status, numbers and reasons."""
    past = [r for r in rows if r["when"] <= when]
    known = [r for r in past if r["t"] is not None]

    def last(hours):
        return [r for r in known if when - r["when"] < timedelta(hours=hours)]

    if len(past) < 72 or len(known) < 0.8 * len(past) or len(last(48)) < 40:
        return {"status": "unknown", "label": "Not enough data", "reasons": ["Too many hours are missing."],
                "warnings": [], "character": [], "balance": None, "frost": None, "thaw": None}

    balance, since = 0.0, known[0]["when"]
    for r in known:
        step = -r["t"] / 24
        balance = max(0.0, balance + (step if step > 0 else step * MELT_FACTOR))
        if balance == 0:
            since = r["when"]
    frost = sum(max(0, -r["t"]) for r in known) / 24
    thaw = sum(max(0, r["t"]) for r in known) / 24
    thaw_hours = sum(r["t"] > 0 for r in known)
    thaw24 = sum(r["t"] > 0 for r in last(24))
    thaw72 = sum(r["t"] > 0 for r in last(72))
    rain48 = total(last(48), "rain") or 0.0

    if len(last(72)) >= 60 and thaw72 >= 0.95 * len(last(72)):
        status, label = "bad", "Falling apart"
        reasons = ["Above freezing for three days, nights included. Ice loses its hold on the rock."]
    elif thaw24 >= 12:
        status, label = "poor", "Thawing"
        reasons = [f"Above freezing for {thaw24} of the last 24 hours."]
    elif balance < BUILDING:
        status, label = "poor", "Too little frost"
        reasons = ["Not enough frost since the last thaw to build ice."]
    elif balance < GOOD:
        status, label = "fair", "Building"
        reasons = ["Frost is building ice, but it is probably still thin."]
    else:
        status, label = "good", "Good freeze"
        reasons = ["A long enough freeze to build ice, if water was running."]
    reasons.append(f"Freeze balance {balance:.0f} degree days (frost {frost:.0f}, thaw {thaw:.0f}).")
    if rain48 >= RAIN_LIMIT:
        reasons.append(f"About {rain48:.0f} mm of rain in the last 48 hours.")
        if status in ("good", "fair"):
            status, label = "poor", "Rained on"

    warnings = []
    day = last(24)
    drop = 0.0
    peak = day[0]["t"]
    for r in day:
        peak = max(peak, r["t"])
        drop = max(drop, peak - r["t"])
    if drop >= COOLING:
        warnings.append(f"Fast cooling: {drop:.0f} °C within 24 hours. "
                        "Free-standing pillars can crack or collapse.")
    if min(r["t"] for r in day) < -10:
        warnings.append("Colder than −10 °C: expect brittle ice.")
    return {"status": status, "label": label, "reasons": reasons, "warnings": warnings,
            "character": character(known, day, balance, since, drop),
            "forming": sum(r["t"] <= 0 for r in known), "thawing": thaw_hours,
            "balance": round(balance, 1), "frost": round(frost, 1), "thaw": round(thaw, 1)}


def analyse(store, site, stations, now):
    rows, bias = hourly(store, site, stations, now)
    days = daily(site, rows)
    for d in days:
        end = datetime.fromisoformat(d["date"]) + timedelta(hours=23)
        d["ice"] = assess(rows, end) if end > now else None
    past = [r for r in rows if not r["forecast"]]
    return {"site": {k: v for k, v in site.items() if k != "horizon"}, "now": assess(rows, now),
            "days": days, "bias": round(bias, 1),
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
