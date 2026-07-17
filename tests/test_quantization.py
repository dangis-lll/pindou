from __future__ import annotations

from PIL import Image

from pindou.core.generator import generate_pattern
from pindou.core.models import GenerationProfile, Inventory, InventoryItem, Palette, PaletteColor, PatternGrid
from pindou.core.quantization import reduce_palette_colors


def sample_palette() -> Palette:
    return Palette("X", [
        PaletteColor("X", "R", "红", "#FF0000"),
        PaletteColor("X", "R2", "近红", "#F00000"),
        PaletteColor("X", "G", "绿", "#00FF00"),
        PaletteColor("X", "B", "蓝", "#0000FF"),
    ])


def test_facility_quantization_respects_maximum_colors() -> None:
    palette = sample_palette()
    grid = PatternGrid(6, 1, ["X:R", "X:R", "X:R2", "X:G", "X:B", "X:B"])
    result = reduce_palette_colors(grid, palette, 2)
    assert len(result.grid.counts()) <= 2
    assert len(result.selected_colors) <= 2


def test_facility_quantization_can_choose_stocked_nearby_color() -> None:
    palette = sample_palette(); grid = PatternGrid(10, 1, ["X:R"] * 10)
    inventory = Inventory("盒子", {
        "X:R": InventoryItem("X:R", quantity=0),
        "X:R2": InventoryItem("X:R2", quantity=100),
    })
    result = reduce_palette_colors(grid, palette, 1, inventory=inventory, shortage_cost=20.0)
    assert result.grid.counts() == {"X:R2": 10}


def test_clean_generation_applies_max_colors(tmp_path) -> None:
    source = tmp_path / "four-colors.png"
    image = Image.new("RGB", (4, 1))
    for x, color in enumerate(((255, 0, 0), (240, 0, 0), (0, 255, 0), (0, 0, 255))):
        image.putpixel((x, 0), color)
    image.save(source)
    result = generate_pattern(
        source, 4, 1, sample_palette(),
        GenerationProfile(image_type="原生像素画", target="干净", max_colors=2),
    )
    assert result.metrics.colors_used <= 2
