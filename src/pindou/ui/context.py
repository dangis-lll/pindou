from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from pindou.core.models import BoardSpec, Palette, PatternGrid, PatternProject
from pindou.core.cleanup import remap_grid_palette
from pindou.palettes import get_palette


class AppContext(QObject):
    project_changed = Signal()
    project_structure_changed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.palette = get_palette("MARD")
        board = BoardSpec()
        self.project = PatternProject("未命名图纸", board, self.palette.brand, PatternGrid.empty(board.grid_width, board.grid_height))
        self.project.capture_palette(self.palette)
        self.project.build.color_order = []

    def set_brand(self, brand: str) -> None:
        self._replace_palette(get_palette(brand))

    def _replace_palette(self, palette: Palette) -> None:
        if self.project.grid.counts():
            self.project.grid = remap_grid_palette(self.project.grid, self.palette, palette)
            self.project.build.completed_colors.clear(); self.project.build.completed_cells.clear()
            self.project.build.color_order = list(self.project.grid.counts())
        self.palette = palette; self.project.capture_palette(palette)
        self.project.record_history(f"切换色板：{palette.brand} / {palette.set_name}")
        self.project_structure_changed.emit("色板已切换")
        self.project_changed.emit()

    def mark_structure_change(self, label: str) -> None:
        self.project.record_history(label)
        self.project_structure_changed.emit(label)
