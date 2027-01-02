"""One self-contained web page with the numbers and charts for every climb."""
import base64
import json
from pathlib import Path

from .analysis import ZONES

HERE = Path(__file__).parent


def data_url(kind, path):
    return f"data:{kind};base64," + base64.b64encode(path.read_bytes()).decode()


def load_guides(folder):
    """Pages of your own route guides, in order: <climb id>-1.jpg and so on."""
    guides = {}
    for page in sorted(Path(folder).glob("*-[0-9]*.jpg"), key=lambda p: (len(p.stem), p.stem)):
        guides.setdefault(page.stem.rpartition("-")[0], []).append(data_url("image/jpeg", page))
    return guides


def load_maps():
    maps = json.loads((HERE / "maps.json").read_text("utf-8"))
    for m in maps:
        m["image"] = data_url("image/jpeg", HERE / f"map-{m['id']}.jpg")
    return maps


def render(results, stations, gauges, now, problems, guides=None):
    data = {"guides": guides or {}, "results": results, "gauges": gauges, "now": now.strftime("%Y-%m-%dT%H:%M"),
            "problems": problems, "papers": json.loads((HERE / "papers.json").read_text("utf-8")), "maps": load_maps(), "stations": list(stations.values()), "zones": [{"id": i, "label": label, "does": does} for i, label, does, _ in ZONES]}
    # "<" is escaped so that no text in the data can close the script element.
    text = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    return (HERE / "report.html").read_text("utf-8").replace("/*DATA*/null", text)
