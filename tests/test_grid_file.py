from __future__ import annotations

from pindou.core.models import Palette, PaletteColor, PatternGrid
from pindou.persistence.grid_file import load_grid, save_grid


def test_grid_json_and_csv_round_trip(tmp_path) -> None:
    palette = Palette("X", [PaletteColor("X", "A1", "红", "#FF0000")])
    grid = PatternGrid(2, 2, ["X:A1", None, None, "X:A1"])
    for extension in ("json", "csv"):
        path = save_grid(grid, palette, tmp_path / f"grid.{extension}")
        restored = load_grid(path, palette)
        assert restored.width == 2 and restored.height == 2
        assert restored.cells == grid.cells

