"""One self-contained web page with the numbers and charts for every climb."""
import base64
import json
from pathlib import Path

from .analysis import ZONES

HERE = Path(__file__).parent


def load_maps():
    maps = json.loads((HERE / "maps.json").read_text("utf-8"))
    for m in maps:
        picture = (HERE / f"map-{m['id']}.jpg").read_bytes()
        m["image"] = "data:image/jpeg;base64," + base64.b64encode(picture).decode()
    return maps


def render(results, stations, gauges, now, problems):
    data = {"results": results, "gauges": gauges, "now": now.strftime("%Y-%m-%dT%H:%M"),
            "problems": problems, "papers": json.loads((HERE / "papers.json").read_text("utf-8")), "maps": load_maps(), "stations": list(stations.values()), "zones": [{"id": i, "label": label, "does": does} for i, label, does, _ in ZONES]}
    # "<" is escaped so that no text in the data can close the script element.
    text = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    return (HERE / "report.html").read_text("utf-8").replace("/*DATA*/null", text)
