"""Characterize the current HTTP contract using isolated SQLite databases."""

from base64 import b64encode
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from backend.app import create_app


ROOT = Path(__file__).resolve().parents[1]
TEST_CONFIG = {
    "DATABASE_BACKEND": "sqlite",
    "DEVICE_ID": "ngoc-01",
    "ADMIN_PASSWORD": "test-admin-only",
    "DEVICE_KEY": "test-device-only",
    "SESSION_SECRET": "test-session-only",
    "LOCATION_UPLOAD_KEY": "testlocationkey",
}


class ApiContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (ROOT / ".runtime").mkdir(exist_ok=True)
        cls.temporary = tempfile.TemporaryDirectory(prefix="api-tests-", dir=ROOT / ".runtime")
        cls.directory = Path(cls.temporary.name)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def setUp(self):
        self.app = self.make_app(self.directory / (self._testMethodName + ".sqlite3"))
        self.repository = self.app.extensions["sos_repository"]
        self.client = self.app.test_client()
        self.headers = {"X-Device-Key": TEST_CONFIG["DEVICE_KEY"]}

    def make_app(self, database):
        return create_app({**TEST_CONFIG, "DB_PATH": str(database), "TESTING": True})

    def login(self):
        response = self.client.post("/login", data={"password": TEST_CONFIG["ADMIN_PASSWORD"]})
        self.assertEqual(response.status_code, 302)

    def post_reading(self, **changes):
        payload = {
            "device_id": "ngoc-01", "event": "telemetry",
            "lat": None, "lon": None, "gps_satellites": 0,
            "bpm": 72, "spo2": 98, "battery_pct": 80.4,
            "battery_voltage": 4.004, "current_ma": 0.6,
        }
        payload.update(changes)
        return self.client.post("/api/device/telemetry", json=payload, headers=self.headers)

    def seed(self, rows):
        with self.repository.connect() as db:
            db.executemany(
                "INSERT INTO readings(device_id,ts,event,lat,lon) VALUES(?,?,?,?,?)", rows
            )

    def test_access_boundaries(self):
        self.assertEqual(self.client.get("/").headers["Location"], "/login")
        self.assertEqual(self.client.get("/login").status_code, 200)
        for path in ("/api/status", "/api/track"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json, {"error": "login required"})
        self.assertEqual(self.client.post("/api/command", json={}).status_code, 401)
        for headers in ({}, {"X-Device-Key": "wrong-key"}):
            with self.subTest(headers=headers):
                self.assertEqual(self.client.get("/api/device/command", headers=headers).status_code, 401)
                self.assertEqual(self.client.post("/api/device/telemetry", json={}, headers=headers).status_code, 401)

    def test_login_dashboard_static_files_and_logout(self):
        self.assertEqual(self.client.post("/login", data={"password": "wrong"}).status_code, 401)
        self.login()
        self.assertEqual(self.client.get("/").status_code, 200)
        for path in ("/static/app.js", "/static/style.css"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            response.close()
        self.assertEqual(self.client.post("/logout").headers["Location"], "/login")
        self.assertEqual(self.client.get("/api/status").status_code, 401)

    def test_empty_dashboard(self):
        self.login()
        response = self.client.get("/api/status")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json), {"latest", "history", "last_location", "alerts", "commands", "now"})
        for field in ("history", "alerts", "commands"):
            self.assertEqual(response.json[field], [])
        self.assertIsNone(response.json["latest"])
        self.assertIsNone(response.json["last_location"])

    def test_location_readings_feed_track_and_freeze_device_reading_positions(self):
        now = 1800001000
        headers = {"X-Location-Key": TEST_CONFIG["LOCATION_UPLOAD_KEY"]}
        point = {"device_id": "ngoc-01", "ts": now - 301, "lat": 21.1, "lon": 105.1, "gps_satellites": 16}
        url = "/api/location"
        with patch("backend.app.services.monitoring.time.time", return_value=now):
            self.login()
            self.assertEqual(self.client.post(url, json=point, headers=self.headers).status_code, 401)
            self.assertEqual(self.client.post(url, json=point, headers=headers).status_code, 200)
            old_headers = {"X-Phone-Location-Key": TEST_CONFIG["LOCATION_UPLOAD_KEY"]}
            self.assertEqual(self.client.post("/api/phone/location", json={**point, "lat": 22}, headers=old_headers).status_code, 200)
            latest_point = {**point, "ts": now - 20, "lat": 21.2, "gps_satellites": 0}
            self.assertEqual(self.client.post(url, json=latest_point, headers=headers).status_code, 200)
            self.assertEqual(self.client.post(url, json={**point, "ts": now - 310, "lat": 21}, headers=headers).status_code, 200)
            dashboard = self.client.get("/api/dashboard").json
            self.assertIsNone(dashboard["latest"])
            self.assertEqual(dashboard["last_location"], {**latest_point, "gps_satellites": None})
            self.assertEqual(dashboard["alerts"], [])
            self.assertEqual(self.post_reading(event="button", event_age_s=50).status_code, 200)
            dashboard = self.client.get("/api/dashboard").json
            sos = dashboard["alerts"][0]
            self.assertEqual(dashboard["last_location"]["ts"], now - 20)
            self.assertEqual((sos["lat"], sos["lon"], sos["gps_satellites"]), (21.1, 105.1, 16))
            self.assertEqual(sos["location_ts"], point["ts"])
            self.assertEqual(self.client.get(f"/api/alerts/{sos['id']}").json["item"], sos)
            self.assertEqual(self.client.get("/api/alerts").json["items"], [sos])
            self.assertEqual(self.client.get("/api/status").json["history"], [sos])
            points = self.client.get("/api/track?device_id=ngoc-01&hours=1").json["points"]
            self.assertEqual([point["lat"] for point in points], [21, 21.1, 21.2])
            self.assertTrue(all(point["event"] == "location" and point["id"] > 0 for point in points))
            self.assertEqual(self.post_reading().status_code, 200)
            latest = self.client.get("/api/dashboard").json["latest"]
            self.assertEqual((latest["lat"], latest["bpm"], latest["location_ts"]), (21.2, 72, now - 20))
            self.assertEqual(self.client.get("/api/track?device_id=ngoc-01&hours=1").json["points"], points)

    def test_location_fallback_validates_points_and_preserves_device_gps_and_event_time(self):
        now = 1800001000
        headers = {"X-Location-Key": TEST_CONFIG["LOCATION_UPLOAD_KEY"]}
        point = {"device_id": "ngoc-01", "ts": now - 305, "lat": 0, "lon": 0, "gps_satellites": 12}
        url = "/api/location"
        with patch("backend.app.services.monitoring.time.time", return_value=now):
            for invalid in ({"device_id": "other"}, {"ts": now + 31}, {"ts": 0},
                            {"lat": None}, {"lat": True}, {"lon": 181}, {"gps_satellites": 12.5}):
                self.assertEqual(self.client.post(url, json={**point, **invalid}, headers=headers).status_code, 400)
            self.assertEqual(self.client.post(url, json=point, headers=headers).status_code, 200)
            self.assertEqual(self.post_reading(event="button").status_code, 200)
            self.assertEqual(self.client.post(url, json={**point, "ts": now}, headers=headers).status_code, 200)
            self.assertEqual(self.post_reading(event="button", device_id="other").status_code, 200)
            self.assertEqual(self.post_reading(event="button", lat=21, lon=105, gps_satellites=5).status_code, 200)
            self.assertEqual(self.post_reading(event="button", event_age_s=4).status_code, 200)
            self.assertEqual(self.post_reading(event="button", event_age_s=5).status_code, 200)
            self.login()
            alerts = self.client.get("/api/alerts").json["items"]
            self.assertEqual([(item["lat"], item["lon"]) for item in alerts],
                             [(0, 0), (None, None), (21, 105), (None, None), (None, None)])
            self.assertEqual(alerts[0]["location_ts"], point["ts"])
            self.assertEqual(alerts[2]["gps_satellites"], 5)

    def test_resolved_sos_archives_its_route_and_the_next_sos_starts_a_new_one(self):
        now = 1800001000
        track_url = "/api/track?device_id=ngoc-01&hours=1"
        headers = {"X-Location-Key": TEST_CONFIG["LOCATION_UPLOAD_KEY"]}
        point = {"device_id": "ngoc-01", "lat": 21, "lon": 105, "gps_satellites": 8}
        with patch("backend.app.services.monitoring.time.time", return_value=now) as clock:
            self.login()
            self.assertEqual(self.client.post("/api/location", headers=headers, json={**point, "ts": now - 60}).status_code, 200)
            self.assertEqual(len(self.client.get(track_url + "&scope=sos").json["points"]), 1)
            self.assertEqual(self.post_reading(event="button", event_age_s=10).status_code, 200)
            sos = self.client.get("/api/dashboard").json["alerts"][0]
            detail = f"/api/alerts/{sos['id']}"
            clock.return_value = now + 20
            self.assertEqual(self.client.post("/api/location", headers=headers, json={**point, "ts": now - 4}).status_code, 200)
            self.assertEqual(self.post_reading(lat=21.1, lon=105).status_code, 200)
            active = self.client.get(track_url + "&scope=sos").json
            self.assertEqual(active["sos"], {"id": sos["id"], "started_at": now - 10, "resolved_at": None})
            self.assertEqual([p["ts"] for p in active["points"]], [now - 4, now + 20])

            anonymous = self.app.test_client()
            self.assertEqual(anonymous.post(detail + "/resolve", json={}, headers=self.headers).status_code, 401)
            self.assertEqual(anonymous.get(detail + "/track").status_code, 401)
            self.assertEqual(self.client.post(detail + "/resolve").status_code, 400)
            resolved = self.client.post(detail + "/resolve", json={})
            self.assertEqual(resolved.json, {"item": {**sos, "resolved_at": now + 20}})
            self.assertEqual(self.client.get(detail).json, resolved.json)
            self.assertEqual(self.client.get("/api/alerts").json["items"][0], resolved.json["item"])

            clock.return_value = now + 40
            self.assertEqual(self.client.post(detail + "/resolve", json={}).json, resolved.json)
            self.assertEqual(self.post_reading(lat=22, lon=105).status_code, 200)
            latest = self.client.get("/api/dashboard").json["latest"]
            self.assertEqual(latest["lat"], 22)
            self.assertEqual(self.client.post(f"/api/alerts/{latest['id']}/resolve", json={}).status_code, 404)
            self.assertEqual(self.client.get(track_url + "&scope=sos").json["points"], [])
            self.assertEqual(self.client.get(detail + "/track").json["points"], active["points"])
            self.assertEqual(len(self.client.get(track_url).json["points"]), 4)

            clock.return_value = now + 60
            self.assertEqual(self.post_reading(event="button", lat=23, lon=105).status_code, 200)
            next_track = self.client.get(track_url + "&scope=sos").json
            self.assertGreater(next_track["sos"]["id"], sos["id"])
            self.assertIsNone(next_track["sos"]["resolved_at"])
            self.assertEqual([p["ts"] for p in next_track["points"]], [now + 60])
            self.assertEqual(self.client.get(detail + "/track").json["points"], active["points"])

    def test_health_alerts_have_individual_tracks_without_starting_live_sos_tracking(self):
        now = 1800001000
        with patch("backend.app.services.monitoring.time.time", return_value=now) as clock:
            self.login()
            for event in ("low_bpm", "high_bpm", "low_spo2", "remote"):
                with self.subTest(event=event):
                    device = f"test-{event}"
                    clock.return_value = now
                    self.assertEqual(self.post_reading(device_id=device, event=event, event_age_s=10).status_code, 200)
                    item = self.client.get("/api/alerts").json["items"][0]
                    detail = f"/api/alerts/{item['id']}"
                    self.assertNotIn("resolved_at", item)
                    clock.return_value = now + 20
                    result = self.client.post(detail + "/resolve", json={})
                    self.assertEqual(result.status_code, 200)
                    self.assertEqual(result.json["item"]["resolved_at"], now + 20)
                    self.assertEqual(self.client.get(detail).json, result.json)

                    self.seed([(device, now - 11, "telemetry", 21, 105),
                               (device, now - 5, "telemetry", 21.001, 105),
                               (device, now + 20, "telemetry", 21.002, 105),
                               (device, now + 21, "telemetry", 21.003, 105),
                               ("another-device", now + 10, "telemetry", 22, 105)])
                    clock.return_value = now + 30
                    response = self.client.get(detail + "/track")
                    if event == "remote":
                        self.assertEqual(response.status_code, 404)
                    else:
                        self.assertEqual(response.status_code, 200)
                        self.assertEqual([point["ts"] for point in response.json["points"]], [now - 5, now + 20])
                    self.assertIsNone(self.client.get(f"/api/track?device_id={device}&scope=sos").json["sos"])

    def test_resolve_all_updates_older_pages_without_overwriting_resolved_or_newer_events(self):
        now = 1800001000
        bulk = "/api/alerts/resolve-all"
        with patch("backend.app.services.monitoring.time.time", return_value=now) as clock:
            self.login()
            self.seed([("ngoc-01", now - 1, "button", None, None),
                       ("ngoc-01", now - 1, "telemetry", None, None),
                       ("ngoc-01", now + 30, "remote", None, None),
                       *[("ngoc-01", now - 1, "high_bpm", None, None)] * 21])
            first = self.client.get("/api/alerts").json
            self.assertEqual(len(first["items"]), 20)
            self.assertTrue(first["pagination"]["has_next"])
            snapshot = first["pagination"]["snapshot"]
            body = {"snapshot": str(snapshot)}
            existing = self.client.post("/api/alerts/1/resolve", json={}).json["item"]
            self.assertEqual(existing["resolved_at"], now)

            anonymous = self.app.test_client()
            self.assertEqual(anonymous.post(bulk, json=body, headers=self.headers).status_code, 401)
            for invalid in ({}, {"snapshot": None}, {"snapshot": True}, {"snapshot": "-1"}, {"snapshot": str(2**63)}):
                self.assertEqual(self.client.post(bulk, json=invalid).status_code, 400)
            self.assertEqual(self.client.get("/api/alerts/3").json["item"].get("resolved_at"), None)

            clock.return_value = now + 20
            self.assertEqual(self.post_reading(event="button").status_code, 200)
            self.assertEqual(self.client.post(bulk, json=body).json, {"resolved": 22})
            page = self.client.get("/api/alerts").json["items"]
            self.assertGreater(page[0]["id"], snapshot)
            self.assertNotIn("resolved_at", page[0])
            self.assertTrue(all(item["resolved_at"] == now + 20 for item in page[1:]))
            older = self.client.get("/api/alerts", query_string={"snapshot": snapshot, "before": first["pagination"]["next_before"]}).json
            self.assertFalse(older["pagination"]["has_unresolved"])
            self.assertTrue(self.client.get("/api/alerts").json["pagination"]["has_unresolved"])
            self.assertEqual([(item["id"], item["resolved_at"]) for item in older["items"]], [(4, now + 20), (3, now + 30), (1, now)])
            telemetry = next(item for item in self.client.get("/api/status").json["history"] if item["id"] == 2)
            self.assertNotIn("resolved_at", telemetry)
            clock.return_value = now + 60
            self.assertEqual(self.client.post(bulk, json=body).json, {"resolved": 0})
            self.assertEqual(self.client.get("/api/alerts/1").json["item"], existing)

    def test_sos_waveform_round_trip_and_idempotent_upload(self):
        sos = self.client.post("/api/device/telemetry?waveform=1", headers=self.headers,
                               json={"event": "button", "device_id": "test-unit"})
        self.assertEqual(sos.status_code, 200)
        self.assertEqual(sos.get_data(as_text=True), "SOS-ID=1\n")
        self.assertEqual(self.post_reading(event="remote").json, {"ok": True})

        upload = "/api/device/sos-waveform/1"
        detail = "/api/alerts/1/waveform"
        initial = (80000).to_bytes(3, "little")
        packet = {"device_id": "test-unit", "age_ms": 18, "quality": "clean", "codec": "ir-delta2-v1",
                  "data": b64encode(initial + b"\x64" + bytes(124)).decode()}
        self.assertEqual(self.client.get(detail).status_code, 401)
        self.assertEqual(self.client.post(upload, json=packet).status_code, 401)
        self.login()
        self.assertIsNone(self.client.get(detail).json["waveform"])
        self.assertEqual(self.client.post(upload, json={**packet, "device_id": "wrong"}, headers=self.headers).status_code, 404)
        self.assertEqual(self.client.post("/api/device/sos-waveform/2", json=packet, headers=self.headers).status_code, 404)
        for invalid in ({"data": "%%%="}, {"data": b64encode(initial + b"\x80" * 125).decode()}, {"age_ms": 121}):
            self.assertEqual(self.client.post(upload, json={**packet, **invalid}, headers=self.headers).status_code, 400)
        response = self.client.post(upload, json=packet, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        retry = self.client.post(upload, json={**packet, "age_ms": 19}, headers=self.headers)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(self.client.get(detail).json["waveform"], {
            "age_ms": 18, "quality": "clean", "sample_rate_hz": 25,
            "samples": [80000 + 50 * i for i in range(126)],
        })
        reading = self.client.get("/api/alerts/1").json["item"]
        self.assertEqual(reading["event"], "button")
        self.assertNotIn("waveform", reading)

    def test_reading_round_trip_and_server_timestamp(self):
        before = int(time.time())
        response = self.post_reading(ts=1)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"ok": True})
        self.login()
        reading = self.client.get("/api/status").json["latest"]
        self.assertEqual(reading["device_id"], "ngoc-01")
        self.assertEqual(reading["bpm"], 72)
        self.assertEqual(reading["spo2"], 98)
        self.assertAlmostEqual(reading["battery_pct"], 80.4)
        self.assertAlmostEqual(reading["battery_voltage"], 4.004)
        self.assertAlmostEqual(reading["current_ma"], 0.6)
        self.assertGreaterEqual(reading["ts"], before)
        self.assertLessEqual(reading["ts"], int(time.time()))

    def test_missing_values_stay_null_and_zero_is_preserved(self):
        response = self.client.post("/api/device/telemetry", json={"device_id": "ngoc-01"}, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.login()
        reading = self.client.get("/api/status").json["latest"]
        for field in ("lat", "lon", "bpm", "spo2", "battery_pct", "battery_voltage", "current_ma", "gps_satellites"):
            self.assertIsNone(reading[field])
        self.assertEqual(self.post_reading(battery_pct=0, current_ma=0).status_code, 200)
        reading = self.client.get("/api/status").json["latest"]
        self.assertEqual(reading["battery_pct"], 0)
        self.assertEqual(reading["current_ma"], 0)

    def test_all_event_types_and_alerts(self):
        events = ("telemetry", "button", "low_bpm", "high_bpm", "low_spo2", "remote")
        for event in events:
            self.assertEqual(self.post_reading(event=event).status_code, 200)
        self.login()
        status = self.client.get("/api/status").json
        self.assertEqual([r["event"] for r in status["history"]], list(reversed(events)))
        self.assertEqual([r["event"] for r in status["alerts"]], list(reversed(events[1:])))

    def test_signal_quality_is_optional_and_round_trips_into_dashboard(self):
        self.login()
        for quality in ("clean", "noisy", None):
            with self.subTest(quality=quality):
                self.assertEqual(self.post_reading(signal_quality=quality).status_code, 200)
                latest = self.client.get("/api/dashboard").json["latest"]
                self.assertEqual(latest["signal_quality"], quality)
                self.assertEqual(latest["bpm"], 72)
        for invalid in ("unknown", [], 1, True):
            with self.subTest(quality=invalid):
                self.assertEqual(self.post_reading(signal_quality=invalid).status_code, 400)

    def test_urgent_low_bpm_preserves_event_time_and_measurements(self):
        self.login()
        response = self.post_reading(event="low_bpm", severity="urgent", event_age_s=90, bpm=39,
                                     spo2=96, lat=21, lon=105, signal_quality="noisy")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.post_reading(signal_quality="clean").status_code, 200)
        dashboard = self.client.get("/api/dashboard").json
        alert = dashboard["alerts"][0]
        self.assertEqual(dashboard["latest"]["signal_quality"], "clean")
        self.assertEqual(alert["signal_quality"], "noisy")
        self.assertEqual((alert["event"], alert["severity"], alert["bpm"]), ("low_bpm", "urgent", 39))
        self.assertEqual((alert["lat"], alert["lon"], alert["spo2"]), (21, 105, 96))
        self.assertEqual(alert["ts"] - alert["occurred_at"], 90)
        self.assertEqual(self.client.get(f"/api/alerts/{alert['id']}").json["item"], alert)
        for invalid in (
            {"event": "telemetry", "severity": "urgent"}, {"event": "button", "severity": "warning"},
            {"event": "low_bpm", "severity": []}, {"event": "low_bpm", "severity": "critical"},
            {"event": "telemetry", "event_age_s": 0}, {"event": "low_bpm", "event_age_s": -1},
            {"event": "low_bpm", "event_age_s": True}, {"event": "low_bpm", "event_age_s": 2**32},
        ):
            self.assertEqual(self.post_reading(**invalid).status_code, 400)

    def test_invalid_json_and_event_are_rejected(self):
        for payload in (None, [], "text", 42):
            with self.subTest(payload=payload):
                response = self.client.post("/api/device/telemetry", json=payload, headers=self.headers)
                self.assertEqual(response.status_code, 400)
        self.assertEqual(self.post_reading(event="unknown").status_code, 400)
        self.assertEqual(self.post_reading(device_id="").status_code, 400)
        self.assertEqual(self.post_reading(device_id="x" * 65).status_code, 400)

    def test_invalid_measurements_do_not_get_saved(self):
        bad_fields = {
            "lat": (91, -91), "lon": (181, -181), "bpm": (-1, 301),
            "spo2": (-1, 101), "battery_pct": (-1, 101),
            "battery_voltage": (-1, 101), "current_ma": (-10001, 10001),
            "gps_satellites": (-1, 101),
        }
        for field, values in bad_fields.items():
            for value in (*values, "invalid", "NaN", "Infinity"):
                with self.subTest(field=field, value=value):
                    self.assertEqual(self.post_reading(**{field: value}).status_code, 400)
        self.assertEqual(self.post_reading(lat=21, lon=None).status_code, 400)
        self.assertEqual(self.post_reading(lat=None, lon=105).status_code, 400)
        self.login()
        self.assertEqual(self.client.get("/api/status").json["history"], [])

    def test_command_is_plain_text_and_retained_until_remote_upload(self):
        poll = lambda device="ngoc-01": self.client.get(
            "/api/device/command", query_string={"device_id": device}, headers=self.headers
        )
        self.assertEqual(poll().data, b"NONE")
        self.assertEqual(poll().mimetype, "text/plain")
        self.login()
        self.assertEqual(self.client.post("/api/command", json={"device_id": "ngoc-01", "command": "LOCATE"}).status_code, 200)
        self.assertEqual(poll().data, b"LOCATE")
        self.assertEqual(poll().data, b"LOCATE")
        self.assertEqual(poll("other-device").data, b"NONE")
        self.post_reading(event="telemetry")
        self.assertEqual(poll().data, b"LOCATE")
        self.assertEqual(self.post_reading(event="remote", spo2=101).status_code, 400)
        self.assertEqual(poll().data, b"LOCATE")
        self.assertEqual(self.post_reading(event="remote").status_code, 200)
        self.assertEqual(poll().data, b"NONE")

    def test_invalid_commands(self):
        self.login()
        for payload in ({"command": "RESET"}, {"command": "LOCATE", "device_id": ""}):
            self.assertEqual(self.client.post("/api/command", json=payload).status_code, 400)

    def test_status_limits_and_last_known_location(self):
        now = int(time.time())
        self.seed([("ngoc-01", now - 500, "telemetry", 21.02, 105.84)])
        self.seed([("ngoc-01", now, "button", None, None) for _ in range(200)])
        self.login()
        status = self.client.get("/api/status").json
        self.assertEqual(len(status["history"]), 150)
        self.assertEqual(len(status["alerts"]), 20)
        self.assertEqual(status["latest"]["id"], 201)
        self.assertEqual(status["history"][-1]["id"], 52)
        self.assertEqual(status["last_location"]["lat"], 21.02)
        self.assertIsNone(status["latest"]["lat"])

    def test_track_device_time_filter_and_order(self):
        now = int(time.time())
        self.seed([
            ("ngoc-01", now - 90000, "telemetry", 20, 104),
            ("ngoc-01", now - 30, "telemetry", 21, 105),
            ("ngoc-01", now - 20, "button", 21.1, 105.1),
            ("other", now - 10, "telemetry", 22, 106),
            ("ngoc-01", now, "telemetry", None, None),
        ])
        self.login()
        result = self.client.get("/api/track?device_id=ngoc-01&hours=24").json
        self.assertEqual(result["hours"], 24)
        self.assertEqual([p["id"] for p in result["points"]], [2, 3])
        self.assertEqual(set(result["points"][0]), {"id", "ts", "lat", "lon", "gps_satellites", "event"})
        self.assertEqual(len(self.client.get("/api/track?hours=168").json["points"]), 3)

    def test_track_limits_and_validation(self):
        self.login()
        for query in ("hours=0", "hours=169", "hours=abc", "hours=1.5", "device_id="):
            self.assertEqual(self.client.get("/api/track?" + query).status_code, 400)
        now = int(time.time())
        self.seed([("ngoc-01", now, "telemetry", 21, 105) for _ in range(1005)])
        points = self.client.get("/api/track").json["points"]
        self.assertEqual(len(points), 1000)
        self.assertEqual(points[0]["id"], 6)
        self.assertEqual(points[-1]["id"], 1005)


if __name__ == "__main__":
    unittest.main()
