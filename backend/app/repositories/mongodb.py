"""MongoDB implementation of the existing readings and commands storage contract."""

from functools import wraps
import logging

from pymongo import ASCENDING, DESCENDING, ReadPreference, ReturnDocument, timeout
from pymongo.errors import DuplicateKeyError, OperationFailure, PyMongoError
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

from .errors import DatabaseUnavailable
from ..migrations.location_readings import LEGACY_POSITIONS, LEGACY_SAMPLES, location_fields, position_update
from ..models import DeviceCommand, Reading, ReadingCounter
from ..models.reading import LOCATION_EVENT, OPTIONAL_READING_FIELDS
from ..alerts import ALERT_PAGE_SIZE, HOME_ALERT_LIMIT, AlertSearch, alert_filter, alert_page_result
from .indexes import ALERT_INDEX, DEVICE_LOCATION_INDEX, GPS_FILTER, LOCATION_INDEX, ensure_reading_indexes

logger = logging.getLogger(__name__)
DEVICE_POSITION_FILTER = {**GPS_FILTER, "event": {"$ne": LOCATION_EVENT}, "location_ts": None}


def storage_errors(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except PyMongoError as error:
            reason = "connection"
            if isinstance(error, OperationFailure) and error.code in {13, 18}:
                reason = "authentication"
            raise DatabaseUnavailable(reason) from None
    return wrapped


def public_reading(document):
    if document is None:
        return None
    return Reading.from_document(document).to_public()


class MongoDBRepository:
    def __init__(self, client, database):
        self.client = client
        self.database_name = database
        self.database = client[database]
        self.readings = self.database["readings"]
        self.commands = self.database["commands"]
        self.counters = self.database["counters"]
        self.waveforms = self.database["sos_waveforms"]

    @storage_errors
    def initialize(self):
        try:
            self.client.admin.command("ping")
            hello = self.client.admin.command("hello")
            if not hello.get("setName") and hello.get("msg") != "isdbgrid":
                raise DatabaseUnavailable("transactions_require_replica_set")
            validator = self.readings.options().get("validator")
            if validator in Reading.previous_validators():
                self.database.command({"collMod": "readings", "validator": {"$jsonSchema": Reading.json_schema()},
                                       "validationLevel": "strict", "validationAction": "error"})
            self._initialize_storage()
        except Exception:
            self.close()
            raise

    def _initialize_storage(self):
        ensure_reading_indexes(self.readings)
        latest = self.readings.find_one({}, {"_id": 1}, sort=[("_id", DESCENDING)])
        maximum = latest["_id"] if latest else 0
        if not isinstance(maximum, int) or isinstance(maximum, bool) or maximum < 0:
            raise ValueError("MongoDB readings must use positive integer IDs")
        self.counters.update_one({"_id": "readings"}, {"$max": {"value": maximum}}, upsert=True)
        counter = self.counters.find_one({"_id": "readings"})
        ReadingCounter.from_document(counter)
        self._migrate_positions()

    def close(self):
        self.client.close()

    def _with_transaction(self, operation):
        with timeout(10), self.client.start_session() as session:
            return session.with_transaction(
                operation,
                read_concern=ReadConcern("snapshot"),
                write_concern=WriteConcern("majority"),
                read_preference=ReadPreference.PRIMARY,
            )

    @storage_errors
    def save_reading(self, reading, timestamp):
        try:
            return self._persist_reading(reading, timestamp)
        except OperationFailure as error:
            if error.code != 121 or not any(field in reading for field in OPTIONAL_READING_FIELDS):
                raise
            validator = self.readings.options().get("validator")
            if validator not in Reading.previous_validators():
                raise
            properties = validator["$jsonSchema"]["properties"]
            if reading["event"] not in properties["event"]["enum"]:
                raise DatabaseUnavailable("reading_schema_upgrade_required") from None
            compatible = {key: value for key, value in reading.items() if key in properties}
            if compatible == reading:
                raise
            if "location_ts" in reading and "location_ts" not in compatible:
                compatible.update(lat=None, lon=None, gps_satellites=None)
            # The first transaction was rejected. Preserve the original reading
            # in a fresh transaction until Atlas accepts the optional fields.
            identifier = self._persist_reading(compatible, timestamp)
            logger.warning("Saved reading with a legacy Atlas validator; optional metadata was omitted")
            return identifier

    def _persist_reading(self, reading, timestamp):
        def persist(session):
            counter = self.counters.find_one_and_update(
                {"_id": "readings"}, {"$inc": {"value": 1}},
                return_document=ReturnDocument.AFTER, session=session,
            )
            document = Reading(id=counter["value"], ts=timestamp, **reading).to_document()
            self.readings.insert_one(document, session=session)
            if reading["event"] == "remote":
                self.commands.update_one({"_id": reading["device_id"]}, {"$set": {"cmd": "NONE"}}, session=session)
            return document["_id"]
        return self._with_transaction(persist)

    @storage_errors
    def save_location(self, location):
        identity = {"event": LOCATION_EVENT, "device_id": location["device_id"], "ts": location["ts"]}
        if self.readings.find_one(identity, {"_id": 1}) is not None:
            return
        reading = {"event": LOCATION_EVENT, "device_id": location["device_id"], **location_fields(location)}
        try:
            self._persist_reading(reading, location["ts"])
        except DuplicateKeyError:
            if self.readings.find_one(identity, {"_id": 1}) is None:
                raise

    def _migrate_positions(self):
        # The old collections stay available until the new documents have been checked.
        for point in self.database[LEGACY_SAMPLES].find({}, {"_id": 0}).sort([("device_id", ASCENDING), ("ts", ASCENDING)]):
            self.save_location(point)
            stored = self.readings.find_one({"event": LOCATION_EVENT, "device_id": point["device_id"], "ts": point["ts"]})
            if location_fields(stored) != location_fields(point):
                raise ValueError("Saved track point conflicts with a location reading")
        for point in self.database[LEGACY_POSITIONS].find().sort("_id", ASCENDING):
            identity = {"_id": point["_id"]}
            reading = self.readings.find_one(identity)
            update = position_update(reading, point)
            if update:
                result = self.readings.update_one({**identity, "lat": None, "lon": None}, {"$set": update})
                if not result.matched_count:
                    position_update(self.readings.find_one(identity), point)

    @storage_errors
    def locations_between(self, device_id, since, until, *, limit):
        query = {"event": LOCATION_EVENT, "device_id": device_id, "ts": {"$gte": since, "$lte": until}}
        fields = ("ts", "lat", "lon", "gps_satellites")
        rows = self.readings.find(query, {field: 1 for field in fields}).sort("ts", DESCENDING).limit(limit)
        return [{"id": int(row["_id"]), **{field: row[field] for field in fields}} for row in rows]

    @storage_errors
    def save_sos_waveform(self, identifier, packet):
        self.waveforms.update_one({"_id": identifier}, {"$setOnInsert": {"packet": packet}}, upsert=True)

    @storage_errors
    def sos_waveform(self, identifier):
        document = self.waveforms.find_one({"_id": identifier})
        return document["packet"] if document else None

    @storage_errors
    def pending_command(self, device_id):
        command = self.commands.find_one({"_id": device_id})
        return DeviceCommand.from_document(command).cmd if command else "NONE"

    @storage_errors
    def queue_locate(self, device_id):
        command = DeviceCommand(device_id, "LOCATE")
        self.commands.update_one({"_id": command.device_id}, {"$set": {"cmd": command.cmd}}, upsert=True)

    @storage_errors
    def dashboard_snapshot(self, *, compact=False):
        readings = self.readings.find({"event": {"$ne": LOCATION_EVENT}}).sort("_id", DESCENDING).limit(1 if compact else 150)
        history = [public_reading(row) for row in readings]
        location = next(self.readings.find(DEVICE_POSITION_FILTER).hint(LOCATION_INDEX).sort("_id", DESCENDING).limit(1), None)
        alerts = [public_reading(row) for row in self.readings.find(alert_filter()).hint(ALERT_INDEX).sort("_id", DESCENDING).limit(HOME_ALERT_LIMIT if compact else 20)]
        commands = [{"device_id": row["_id"], "cmd": row.get("cmd", "NONE")} for row in self.commands.find()]
        result = {
            "latest": history[0] if history else None,
            "history": history,
            "last_location": {key: location.get(key) for key in ("device_id", "lat", "lon", "ts")} if location else None,
            "alerts": alerts,
            "commands": commands,
        }
        if compact:
            result.pop("history")
        return result

    @storage_errors
    def alert_by_id(self, identifier):
        return public_reading(self.readings.find_one({"_id": identifier, **alert_filter()}))

    @storage_errors
    def latest_sos(self, device_id):
        rows = self.readings.find({"device_id": device_id, "event": "button"}).hint(ALERT_INDEX)
        return public_reading(next(rows.sort("_id", DESCENDING).limit(1), None))

    @storage_errors
    def resolve_alert(self, identifier, timestamp):
        identity = {"_id": identifier, **alert_filter()}
        updated = self.readings.find_one_and_update({**identity, "resolved_at": None},
                                                    {"$set": {"resolved_at": timestamp}},
                                                    return_document=ReturnDocument.AFTER)
        return public_reading(updated if updated is not None else self.readings.find_one(identity))

    @storage_errors
    def resolve_all_alerts(self, snapshot, timestamp, *, search=AlertSearch()):
        query = {**alert_filter(snapshot, search=search), "resolved_at": None}
        update = [{"$set": {"resolved_at": {"$max": ["$ts", timestamp]}}}]
        result = self._with_transaction(lambda session: self.readings.update_many(query, update, session=session))
        return result.modified_count

    @storage_errors
    def has_unresolved_alerts(self, snapshot, *, search=AlertSearch()):
        query = {**alert_filter(snapshot, search=search), "resolved_at": None}
        return next(self.readings.find(query, {"_id": 1}).hint(ALERT_INDEX).limit(1), None) is not None

    @storage_errors
    def alert_page(self, snapshot=None, before=None, after=None, *, search=AlertSearch()):
        query = alert_filter(snapshot, before, after, search=search)
        direction = ASCENDING if after is not None else DESCENDING
        rows = list(self.readings.find(query).hint(ALERT_INDEX).sort("_id", direction).limit(ALERT_PAGE_SIZE + 1))
        extra = len(rows) > ALERT_PAGE_SIZE
        rows = rows[:ALERT_PAGE_SIZE]
        if after is not None:
            rows.reverse()
        if snapshot is None:
            snapshot = rows[0]["_id"] if rows else 0
        has_previous = extra if after is not None else False
        has_next = extra if after is None else False
        if rows and before is not None:
            previous = alert_filter(snapshot, after=rows[0]["_id"], search=search)
            has_previous = next(self.readings.find(previous, {"_id": 1}).hint(ALERT_INDEX).limit(1), None) is not None
        if rows and after is not None:
            following = alert_filter(snapshot, before=rows[-1]["_id"], search=search)
            has_next = next(self.readings.find(following, {"_id": 1}).hint(ALERT_INDEX).limit(1), None) is not None
        return alert_page_result([public_reading(row) for row in rows], snapshot, has_previous=has_previous, has_next=has_next)

    @storage_errors
    def track_points(self, device_id, since, until=2**63 - 1):
        query = {**DEVICE_POSITION_FILTER, "device_id": device_id, "ts": {"$gte": since, "$lte": until}}
        rows = list(self.readings.find(query).hint(DEVICE_LOCATION_INDEX).sort("_id", DESCENDING).limit(1000))
        return [{"id": int(row["_id"]), **{key: row.get(key) for key in ("ts", "lat", "lon", "gps_satellites", "event")}}
                for row in reversed(rows)]
