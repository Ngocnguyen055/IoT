"""Validate independent location samples and merge them into position views."""

from ..validation import ValidationError, finite_measurement, require_object
from ..models.reading import LOCATION_EVENT


# Matches the dashboard's fresh-location window.
LOCATION_MAX_AGE = 300
MAX_CLOCK_SKEW = 30
TRACK_LIMIT = 1000


def location_payload(payload, device_id, now):
    payload = require_object(payload)
    if payload.get("device_id") != device_id:
        raise ValidationError("bad device_id")
    timestamp = payload.get("ts")
    if type(timestamp) is not int or not 1 <= timestamp <= now + MAX_CLOCK_SKEW:
        raise ValidationError("bad field: ts")
    latitude, longitude = (payload.get(name) for name in ("lat", "lon"))
    if type(latitude) not in (int, float) or type(longitude) not in (int, float):
        raise ValidationError("lat/lon required")
    satellites = payload.get("gps_satellites")
    if satellites is not None and (type(satellites) is not int or not 0 <= satellites <= 100):
        raise ValidationError("bad field: gps_satellites")
    return {"device_id": device_id, "ts": timestamp, "lat": finite_measurement("lat", latitude),
            "lon": finite_measurement("lon", longitude), "gps_satellites": satellites or None}


def merge_track_points(readings, locations):
    if not locations:
        return readings
    points = readings + [{"event": LOCATION_EVENT, **point} for point in locations]
    return sorted(points, key=lambda point: (point["ts"], point["id"]))[-TRACK_LIMIT:]
