"""Weather sources.

Observations: Veðurstofa Íslands (Icelandic Met Office), api.vedur.is.
Precipitation at the climbs, cloud and forecast: Open-Meteo, free for non-commercial use.
Backup forecast when Open-Meteo does not answer: MET Norway, api.met.no. It gives no gusts for Iceland.
MET Norway asks callers to say who they are: set ICEWEATHER_CONTACT to an address of yours to do that.
All times are UTC, which is also local time in Iceland all year.
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from .store import OBS

VEDUR = "https://api.vedur.is/weather/observations/aws/hour"
OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
MET_NORWAY = "https://api.met.no/weatherapi/locationforecast/2.0/complete"
AGENT = " ".join(filter(None, ["iceweather/0.1", os.environ.get("ICEWEATHER_CONTACT")]))


def reason(error):
    """The site's own explanation when it gives one, such as a used up daily limit."""
    try:
        return json.load(error)["reason"]
    except (ValueError, KeyError, TypeError):
        return str(error)


def get_json(url, params, tries=3):
    request = urllib.request.Request(url + "?" + urllib.parse.urlencode(params),
                                     headers={"User-Agent": AGENT, "Accept": "application/json"})
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code < 500 or attempt == tries - 1:
                raise OSError(reason(error)) from error
        except (urllib.error.URLError, TimeoutError):
            if attempt == tries - 1:
                raise
        time.sleep(2 ** attempt)


def parse_vedur(payload):
    return [{"time": row["time"][:16], **{c: row.get(c) for c in OBS}} for row in payload]


def fetch_station(station, first_day, last_day):
    return parse_vedur(get_json(VEDUR, {"station_id": station, "day_from": first_day, "day_to": last_day}))


def parse_open_meteo(payload):
    h = payload["hourly"]
    return [{"time": t[:16], "t": h["temperature_2m"][i], "precip": h["precipitation"][i],
             "cloud": h["cloud_cover"][i], "gust": h["wind_gusts_10m"][i]}
            for i, t in enumerate(h["time"])]


def fetch_model(sites, past_days, forecast_days):
    """Hourly rows for each site, in the same order, from a single request."""
    def each(field):
        return ",".join(str(s[field]) for s in sites)
    payload = get_json(OPEN_METEO, {
        "latitude": each("lat"), "longitude": each("lon"), "elevation": each("elevation"),
        "hourly": "temperature_2m,precipitation,cloud_cover,wind_gusts_10m",
        "wind_speed_unit": "ms", "timezone": "GMT",
        "past_days": past_days, "forecast_days": forecast_days})
    return [parse_open_meteo(p) for p in (payload if isinstance(payload, list) else [payload])]


def parse_met_norway(payload):
    """Hourly rows. Later days come in steps of six hours, which are filled in evenly."""
    steps = []
    for entry in payload["properties"]["timeseries"]:
        now, data = entry["data"]["instant"]["details"], entry["data"]
        steps.append((datetime.strptime(entry["time"], "%Y-%m-%dT%H:%M:%SZ"), now, data))
    when, now, _ = steps[0]
    rows = [{"time": when.strftime("%Y-%m-%dT%H:%M"), "t": now["air_temperature"],
             "cloud": now.get("cloud_area_fraction")}]
    for (start, a, data), (end, b, _) in zip(steps, steps[1:]):
        hours = round((end - start).total_seconds() / 3600)
        # Amounts are for the time ahead there, and for the hour before in the rest of this program.
        ahead = data.get(f"next_{hours}_hours", {}).get("details", {}).get("precipitation_amount")
        for k in range(1, hours + 1):
            def between(field):
                if a.get(field) is None or b.get(field) is None:
                    return None
                return a[field] + (b[field] - a[field]) * k / hours
            rows.append({"time": (start + timedelta(hours=k)).strftime("%Y-%m-%dT%H:%M"),
                         "t": between("air_temperature"), "cloud": between("cloud_area_fraction"),
                         "precip": None if ahead is None else ahead / hours})
    return rows


def fetch_met_norway(site):
    return parse_met_norway(get_json(MET_NORWAY, {
        "lat": round(site["lat"], 4), "lon": round(site["lon"], 4), "altitude": site["elevation"]}))
