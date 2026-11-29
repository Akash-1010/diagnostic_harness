"""Routing learns from reviewed check utility. Evidence rules remain versioned by the catalog."""
import sqlite3
from contextlib import closing


class RoutingHistory:
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS reviews (
                profile TEXT, snapshot TEXT, episode TEXT, check_id TEXT, useful INTEGER,
                PRIMARY KEY(profile, snapshot, episode, check_id))""")

    def review(self, report, profile, episode, check_id, useful):
        verified = any(a.get("action") == {"episode": episode, "check": check_id}
                       and "finding" in a for a in report["audit"])
        if not verified:
            raise ValueError("review must refer to a completed validated check")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR REPLACE INTO reviews VALUES (?, ?, ?, ?, ?)",
                       (profile, report["snapshot"], episode, check_id, int(useful)))

    def adjustments(self, profile):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("""SELECT check_id, sum(useful), count(*) FROM reviews
                                 WHERE profile = ? GROUP BY check_id""", (profile,))
            # Bounded, shrunk estimate. Only changes priority among eligible checks.
            return {key: 10 * (2 * hits - count) / (count + 4) for key, hits, count in rows}
