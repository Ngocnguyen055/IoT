"""Accept independent position samples with a separate upload key."""

from hmac import compare_digest

from flask import Blueprint, current_app, jsonify, request

from . import service


blueprint = Blueprint("location", __name__, url_prefix="/api")


@blueprint.post("/location")
@blueprint.post("/phone/location")
def location():
    key = current_app.config["LOCATION_UPLOAD_KEY"].encode("utf-8")
    provided = request.headers.get("X-Location-Key", request.headers.get("X-Phone-Location-Key", "")).encode("utf-8")
    if not key or not compare_digest(provided, key):
        return jsonify(error="location upload unauthorized"), 401
    if request.content_length is None or request.content_length > 1024:
        return jsonify(error="bad location size"), 400
    service().record_location(request.get_json(silent=True))
    return jsonify(ok=True)
