from __future__ import annotations

from PIL import Image

from pindou.core.generator import adjust_color_temperature, generate_pattern, prepare_reference, remove_edge_background
from pindou.core.models import GenerationProfile, Inventory, InventoryItem, Palette, PaletteColor
from pindou.palettes import get_palette


def test_generate_pattern_is_deterministic(tmp_path) -> None:
    source = tmp_path / "blocks.png"
    image = Image.new("RGB", (20, 10), "#D95845")
    for x in range(10, 20):
        for y in range(10):
            image.putpixel((x, y), (59, 139, 168))
    image.save(source)
    palette = get_palette("MARD")
    profile = GenerationProfile(image_type="原生像素画", target="还原", max_colors=8)
    first = generate_pattern(source, 10, 5, palette, profile)
    second = generate_pattern(source, 10, 5, palette, profile)
    assert first.grid.cells == second.grid.cells
    assert first.metrics.total_beads == 50
    assert first.metrics.colors_used == 2


def test_strict_inventory_assigns_within_each_color_limit(tmp_path) -> None:
    source = tmp_path / "red.png"
    Image.new("RGB", (2, 1), "#FF0000").save(source)
    red = PaletteColor("TEST", "R", "红", "#FF0000")
    blue = PaletteColor("TEST", "B", "蓝", "#0000FF")
    palette = Palette("TEST", [red, blue])
    inventory = Inventory("盒子", {
        red.id: InventoryItem(red.id, quantity=1),
        blue.id: InventoryItem(blue.id, quantity=1),
    })
    profile = GenerationProfile(image_type="原生像素画", target="还原", max_colors=2, inventory_policy="严格不超库存")
    result = generate_pattern(source, 2, 1, palette, profile, inventory)
    assert result.grid.counts() == {red.id: 1, blue.id: 1}


def test_strict_inventory_rejects_insufficient_total(tmp_path) -> None:
    source = tmp_path / "red.png"
    Image.new("RGB", (2, 1), "#FF0000").save(source)
    red = PaletteColor("TEST", "R", "红", "#FF0000")
    palette = Palette("TEST", [red])
    inventory = Inventory("盒子", {red.id: InventoryItem(red.id, quantity=1)})
    profile = GenerationProfile(inventory_policy="严格不超库存")
    try:
        generate_pattern(source, 2, 1, palette, profile, inventory)
    except ValueError as error:
        assert "只有 1 颗" in str(error)
    else:
        raise AssertionError("insufficient strict inventory was accepted")


def test_strict_inventory_also_respects_maximum_colors(tmp_path) -> None:
    source = tmp_path / "rgb.png"
    image = Image.new("RGB", (3, 1)); image.putdata(((255, 0, 0), (0, 255, 0), (0, 0, 255))); image.save(source)
    colors = [
        PaletteColor("TEST", "R", "红", "#FF0000"),
        PaletteColor("TEST", "G", "绿", "#00FF00"),
        PaletteColor("TEST", "B", "蓝", "#0000FF"),
    ]
    palette = Palette("TEST", colors)
    inventory = Inventory("盒子", {
        colors[0].id: InventoryItem(colors[0].id, quantity=2),
        colors[1].id: InventoryItem(colors[1].id, quantity=1),
        colors[2].id: InventoryItem(colors[2].id, quantity=1),
    })
    result = generate_pattern(
        source, 3, 1, palette,
        GenerationProfile(image_type="原生像素画", max_colors=2, inventory_policy="严格不超库存"),
        inventory,
    )
    assert len(result.grid.counts()) <= 2
    assert all(amount <= inventory.available(color_id) for color_id, amount in result.grid.counts().items())


def test_strict_inventory_reports_infeasible_color_limit(tmp_path) -> None:
    source = tmp_path / "three.png"; Image.new("RGB", (3, 1), "red").save(source)
    colors = [PaletteColor("TEST", code, code, value) for code, value in (("R", "#FF0000"), ("G", "#00FF00"), ("B", "#0000FF"))]
    palette = Palette("TEST", colors)
    inventory = Inventory("盒子", {color.id: InventoryItem(color.id, quantity=1) for color in colors})
    try:
        generate_pattern(source, 3, 1, palette, GenerationProfile(max_colors=2, inventory_policy="严格不超库存"), inventory)
    except ValueError as error:
        assert "最大 2 色" in str(error)
    else:
        raise AssertionError("infeasible strict color limit was accepted")


def test_edge_background_removal_keeps_enclosed_subject() -> None:
    image = Image.new("RGB", (9, 9), "white")
    for x in range(3, 6):
        for y in range(3, 6): image.putpixel((x, y), (220, 20, 40))
    removed = remove_edge_background(image, tolerance=12)
    assert removed.getpixel((0, 0))[3] == 0
    assert removed.getpixel((4, 4))[3] == 255


def test_normalized_crop_is_applied_before_resize(tmp_path) -> None:
    source = tmp_path / "split.png"
    image = Image.new("RGB", (10, 4), "red")
    for x in range(5, 10):
        for y in range(4): image.putpixel((x, y), (0, 0, 255))
    image.save(source)
    profile = GenerationProfile(image_type="原生像素画", crop_rect=(0.5, 0.0, 1.0, 1.0))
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
