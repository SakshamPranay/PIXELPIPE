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


@dataclass(frozen=True)
class ProcessedImage:
    width: int
    height: int
    variants: list[Variant]


def build_variants(
    data: bytes, sizes: tuple[int, ...], max_pixels: int = 100_000_000
) -> ProcessedImage:
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        with Image.open(io.BytesIO(data)) as raw:
            raw.load()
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
    return ProcessedImage(width, height, variants)
