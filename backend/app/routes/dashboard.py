"""Authenticated dashboard data and requests for remote location."""

from flask import Blueprint, jsonify, request

from ..auth import admin_auth
from . import service


blueprint = Blueprint("dashboard", __name__, url_prefix="/api")


@blueprint.get("/status")
@admin_auth
def status():
    return jsonify(service().status())


@blueprint.get("/dashboard")
@admin_auth
def compact_dashboard():
    return jsonify(service().status(compact=True))


@blueprint.get("/alerts")
@admin_auth
def alerts():
    return jsonify(service().alerts(**{name: request.args.get(name)
                                      for name in ("snapshot", "before", "after", "q", "since", "until")}))


@blueprint.get("/track")
@admin_auth
def track():
    return jsonify(service().track(request.args.get("device_id", "ngoc-01"), request.args.get("hours", "24"),
                                   sos_scope=request.args.get("scope") == "sos"))


@blueprint.get("/alerts/<reading_id>")
@admin_auth
def alert_detail(reading_id):
    item = service().alert(reading_id)
    if item is None:
        return jsonify(error="Không tìm thấy sự kiện."), 404
    return jsonify(item=item)


@blueprint.post("/alerts/<reading_id>/resolve")
@admin_auth
def resolve_alert(reading_id):
    if not isinstance(request.get_json(silent=True), dict):
        return jsonify(error="JSON required"), 400
    result = service().resolve_alert(reading_id, **{name: request.args.get(name)
                                                  for name in ("snapshot", "q", "since", "until")})
    if result is None:
        return jsonify(error="Không tìm thấy sự kiện."), 404
    return jsonify(result)


@blueprint.post("/alerts/resolve-all")
@admin_auth
def resolve_all_alerts():
    return jsonify(resolved=service().resolve_all_alerts(request.get_json(silent=True)))


@blueprint.get("/alerts/<reading_id>/track")
@admin_auth
def alert_track(reading_id):
    result = service().event_track(reading_id)
    if result is None:
        return jsonify(error="Không tìm thấy sự kiện có hỗ trợ hành trình."), 404
    return jsonify(result)


@blueprint.get("/alerts/<reading_id>/waveform")
@admin_auth
def alert_waveform(reading_id):
    return jsonify(waveform=service().sos_waveform(reading_id))


@blueprint.post("/command")
@admin_auth
def issue_command():
    service().issue_locate(request.get_json(silent=True))
    return jsonify(ok=True, message="Đã xếp lệnh; chờ thiết bị kết nối")
