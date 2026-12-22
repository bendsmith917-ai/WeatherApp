"""Work out elevation, aspect and mountain skyline for each climb.

Only needed when a climb is added or moved. Needs numpy and rasterio, plus the
Copernicus GLO-30 terrain tiles for the area:

  https://copernicus-dem-30m.s3.amazonaws.com/<name>/<name>.tif
  with <name> = Copernicus_DSM_COG_10_N64_00_W022_00_DEM and ..._W021_00_DEM

  python tools/build_sites.py west.tif east.tif

Reads tools/climbs.json and writes iceweather/sites.json.
"""
import json
import sys
from pathlib import Path

import numpy as np
import rasterio

ROOT = Path(__file__).resolve().parent.parent
M_PER_DEG = 111_320.0
EARTH_R = 6_371_000.0 * 7 / 6  # effective radius, allows for normal refraction
STEP_DEG = 2


def main(west, east):
    with rasterio.open(west) as a, rasterio.open(east) as b:
        t = a.transform
        z = np.hstack([a.read(1), b.read(1)]).astype(float)
    rows, cols = z.shape

    def height(lat, lon):
        r = np.clip((lat - t.f) / t.e - 0.5, 0, rows - 1.001)
        c = np.clip((lon - t.c) / t.a - 0.5, 0, cols - 1.001)
        r0, c0 = r.astype(int), c.astype(int)
        fr, fc = r - r0, c - c0
        return ((1 - fr) * ((1 - fc) * z[r0, c0] + fc * z[r0, c0 + 1])
                + fr * ((1 - fc) * z[r0 + 1, c0] + fc * z[r0 + 1, c0 + 1]))

    sites = []
    for climb in json.loads((ROOT / "tools/climbs.json").read_text()):
        # Use the steepest cell within about 150 m, so the point sits on the cliff.
        coslat = np.cos(np.radians(climb["lat"]))
        r = int((climb["lat"] - t.f) / t.e)
        c = int((climb["lon"] - t.c) / t.a)
        w = 6
        patch = z[r - w - 1:r + w + 2, c - w - 1:c + w + 2]
        gy, gx = np.gradient(patch, -t.e * M_PER_DEG, t.a * M_PER_DEG * coslat)
        slope = np.degrees(np.arctan(np.hypot(gx, gy)))[1:-1, 1:-1]
        i, j = np.unravel_index(slope.argmax(), slope.shape)
        near = (slice(max(i, 1), i + 3), slice(max(j, 1), j + 3))
        measured = float(np.degrees(np.arctan2(-gx[near].mean(), gy[near].mean())) % 360)
        aspect = climb.get("aspect", round(measured))
        lat = t.f + (r - w + i + 0.5) * t.e
        lon = t.c + (c - w + j + 0.5) * t.a
        z0 = float(z[r - w + i, c - w + j])

        dist = np.concatenate([np.arange(45, 3000, 30), np.arange(3000, 40000, 100)])
        horizon = []
        for az in np.radians(np.arange(0, 360, STEP_DEG)):
            h = height(lat + dist * np.cos(az) / M_PER_DEG,
                       lon + dist * np.sin(az) / (M_PER_DEG * coslat))
            rise = h - z0 - 2 - dist ** 2 / (2 * EARTH_R)
            horizon.append(round(max(0.0, float(np.degrees(np.arctan2(rise, dist)).max())), 1))
        sites.append({**climb, "lat": round(lat, 5), "lon": round(lon, 5),
                      "elevation": round(z0), "aspect": aspect, "horizon": horizon})
        print(f"{climb['id']:18} {lat:.4f} {lon:.4f} {z0:4.0f} m  slope {slope.max():.0f}"
              f"  terrain aspect {measured:.0f}  south skyline {horizon[180 // STEP_DEG]}")
    text = json.dumps(sites, ensure_ascii=False, indent=1)
    (ROOT / "iceweather/sites.json").write_text(text + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:3])
