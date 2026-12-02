"""Pack the published PPGNet weights for native ESP32 inference."""

import argparse
from hashlib import sha256
from io import BytesIO
import math
from pathlib import Path
import struct
from zipfile import BadZipFile, ZipFile


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_HEADER = ROOT / "firmware" / "ESP32_Firmware" / "ppgnet_model.local.h"
# Upstream commit 54d8eaaa13bffe5af34cdea74ae8112794985dd5.
# Public SHA-256 digest for the checkpoint and its contiguous tensor layout.
CHECKPOINT_DIGEST = bytes.fromhex(
    "20 78 89 10 af ae 9d bc dd 02 6a d5 35 ec e0 f3 "
    "5f c4 e7 ce 96 d1 4a 73 2c 6a 53 50 7e 11 b9 06"
)


def read_checkpoint(path):
    if path.suffix.lower() == ".pt":
        return path.read_bytes()
    with ZipFile(path) as archive:
        candidates = [name for name in archive.namelist() if Path(name).name == "ppgnet.pt"]
        if len(candidates) != 1:
            raise ValueError("Expected one ppgnet.pt in the upstream ZIP")
        return archive.read(candidates[0])


def verified_weights(blob):
    if sha256(blob).digest() != CHECKPOINT_DIGEST:
        raise ValueError("Checkpoint differs from the supported PPGNet release")
    with ZipFile(BytesIO(blob)) as archive:
        prefix = "ppgnet/"
        if archive.read(prefix + "byteorder") != b"little":
            raise ValueError("Expected little-endian PPGNet weights")

        def tensor(storage, count):
            return struct.unpack(f"<{count}f", archive.read(f"{prefix}data/{storage}"))

        for layer, (storage, outputs, taps) in enumerate(((0, 16, 7), (7, 32, 80), (14, 64, 96)), 1):
            weights = tensor(storage, outputs * taps)
            bias, gamma, beta, mean, variance = (
                tensor(storage + offset, outputs) for offset in range(1, 6)
            )
            # Fold inference-mode BatchNorm (eps=1e-5) into each convolution.
            scales = [g / math.sqrt(v + 1e-5) for g, v in zip(gamma, variance)]
            yield f"CONV{layer}_WEIGHTS", tuple(w * scales[i // taps] for i, w in enumerate(weights))
            yield f"CONV{layer}_BIAS", tuple(b + (a - m) * s for a, m, s, b in zip(bias, mean, scales, beta))
        yield "HEAD_WEIGHTS", tensor(21, 128)
        yield "HEAD_BIAS", tensor(22, 2)


def write_header(path, arrays):
    lines = ["#pragma once", "", "namespace PpgNetWeights {", "",
             f'constexpr char SHA256[] = "{CHECKPOINT_DIGEST.hex()}";', ""]
    for name, values in arrays:
        lines.append(f"constexpr float {name}[] = {{")
        for offset in range(0, len(values), 6):
            lines.append("  " + ", ".join(f"{value:.8e}f" for value in values[offset:offset + 6]) + ",")
        lines.extend(["};", ""])
    lines.extend(["}  // namespace PpgNetWeights", ""])
    temporary = path.with_suffix(".tmp")
    temporary.write_text("\n".join(lines), encoding="ascii")
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Upstream ZIP or ppgnet.pt")
    parser.add_argument("--output", type=Path, default=DEFAULT_HEADER, help="Destination header")
    args = parser.parse_args()
    try:
        weights = tuple(verified_weights(read_checkpoint(args.source)))
        write_header(args.output, weights)
    except (OSError, ValueError, KeyError, BadZipFile, struct.error) as error:
        parser.exit(1, f"PPGNet export failed: {error}\n")
    print(f"Embedded {sum(len(values) for _, values in weights)} float32 parameters in {args.output}")
    print(f"Checkpoint SHA-256: {CHECKPOINT_DIGEST.hex()}")


if __name__ == "__main__":
    main()
