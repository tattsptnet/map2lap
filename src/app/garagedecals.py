"""Offline garage artwork. The catalogue and exports use the same rasterised decals."""
import base64
from functools import cache
from io import BytesIO
from pathlib import Path
import zipfile

from PIL import Image

from app import paths

ASSETS = Path(paths.ROOT, "assets/garage")
PNG = "data:image/png;base64,"


@cache
def _files():
    """Load the small archive once, on first use. Its keys are never filesystem paths."""
    with zipfile.ZipFile(ASSETS / "decals.zip") as archive:
        return {key: archive.read(key) for key in archive.namelist()}


def contains(key):
    """Check a decal ID against the bundled images."""
    return isinstance(key, str) and key.startswith(("game-", "flag-")) and key+".webp" in _files()


def serve(key):
    """Return a catalogue entry or an image for the Garage."""
    if key == "catalogue":
        return _files()["catalogue.json"], "application/json"
    if not contains(key):
        raise ValueError("Unknown decal")
    return _files()[key+".webp"], "image/webp"


def image(key, upload=None):
    """Decode a local motif or a browser-rasterised PNG. Never open a user URL or SVG."""
    if key == "upload":
        # A 320 px RGBA canvas needs about 550 kB as uncompressed base64 including PNG framing.
        if not isinstance(upload, str) or not upload.startswith(PNG) or len(upload) > 600_000:
            raise ValueError("Invalid decal")
        raw = base64.b64decode(upload[len(PNG):], validate=True)
    else:
        raw = serve(key)[0]
    try:
        with Image.open(BytesIO(raw), formats=["PNG" if key == "upload" else "WEBP"]) as source:
            if max(source.size) > 320 or source.is_animated:
                raise ValueError("Invalid decal dimensions")
            rgba = source.convert("RGBA")
    except (OSError, Image.DecompressionBombError) as error:
        raise ValueError("Invalid decal") from error
    if not rgba.getchannel("A").point(lambda a: 255 if a >= 128 else 0).getbbox():
        raise ValueError("Empty decal")
    return rgba
