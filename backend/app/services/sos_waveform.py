"""Validate and restore the ESP32's five-second, lossless MAX30102 IR packet."""

import base64
import binascii

from ..validation import ValidationError, device_identifier, require_object


SAMPLE_RATE = 25
SAMPLE_COUNT = 5 * SAMPLE_RATE + 1
RAW_BYTES = SAMPLE_COUNT * 3
MIN_IR = 50000
MAX_IR = (1 << 18) - 1


def waveform_payload(payload):
    payload = require_object(payload)
    device = payload.get("device_id")
    if not isinstance(device, str):
        raise ValidationError("bad device_id")
    device = device_identifier(device)
    age = payload.get("age_ms")
    quality, codec, data = (payload.get(field) for field in ("quality", "codec", "data"))
    if (type(age) is not int or not 0 <= age <= 120 or quality not in (None, "clean", "noisy")
            or codec not in ("ir-raw-v1", "ir-delta-v1", "ir-delta2-v1")
            or not isinstance(data, str) or not 4 <= len(data) <= 4 * ((RAW_BYTES + 2) // 3)):
        raise ValidationError("bad waveform metadata")
    packet = {"codec": codec, "quality": quality, "age_ms": age, "data": data}
    decode_waveform(packet)
    return device, packet


def decode_waveform(packet):
    try:
        data = base64.b64decode(packet["data"], validate=True)
    except (binascii.Error, ValueError):
        raise ValidationError("bad waveform data") from None
    codec = packet["codec"]
    if codec == "ir-raw-v1":
        if len(data) != RAW_BYTES:
            raise ValidationError("bad raw waveform length")
        samples = [int.from_bytes(data[i:i + 3], "little") for i in range(0, len(data), 3)]
    else:
        if not 3 + SAMPLE_COUNT - 1 <= len(data) < RAW_BYTES:
            raise ValidationError("bad delta waveform length")
        samples = [int.from_bytes(data[:3], "little")]
        cursor, previous_delta = 3, 0
        for _ in range(1, SAMPLE_COUNT):
            value, cursor = read_delta(data, cursor)
            delta = value + previous_delta if codec == "ir-delta2-v1" else value
            samples.append(samples[-1] + delta)
            previous_delta = delta
        if cursor != len(data):
            raise ValidationError("extra waveform data")
    if any(not MIN_IR <= sample <= MAX_IR for sample in samples):
        raise ValidationError("waveform outside ADC range")
    return samples


def read_delta(data, cursor):
    value = 0
    for shift in (0, 7, 14):
        if cursor == len(data):
            break
        byte = data[cursor]
        cursor += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return (value >> 1) ^ -(value & 1), cursor
    raise ValidationError("bad waveform delta")
