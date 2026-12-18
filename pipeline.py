"""Local permission ledger, USGS reader and transactional earthquake pipeline."""

import datetime as dt
import gzip
import hashlib
import json
import math
import sqlite3
import threading
import time
import urllib.error
import urllib.request

URL = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson"
LIMIT = 12_000_000


def localday(now):
    return dt.datetime.fromtimestamp(now).date().isoformat()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch():
    request = urllib.request.Request(
        URL,
        headers={
            "User-Agent": "QuakeWatchLocal/1.0",
            "Accept": "application/geo+json, application/json",
        },
    )
    with urllib.request.build_opener(NoRedirect).open(request, timeout=14) as response:
        if response.status != 200:
            raise ValueError("HTTP status " + str(response.status))
        data = response.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise ValueError("Snapshot too large")
        return data


def number(v, low, high):
    if type(v) not in (int, float) or not math.isfinite(v) or not low <= v <= high:
        raise ValueError("invalid number")
    return v


def parse(raw, now):
    doc = json.loads(raw)
    if (
        not isinstance(doc, dict)
        or doc.get("type") != "FeatureCollection"
        or not isinstance(doc.get("features"), list)
    ):
        raise ValueError("Invalid GeoJSON collection")
    meta = doc.get("metadata", {})
    generated = (
        number(meta["generated"], (now - 86400) * 1000, (now + 600) * 1000) / 1000
    )
    events = {}
    bad = other = duplicates = 0
    for f in doc["features"]:
        try:
            e = f["id"]
            p = f["properties"]
            geo = f["geometry"]
            if (
                f["type"] != "Feature"
                or not isinstance(e, str)
                or not e.strip()
                or len(e) > 160
                or geo["type"] != "Point"
            ):
                raise ValueError()
            if not isinstance(p["type"], str):
                raise ValueError()
            if p["type"] != "earthquake":
                other += 1
                continue
            lon, lat, depth = geo["coordinates"]
            number(lon, -180, 180)
            number(lat, -90, 90)
            number(depth, -30, 1000)
            mag = p.get("mag")
            if mag is not None:
                number(mag, -10, 12)
            when = (
                number(p["time"], (generated - 90000) * 1000, (generated + 600) * 1000)
                / 1000
            )
            updated = (
                number(p["updated"], when * 1000 - 1000, (now + 600) * 1000) / 1000
            )
            place = p.get("place") or e
            if not isinstance(place, str):
                raise ValueError()
            item = (
                e,
                when,
                updated,
                lon,
                lat,
                depth,
                mag,
                " ".join(place.split())[:240],
            )
            if e in events:
                duplicates += 1
                if events[e][2] >= updated:
                    continue
            events[e] = item
        except (ValueError, TypeError, KeyError, IndexError, OverflowError):
            bad += 1
    if bad and not events:
        raise ValueError("No usable earthquake records")
    if meta.get("count", len(doc["features"])) != len(doc["features"]):
        raise ValueError("Incomplete collection")
    return generated, list(events.values()), bad, other, duplicates


class Engine:
    def __init__(self, path, clock=time.time, reader=fetch):
        self.clock = clock
        self.reader = reader
        self.db = sqlite3.connect(path, timeout=5, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS decisions(day TEXT PRIMARY KEY, choice TEXT, decided REAL, remind REAL);
        CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS bronze(hash TEXT PRIMARY KEY,received REAL,raw_gzip BLOB);
        CREATE TABLE IF NOT EXISTS silver(id TEXT PRIMARY KEY,occurred REAL,updated REAL,lon REAL,lat REAL,depth REAL,mag REAL,place TEXT);
        CREATE TABLE IF NOT EXISTS gold(hour_utc INTEGER,band TEXT,events INTEGER,peak REAL,mean_depth REAL,PRIMARY KEY(hour_utc,band));
        """)
        self.generation = 0
        self.day = localday(clock())
        self.busy = False

    def get(self, k, default=""):
        with self.lock:
            row = self.db.execute(
                "SELECT value FROM state WHERE key=?", (k,)
            ).fetchone()
            return row[0] if row else default

    def put(self, k, v):
        self.db.execute("INSERT OR REPLACE INTO state VALUES (?,?)", (k, str(v)))

    def choice(self):
        with self.lock:
            day = localday(self.clock())
            if day != self.day:
                self.day = day
                self.generation += 1
                with self.db:
                    self.db.execute(
                        "UPDATE decisions SET choice='expired' WHERE choice='approved' AND day<>?",
                        (day,),
                    )
                    self.put("next", 0)
            row = self.db.execute(
                "SELECT choice,remind FROM decisions WHERE day=?", (day,)
            ).fetchone()
            if not row:
                return "pending"
            if row[0] == "later" and self.clock() >= row[1]:
                return "pending"
            return row[0]

    def decide(self, choice, day):
        if choice not in ("approved", "skipped", "stopped", "later", "asked"):
            raise ValueError()
        with self.lock, self.db:
            now = self.clock()
            if day != localday(now):
                return False
            self.generation += 1
            self.db.execute(
                "UPDATE decisions SET choice='expired' WHERE day<>? AND choice='approved'",
                (day,),
            )
            self.db.execute(
                "INSERT OR REPLACE INTO decisions VALUES (?,?,?,?)",
                (day, choice, now, now + 900),
            )
            self.put("next", 0)
            return True

    def due(self):
        with self.lock:
            return (
                self.choice() == "approved"
                and not self.busy
                and self.clock() >= float(self.get("next", 0))
            )

    def poll(self, manual=False):
        with self.lock:
            if (
                self.choice() != "approved"
                or self.busy
                or (not manual and not self.due())
            ):
                return False
            stamp = self.generation
            day = self.day
            self.busy = True
            with self.db:
                self.put("next", self.clock() + 60)

        def allowed():
            return (
                self.choice() == "approved"
                and day == localday(self.clock())
                and stamp == self.generation
            )

        try:
            if not allowed():
                return False
            raw = self.reader()
            now = self.clock()
            digest = hashlib.sha256(raw).hexdigest()
            zipped = gzip.compress(raw, compresslevel=3)
            with self.lock, self.db:
                if not allowed():
                    return False
                self.db.execute(
                    "INSERT OR REPLACE INTO bronze VALUES (?,?,?)",
                    (digest, now, zipped),
                )
                self.db.execute(
                    "DELETE FROM bronze WHERE received<?", (now - 48 * 3600,)
                )
            generated, rows, bad, other, duplicates = parse(raw, now)
            with self.lock, self.db:
                if not allowed():
                    return False
                if generated < float(self.get("generated", 0)):
                    raise ValueError("Older snapshot rejected")
                self.db.execute(
                    "CREATE TEMP TABLE IF NOT EXISTS incoming AS SELECT * FROM silver WHERE 0"
                )
                self.db.execute("DELETE FROM incoming")
                self.db.executemany(
                    "INSERT INTO incoming VALUES (?,?,?,?,?,?,?,?)", rows
                )
                self.db.execute(
                    "DELETE FROM silver WHERE id NOT IN (SELECT id FROM incoming)"
                )
                self.db.execute("""INSERT INTO silver SELECT * FROM incoming WHERE true
                    ON CONFLICT(id) DO UPDATE SET occurred=excluded.occurred,updated=excluded.updated,
                    lon=excluded.lon,lat=excluded.lat,depth=excluded.depth,mag=excluded.mag,place=excluded.place
                    WHERE excluded.updated>=silver.updated""")
                self.db.execute("DELETE FROM gold")
                self.db.execute("""INSERT INTO gold SELECT cast(occurred/3600 AS INTEGER)*3600,
                    CASE WHEN mag IS NULL THEN 'unknown' WHEN mag>=5 THEN '5+' WHEN mag>=3 THEN '3-5' ELSE '<3' END,
                    count(*),max(mag),avg(depth) FROM silver GROUP BY 1,2""")
                for key, value in dict(
                    success=now,
                    generated=generated,
                    digest=digest,
                    error="",
                    invalid=bad,
                    other=other,
                    duplicates=duplicates,
                ).items():
                    self.put(key, value)
            return True
        except Exception as exc:
            with self.lock, self.db:
                if allowed():
                    self.put("error", str(exc)[:160] or type(exc).__name__)
                    self.put("failed", self.clock())
            return False
        finally:
            with self.lock:
                self.busy = False

    def snapshot(self):
        with self.lock:
            return (
                list(self.db.execute("SELECT * FROM silver ORDER BY occurred DESC")),
                list(self.db.execute("SELECT * FROM gold ORDER BY hour_utc")),
                dict(self.db.execute("SELECT key,value FROM state")),
            )
