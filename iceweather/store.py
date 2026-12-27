"""Hourly history in one SQLite file. Saving the same hour twice updates it."""
import sqlite3
from pathlib import Path

OBS = ("t", "tx", "tn", "rh", "f", "fg", "d", "r")
MODEL = ("t", "precip", "cloud", "gust")


class Store:
    def __init__(self, path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        for table, key, cols in (("obs", "station", OBS), ("model", "site", MODEL),
                                 ("backup", "site", MODEL)):
            fields = ", ".join(f"{c} REAL" for c in cols)
            self.db.execute(f"CREATE TABLE IF NOT EXISTS {table} "
                            f"({key} NOT NULL, time TEXT NOT NULL, {fields}, PRIMARY KEY ({key}, time))")
        self.db.execute("CREATE TABLE IF NOT EXISTS fetched (source TEXT PRIMARY KEY, time TEXT NOT NULL)")

    def set_fetched(self, source, time):
        """Remember when a forecast was last fetched, so an old one is not mistaken for a new one."""
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO fetched VALUES (?, ?)", (source, time))

    def fetched(self, source):
        row = self.db.execute("SELECT time FROM fetched WHERE source=?", (source,)).fetchone()
        return row["time"] if row else ""

    def _save(self, table, key_name, key, cols, rows):
        # A later null never wipes out a value that was already saved.
        update = ", ".join(f"{c}=COALESCE(excluded.{c}, {c})" for c in cols)
        marks = ", ".join("?" * (len(cols) + 2))
        with self.db:
            self.db.executemany(
                f"INSERT INTO {table} ({key_name}, time, {', '.join(cols)}) VALUES ({marks}) "
                f"ON CONFLICT ({key_name}, time) DO UPDATE SET {update}",
                [(key, r["time"], *(r.get(c) for c in cols)) for r in rows])
        return len(rows)

    def save_obs(self, station, rows):
        return self._save("obs", "station", station, OBS, rows)

    def save_model(self, site, rows):
        return self._save("model", "site", site, MODEL, rows)

    def save_backup(self, site, rows):
        return self._save("backup", "site", site, MODEL, rows)

    def _load(self, table, key_name, key, start, end):
        rows = self.db.execute(f"SELECT * FROM {table} WHERE {key_name}=? AND time>=? AND time<=?",
                               (key, start, end))
        return {r["time"]: dict(r) for r in rows}

    def obs(self, station, start, end):
        return self._load("obs", "station", station, start, end)

    def model(self, site, start, end):
        return self._load("model", "site", site, start, end)

    def backup(self, site, start, end):
        return self._load("backup", "site", site, start, end)
