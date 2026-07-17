from __future__ import annotations

import numpy as np

from pindou.core.cleanup import remap_grid_palette, remap_rare_colors, remove_dominant_border_region, remove_small_components
from pindou.core.dithering import error_diffusion
from pindou.core.models import Palette, PaletteColor, PatternGrid


def test_cleanup_replaces_single_cell_island() -> None:
    grid = PatternGrid(3, 3, ["A"] * 9)
    grid.set(1, 1, "B")
    cleaned, replaced = remove_small_components(grid, maximum_size=1)
    assert replaced == 1
    assert cleaned.get(1, 1) == "A"


def test_dithering_is_deterministic_and_uses_palette_only() -> None:
    palette = Palette("X", [
        PaletteColor("X", "0", "黑", "#000000"),
        PaletteColor("X", "1", "白", "#FFFFFF"),
    ])
    pixels = np.zeros((4, 8, 4), dtype=np.uint8)
    pixels[..., :3] = 128; pixels[..., 3] = 255
    first, _ = error_diffusion(pixels, palette, strength=1.0)
    second, _ = error_diffusion(pixels, palette, strength=1.0)
    assert first.cells == second.cells
    assert set(first.cells) == {"X:0", "X:1"}


def test_palette_remap_prefers_exact_hex_then_nearest_color() -> None:
    source = Palette("OLD", [PaletteColor("OLD", "R", "红", "#FF0000"), PaletteColor("OLD", "K", "黑", "#050505")])
    target = Palette("NEW", [PaletteColor("NEW", "R2", "红", "#FF0000"), PaletteColor("NEW", "W", "白", "#FFFFFF")])
    remapped = remap_grid_palette(PatternGrid(2, 1, ["OLD:R", "OLD:K"]), source, target)
    assert remapped.cells == ["NEW:R2", "NEW:R2"]


def test_save_beans_clears_only_edge_connected_background() -> None:
    grid = PatternGrid(5, 5, ["BG"] * 25)
    for y in range(1, 4):
        for x in range(1, 4): grid.set(x, y, "SUBJECT")
    grid.set(2, 2, "BG")  # enclosed detail with the same color must survive
    cleared, amount = remove_dominant_border_region(grid)
    assert amount == 16
    assert cleared.get(0, 0) is None
    assert cleared.get(2, 2) == "BG"


def test_rare_colors_are_remapped_to_nearest_regular_color() -> None:
    palette = Palette("X", [
        PaletteColor("X", "R1", "红", "#FF0000"), PaletteColor("X", "R2", "近红", "#EE1010"),
        PaletteColor("X", "B", "蓝", "#0000FF"),
    ])
    grid = PatternGrid(3, 2, ["X:R1", "X:R1", "X:R1", "X:R1", "X:R2", "X:B"])
    result, changed, colors = remap_rare_colors(grid, palette, maximum_usage=1)
    assert changed == 2 and set(colors) == {"X:R2", "X:B"}
    assert result.cells.count("X:R1") == 6
