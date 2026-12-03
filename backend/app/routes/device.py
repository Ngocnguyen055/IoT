"""HTTP endpoints used by ESP32 firmware."""

from flask import Blueprint, Response, jsonify, request

from ..auth import device_auth
from . import service


blueprint = Blueprint("device", __name__, url_prefix="/api/device")


@blueprint.post("/telemetry")
@device_auth
def telemetry():
    identifier, event = service().record_telemetry(request.get_json(silent=True))
    if event == "button" and request.args.get("waveform") == "1":
        return Response(f"SOS-ID={identifier}\n", mimetype="text/plain")
    return jsonify(ok=True)


@blueprint.post("/sos-waveform/<reading_id>")
@device_auth
def sos_waveform(reading_id):
    if request.content_length is None or request.content_length > 1536:
        return jsonify(error="bad waveform size"), 400
    if not service().record_sos_waveform(reading_id, request.get_json(silent=True)):
        return jsonify(error="SOS event not found"), 404
    return jsonify(ok=True)


@blueprint.get("/command")
@device_auth
def device_command():
    command = service().pending_command(request.args.get("device_id", ""))
    return command, 200, {"Content-Type": "text/plain"}
