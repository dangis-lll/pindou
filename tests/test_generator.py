from __future__ import annotations

from PIL import Image

from pindou.core.generator import adjust_color_temperature, generate_pattern, prepare_reference, remove_edge_background
from pindou.core.models import GenerationProfile
from pindou.palettes import get_palette


def test_generate_pattern_is_deterministic(tmp_path) -> None:
    source = tmp_path / "blocks.png"
    image = Image.new("RGB", (20, 10), "#D95845")
    for x in range(10, 20):
        for y in range(10):
            image.putpixel((x, y), (59, 139, 168))
    image.save(source)
    palette = get_palette("MARD")
    profile = GenerationProfile(image_type="原生像素画")
    first = generate_pattern(source, 10, 5, palette, profile)
    second = generate_pattern(source, 10, 5, palette, profile)
    assert first.grid.cells == second.grid.cells
    assert first.metrics.total_beads == 50
    assert first.metrics.colors_used == 2


def test_edge_background_removal_keeps_enclosed_subject() -> None:
    image = Image.new("RGB", (9, 9), "white")
    for x in range(3, 6):
        for y in range(3, 6):
            image.putpixel((x, y), (220, 20, 40))
    removed = remove_edge_background(image, tolerance=12)
    assert removed.getpixel((0, 0))[3] == 0
    assert removed.getpixel((4, 4))[3] == 255


def test_normalized_crop_is_applied_before_resize(tmp_path) -> None:
    source = tmp_path / "split.png"
    image = Image.new("RGB", (10, 4), "red")
    for x in range(5, 10):
        for y in range(4):
            image.putpixel((x, y), (0, 0, 255))
    image.save(source)
    profile = GenerationProfile(image_type="原生像素画", crop_rect=(0.5, 0.0, 1.0, 1.0))
    cropped = prepare_reference(source, 3, 3, profile)
    assert all(pixel[:3] == (0, 0, 255) for pixel in cropped.getdata())


def test_crop_coordinates_are_applied_before_rotation(tmp_path) -> None:
    source = tmp_path / "split.png"
    image = Image.new("RGB", (10, 4), "red")
    for x in range(5, 10):
        for y in range(4):
            image.putpixel((x, y), (0, 0, 255))
    image.save(source)
    profile = GenerationProfile(image_type="原生像素画", crop_rect=(0.5, 0.0, 1.0, 1.0), rotation=90)
    cropped = prepare_reference(source, 3, 3, profile)
    assert all(pixel[:3] == (0, 0, 255) for pixel in cropped.getdata())


def test_complete_image_fit_adds_transparent_padding(tmp_path) -> None:
    source = tmp_path / "portrait.png"
    Image.new("RGB", (9, 16), "red").save(source)
    profile = GenerationProfile(image_type="原生像素画", fit_mode="完整显示（空白补边）")
    fitted = prepare_reference(source, 10, 10, profile)
    assert fitted.size == (10, 10)
    assert fitted.getpixel((0, 5))[3] == 0
    assert fitted.getpixel((5, 5))[:3] == (255, 0, 0)
    generated = generate_pattern(source, 10, 10, get_palette("MARD"), profile)
    assert all(generated.grid.get(0, y) is None for y in range(10))


def test_color_temperature_shifts_red_and_blue_channels() -> None:
    image = Image.new("RGB", (1, 1), (120, 120, 120))
    warm = adjust_color_temperature(image, 1.0).getpixel((0, 0))
    cool = adjust_color_temperature(image, -1.0).getpixel((0, 0))
    assert warm[0] > warm[2]
    assert cool[0] < cool[2]
