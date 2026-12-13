import io

import pytest
from PIL import Image

from app.processor import InvalidImageError, build_variants


def make_jpeg(width=400, height=200, orientation=None, gps=False) -> bytes:
    image = Image.new("RGB", (width, height), "red")
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    if gps:
        exif[0x010F] = "SecretCameraMaker"
        exif[0x0110] = "Model X"
        exif[0x8825] = {1: "N", 2: (1.0, 17.0, 0.0), 3: "E", 4: (103.0, 51.0, 39.0)}
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif)
    return buffer.getvalue()


def test_produces_requested_sizes_without_upscaling():
    result = build_variants(make_jpeg(1000, 500), (150, 400, 800))
    assert [v.size for v in result.variants] == [150, 400, 800]
    assert max(result.variants[0].width, result.variants[0].height) == 150
    small = build_variants(make_jpeg(100, 50), (800,))
    assert small.variants[0].width == 100  # never upscaled


def test_exif_is_stripped_from_every_variant():
    result = build_variants(make_jpeg(gps=True), (150,))
    out = Image.open(io.BytesIO(result.variants[0].data))
    assert out.format == "WEBP"
    assert len(out.getexif()) == 0


def test_orientation_applied_before_stripping():
    result = build_variants(make_jpeg(200, 100, orientation=6), (800,))
    assert (result.width, result.height) == (100, 200)  # rotated, not sideways


def test_corrupt_data_raises_invalid_image():
    with pytest.raises(InvalidImageError):
        build_variants(b"not an image at all", (150,))


def test_decompression_bomb_guard():
    with pytest.raises(InvalidImageError):
        build_variants(make_jpeg(400, 400), (150,), max_pixels=100)


def test_source_info_reports_what_was_stripped():
    result = build_variants(make_jpeg(gps=True), (150,))
    src = result.source
    assert src.found and src.gps and src.camera == "SecretCameraMaker Model X"
    assert src.format == "JPEG"
    plain = build_variants(make_jpeg(), (150,)).source
    assert not plain.found and not plain.gps and plain.camera == ""
    out = Image.open(io.BytesIO(result.variants[0].data))
    assert len(out.getexif()) == 0 and result.variants[0].nbytes == len(result.variants[0].data)
