"""Copy a consistent SQLite snapshot without changing IDs or overwriting Atlas data."""

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile

from ..models import READING_FIELDS, Reading
from ..models.reading import OPTIONAL_READING_FIELDS
from ..services.sos_waveform import waveform_payload
from .location_readings import consolidate_locations, legacy_sqlite_locations


class MigrationError(RuntimeError):
    pass


class MigrationConflict(MigrationError):
    pass


@dataclass(frozen=True)
class Snapshot:
    readings: tuple
    commands: tuple
    sequence: int
    waveforms: tuple = ()

    @property
    def fingerprint(self):
        content = {"readings": self.readings, "commands": self.commands, "sequence": self.sequence}
        if self.waveforms:
            content["waveforms"] = self.waveforms
        encoded = json.dumps(content, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()


def read_snapshot(path):
    """Read one SQLite transaction; mode=ro never creates or changes the source."""
    path = Path(path).resolve()
    try:
        connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("BEGIN")
            if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise MigrationError("SQLite integrity check failed")
            stored_columns = {row["name"] for row in connection.execute("PRAGMA table_info(readings)")}
            metadata_fields = tuple(field for field in OPTIONAL_READING_FIELDS if field in stored_columns)
            columns = ",".join(("id", *READING_FIELDS, *metadata_fields))
            readings = []
            for row in connection.execute(f"SELECT {columns} FROM readings ORDER BY id"):
                document = {"_id": row["id"], **{key: row[key] for key in READING_FIELDS}}
                metadata = {field: row[field] for field in metadata_fields if row[field] is not None}
                if metadata:
                    document.update(metadata)
                    try:
                        Reading.from_document(document, strict=True)
                    except ValueError as error:
                        raise MigrationError("SQLite contains invalid optional reading data") from error
                readings.append(document)
            commands = tuple({"_id": row["device_id"], "cmd": row["cmd"]} for row in connection.execute("SELECT device_id,cmd FROM commands ORDER BY device_id"))
            locations, positions = legacy_sqlite_locations(connection)
            waveforms = []
            if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sos_waveforms'").fetchone():
                sos_devices = {row["_id"]: row["device_id"] for row in readings if row["event"] == "button"}
                for row in connection.execute("SELECT reading_id,packet FROM sos_waveforms ORDER BY reading_id"):
                    identifier = row["reading_id"]
                    try:
                        fields = json.loads(row["packet"])
                        _, packet = waveform_payload({**fields, "device_id": sos_devices[identifier]})
                    except (KeyError, TypeError, ValueError) as error:
                        raise MigrationError("SQLite contains an invalid SOS waveform") from error
                    waveforms.append({"_id": identifier, "packet": packet})
            row = connection.execute("SELECT seq FROM sqlite_sequence WHERE name='readings'").fetchone()
            sequence = row[0] if row else 0
        finally:
            connection.close()
    except sqlite3.Error:
        raise MigrationError("Cannot read the expected SQLite schema; source was not modified") from None
    if any(not isinstance(row["_id"], int) or isinstance(row["_id"], bool) or row["_id"] <= 0
           or not isinstance(row["ts"], int) for row in readings):
        raise MigrationError("SQLite readings must have positive integer IDs and integer timestamps")
    if any(not isinstance(row["_id"], str) or not row["_id"] or row["cmd"] not in {"NONE", "LOCATE"} for row in commands):
        raise MigrationError("SQLite commands contain an unsupported device or command")
    if not isinstance(sequence, int) or sequence < 0:
        raise MigrationError("SQLite readings sequence must be a nonnegative integer")
    sequence = max(sequence, readings[-1]["_id"] if readings else 0)
    try:
        sequence = consolidate_locations(readings, locations, positions, sequence)
    except (ValueError, TypeError, KeyError) as error:
        raise MigrationError("SQLite contains inconsistent location data") from error
    snapshot = Snapshot(tuple(readings), commands, sequence, tuple(waveforms))
    try:
        snapshot.fingerprint
    except (ValueError, TypeError):
        raise MigrationError("SQLite values cannot be represented without data loss") from None
    return snapshot


def _plan(snapshot, repository, session=None):
    """Check every existing row before writing; a partial matching import can resume."""
    missing = {}
    for name in ("readings", "commands", "waveforms"):
        source = getattr(snapshot, name)
        expected = {row["_id"]: row for row in source}
        found = set()
        for document in getattr(repository, name).find({}, session=session):
            key = document["_id"]
            valid_key = isinstance(key, str) if name == "commands" else isinstance(key, int) and not isinstance(key, bool)
            if not valid_key:
                raise MigrationConflict(f"Atlas {name} uses incompatible IDs")
            if key not in expected or document != expected[key]:
                raise MigrationConflict(f"Atlas {name} differs from SQLite; no rows were overwritten")
            found.add(key)
        missing[name] = [row for row in source if row["_id"] not in found]
    counter = repository.counters.find_one({"_id": "readings"}, session=session)
    if counter is not None and (not isinstance(counter.get("value"), int)
                                or isinstance(counter["value"], bool) or counter["value"] < 0):
        raise MigrationConflict("Atlas readings counter is invalid")
    return missing


def verify_snapshot(snapshot, repository, session=None):
    missing = _plan(snapshot, repository, session)
    if any(missing.values()):
        raise MigrationError("Atlas is missing SQLite rows")
    counter = repository.counters.find_one({"_id": "readings"}, session=session)
    if counter is None or counter["value"] < snapshot.sequence:
        raise MigrationError("Atlas counter would reuse an existing SQLite ID")
    return {"readings": len(snapshot.readings), "commands": len(snapshot.commands), "waveforms": len(snapshot.waveforms),
            "source_sequence": snapshot.sequence, "target_counter": counter["value"],
            "source_fingerprint": snapshot.fingerprint}


def migrate_snapshot(snapshot, repository):
    """Import all rows atomically. Repeating a matching import inserts nothing."""
    def copy(session):
        missing = _plan(snapshot, repository, session)
        for name, documents in missing.items():
            if documents:
                getattr(repository, name).insert_many(documents, session=session)
        repository.counters.update_one({"_id": "readings"}, {"$max": {"value": snapshot.sequence}}, upsert=True, session=session)
        verify_snapshot(snapshot, repository, session)
        return {f"inserted_{name}": len(documents) for name, documents in missing.items()}

    inserted = repository._with_transaction(copy)
    return {**inserted, **verify_snapshot(snapshot, repository)}


def verify_read_models(sqlite_repository, mongodb_repository):
    """Compare the data returned to the dashboard and GPS history, without fake writes."""
    from ..repositories.sqlite import SQLiteRepository

    def normalized_dashboard(repository):
        data = repository.dashboard_snapshot()
        data["commands"] = sorted(data["commands"], key=lambda row: row["device_id"])
        return data

    with tempfile.TemporaryDirectory(prefix="location-read-check-") as directory:
        copy = SQLiteRepository(Path(directory) / "verification.sqlite3")
        with sqlite_repository.connect() as source, copy.connect() as target:
            source.backup(target)
        copy.initialize()
        if normalized_dashboard(mongodb_repository) != normalized_dashboard(copy):
            raise MigrationError("MongoDB dashboard differs from the SQLite snapshot")
        # Include devices older than the dashboard's 150-row window.
        with copy.connect() as connection:
            devices = {row[0] for row in connection.execute("SELECT DISTINCT device_id FROM readings")}
        for device in devices:
            if (copy.track_points(device, 0) != mongodb_repository.track_points(device, 0)
                    or copy.locations_between(device, 0, 2**63 - 1, limit=1000)
                    != mongodb_repository.locations_between(device, 0, 2**63 - 1, limit=1000)):
                raise MigrationError("MongoDB GPS history differs from the SQLite snapshot")
    return {"dashboard_matches": True, "gps_devices_checked": len(devices)}
