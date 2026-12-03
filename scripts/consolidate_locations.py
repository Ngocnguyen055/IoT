"""Consolidate location storage and optionally archive and remove the old collections."""

import argparse
from datetime import datetime, timezone

from bson import json_util
from pymongo.errors import PyMongoError

from backend.app.config import build_config
from backend.app.migrations.location_readings import LEGACY_POSITIONS, LEGACY_SAMPLES, location_fields, position_update
from backend.app.models.reading import LOCATION_EVENT
from backend.app.repositories.errors import DatabaseUnavailable
from backend.app.repositories.factory import build_repository
from project_config import ROOT
from scripts.migrate_mongodb import require_stopped_web


def archive_and_remove(repository, directory):
    database = repository.database
    existing = set(database.list_collection_names())
    archive = {name: list(database[name].find().sort("_id", 1))
               for name in (LEGACY_SAMPLES, LEGACY_POSITIONS) if name in existing}
    if not archive:
        return None

    for point in archive.get(LEGACY_SAMPLES, []):
        reading = repository.readings.find_one({"event": LOCATION_EVENT, "device_id": point["device_id"], "ts": point["ts"]})
        if reading is None or location_fields(reading) != location_fields(point):
            raise ValueError("A track point has not migrated")
    for point in archive.get(LEGACY_POSITIONS, []):
        if position_update(repository.readings.find_one({"_id": point["_id"]}), point):
            raise ValueError("An event position has not migrated")

    directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path = directory / f"location-storage-{timestamp}.json"
    payload = {"database": repository.database_name, "collections": archive}
    with path.open("x", encoding="utf-8") as output:
        output.write(json_util.dumps(payload, indent=2))
    if json_util.loads(path.read_text(encoding="utf-8")) != payload:
        raise ValueError("Could not verify the location backup")
    for name, documents in archive.items():
        if list(database[name].find().sort("_id", 1)) != documents:
            raise ValueError("Legacy location data changed while it was being backed up")
    for name in archive:
        database.drop_collection(name)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--remove-legacy", action="store_true", help="Verify and archive the copied data before dropping the old collections")
    args = parser.parse_args()
    repository = None
    try:
        require_stopped_web()
        settings = build_config()
        if settings["DATABASE_BACKEND"] != "mongodb":
            raise ValueError("The configured database is not MongoDB")
        repository = build_repository(settings)
        repository.initialize()
        print("Location migration verified in readings.")
        if args.remove_legacy:
            path = archive_and_remove(repository, ROOT / ".runtime" / "backups")
            print(f"Legacy collections archived to {path} and removed." if path else "No legacy collections remain.")
        return 0
    except (DatabaseUnavailable, PyMongoError):
        print("Atlas did not accept the operation. Check the connection and database permissions.")
    except (ValueError, RuntimeError, OSError) as error:
        print(f"Location consolidation stopped: {error}")
    finally:
        if repository is not None:
            repository.close()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
