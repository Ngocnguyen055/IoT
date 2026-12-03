"""Move previously recorded position data into the readings model."""

from ..models.reading import LOCATION_EVENT, Reading


LEGACY_SAMPLES = "phone_locations"
LEGACY_POSITIONS = "phone_event_locations"
POSITION_FIELDS = ("lat", "lon", "gps_satellites")


def location_fields(point):
    return {field: point[field] for field in POSITION_FIELDS}


def position_update(reading, point):
    if reading is None or reading["event"] == LOCATION_EVENT:
        raise ValueError("Saved position has no matching device reading")
    update = {**location_fields(point), "location_ts": point["ts"]}
    if reading.get("lat") is not None or reading.get("lon") is not None:
        if any(reading.get(field) != value for field, value in update.items()):
            raise ValueError("Saved position conflicts with the reading")
        return {}
    if point["lat"] is None or point["lon"] is None:
        raise ValueError("Saved position is missing coordinates")
    Reading.from_document({**reading, **update})
    return update


def legacy_sqlite_locations(connection):
    names = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    samples = [dict(row) for row in connection.execute(
        f"SELECT device_id,ts,lat,lon,gps_satellites FROM {LEGACY_SAMPLES} ORDER BY device_id,ts"
    )] if LEGACY_SAMPLES in names else []
    positions = [dict(row) for row in connection.execute(
        f"SELECT reading_id AS _id,ts,lat,lon,gps_satellites FROM {LEGACY_POSITIONS} ORDER BY reading_id"
    )] if LEGACY_POSITIONS in names else []
    return samples, positions


def consolidate_locations(readings, samples, positions, sequence):
    """Preserve existing IDs and allocate stable IDs for the old track points."""
    by_id = {reading["_id"]: reading for reading in readings}
    by_time = {(row["device_id"], row["ts"]): row for row in readings if row["event"] == LOCATION_EVENT}
    for point in positions:
        reading = by_id.get(point["_id"])
        update = position_update(reading, point)
        reading.update(update)
    for point in samples:
        key = (point["device_id"], point["ts"])
        existing = by_time.get(key)
        if existing is not None:
            if location_fields(existing) != location_fields(point):
                raise ValueError("Saved track point conflicts with a location reading")
            continue
        sequence += 1
        document = Reading(id=sequence, event=LOCATION_EVENT, **point).to_document()
        readings.append(document)
        by_time[key] = document
    return sequence
