"""Decode the exact bytes inventoried for review. Run once per version with previews."""

import hashlib
import io
import json
import sys
from pathlib import Path

from PIL import Image


def verify(entry):
    path = Path(entry["path"])
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != entry["sha256"]:
        raise ValueError("预览在核验期间发生变化")
    expected = "PNG" if path.suffix.lower() == ".png" else "JPEG"
    with Image.open(io.BytesIO(data), formats=[expected]) as image:
        image.verify()
    # Pillow's verify() alone does not decode the pixel stream.
    with Image.open(io.BytesIO(data), formats=[expected]) as image:
        image.load()


if __name__ == "__main__":
    for item in json.load(sys.stdin):
        try:
            verify(item)
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
            sys.exit(f"{item['path']} {error}")
