"""Stored telemetry and alert model; units and field names match the device API."""

from dataclasses import dataclass
from copy import deepcopy
import math


HEALTH_EVENTS = {"low_bpm", "high_bpm", "low_spo2"}
EVENTS = {"telemetry", "button", "remote", *HEALTH_EVENTS}
LOCATION_EVENT = "location"
SIGNAL_QUALITIES = ("clean", "noisy")
ALERT_SEVERITIES = ("warning", "urgent")
OPTIONAL_READING_FIELDS = ("signal_quality", "severity", "occurred_at", "location_ts", "resolved_at")
MEASUREMENT_RANGES = {
    "lat": (-90, 90), "lon": (-180, 180), "gps_satellites": (0, 100),
    "bpm": (0, 300), "spo2": (0, 100), "battery_pct": (0, 100),
    "battery_voltage": (0, 100), "current_ma": (-10000, 10000),
}
READING_FIELDS = ("device_id", "ts", "event", *MEASUREMENT_RANGES)
NUMBER_TYPES = ["double", "int", "long"]


@dataclass(frozen=True)
class Reading:
    id: int
    device_id: str
    ts: int
    event: str
    lat: float | None = None
    lon: float | None = None
    gps_satellites: float | None = None
    bpm: float | None = None
    spo2: float | None = None
    battery_pct: float | None = None
    battery_voltage: float | None = None
    current_ma: float | None = None
    signal_quality: str | None = None
    severity: str | None = None
    occurred_at: int | None = None
    location_ts: int | None = None
    resolved_at: int | None = None

    def __post_init__(self):
        if not isinstance(self.id, int) or isinstance(self.id, bool) or not 1 <= self.id <= 2**63 - 1:
            raise ValueError("Reading ID must be a positive BSON integer")
        if not isinstance(self.device_id, str) or not 1 <= len(self.device_id) <= 64:
            raise ValueError("Reading device_id must have 1 to 64 characters")
        if not isinstance(self.ts, int) or isinstance(self.ts, bool) or self.ts < 0:
            raise ValueError("Reading timestamp must be Unix seconds")
        if self.event not in EVENTS and self.event != LOCATION_EVENT:
            raise ValueError("Unsupported reading event")
        for name, (lower, upper) in MEASUREMENT_RANGES.items():
            value = getattr(self, name)
            if value is not None and (not isinstance(value, (int, float)) or isinstance(value, bool)
                                      or not math.isfinite(value) or not lower <= value <= upper):
                raise ValueError(f"Invalid reading field: {name}")
        if (self.lat is None) != (self.lon is None):
            raise ValueError("Latitude and longitude must be present together")
        if self.event == LOCATION_EVENT and self.lat is None:
            raise ValueError("Location reading requires coordinates")
        if self.signal_quality is not None and self.signal_quality not in SIGNAL_QUALITIES:
            raise ValueError("Invalid signal quality")
        if self.severity is not None and (self.event not in HEALTH_EVENTS or self.severity not in ALERT_SEVERITIES):
            raise ValueError("Invalid health alert severity")
        if self.occurred_at is not None and (
            not isinstance(self.occurred_at, int) or isinstance(self.occurred_at, bool)
            or self.event in {"telemetry", LOCATION_EVENT} or not 0 <= self.occurred_at <= self.ts
        ):
            raise ValueError("Invalid event timestamp")
        if self.location_ts is not None:
            reference = self.ts if self.occurred_at is None else self.occurred_at
            if (self.event == LOCATION_EVENT or self.lat is None or not isinstance(self.location_ts, int)
                    or isinstance(self.location_ts, bool) or not 0 <= self.location_ts <= reference):
                raise ValueError("Invalid position timestamp")
        if self.resolved_at is not None and (
            self.event in {"telemetry", LOCATION_EVENT} or not isinstance(self.resolved_at, int)
            or isinstance(self.resolved_at, bool)
            or not self.ts <= self.resolved_at <= 2**63 - 1
        ):
            raise ValueError("Invalid event resolution timestamp")

    def to_document(self):
        document = {"_id": self.id, **{name: getattr(self, name) for name in READING_FIELDS}}
        # Optional in BSON so the existing documents and migration fingerprints stay valid.
        for field in OPTIONAL_READING_FIELDS:
            value = getattr(self, field)
            if value is not None:
                document[field] = value
        return document

    def to_public(self):
        result = {name: getattr(self, name) for name in READING_FIELDS}
        result["id"] = self.id
        result.update({field: getattr(self, field) for field in OPTIONAL_READING_FIELDS
                       if field not in ("location_ts", "resolved_at") or getattr(self, field) is not None})
        for name in ("gps_satellites", "bpm", "spo2"):
            value = result[name]
            if isinstance(value, float) and value.is_integer():
                result[name] = int(value)
        return result

    @classmethod
    def from_document(cls, document, *, strict=False):
        if strict and set(document) - set(OPTIONAL_READING_FIELDS) != {"_id", *READING_FIELDS}:
            raise ValueError("Stored reading fields differ from the model")
        if strict and any(field in document and document[field] is None for field in OPTIONAL_READING_FIELDS):
            raise ValueError("Optional reading fields must be absent or valid")
        return cls(id=document["_id"], **{name: document.get(name) for name in (*READING_FIELDS, *OPTIONAL_READING_FIELDS)})

    @staticmethod
    def json_schema():
        properties = {
            "_id": {"bsonType": ["int", "long"], "minimum": 1},
            "device_id": {"bsonType": "string", "minLength": 1, "maxLength": 64},
            "ts": {"bsonType": ["int", "long"], "minimum": 0},
            "event": {"enum": sorted(EVENTS | {LOCATION_EVENT})},
        }
        properties.update({name: {"bsonType": [*NUMBER_TYPES, "null"], "minimum": limits[0], "maximum": limits[1]}
                           for name, limits in MEASUREMENT_RANGES.items()})
        properties["signal_quality"] = {"enum": list(SIGNAL_QUALITIES)}
        properties["severity"] = {"enum": list(ALERT_SEVERITIES)}
        properties["occurred_at"] = {"bsonType": ["int", "long"], "minimum": 0}
        properties["location_ts"] = {"bsonType": ["int", "long"], "minimum": 0}
        properties["resolved_at"] = {"bsonType": ["int", "long"], "minimum": 0}
        return {"bsonType": "object", "required": ["_id", *READING_FIELDS], "additionalProperties": False,
                "properties": properties,
                "oneOf": [{"properties": {"lat": {"bsonType": "null"}, "lon": {"bsonType": "null"}}},
                          {"properties": {"lat": {"bsonType": NUMBER_TYPES}, "lon": {"bsonType": NUMBER_TYPES}}}]}

    @classmethod
    def previous_validators(cls):
        """Exact validators used by earlier firmware and application versions."""
        before_resolution = cls.json_schema()
        del before_resolution["properties"]["resolved_at"]
        previous = deepcopy(before_resolution)
        del previous["properties"]["location_ts"]
        previous["properties"]["event"]["enum"].remove(LOCATION_EVENT)
        edge_ai = deepcopy(previous)
        properties = edge_ai["properties"]
        properties["event"]["enum"].remove("low_bpm")
        del properties["severity"]
        del properties["occurred_at"]
        original = deepcopy(edge_ai)
        del original["properties"]["signal_quality"]
        return tuple({"$jsonSchema": schema} for schema in (edge_ai, original, previous, before_resolution))
