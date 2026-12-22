"""Hours of possible direct sun on a climb, with the mountains around it in the way."""
from datetime import datetime, timedelta
from math import asin, atan2, cos, degrees, radians, sin, tan


def position(when, lat, lon):
    """Solar elevation and azimuth in degrees (NOAA method), with refraction. `when` is UTC."""
    jc = ((when - datetime(2000, 1, 1, 12)).total_seconds() / 86400) / 36525
    mean_long = radians((280.46646 + jc * (36000.76983 + jc * 0.0003032)) % 360)
    m = radians(357.52911 + jc * (35999.05029 - 0.0001537 * jc))
    ecc = 0.016708634 - jc * 0.000042037
    centre = (sin(m) * (1.914602 - jc * 0.004817) + sin(2 * m) * (0.019993 - 0.000101 * jc)
              + sin(3 * m) * 0.000289)
    node = radians(125.04 - 1934.136 * jc)
    apparent = radians(degrees(mean_long) + centre - 0.00569 - 0.00478 * sin(node))
    tilt = radians(23.4392911 - 0.0130042 * jc + 0.00256 * cos(node))
    decl = asin(sin(tilt) * sin(apparent))
    y = tan(tilt / 2) ** 2
    eq_time = 4 * degrees(y * sin(2 * mean_long) - 2 * ecc * sin(m)
                          + 4 * ecc * y * sin(m) * cos(2 * mean_long)
                          - 0.5 * y * y * sin(4 * mean_long) - 1.25 * ecc * ecc * sin(2 * m))
    minutes = when.hour * 60 + when.minute + when.second / 60
    hour_angle = radians((minutes + eq_time + 4 * lon) / 4 - 180)
    p = radians(lat)
    elevation = degrees(asin(sin(p) * sin(decl) + cos(p) * cos(decl) * cos(hour_angle)))
    azimuth = degrees(atan2(sin(hour_angle), cos(hour_angle) * sin(p) - tan(decl) * cos(p))) + 180
    if elevation > -1:
        elevation += 1.02 / tan(radians(elevation + 10.3 / (elevation + 5.11))) / 60
    return elevation, azimuth % 360


def sunlit(site, when):
    elevation, azimuth = position(when, site["lat"], site["lon"])
    if elevation <= 0 or cos(radians(azimuth - site["aspect"])) <= 0:
        return False
    skyline = site["horizon"]
    x = azimuth / (360 / len(skyline))
    i = int(x) % len(skyline)
    return elevation > skyline[i] + (x - int(x)) * (skyline[(i + 1) % len(skyline)] - skyline[i])


def sun_by_hour(site, day, step=5):
    """Hours of possible sun (0 to 1) for each of the 24 hours of `day`."""
    return [sum(sunlit(site, day + timedelta(hours=h, minutes=m + step / 2))
                for m in range(0, 60, step)) * step / 60 for h in range(24)]
