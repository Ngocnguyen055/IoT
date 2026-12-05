"""SQLite persistence preserving the existing schema and transaction boundaries."""

from contextlib import contextmanager
import json
import sqlite3

from ..alerts import ALERT_EVENTS, ALERT_PAGE_SIZE, HOME_ALERT_LIMIT, AlertSearch, alert_page_result
from ..migrations.location_readings import legacy_sqlite_locations, location_fields, position_update
from ..models.reading import LOCATION_EVENT


EVENT_SQL = "event IN (" + ",".join("'" + event + "'" for event in ALERT_EVENTS) + ")"
READING_METADATA_COLUMNS = {"signal_quality": "TEXT", "severity": "TEXT", "occurred_at": "INTEGER",
                            "location_ts": "INTEGER", "resolved_at": "INTEGER"}
DEVICE_POSITION_SQL = f"lat IS NOT NULL AND lon IS NOT NULL AND event != '{LOCATION_EVENT}' AND location_ts IS NULL"


def public_reading(row):
    result = dict(row)
    for field in ("location_ts", "resolved_at"):
        if result.get(field) is None:
            result.pop(field, None)
    return result


def alert_where(snapshot=None, before=None, after=None, *, search=AlertSearch()):
    clauses, parameters = [EVENT_SQL], []
    for operator, value in (("<=", snapshot), ("<", before), (">", after)):
        if value is not None:
            clauses.append(f"id {operator} ?")
            parameters.append(value)
    if search.query:
        matches = search.matching_events
        device_contains = "instr(history_casefold(device_id), ?) > 0"
        parameters.append(search.query.casefold())
        if matches:
            placeholders = ",".join("?" for _ in matches)
            clauses.append(f"({device_contains} OR event IN ({placeholders}))")
            parameters.extend(matches)
        else:
            clauses.append(device_contains)
    if search.since is not None:
        clauses.append("COALESCE(occurred_at, ts) >= ? AND COALESCE(occurred_at, ts) < ?")
        parameters.extend((search.since, search.until))
    return " AND ".join(clauses), parameters


class SQLiteRepository:
    def __init__(self, database):
        self.database = database

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.database, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.create_function("history_casefold", 1, str.casefold, deterministic=True)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self):
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS readings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, device_id TEXT NOT NULL, ts INTEGER NOT NULL,
                    event TEXT NOT NULL, lat REAL, lon REAL, gps_satellites INTEGER,
                    bpm INTEGER, spo2 INTEGER, battery_pct REAL, battery_voltage REAL, current_ma REAL,
                    signal_quality TEXT, severity TEXT, occurred_at INTEGER, location_ts INTEGER, resolved_at INTEGER
                );
                CREATE INDEX IF NOT EXISTS idx_readings_device_ts ON readings(device_id, ts);
                CREATE TABLE IF NOT EXISTS commands (
                    device_id TEXT PRIMARY KEY, cmd TEXT NOT NULL DEFAULT 'NONE'
                );
                CREATE TABLE IF NOT EXISTS sos_waveforms (
                    reading_id INTEGER PRIMARY KEY REFERENCES readings(id), packet TEXT NOT NULL
                );
            """)
            # Serialize the schema check with the ALTER for older SQLite files.
            db.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(readings)")}
            for field, sql_type in READING_METADATA_COLUMNS.items():
                if field not in columns:
                    db.execute(f"ALTER TABLE readings ADD COLUMN {field} {sql_type}")
            db.execute(f"CREATE INDEX IF NOT EXISTS idx_readings_alerts_id_v2 ON readings(id DESC) WHERE {EVENT_SQL}")
            db.execute("CREATE INDEX IF NOT EXISTS idx_readings_location_id ON readings(id DESC) WHERE lat IS NOT NULL AND lon IS NOT NULL")
            db.execute("CREATE INDEX IF NOT EXISTS idx_readings_device_location_id ON readings(device_id,id DESC) WHERE lat IS NOT NULL AND lon IS NOT NULL")
            db.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS idx_readings_location_sample ON readings(device_id,ts) WHERE event='{LOCATION_EVENT}'")
            self._migrate_positions(db)

    def save_reading(self, reading, timestamp):
        with self.connect() as db:
            cursor = db.execute("""
                INSERT INTO readings(device_id,ts,event,lat,lon,gps_satellites,bpm,spo2,battery_pct,battery_voltage,
                                     current_ma,signal_quality,severity,occurred_at,location_ts)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (reading["device_id"], timestamp, reading["event"], reading["lat"], reading["lon"],
                  reading["gps_satellites"], reading["bpm"], reading["spo2"], reading["battery_pct"],
                  reading["battery_voltage"], reading["current_ma"], reading.get("signal_quality"),
                  reading.get("severity"), reading.get("occurred_at"), reading.get("location_ts")))
            if reading["event"] == "remote":
                db.execute("UPDATE commands SET cmd='NONE' WHERE device_id=?", (reading["device_id"],))
            return cursor.lastrowid

    def save_location(self, location):
        with self.connect() as db:
            self._insert_location(db, location)

    @staticmethod
    def _insert_location(db, location):
        db.execute(f"""
            INSERT INTO readings(device_id,ts,event,lat,lon,gps_satellites) VALUES(?,?,?,?,?,?)
            ON CONFLICT(device_id,ts) WHERE event='{LOCATION_EVENT}' DO NOTHING
        """, (location["device_id"], location["ts"], LOCATION_EVENT,
              location["lat"], location["lon"], location["gps_satellites"]))

    def _migrate_positions(self, db):
        samples, positions = legacy_sqlite_locations(db)
        for point in samples:
            stored = db.execute("SELECT lat,lon,gps_satellites FROM readings WHERE event=? AND device_id=? AND ts=?",
                                (LOCATION_EVENT, point["device_id"], point["ts"])).fetchone()
            if stored is None:
                self._insert_location(db, point)
            elif location_fields(stored) != location_fields(point):
                raise ValueError("Saved track point conflicts with a location reading")
        for point in positions:
            row = db.execute("SELECT id AS _id,* FROM readings WHERE id=?", (point["_id"],)).fetchone()
            update = position_update(dict(row) if row else None, point)
            if update:
                db.execute("UPDATE readings SET lat=:lat,lon=:lon,gps_satellites=:gps_satellites,location_ts=:location_ts WHERE id=:id",
                           {**update, "id": point["_id"]})

    def locations_between(self, device_id, since, until, *, limit):
        with self.connect() as db:
            rows = db.execute("""
                SELECT id,ts,lat,lon,gps_satellites FROM readings
                WHERE event=? AND device_id=? AND ts BETWEEN ? AND ? ORDER BY ts DESC LIMIT ?
            """, (LOCATION_EVENT, device_id, since, until, limit)).fetchall()
        return [dict(row) for row in rows]

    def save_sos_waveform(self, identifier, packet):
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO sos_waveforms(reading_id,packet) VALUES(?,?)",
                       (identifier, json.dumps(packet, separators=(",", ":"))))

    def sos_waveform(self, identifier):
        with self.connect() as db:
            row = db.execute("SELECT packet FROM sos_waveforms WHERE reading_id=?", (identifier,)).fetchone()
        return json.loads(row["packet"]) if row else None

    def pending_command(self, device_id):
        with self.connect() as db:
            row = db.execute("SELECT cmd FROM commands WHERE device_id=?", (device_id,)).fetchone()
        return row["cmd"] if row else "NONE"

    def queue_locate(self, device_id):
        with self.connect() as db:
            db.execute("""
                INSERT INTO commands(device_id,cmd) VALUES(?, 'LOCATE')
                ON CONFLICT(device_id) DO UPDATE SET cmd='LOCATE'
            """, (device_id,))

    def dashboard_snapshot(self, *, compact=False):
        with self.connect() as db:
            history = [public_reading(row) for row in db.execute(
                "SELECT * FROM readings WHERE event != ? ORDER BY id DESC LIMIT ?", (LOCATION_EVENT, 1 if compact else 150))]
            location = db.execute(f"""
                SELECT device_id,lat,lon,ts FROM readings
                WHERE {DEVICE_POSITION_SQL} ORDER BY id DESC LIMIT 1
            """).fetchone()
            alerts = [public_reading(row) for row in db.execute(
                f"SELECT * FROM readings WHERE {EVENT_SQL} ORDER BY id DESC LIMIT ?", (HOME_ALERT_LIMIT if compact else 20,)
            )]
            commands = [dict(row) for row in db.execute("SELECT device_id,cmd FROM commands")]
        result = {
            "latest": history[0] if history else None,
            "history": history,
            "last_location": dict(location) if location else None,
            "alerts": alerts,
            "commands": commands,
        }
        if compact:
            result.pop("history")
        return result

    def alert_by_id(self, identifier):
        with self.connect() as db:
            row = db.execute(f"SELECT * FROM readings WHERE id=? AND {EVENT_SQL}", (identifier,)).fetchone()
        return public_reading(row) if row else None

    def latest_sos(self, device_id):
        with self.connect() as db:
            row = db.execute(f"""
                SELECT * FROM readings WHERE {EVENT_SQL} AND device_id=? AND event='button'
                ORDER BY id DESC LIMIT 1
            """, (device_id,)).fetchone()
        return public_reading(row) if row else None

    def resolve_alert(self, identifier, timestamp):
        with self.connect() as db:
            db.execute(f"UPDATE readings SET resolved_at=? WHERE id=? AND {EVENT_SQL} AND resolved_at IS NULL",
                       (timestamp, identifier))
            row = db.execute(f"SELECT * FROM readings WHERE id=? AND {EVENT_SQL}", (identifier,)).fetchone()
        return public_reading(row) if row else None

    def resolve_all_alerts(self, snapshot, timestamp, *, search=AlertSearch()):
        conditions, parameters = alert_where(snapshot, search=search)
        with self.connect() as db:
            result = db.execute(f"""
                UPDATE readings SET resolved_at=MAX(ts, ?)
                WHERE {conditions} AND resolved_at IS NULL
            """, (timestamp, *parameters))
            return result.rowcount

    def has_unresolved_alerts(self, snapshot, *, search=AlertSearch()):
        conditions, parameters = alert_where(snapshot, search=search)
        with self.connect() as db:
            row = db.execute(f"SELECT 1 FROM readings WHERE {conditions} AND resolved_at IS NULL LIMIT 1",
                             parameters).fetchone()
        return row is not None

    def alert_page(self, snapshot=None, before=None, after=None, *, search=AlertSearch()):
        conditions, parameters = alert_where(snapshot, before, after, search=search)
        direction = "ASC" if after is not None else "DESC"
        with self.connect() as db:
            rows = [public_reading(row) for row in db.execute(
                f"SELECT * FROM readings WHERE {conditions} ORDER BY id {direction} LIMIT ?", (*parameters, ALERT_PAGE_SIZE + 1))]
            extra = len(rows) > ALERT_PAGE_SIZE
            rows = rows[:ALERT_PAGE_SIZE]
            if after is not None:
                rows.reverse()
            if snapshot is None:
                snapshot = rows[0]["id"] if rows else 0
            has_previous = extra if after is not None else False
            has_next = extra if after is None else False
            if rows and before is not None:
                previous, parameters = alert_where(snapshot, after=rows[0]["id"], search=search)
                has_previous = db.execute(f"SELECT 1 FROM readings WHERE {previous} LIMIT 1", parameters).fetchone() is not None
            if rows and after is not None:
                following, parameters = alert_where(snapshot, before=rows[-1]["id"], search=search)
                has_next = db.execute(f"SELECT 1 FROM readings WHERE {following} LIMIT 1", parameters).fetchone() is not None
        return alert_page_result(rows, snapshot, has_previous=has_previous, has_next=has_next)

    def track_points(self, device_id, since, until=2**63 - 1):
        with self.connect() as db:
            rows = db.execute(f"""
                SELECT id,ts,lat,lon,gps_satellites,event FROM readings
                WHERE device_id=? AND ts BETWEEN ? AND ? AND {DEVICE_POSITION_SQL}
                ORDER BY id DESC LIMIT 1000
            """, (device_id, since, until)).fetchall()
        return [dict(row) for row in reversed(rows)]
