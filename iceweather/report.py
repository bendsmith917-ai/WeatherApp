"""One self-contained web page with the numbers and charts for every climb."""
import json
from pathlib import Path

from .analysis import ZONES

TEMPLATE = Path(__file__).with_name("report.html")


def render(results, gauges, now, problems):
    data = {"results": results, "gauges": gauges, "now": now.strftime("%Y-%m-%dT%H:%M"),
            "problems": problems, "zones": [{"id": i, "label": label} for i, label, _ in ZONES]}
    # "<" is escaped so that no text in the data can close the script element.
    text = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    return TEMPLATE.read_text("utf-8").replace("/*DATA*/null", text)
