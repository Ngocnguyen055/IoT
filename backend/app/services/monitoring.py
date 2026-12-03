"""Coordinate validation, timestamps, readings and pending device commands."""

import time

from ..validation import alert_identifier, alert_parameters, command_payload, telemetry_payload, track_parameters
from .location import LOCATION_MAX_AGE, TRACK_LIMIT, location_payload, merge_track_points
from .sos_waveform import decode_waveform, waveform_payload


class MonitoringService:
    def __init__(self, repository, *, location_device="ngoc-01"):
        self.repository = repository
        self.location_device = location_device

    def record_telemetry(self, payload):
        reading = telemetry_payload(payload)
        received_at = int(time.time())
        age = reading.pop("event_age_s", None)
        if age is not None:
            reading["occurred_at"] = max(0, received_at - age)
        event = reading["event"]
        if reading["lat"] is None and reading["device_id"] == self.location_device:
            occurred_at = reading.get("occurred_at", received_at)
            position = self._latest_location(self.location_device, occurred_at - LOCATION_MAX_AGE, occurred_at)
            if position is not None:
                reading.update({field: position[field] for field in ("lat", "lon", "gps_satellites")})
                reading["location_ts"] = position["ts"]
        return self.repository.save_reading(reading, received_at), event

    def record_location(self, payload):
        location = location_payload(payload, self.location_device, int(time.time()))
        self.repository.save_location(location)

    def _latest_location(self, device_id, since, until):
        points = self.repository.locations_between(device_id, since, until, limit=1)
        return points[0] if points else None

    def record_sos_waveform(self, identifier, payload):
        identifier = alert_identifier(identifier)
        device, packet = waveform_payload(payload)
        item = self.repository.alert_by_id(identifier)
        if not item or item["event"] != "button" or item["device_id"] != device:
            return False
        self.repository.save_sos_waveform(identifier, packet)
        return True

    def sos_waveform(self, identifier):
        packet = self.repository.sos_waveform(alert_identifier(identifier))
        if packet is None:
            return None
        return {"samples": decode_waveform(packet), "age_ms": packet["age_ms"],
                "quality": packet["quality"], "sample_rate_hz": 25}

    def pending_command(self, device_id):
        return self.repository.pending_command(device_id)

    def issue_locate(self, payload):
        self.repository.queue_locate(command_payload(payload))

    def status(self, *, compact=False):
        result = self.repository.dashboard_snapshot(compact=True) if compact else self.repository.dashboard_snapshot()
        now = int(time.time())
        latest = result["latest"]
        device_id = latest["device_id"] if latest else self.location_device
        sample = self._latest_location(device_id, 0, now)
        position = result["last_location"]
        if sample is not None and (position is None or position["device_id"] != device_id or sample["ts"] > position["ts"]):
            result["last_location"] = {"device_id": device_id, **{k: v for k, v in sample.items() if k != "id"}}
        result["now"] = now
        return result

    def alerts(self, snapshot=None, before=None, after=None):
        return self.repository.alert_page(**alert_parameters(snapshot, before, after))

    def alert(self, identifier):
        return self.repository.alert_by_id(alert_identifier(identifier))

    def track(self, device_id, hours):
        device_id, hours = track_parameters(device_id, hours)
        now = int(time.time())
        since = now - hours * 3600
        points = self.repository.track_points(device_id, since)
        locations = self.repository.locations_between(device_id, since, now, limit=TRACK_LIMIT)
        return {"device_id": device_id, "hours": hours, "points": merge_track_points(points, locations)}
