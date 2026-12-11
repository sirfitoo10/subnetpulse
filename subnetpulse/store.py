"""SQLite persistence with chronological snapshot and alert queries."""
import json
import sqlite3
from contextlib import closing


class Store:
    def __init__(self, path):
        self.path = path
        with closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS snapshots (
                    netuid INTEGER, timestamp TEXT, payload TEXT NOT NULL,
                    PRIMARY KEY (netuid, timestamp)
                );
                CREATE TABLE IF NOT EXISTS alerts (
                    netuid INTEGER, timestamp TEXT, payload TEXT NOT NULL,
                    PRIMARY KEY (netuid, timestamp)
                );
            """)

    def _connect(self):
        return sqlite3.connect(self.path, timeout=10)

    def save_snapshot(self, snapshot, *, alerts=None):
        key = snapshot["netuid"], snapshot["timestamp"]
        with closing(self._connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO snapshots VALUES (?, ?, ?)",
                       (*key, json.dumps(snapshot)))
            if alerts is not None:
                self._write_alerts(db, *key, alerts)

    @staticmethod
    def _write_alerts(db, netuid, timestamp, alerts):
        db.execute("INSERT OR REPLACE INTO alerts VALUES (?, ?, ?)",
                   (netuid, timestamp, json.dumps(list(alerts))))

    def save_alerts(self, netuid, timestamp, alerts):
        with closing(self._connect()) as db, db:
            self._write_alerts(db, netuid, timestamp, alerts)

    def _load(self, table, netuid, limit):
        with closing(self._connect()) as db:
            rows = db.execute(
                f"SELECT payload FROM {table} WHERE netuid = ? "
                "ORDER BY timestamp DESC LIMIT ?", (netuid, limit)
            ).fetchall()
        return [json.loads(row[0]) for row in reversed(rows)]

    def load_series(self, netuid, limit=20):
        return self._load("snapshots", netuid, limit)

    def load_alerts(self, netuid, limit=20):
        return [alert for batch in self._load("alerts", netuid, limit) for alert in batch]

    def list_netuids(self):
        with closing(self._connect()) as db:
            return [row[0] for row in db.execute("SELECT DISTINCT netuid FROM snapshots ORDER BY netuid")]
