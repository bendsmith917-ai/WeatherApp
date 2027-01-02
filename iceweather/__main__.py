"""python -m iceweather [update|report]: with no argument, does both."""
import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import analysis, report, sources
from .store import Store

HERE = Path(__file__).parent


def load_config():
    stations = {int(k): v for k, v in json.loads((HERE / "stations.json").read_text("utf-8")).items()}
    return stations, json.loads((HERE / "sites.json").read_text("utf-8"))


def update(store, stations, sites, now):
    """Fetch the whole window each time, so a week without running leaves no gap."""
    first = (now - timedelta(days=analysis.HISTORY_DAYS)).date().isoformat()
    problems = []
    for ident, station in stations.items():
        try:
            rows = sources.fetch_station(ident, first, now.date().isoformat())
            print(f"{station['name']}: {store.save_obs(ident, rows)} hours")
        except (OSError, ValueError, KeyError) as error:
            problems.append(f"{station['name']}: {error}")
    try:
        for site, rows in zip(sites, sources.fetch_model(sites, analysis.HISTORY_DAYS, analysis.FORECAST_DAYS + 1)):
            print(f"{site['name']}: {store.save_model(site['id'], rows)} hours")
        store.set_fetched("Open-Meteo", analysis.key(now))
    except (OSError, ValueError, KeyError) as error:
        problems.append(f"Open-Meteo forecast: {error}")
        try:
            for site in sites:
                rows = sources.fetch_met_norway(site)
                print(f"{site['name']}: {store.save_backup(site['id'], rows)} hours from MET Norway")
            store.set_fetched("MET Norway", analysis.key(now))
        except (OSError, ValueError, KeyError) as error:
            problems.append(f"MET Norway forecast: {error}")
    for problem in problems:
        print("Failed:", problem)
    return problems


def main():
    parser = argparse.ArgumentParser(prog="iceweather", description=__doc__)
    parser.add_argument("command", nargs="?", choices=["update", "report"])
    parser.add_argument("--db", default="data/weather.db")
    parser.add_argument("--out", default="report.html")
    parser.add_argument("--guides", default="data/guides", help="folder with route guide pages, <climb id>-1.jpg")
    args = parser.parse_args()
    now = datetime.now(timezone.utc).replace(tzinfo=None, minute=0, second=0, microsecond=0)
    stations, sites = load_config()
    store = Store(args.db)
    problems = update(store, stations, sites, now) if args.command != "report" else []
    if args.command != "update":
        results = [analysis.analyse(store, s, stations, now, sites) for s in sites]
        page = report.render(results, stations, analysis.gauge_totals(store, now), now, problems,
                             report.load_guides(args.guides))
        Path(args.out).write_text(page, "utf-8")
        for r in results:
            print(f"{r['site']['name']}: {r['now']['label']}")
        print(f"Wrote {args.out}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
