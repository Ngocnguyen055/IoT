"""Coordinate validation, timestamps, readings and pending device commands."""

import time

from ..models.reading import HEALTH_EVENTS
from ..validation import (ValidationError, alert_identifier, alert_parameters, alert_search_parameters,
                          command_payload, require_object, telemetry_payload, track_parameters)
from .location import LOCATION_MAX_AGE, TRACK_LIMIT, location_payload, merge_track_points
from .sos_waveform import decode_waveform, waveform_payload


def _event_time(item):
    occurred_at = item.get("occurred_at")
    return item["ts"] if occurred_at is None else occurred_at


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

    def alerts(self, snapshot=None, before=None, after=None, *, q=None, since=None, until=None):
        search = alert_search_parameters(q, since, until)
        result = self.repository.alert_page(**alert_parameters(snapshot, before, after), search=search)
        pagination = result["pagination"]
        pagination["has_unresolved"] = self.repository.has_unresolved_alerts(pagination["snapshot"], search=search)
        if search.query or search.since is not None:
            pagination["filtered"] = True
        return result

    def alert(self, identifier):
        return self.repository.alert_by_id(alert_identifier(identifier))

    def resolve_alert(self, identifier, snapshot=None, *, q=None, since=None, until=None):
        snapshot = alert_parameters(snapshot)["snapshot"]
        search = alert_search_parameters(q, since, until)
        item = self.alert(identifier)
        if item is not None and "resolved_at" not in item:
            item = self.repository.resolve_alert(item["id"], max(item["ts"], int(time.time())))
        if item is None:
            return None
        result = {"item": item}
        if snapshot is not None:
            result["has_unresolved"] = self.repository.has_unresolved_alerts(snapshot, search=search)
        return result

    def resolve_all_alerts(self, payload):
        payload = require_object(payload)
        snapshot = alert_parameters(payload.get("snapshot"))["snapshot"]
        if snapshot is None:
            raise ValidationError("snapshot required")
        search = alert_search_parameters(payload.get("q"), payload.get("since"), payload.get("until"))
        return self.repository.resolve_all_alerts(snapshot, int(time.time()), search=search)

    def _track_between(self, device_id, since, until):
        points = self.repository.track_points(device_id, since, until)
        locations = self.repository.locations_between(device_id, since, until, limit=TRACK_LIMIT)
        return merge_track_points(points, locations)

    def track(self, device_id, hours, *, sos_scope=False):
        device_id, hours = track_parameters(device_id, hours)
        now = int(time.time())
        since = now - hours * 3600
        result = {"device_id": device_id, "hours": hours}
        if sos_scope:
            item = self.repository.latest_sos(device_id)
            result["sos"] = None
            if item is not None:
                started_at = _event_time(item)
                resolved_at = item.get("resolved_at")
                result["sos"] = {"id": item["id"], "started_at": started_at, "resolved_at": resolved_at}
                if resolved_at is not None:
                    return {**result, "points": []}
                since = max(since, started_at)
        return {**result, "points": self._track_between(device_id, since, now)}

    def event_track(self, identifier):
        item = self.alert(identifier)
        if item is None or item["event"] not in {"button", *HEALTH_EVENTS}:
            return None
        since = _event_time(item)
        resolved_at = item.get("resolved_at")
        until = int(time.time()) if resolved_at is None else resolved_at
        return {"points": self._track_between(item["device_id"], since, until)}
