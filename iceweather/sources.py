"""Weather sources.

Observations: Veðurstofa Íslands (Icelandic Met Office), api.vedur.is.
Precipitation at the climbs, cloud and forecast: Open-Meteo, free for non-commercial use.
All times are UTC, which is also local time in Iceland all year.
"""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from .store import OBS

VEDUR = "https://api.vedur.is/weather/observations/aws/hour"
OPEN_METEO = "https://api.open-meteo.com/v1/forecast"


def reason(error):
    """The site's own explanation when it gives one, such as a used up daily limit."""
    try:
        return json.load(error)["reason"]
    except (ValueError, KeyError, TypeError):
        return str(error)


def get_json(url, params, tries=3):
    request = urllib.request.Request(url + "?" + urllib.parse.urlencode(params),
                                     headers={"User-Agent": "iceweather/0.1", "Accept": "application/json"})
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
