"""Draw the two background maps used on the page, from the terrain tiles in build_sites.py.

  python tools/build_map.py west.tif east.tif

Needs numpy, rasterio and Pillow. Writes iceweather/map-*.jpg. The bounds are in iceweather/maps.json,
which the page also reads to place the climbs, stations and names.
"""
import json
import sys
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image

PACKAGE = Path(__file__).resolve().parent.parent / "iceweather"
WIDTH = 1000


def main(west, east):
    with rasterio.open(west) as a, rasterio.open(east) as b:
        t = a.transform
        z = np.hstack([a.read(1), b.read(1)]).astype(float)
    for spec in json.loads((PACKAGE / "maps.json").read_text("utf-8")):
        lon0, lat0, lon1, lat1 = spec["bounds"]
        r0, r1 = (round((lat - t.f) / t.e) for lat in (lat1, lat0))
        c0, c1 = (round((lon - t.c) / t.a) for lon in (lon0, lon1))
        h = z[r0:r1, c0:c1]
        dx = t.a * 111_320 * np.cos(np.radians((lat0 + lat1) / 2))
        dy = -t.e * 111_320
        gy, gx = np.gradient(h, dy, dx)
        # Light from the north-west, the usual convention on maps.
        n = np.sqrt(gx ** 2 + gy ** 2 + 1)
        shade = np.clip((gx * 0.5 + gy * 0.5 + 0.7071) / n / 0.7071, 0.35, 1.35)
        low, high = np.array([214, 224, 208.0]), np.array([246, 244, 238.0])
        k = np.clip(h / 800, 0, 1)[..., None]
        image = (low * (1 - k) + high * k) * (0.35 + 0.65 * shade[..., None])
        # Lakes are levelled in the terrain data, so a completely flat 5 by 5 block is water.
        flat = np.ones_like(h, bool)
        for i in range(-2, 3):
            for j in range(-2, 3):
                flat &= np.abs(np.roll(h, (i, j), (0, 1)) - h) < 0.01
        lake = np.zeros_like(flat)
        for i in range(-2, 3):
            for j in range(-2, 3):
                lake |= np.roll(flat, (i, j), (0, 1))
        image[(h < 1) | lake] = [166, 200, 220]
        height = round(WIDTH * h.shape[0] * dy / (h.shape[1] * dx))
        picture = Image.fromarray(image.clip(0, 255).astype(np.uint8)).resize((WIDTH, height), Image.LANCZOS)
        picture.save(PACKAGE / f"map-{spec['id']}.jpg", quality=80)
        print(spec["id"], picture.size)


if __name__ == "__main__":
    main(*sys.argv[1:3])
