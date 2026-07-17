from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from pindou.core.models import BoardSpec, Inventory, Palette, PaletteColor, PatternGrid, PatternProject
from pindou.core.inventory import release_project
from pindou.core.cleanup import remap_grid_palette
from pindou.palettes import get_palette, get_palette_set
from pindou.persistence import AppRepository


class AppContext(QObject):
    project_changed = Signal()
    materials_changed = Signal()
    project_structure_changed = Signal(str)

    def __init__(self, repository: AppRepository) -> None:
        super().__init__()
        self.repository = repository
        self.palette = get_palette("MARD")
        self.inventory = repository.load_inventory("工作室")
        board = BoardSpec()
        self.project = PatternProject("未命名图纸", board, self.palette.brand, PatternGrid.empty(board.grid_width, board.grid_height))
        self.project.capture_palette(self.palette)
        self.project.build.color_order = []

    def set_brand(self, brand: str) -> None:
        self._replace_palette(get_palette(brand))

    def set_palette_set(self, name: str) -> None:
        self._replace_palette(get_palette_set(self.palette.brand, name))

    def _replace_palette(self, palette: Palette) -> None:
        self.release_reservation_for_edit()
        if self.project.grid.counts():
            self.project.grid = remap_grid_palette(self.project.grid, self.palette, palette)
            self.project.build.completed_colors.clear(); self.project.build.completed_cells.clear()
            self.project.build.color_order = list(self.project.grid.counts())
        self.palette = palette; self.project.capture_palette(palette)
        self.project.record_history(f"切换色板：{palette.brand} / {palette.set_name}")
        self.project_structure_changed.emit("色板已切换")
        self.materials_changed.emit(); self.project_changed.emit()

    def set_palette(self, palette) -> None:  # noqa: ANN001
        self._replace_palette(palette)

    def set_inventory_profile(self, name: str) -> None:
        self.inventory = self.repository.load_inventory(name)
        self.materials_changed.emit(); self.project_changed.emit()

    def create_inventory_profile(self, name: str) -> None:
        self.inventory = self.repository.create_inventory_profile(name)
        self.materials_changed.emit(); self.project_changed.emit()

    def release_reservation_for_edit(self) -> None:
        if not self.project.inventory_reservation: return
        inventory = self.inventory if self.project.inventory_profile == self.inventory.name else self.repository.load_inventory(self.project.inventory_profile)
        release_project(self.project, inventory); self.repository.save_inventory(inventory)
        if inventory.name == self.inventory.name: self.materials_changed.emit()

    def set_project(self, project: PatternProject) -> None:
        self.project = project
        project.normalize_build()
        if project.palette_colors:
            self.palette = Palette(
                project.palette_brand,
                [PaletteColor(**color) for color in project.palette_colors],
                project.palette_set_name or "项目色板快照",
            )
        else:
            self.palette = get_palette(project.palette_brand)
            project.capture_palette(self.palette)
        if not project.build.color_order:
            project.build.color_order = list(project.grid.counts())
        if project.inventory_profile:
            self.inventory = self.repository.load_inventory(project.inventory_profile)
            self.materials_changed.emit()
        self.project_changed.emit()

    def mark_structure_change(self, label: str) -> None:
        self.project.record_history(label)
        self.project_structure_changed.emit(label)
