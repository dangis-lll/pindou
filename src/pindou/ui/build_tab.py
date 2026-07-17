from __future__ import annotations

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QColor, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QMessageBox, QProgressBar, QPushButton, QToolButton, QVBoxLayout, QWidget,
)

from pindou.canvas import MiniMapWidget, PatternView
from pindou.core.build import toggle_completed_region
from pindou.core.inventory import deduct_project, release_project, reserve_project
from .context import AppContext


class BuildTab(QWidget):
    def __init__(self, context: AppContext) -> None:
        super().__init__(); self.context = context; self._selection_start: tuple[int, int] | None = None
        root = QVBoxLayout(self); root.setContentsMargins(20, 18, 20, 20); root.setSpacing(12)
        top = QFrame(objectName="buildHeader"); header = QHBoxLayout(top); header.setContentsMargins(16, 12, 16, 12)
        self.previous = QPushButton("上一色"); self.previous.clicked.connect(lambda: self._move(-1)); header.addWidget(self.previous)
        current_box = QVBoxLayout(); self.current = QLabel("暂无颜色", objectName="buildCurrent"); self.position = QLabel("先在生成与编辑中建立图纸", objectName="muted")
        self.current.setAlignment(Qt.AlignmentFlag.AlignCenter); self.position.setAlignment(Qt.AlignmentFlag.AlignCenter)
        current_box.addWidget(self.current); current_box.addWidget(self.position); header.addLayout(current_box, 1)
        self.next = QPushButton("下一色", objectName="primaryButton"); self.next.clicked.connect(lambda: self._move(1)); header.addWidget(self.next)
        root.addWidget(top)

        content = QHBoxLayout(); content.setSpacing(14)
        canvas_box = QFrame(objectName="workspace"); canvas_layout = QVBoxLayout(canvas_box); canvas_layout.setContentsMargins(0, 0, 0, 0)
        tools = QHBoxLayout(); tools.setContentsMargins(12, 8, 12, 8)
        fit = QToolButton(); fit.setText("适应窗口"); fit.clicked.connect(self._fit); tools.addWidget(fit)
        reset = QToolButton(); reset.setText("100%"); reset.clicked.connect(self._reset); tools.addWidget(reset)
        self.dim = QCheckBox("弱化其他颜色"); self.dim.setChecked(True); self.dim.toggled.connect(self._update_highlight); tools.addWidget(self.dim)
        self.outline = QCheckBox("描边"); self.outline.setChecked(True); self.outline.toggled.connect(self._toggle_outline); tools.addWidget(self.outline)
        self.only_current = QCheckBox("只显示当前色"); self.only_current.toggled.connect(self._update_highlight); tools.addWidget(self.only_current)
        self.blink = QCheckBox("闪烁"); self.blink.toggled.connect(self._toggle_blink); tools.addWidget(self.blink)
        self.guide = QCheckBox("下一颗引导"); self.guide.setChecked(True); self.guide.toggled.connect(self._refresh_current); tools.addWidget(self.guide)
        self.row_guide = QCheckBox("整行引导"); self.row_guide.toggled.connect(self._toggle_row_guide); tools.addWidget(self.row_guide)
        self.selection_mode = QToolButton(); self.selection_mode.setText("框选完成"); self.selection_mode.setCheckable(True); self.selection_mode.toggled.connect(self._selection_mode_changed); tools.addWidget(self.selection_mode)
        for label, method in (("网格", "set_grid_visible"), ("板界", "set_board_boundaries_visible"), ("十格线", "set_position_guides_visible")):
            button = QToolButton(); button.setText(label); button.setCheckable(True); button.setChecked(True)
            button.toggled.connect(lambda checked, name=method: getattr(self.canvas, name)(checked)); tools.addWidget(button)
        tools.addStretch(); canvas_layout.addLayout(tools)
        self.canvas = PatternView(); canvas_layout.addWidget(self.canvas, 1); content.addWidget(canvas_box, 1)
        self.canvas.cell_clicked.connect(self._toggle_cell)
        self.canvas.cell_moved.connect(self._selection_moved); self.canvas.cell_released.connect(self._selection_released)

        panel = QFrame(objectName="panel"); panel.setFixedWidth(300); side = QVBoxLayout(panel); side.setContentsMargins(16, 18, 16, 18)
        side.addWidget(QLabel("颜色队列", objectName="sectionLabel"))
        self.sort_order = QComboBox(); self.sort_order.addItems(("按色号", "按用量（多到少）", "按颜色族", "自定义拖动")); self.sort_order.currentTextChanged.connect(self._sort_colors); side.addWidget(self.sort_order)
        self.queue = QListWidget(); self.queue.itemClicked.connect(self._jump)
        self.queue.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove); self.queue.model().rowsMoved.connect(self._queue_moved)
        side.addWidget(self.queue, 1)
        side.addWidget(QLabel("位置概览", objectName="sectionLabel"))
        self.minimap = MiniMapWidget(); self.minimap.navigate.connect(self.canvas.centerOn); side.addWidget(self.minimap)
        self.canvas.view_changed.connect(self.minimap.set_visible_rect)
        self.color_progress = QProgressBar(); self.color_progress.setFormat("当前色 %v / %m"); side.addWidget(self.color_progress)
        self.project_progress = QProgressBar(); self.project_progress.setFormat("总进度 %p%"); side.addWidget(self.project_progress)
        complete = QPushButton("标记整色完成", objectName="primaryButton"); complete.clicked.connect(self._complete_color); side.addWidget(complete)
        reset_progress = QPushButton("重置当前制作进度", objectName="secondaryButton"); reset_progress.clicked.connect(self._reset_progress); side.addWidget(reset_progress)
        self.reserve_button = QPushButton("预留图纸所需库存", objectName="secondaryButton"); self.reserve_button.clicked.connect(self._toggle_reservation); side.addWidget(self.reserve_button)
        deduct = QPushButton("完成制作并扣减库存", objectName="secondaryButton"); deduct.clicked.connect(self._deduct_inventory); side.addWidget(deduct)
        content.addWidget(panel); root.addLayout(content, 1)
        context.project_changed.connect(self.reload); self.reload()
        self._blink_timer = QTimer(self); self._blink_timer.setInterval(520); self._blink_timer.timeout.connect(self._blink_step)
        for key, callback in (("A", lambda: self._move(-1)), ("D", lambda: self._move(1)), ("Space", self._complete_color), ("F", self._fit), ("0", self._reset)):
            shortcut = QShortcut(QKeySequence(key), self); shortcut.activated.connect(callback)

    def reload(self) -> None:
        project = self.context.project; counts = project.grid.counts()
        if set(project.build.color_order) != set(counts):
            old = [item for item in project.build.color_order if item in counts]
            project.build.color_order = old + [item for item in counts if item not in old]
        if project.build.color_order:
            project.build.current_index = min(project.build.current_index, len(project.build.color_order) - 1)
        else: project.build.current_index = 0
        self.canvas.set_content(project.grid, self.context.palette, project.board)
        self.canvas.set_completed_cells(project.build.completed_cells)
        self.minimap.set_content(project.grid, self.context.palette)
        self.queue.clear(); lookup = self.context.palette.by_id()
        for index, color_id in enumerate(project.build.color_order):
            color = lookup.get(color_id); amount = counts.get(color_id, 0)
            label = f"{color.code if color else color_id}    {amount:,} 颗"
            if color_id in project.build.completed_colors: label += "    已完成"
            item = QListWidgetItem(label); item.setData(Qt.ItemDataRole.UserRole, color_id)
            if color:
                pixmap = QPixmap(22, 22); pixmap.fill(QColor(color.display_hex)); item.setIcon(__import__("PySide6.QtGui", fromlist=["QIcon"]).QIcon(pixmap))
            self.queue.addItem(item)
        self._refresh_current()
        self.reserve_button.setText("释放已预留库存" if project.inventory_reservation else "预留图纸所需库存")

    def _refresh_current(self) -> None:
        project = self.context.project; order = project.build.color_order; counts = project.grid.counts(); lookup = self.context.palette.by_id()
        if not order:
            self.current.setText("暂无颜色"); self.position.setText("先在生成与编辑中建立图纸")
            self.canvas.item.hide_others = False
            self.canvas.set_highlight(None); self.canvas.set_guide_cell(None)
            self.previous.setEnabled(False); self.next.setEnabled(False)
            self.color_progress.setRange(0, 1); self.color_progress.setValue(0)
            self.project_progress.setRange(0, 1); self.project_progress.setValue(0); return
        index = project.build.current_index; color_id = order[index]; color = lookup.get(color_id); amount = counts[color_id]
        self.current.setText(f"{color.code if color else color_id}  ·  {amount:,} 颗")
        self.position.setText(f"第 {index + 1} 色，共 {len(order)} 色")
        self.canvas.item.hide_others = self.only_current.isChecked()
        self.canvas.set_highlight(color_id, self.dim.isChecked()); self.queue.setCurrentRow(index)
        positions = {project.grid.index(x, y) for x, y in project.grid.iter_positions(color_id)}
        done = len(positions & project.build.completed_cells)
        self.color_progress.setRange(0, amount); self.color_progress.setValue(done)
        total = sum(counts.values()); occupied = {index for index, value in enumerate(project.grid.cells) if value is not None}
        completed = len(occupied & project.build.completed_cells)
        self.project_progress.setRange(0, max(1, total)); self.project_progress.setValue(completed)
        pending = sorted(positions - project.build.completed_cells)
        if self.row_guide.isChecked() and pending:
            row = pending[0] // project.grid.width
            self.canvas.set_guide_cells({cell for cell in pending if cell // project.grid.width == row})
        else:
            self.canvas.set_guide_cell(pending[0] if self.guide.isChecked() and pending else None)
        self.previous.setEnabled(index > 0); self.next.setEnabled(index + 1 < len(order))

    def _move(self, delta: int) -> None:
        order = self.context.project.build.color_order
        if order:
            self.context.project.build.current_index = max(0, min(len(order) - 1, self.context.project.build.current_index + delta)); self._refresh_current()

    def _jump(self, item: QListWidgetItem) -> None:
        color_id = item.data(Qt.ItemDataRole.UserRole)
        if color_id in self.context.project.build.color_order:
            self.context.project.build.current_index = self.context.project.build.color_order.index(color_id); self._refresh_current()

    def _complete_color(self) -> None:
        build = self.context.project.build
        if not build.color_order: return
        color = build.color_order[build.current_index]
        indices = {self.context.project.grid.index(x, y) for x, y in self.context.project.grid.iter_positions(color)}
        if color in build.completed_colors:
            build.completed_colors.remove(color); build.completed_cells.difference_update(indices)
        else:
            build.completed_colors.add(color); build.completed_cells.update(indices)
        self.reload()
        if color in build.completed_colors and build.current_index + 1 < len(build.color_order): self._move(1)
        self.context.project_changed.emit()

    def _reset_progress(self) -> None:
        self.context.project.build.completed_colors.clear(); self.context.project.build.completed_cells.clear(); self.reload()
        self.context.project_changed.emit()

    def _toggle_cell(self, x: int, y: int) -> None:
        project = self.context.project; build = project.build
        if not build.color_order: return
        if self.selection_mode.isChecked():
            self._selection_start = (x, y); self.canvas.item.selection_rect = (x, y, 1, 1); self.canvas.item.update(); return
        color = build.color_order[build.current_index]
        if project.grid.get(x, y) != color: return
        index = project.grid.index(x, y)
        if index in build.completed_cells: build.completed_cells.remove(index)
        else: build.completed_cells.add(index)
        color_indices = {project.grid.index(px, py) for px, py in project.grid.iter_positions(color)}
        if color_indices.issubset(build.completed_cells): build.completed_colors.add(color)
        else: build.completed_colors.discard(color)
        self.canvas.set_completed_cells(build.completed_cells); self._refresh_current()
        self.context.project_changed.emit()

    def _selection_moved(self, x: int, y: int) -> None:
        if not self.selection_mode.isChecked() or self._selection_start is None: return
        sx, sy = self._selection_start; x0, x1 = sorted((sx, x)); y0, y1 = sorted((sy, y))
        self.canvas.item.selection_rect = (x0, y0, x1 - x0 + 1, y1 - y0 + 1); self.canvas.item.update()

    def _selection_released(self, x: int, y: int) -> None:
        if not self.selection_mode.isChecked() or self._selection_start is None: return
        project = self.context.project; build = project.build
        if build.color_order:
            color = build.color_order[build.current_index]
            toggle_completed_region(project.grid, color, build.completed_cells, self._selection_start, (x, y))
            all_color = {project.grid.index(px, py) for px, py in project.grid.iter_positions(color)}
            if all_color and all_color.issubset(build.completed_cells): build.completed_colors.add(color)
            else: build.completed_colors.discard(color)
        self._selection_start = None; self.canvas.item.selection_rect = None
        self.canvas.set_completed_cells(build.completed_cells); self._refresh_current(); self.context.project_changed.emit()

    def _selection_mode_changed(self, enabled: bool) -> None:
        self._selection_start = None; self.canvas.item.selection_rect = None; self.canvas.item.update()

    def _toggle_outline(self, enabled: bool) -> None:
        self.canvas.item.highlight_outline = enabled; self.canvas.item.update()

    def _update_highlight(self) -> None: self._refresh_current()
    def _fit(self) -> None: self.canvas.fit_pattern()
    def _reset(self) -> None: self.canvas.reset_zoom()

    def _toggle_blink(self, enabled: bool) -> None:
        if enabled: self._blink_timer.start()
        else:
            self._blink_timer.stop(); self.canvas.item.flash_highlight = False; self.canvas.item.update()

    def _blink_step(self) -> None:
        self.canvas.item.flash_highlight = not self.canvas.item.flash_highlight; self.canvas.item.update()

    def _toggle_row_guide(self, enabled: bool) -> None:
        if enabled:
            self.guide.blockSignals(True); self.guide.setChecked(False); self.guide.blockSignals(False)
        self._refresh_current()

    def _sort_colors(self, mode: str) -> None:
        build = self.context.project.build; counts = self.context.project.grid.counts(); lookup = self.context.palette.by_id()
        if mode == "按色号": build.color_order.sort(key=lambda color_id: lookup[color_id].code if color_id in lookup else color_id)
        elif mode == "按用量（多到少）": build.color_order.sort(key=lambda color_id: (-counts.get(color_id, 0), color_id))
        elif mode == "按颜色族":
            import colorsys
            build.color_order.sort(key=lambda color_id: colorsys.rgb_to_hsv(*(channel / 255 for channel in lookup[color_id].rgb))[0] if color_id in lookup else 0)
        else: return
        build.current_index = 0; self.reload(); self.context.project_changed.emit()

    def _queue_moved(self, *args) -> None:  # noqa: ANN002
        order = [self.queue.item(row).data(Qt.ItemDataRole.UserRole) for row in range(self.queue.count())]
        if order and set(order) == set(self.context.project.build.color_order):
            current = self.context.project.build.color_order[self.context.project.build.current_index] if self.context.project.build.color_order else None
            self.context.project.build.color_order = order
            self.context.project.build.current_index = order.index(current) if current in order else 0
            self.sort_order.blockSignals(True); self.sort_order.setCurrentText("自定义拖动"); self.sort_order.blockSignals(False)
            self._refresh_current(); self.context.project_changed.emit()

    def _toggle_reservation(self) -> None:
        project = self.context.project
        try:
            if project.inventory_reservation: release_project(project, self.context.inventory)
            else: reserve_project(project, self.context.inventory)
            self.context.repository.save_inventory(self.context.inventory)
            self.context.materials_changed.emit(); self.context.project_changed.emit(); self.reload()
        except Exception as exc:
            QMessageBox.warning(self, "库存操作未完成", str(exc))

    def _deduct_inventory(self) -> None:
        answer = QMessageBox.question(self, "确认扣减", "将按当前图纸用量扣减实际库存。此操作不能通过图纸撤销，是否继续？")
        if answer != QMessageBox.StandardButton.Yes: return
        try:
            deduct_project(self.context.project, self.context.inventory)
            self.context.repository.save_inventory(self.context.inventory)
            self.context.materials_changed.emit(); self.context.project_changed.emit(); self.reload()
            QMessageBox.information(self, "库存已扣减", "实际用量已从当前库存方案扣除。")
        except Exception as exc:
            QMessageBox.warning(self, "无法扣减库存", str(exc))
