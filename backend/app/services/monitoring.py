"""Coordinate validation, timestamps, readings and pending device commands."""

import time

from ..validation import alert_identifier, alert_parameters, command_payload, telemetry_payload, track_parameters


class MonitoringService:
    def __init__(self, repository):
        self.repository = repository

    def record_telemetry(self, payload):
        reading = telemetry_payload(payload)
        received_at = int(time.time())
        age = reading.pop("event_age_s", None)
        if age is not None:
            reading["occurred_at"] = max(0, received_at - age)
        self.repository.save_reading(reading, received_at)

    def pending_command(self, device_id):
        return self.repository.pending_command(device_id)

    def issue_locate(self, payload):
        self.repository.queue_locate(command_payload(payload))

    def status(self, *, compact=False):
        result = self.repository.dashboard_snapshot(compact=True) if compact else self.repository.dashboard_snapshot()
        result["now"] = int(time.time())
        return result

    def alerts(self, snapshot=None, before=None, after=None):
        return self.repository.alert_page(**alert_parameters(snapshot, before, after))

    def alert(self, identifier):
        return self.repository.alert_by_id(alert_identifier(identifier))

    def track(self, device_id, hours):
        device_id, hours = track_parameters(device_id, hours)
        since = int(time.time()) - hours * 3600
        return {"device_id": device_id, "hours": hours,
                "points": self.repository.track_points(device_id, since)}
