"""Pure image logic: validate, fix orientation, strip metadata, resize.

Output is WebP. Pillow only writes EXIF/GPS if we pass it explicitly, so simply not
passing it strips all metadata. Orientation is applied first so photos are not rotated.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError


class InvalidImageError(Exception):
    """The bytes are not a decodable image (corrupt file, wrong type, decompression bomb)."""


@dataclass(frozen=True)
class Variant:
    size: int
    data: bytes
    width: int
    height: int

    @property
    def nbytes(self) -> int:
        return len(self.data)


@dataclass(frozen=True)
class SourceInfo:
    """What the ORIGINAL file contained (all of it is dropped from the outputs)."""

    found: bool        # any EXIF at all
    gps: bool          # a GPS location was embedded
    camera: str        # e.g. "Apple iPhone 15 Pro"
    taken: str         # capture time, if recorded
    format: str        # original encoding, e.g. JPEG


@dataclass(frozen=True)
class ProcessedImage:
    width: int
    height: int
    variants: list[Variant]
    source: SourceInfo


def read_source_info(raw: Image.Image) -> SourceInfo:
    try:
        exif = raw.getexif()
        gps = exif.get_ifd(0x8825)
        sub = exif.get_ifd(0x8769)
        camera = " ".join(str(exif.get(tag, "")).strip() for tag in (0x010F, 0x0110)).strip()
        taken = str(sub.get(0x9003) or exif.get(0x0132) or "").strip()
        return SourceInfo(len(exif) > 0, bool(gps), camera, taken, raw.format or "")
    except (SyntaxError, ValueError, KeyError, OSError, AttributeError, TypeError):
        return SourceInfo(False, False, "", "", raw.format or "")


def build_variants(
    data: bytes, sizes: tuple[int, ...], max_pixels: int = 100_000_000
) -> ProcessedImage:
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        with Image.open(io.BytesIO(data)) as raw:
            raw.load()
            source = read_source_info(raw)
            image = ImageOps.exif_transpose(raw)
            image.load()
    except (
        UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError
    ) as exc:
        raise InvalidImageError(str(exc)) from exc

    has_alpha = image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info)
    image = image.convert("RGBA" if has_alpha else "RGB")
    width, height = image.size

    variants: list[Variant] = []
    for size in sizes:
        resized = image.copy()
        resized.thumbnail((size, size), Image.Resampling.LANCZOS)  # never upscales
        buffer = io.BytesIO()
        resized.save(buffer, format="WEBP", quality=80, method=4)  # no exif= -> metadata stripped
        variants.append(Variant(size, buffer.getvalue(), *resized.size))
    return ProcessedImage(width, height, variants, source)
