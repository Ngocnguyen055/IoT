"""Alert history ordering and response shape, shared by both storage backends."""

from dataclasses import dataclass
import re
import unicodedata

from .models import EVENTS


ALERT_EVENTS = tuple(sorted(EVENTS - {"telemetry"}))
ALERT_PAGE_SIZE = 20
HOME_ALERT_LIMIT = 8
EVENT_SEARCH_NAMES = {
    "button": "Nhấn nút SOS",
    "high_bpm": "Cảnh báo nhịp tim cao Cảnh báo BPM trên ngưỡng",
    "low_bpm": "Cảnh báo nhịp tim thấp BPM",
    "low_spo2": "Cảnh báo SpO₂ thấp",
    "remote": "Yêu cầu định vị từ website",
}


def normalize_search(value):
    value = unicodedata.normalize("NFKD", value.casefold()).replace("đ", "d")
    return " ".join("".join(char for char in value if not unicodedata.combining(char)).split())


@dataclass(frozen=True)
class AlertSearch:
    query: str = ""
    since: int | None = None
    until: int | None = None

    @property
    def matching_events(self):
        term = normalize_search(self.query)
        return [event for event, title in EVENT_SEARCH_NAMES.items()
                if term and (term in normalize_search(title) or term in event)]


def alert_filter(snapshot=None, before=None, after=None, *, search=AlertSearch()):
    query = {"event": {"$in": list(ALERT_EVENTS)}}
    bounds = {}
    if snapshot is not None:
        bounds["$lte"] = snapshot
    if before is not None:
        bounds["$lt"] = before
    if after is not None:
        bounds["$gt"] = after
    if bounds:
        query["_id"] = bounds
    conditions = []
    if search.query:
        conditions.append({"$or": [
            {"event": {"$in": search.matching_events}},
            {"device_id": {"$regex": re.escape(search.query), "$options": "i"}},
        ]})
    if search.since is not None:
        times = {"$gte": search.since, "$lt": search.until}
        conditions.append({"$or": [{"occurred_at": times}, {"occurred_at": None, "ts": times}]})
    if conditions:
        query["$and"] = conditions
    return query


def alert_page_result(items, snapshot, *, has_previous, has_next):
    has_previous, has_next = bool(items) and has_previous, bool(items) and has_next
    return {"items": items, "pagination": {
        "page_size": ALERT_PAGE_SIZE, "snapshot": snapshot,
        "has_previous": has_previous, "has_next": has_next,
        "previous_after": items[0]["id"] if has_previous else None,
        "next_before": items[-1]["id"] if has_next else None,
    }}
