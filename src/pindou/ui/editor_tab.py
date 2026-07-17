from __future__ import annotations

from pathlib import Path

from PIL.ImageQt import ImageQt
from PySide6.QtCore import QSize, QThreadPool, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPixmap, QUndoCommand, QUndoStack
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QSlider, QSpinBox, QToolButton,
    QVBoxLayout, QWidget,
)

from pindou.canvas import PatternView, grid_image
from pindou.core.cleanup import remap_rare_colors, remove_small_components
from pindou.core.generator import GenerationResult, generate_pattern, prepare_reference
from pindou.core.inventory import repair_inventory_shortage
from pindou.core.models import GenerationProfile
from pindou.persistence import load_grid
from .context import AppContext
from .crop_dialog import CropDialog
from .workers import FunctionWorker


class CellChangeCommand(QUndoCommand):
    def __init__(self, context: AppContext, x: int, y: int, after: str | None) -> None:
        super().__init__("修改豆色")
        context.release_reservation_for_edit()
        self.context, self.x, self.y, self.after = context, x, y, after
        self.before = context.project.grid.get(x, y)

    def undo(self) -> None:
        self.context.project.grid.set(self.x, self.y, self.before)
        self.context.project_changed.emit()

    def redo(self) -> None:
        self.context.project.grid.set(self.x, self.y, self.after)
        self.context.project_changed.emit()


class BatchChangeCommand(QUndoCommand):
    def __init__(self, context: AppContext, changes: list[tuple[int, str | None, str | None]], label: str) -> None:
        super().__init__(label); context.release_reservation_for_edit(); self.context = context; self.changes = changes

    def _apply(self, use_after: bool) -> None:
        for index, before, after in self.changes:
            self.context.project.grid.cells[index] = after if use_after else before
        self.context.project_changed.emit()

    def undo(self) -> None: self._apply(False)
    def redo(self) -> None: self._apply(True)


class EditorTab(QWidget):
    def __init__(self, context: AppContext) -> None:
        super().__init__()
        self.context = context
        self.source_path: str | None = None
        self.selected_color: str | None = None
        self.tool = "画笔"
        self.results: dict[str, GenerationResult] = {}
        self._workers: list[FunctionWorker] = []
        self._shape_start: tuple[int, int] | None = None
        self._stroke: dict[int, tuple[str | None, str | None]] = {}
        self.selection: tuple[int, int, int, int] | None = None
        self.clipboard: tuple[int, int, list[str | None]] | None = None
        self._selection_start: tuple[int, int] | None = None
        self.crop_rect: tuple[float, float, float, float] | None = None
        self._project_marker: int | None = None
        self._reference_key: tuple | None = None
        self._history_prefix: list[str] = []
        self._generation_signature: tuple | None = None
        self._generation_stale = False
        self.undo_stack = QUndoStack(self)
        self.undo_stack.indexChanged.connect(self._sync_edit_history)
        self.thread_pool = QThreadPool.globalInstance()

        root = QHBoxLayout(self); root.setContentsMargins(20, 20, 20, 20); root.setSpacing(14)
        controls = QFrame(objectName="panel"); controls.setFixedWidth(250)
        left = QVBoxLayout(controls); left.setContentsMargins(18, 20, 18, 20)
        left.addWidget(QLabel("生成设置", objectName="sectionTitle"))
        self.source_label = QLabel("尚未选择图片", objectName="emptyCopy"); self.source_label.setWordWrap(True)
        left.addWidget(self.source_label)
        import_button = QPushButton("选择图片", objectName="secondaryButton")
        import_button.clicked.connect(self._choose_image); left.addWidget(import_button)
        self.crop_button = QPushButton("裁剪图片", objectName="secondaryButton"); self.crop_button.setEnabled(False)
        self.crop_button.clicked.connect(self._crop_image); left.addWidget(self.crop_button)
        import_pattern = QPushButton("导入图纸 JSON / CSV", objectName="secondaryButton")
        import_pattern.clicked.connect(self._import_pattern); left.addWidget(import_pattern)
        left.addSpacing(14); left.addWidget(QLabel("图片类型", objectName="fieldLabel"))
        self.image_type = QComboBox(); self.image_type.addItems(("自动", "卡通/动漫", "照片", "真人", "Logo/线稿", "原生像素画")); left.addWidget(self.image_type)
        self.image_type.currentTextChanged.connect(self._reference_settings_changed)
        left.addWidget(QLabel("库存策略", objectName="fieldLabel"))
        self.inventory_policy = QComboBox(); self.inventory_policy.addItems(("忽略库存", "仅用有库存色", "严格不超库存", "允许缺货并生成采购清单")); left.addWidget(self.inventory_policy)
        left.addWidget(QLabel("最大颜色数", objectName="fieldLabel"))
        self.max_colors = QSpinBox(); self.max_colors.setRange(2, 291); self.max_colors.setValue(24); left.addWidget(self.max_colors)
        left.addWidget(QLabel("还原模式抖动", objectName="fieldLabel"))
        self.dither = QSlider(Qt.Orientation.Horizontal); self.dither.setRange(0, 100); self.dither.setValue(42); self.dither.setToolTip("照片渐变更自然，但会增加零散颜色")
        left.addWidget(self.dither)
        transform_row = QHBoxLayout()
        rotate = QPushButton("旋转 90°"); rotate.clicked.connect(self._rotate_source); transform_row.addWidget(rotate)
        self.mirror = QCheckBox("水平镜像"); transform_row.addWidget(self.mirror); left.addLayout(transform_row)
        self.mirror.toggled.connect(self._reference_settings_changed)
        self.remove_background = QCheckBox("移除边界背景"); self.remove_background.setToolTip("清除与图片边缘相连的近似背景色")
        self.remove_background.toggled.connect(self._reference_settings_changed)
        left.addWidget(self.remove_background)
        self.rotation = 0
        self.adjustment_labels: dict[str, QLabel] = {}
        self.adjustments: dict[str, QSlider] = {}
        for key, label in (("brightness", "亮度"), ("contrast", "对比度"), ("saturation", "饱和度")):
            row = QHBoxLayout(); row.addWidget(QLabel(label, objectName="fieldLabel"))
            value_label = QLabel("100%", objectName="helper"); row.addStretch(); row.addWidget(value_label); left.addLayout(row)
            slider = QSlider(Qt.Orientation.Horizontal); slider.setRange(50, 150); slider.setValue(100)
            slider.valueChanged.connect(lambda value, k=key: self.adjustment_labels[k].setText(f"{value}%"))
            slider.valueChanged.connect(self._reference_settings_changed)
            self.adjustment_labels[key] = value_label; self.adjustments[key] = slider; left.addWidget(slider)
        temperature_row = QHBoxLayout(); temperature_row.addWidget(QLabel("色温", objectName="fieldLabel"))
        self.temperature_label = QLabel("中性", objectName="helper"); temperature_row.addStretch(); temperature_row.addWidget(self.temperature_label); left.addLayout(temperature_row)
        self.temperature = QSlider(Qt.Orientation.Horizontal); self.temperature.setRange(-100, 100)
        self.temperature.valueChanged.connect(self._temperature_changed); self.temperature.valueChanged.connect(self._reference_settings_changed); left.addWidget(self.temperature)
        self.generate_button = QPushButton("生成三种方案", objectName="primaryButton")
        self.generate_button.clicked.connect(self._generate_all); left.addWidget(self.generate_button)
        self.status = QLabel("选择图片后，可同时比较还原、干净与省豆。", objectName="helper"); self.status.setWordWrap(True); left.addWidget(self.status)
        left.addStretch(); root.addWidget(controls)

        canvas_frame = QFrame(objectName="workspace"); canvas_layout = QVBoxLayout(canvas_frame); canvas_layout.setContentsMargins(0, 0, 0, 0)
        toolbar = QHBoxLayout(); toolbar.setContentsMargins(12, 8, 12, 8)
        for name in ("画笔", "橡皮", "填充", "吸管", "直线", "矩形", "框选", "连通换色", "全局换色"):
            button = QToolButton(); button.setText(name); button.setCheckable(True); button.setChecked(name == "画笔")
            button.clicked.connect(lambda checked=False, n=name: self._set_tool(n))
            toolbar.addWidget(button)
        for name, callback in (("复制", self._copy_selection), ("粘贴", self._activate_paste), ("移动", self._activate_move), ("水平翻转", self._flip_selection)):
            button = QToolButton(); button.setText(name); button.clicked.connect(callback); toolbar.addWidget(button)
        toolbar.addSpacing(12)
        undo = QToolButton(); undo.setText("撤销"); undo.clicked.connect(self.undo_stack.undo); toolbar.addWidget(undo)
        redo = QToolButton(); redo.setText("重做"); redo.clicked.connect(self.undo_stack.redo); toolbar.addWidget(redo)
        toolbar.addStretch()
        fit = QToolButton(); fit.setText("适应窗口"); fit.clicked.connect(self._fit); toolbar.addWidget(fit)
        codes = QToolButton(); codes.setText("显示色号"); codes.setCheckable(True); codes.toggled.connect(self._show_codes); toolbar.addWidget(codes)
        for label, method in (("网格", "set_grid_visible"), ("板界", "set_board_boundaries_visible"), ("十格线", "set_position_guides_visible")):
            button = QToolButton(); button.setText(label); button.setCheckable(True); button.setChecked(True)
            button.toggled.connect(lambda checked, name=method: getattr(self.canvas, name)(checked)); toolbar.addWidget(button)
        self.reference_button = QToolButton(); self.reference_button.setText("参考图"); self.reference_button.setCheckable(True); self.reference_button.setEnabled(False)
        self.reference_button.toggled.connect(self._toggle_reference); toolbar.addWidget(self.reference_button)
        self.reference_opacity = QSlider(Qt.Orientation.Horizontal); self.reference_opacity.setRange(5, 90); self.reference_opacity.setValue(35); self.reference_opacity.setFixedWidth(90)
        self.reference_opacity.setToolTip("参考图透明度"); self.reference_opacity.valueChanged.connect(self._reference_opacity_changed); toolbar.addWidget(self.reference_opacity)
        canvas_layout.addLayout(toolbar)
        self.canvas = PatternView(); self.canvas.cell_clicked.connect(self._cell_clicked); canvas_layout.addWidget(self.canvas, 1)
        self.canvas.set_editing(True); self.canvas.cell_moved.connect(self._cell_moved); self.canvas.cell_released.connect(self._cell_released)
        root.addWidget(canvas_frame, 1)

        inspector = QFrame(objectName="panel"); inspector.setFixedWidth(285)
        right = QVBoxLayout(inspector); right.setContentsMargins(16, 18, 16, 18)
        right.addWidget(QLabel("方案比较", objectName="sectionLabel"))
        self.result_list = QListWidget(); self.result_list.setMaximumHeight(210); self.result_list.setIconSize(QSize(58, 58)); self.result_list.setSpacing(3)
        self.result_list.itemClicked.connect(self._preview_result); right.addWidget(self.result_list)
        self.use_result = QPushButton("采用选中方案", objectName="secondaryButton"); self.use_result.clicked.connect(self._adopt_result); right.addWidget(self.use_result)
        right.addSpacing(12); right.addWidget(QLabel("颜色", objectName="sectionLabel"))
        self.palette_filter = QComboBox(); self.palette_filter.addItems(("全部颜色", "已使用", "有库存", "当前缺货")); self.palette_filter.currentTextChanged.connect(self._reload_palette); right.addWidget(self.palette_filter)
        self.palette_list = QListWidget(); self.palette_list.setViewMode(QListWidget.ViewMode.IconMode); self.palette_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.palette_list.setIconSize(__import__("PySide6.QtCore", fromlist=["QSize"]).QSize(28, 28)); self.palette_list.itemClicked.connect(self._color_selected); right.addWidget(self.palette_list, 1)
        cleanup = QPushButton("清理 1～2 颗孤立区域", objectName="secondaryButton"); cleanup.clicked.connect(self._smart_cleanup); right.addWidget(cleanup)
        rare = QPushButton("合并少量使用色", objectName="secondaryButton"); rare.clicked.connect(self._smart_rare_colors); right.addWidget(rare)
        shortage = QPushButton("处理库存不足色", objectName="secondaryButton"); shortage.clicked.connect(self._smart_inventory); right.addWidget(shortage)
        self.stats = QLabel("0 颗 · 0 色", objectName="metric"); right.addWidget(self.stats)
        self.missing_stats = QLabel("库存充足", objectName="helper"); right.addWidget(self.missing_stats)
        self.history_stats = QLabel("暂无编辑记录", objectName="helper"); self.history_stats.setWordWrap(True); right.addWidget(self.history_stats)
        root.addWidget(inspector)

        context.project_changed.connect(self.reload)
        context.project_structure_changed.connect(self._structure_changed)
        context.materials_changed.connect(self._reload_palette)
        self._reload_palette(); self.reload()

    def _load_project_history(self) -> None:
        self.undo_stack.blockSignals(True); self.undo_stack.clear(); self.undo_stack.blockSignals(False)
        self._history_prefix = list(self.context.project.edit_history_summary)[-100:]
        self.selection = None; self.clipboard = None; self._selection_start = None
        if hasattr(self, "canvas"):
            self.canvas.item.selection_rect = None; self.canvas.item.update()

    def _sync_edit_history(self, index: int) -> None:
        applied = [self.undo_stack.command(position).text() for position in range(index)]
        self.context.project.edit_history_summary = (self._history_prefix + applied)[-100:]
        if hasattr(self, "history_stats"):
            history = self.context.project.edit_history_summary
            self.history_stats.setText(f"编辑记录 {len(history)} 条 · 最近：{history[-1]}" if history else "暂无编辑记录")

    def _record_checkpoint(self, label: str) -> None:
        applied = [self.undo_stack.command(position).text() for position in range(self.undo_stack.index())]
        history = (self._history_prefix + applied + [label])[-100:]
        self.undo_stack.blockSignals(True); self.undo_stack.clear(); self.undo_stack.blockSignals(False)
        self._history_prefix = history; self.context.project.edit_history_summary = history

    def _structure_changed(self, label: str) -> None:
        self.undo_stack.blockSignals(True); self.undo_stack.clear(); self.undo_stack.blockSignals(False)
        self._history_prefix = list(self.context.project.edit_history_summary)[-100:]
        self.selection = None; self.clipboard = None; self._selection_start = None
        self.canvas.item.selection_rect = None; self.canvas.item.update()

    def _reload_palette(self) -> None:
        selected = self.selected_color
        self.palette_list.clear()
        counts = self.context.project.grid.counts(); mode = self.palette_filter.currentText() if hasattr(self, "palette_filter") else "全部颜色"
        for color in self.context.palette.colors:
            available = self.context.inventory.available(color.id); used = counts.get(color.id, 0); missing = max(0, used - available)
            if mode == "已使用" and not used: continue
            if mode == "有库存" and not available: continue
            if mode == "当前缺货" and not missing: continue
            pixmap = QPixmap(28, 28); pixmap.fill(QColor(color.display_hex))
            label = f"{color.code}\n{used}" if used else color.code
            item = QListWidgetItem(__import__("PySide6.QtGui", fromlist=["QIcon"]).QIcon(pixmap), label)
            item.setData(Qt.ItemDataRole.UserRole, color.id); item.setToolTip(f"{color.code} · {color.name}\n已用 {used} · 可用 {available} · 缺 {missing}")
            self.palette_list.addItem(item)
            if color.id == selected: self.palette_list.setCurrentItem(item)
        if self.palette_list.count() and not self.palette_list.currentItem():
            self.palette_list.setCurrentRow(0); self.selected_color = self.palette_list.item(0).data(Qt.ItemDataRole.UserRole)

    def reload(self) -> None:
        if self._project_marker != id(self.context.project):
            self._project_marker = id(self.context.project)
            self._load_project_history()
            source = self.context.project.source_image
            self.source_path = source if source and Path(source).is_file() else None
            profile = self.context.project.profile
            self.crop_rect = tuple(profile.crop_rect) if profile.crop_rect else None
            self.rotation = profile.rotation
            self.image_type.setCurrentText(profile.image_type)
            self.inventory_policy.setCurrentText(profile.inventory_policy)
            self.max_colors.setValue(profile.max_colors)
            self.dither.setValue(round(profile.dither_strength * 100))
            self.mirror.setChecked(profile.mirror_horizontal)
            self.remove_background.setChecked(profile.remove_background)
            for key in ("brightness", "contrast", "saturation"):
                self.adjustments[key].setValue(round(getattr(profile, key) * 100))
            self.temperature.setValue(round(profile.color_temperature * 100))
            self.source_label.setText(Path(source).name if self.source_path else "尚未选择图片")
            self.crop_button.setEnabled(bool(self.source_path)); self.reference_button.setEnabled(bool(self.source_path))
            self._reference_key = None
        self.canvas.set_content(self.context.project.grid, self.context.palette, self.context.project.board)
        counts = self.context.project.grid.counts()
        self.stats.setText(f"{sum(counts.values()):,} 颗  ·  {len(counts)} 色")
        missing = sum(max(0, amount - self.context.inventory.available(color)) for color, amount in counts.items())
        self.missing_stats.setText(f"缺货 {missing:,} 颗" if missing else "当前库存充足")
        history = self.context.project.edit_history_summary
        self.history_stats.setText(f"编辑记录 {len(history)} 条 · 最近：{history[-1]}" if history else "暂无编辑记录")
        self._reload_palette()
        if self.reference_button.isChecked(): self._update_reference(self.context.project.profile)

    def _choose_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择图片", "", "图片 (*.png *.jpg *.jpeg *.webp)")
        if path:
            self.source_path = path; self.crop_rect = None
            self.source_label.setText(Path(path).name); self.crop_button.setEnabled(True)
            self.reference_button.setEnabled(True); self._reference_key = None

    def _import_pattern(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入已有图纸", "", "图纸 (*.json *.csv)")
        if not path: return
        try:
            grid = load_grid(path, self.context.palette)
            self.context.release_reservation_for_edit()
            self.context.project.grid = grid
            self.context.project.board.columns = grid.width; self.context.project.board.rows = grid.height
            self.context.project.board.boards_x = 1; self.context.project.board.boards_y = 1
            self.context.project.build.color_order = list(grid.counts())
            self._record_checkpoint("导入已有图纸"); self.context.project_changed.emit()
            self.status.setText(f"已导入 {grid.width} × {grid.height} 图纸。")
        except Exception as exc:
            QMessageBox.critical(self, "图纸导入失败", str(exc))

    def _generate_all(self) -> None:
        if not self.source_path:
            QMessageBox.information(self, "需要图片", "请先选择一张 JPG、PNG 或 WebP 图片。")
            return
        self.results.clear(); self.result_list.clear(); self.generate_button.setEnabled(False)
        self._generation_signature = self._current_generation_signature(); self._generation_stale = False
        self.status.setText("正在后台生成三个方案…")
        for target in ("还原", "干净", "省豆"):
            profile = self._profile_from_controls(target)
            worker = FunctionWorker(
                generate_pattern, self.source_path, self.context.project.board.grid_width,
                self.context.project.board.grid_height, self.context.palette, profile, self.context.inventory,
            )
            worker.signals.result.connect(self._result_ready)
            worker.signals.error.connect(self._generation_error)
            worker.signals.finished.connect(lambda w=worker: self._worker_done(w))
            self._workers.append(worker); self.thread_pool.start(worker)

    def _result_ready(self, result: GenerationResult) -> None:
        if self._generation_signature != self._current_generation_signature() or (
            result.grid.width, result.grid.height
        ) != (self.context.project.board.grid_width, self.context.project.board.grid_height):
            self._generation_stale = True; self.status.setText("生成期间底板或色板已改变，本批结果已丢弃。") ; return
        self.results[result.target] = result
        metric = result.metrics
        preview = QPixmap.fromImage(grid_image(result.grid, self.context.palette)).scaled(
            58, 58, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation,
        )
        item = QListWidgetItem(QIcon(preview),
            f"{result.target}  {metric.total_beads:,}颗 · {metric.colors_used}色\n"
            f"缺{metric.missing_beads} · 孤点{metric.isolated_cells} · ΔE {metric.mean_distance:.1f}")
        item.setSizeHint(QSize(0, 64))
        item.setToolTip("总豆数 / 用色数 / 缺货数 / 孤立豆 / 平均感知色差")
        item.setData(Qt.ItemDataRole.UserRole, result.target); self.result_list.addItem(item)
        if self.result_list.count() == 1:
            self.result_list.setCurrentItem(item); self._show_result(result)

    def _generation_error(self, detail: str) -> None:
        message = detail.strip().splitlines()[-1] if detail.strip() else "生成失败"
        self.status.setText(message)

    def _worker_done(self, worker: FunctionWorker) -> None:
        if worker in self._workers: self._workers.remove(worker)
        if not self._workers:
            self.generate_button.setEnabled(True)
            if self._generation_stale:
                self.status.setText("设置已改变，请按新设置重新生成三个方案。")
            else:
                self.status.setText(f"已生成 {len(self.results)} 个方案，选择后可采用。")

    def _current_generation_signature(self) -> tuple:
        board = self.context.project.board
        return (id(self.context.project), board.grid_width, board.grid_height, tuple(color.id for color in self.context.palette.colors))

    def _preview_result(self, item: QListWidgetItem) -> None:
        result = self.results.get(item.data(Qt.ItemDataRole.UserRole))
        if result: self._show_result(result)

    def _show_result(self, result: GenerationResult) -> None:
        self.canvas.set_content(result.grid, self.context.palette, self.context.project.board)
        if self.reference_button.isChecked(): self._update_reference(result.profile)

    def _adopt_result(self) -> None:
        item = self.result_list.currentItem()
        if not item: return
        result = self.results[item.data(Qt.ItemDataRole.UserRole)]
        self.context.release_reservation_for_edit()
        self.context.project.grid = result.grid.copy()
        self.context.project.profile = result.profile
        self.context.project.source_image = self.source_path
        self.context.project.build.color_order = list(result.grid.counts())
        self._record_checkpoint(f"采用生成方案：{result.target}"); self.context.project_changed.emit()

    def _set_tool(self, name: str) -> None:
        self.tool = name
        self._shape_start = None
        for button in self.findChildren(QToolButton):
            if button.text() in ("画笔", "橡皮", "填充", "吸管", "直线", "矩形", "框选", "连通换色", "全局换色"):
                button.setChecked(button.text() == name)

    def _cell_clicked(self, x: int, y: int) -> None:
        if self.tool == "吸管":
            value = self.context.project.grid.get(x, y)
            if value: self.selected_color = value; self.tool = "画笔"
            return
        if self.tool in {"画笔", "橡皮"}:
            self._stroke = {}; self._paint_stroke_cell(x, y); return
        if self.tool in {"填充", "连通换色"}:
            self._replace_connected(x, y); return
        if self.tool == "全局换色":
            self._replace_global(x, y); return
        if self.tool in {"直线", "矩形"}:
            if self._shape_start is None:
                self._shape_start = (x, y); self.status.setText(f"{self.tool}起点：{x + 1}, {y + 1}；点击终点。")
            else:
                start = self._shape_start; self._shape_start = None; self._draw_shape(start, (x, y), self.tool)
            return
        if self.tool == "框选":
            if self._selection_start is None:
                self._selection_start = (x, y); self.status.setText("点击框选区域的另一角。")
            else:
                x0, x1 = sorted((self._selection_start[0], x)); y0, y1 = sorted((self._selection_start[1], y))
                self.selection = (x0, y0, x1 - x0 + 1, y1 - y0 + 1); self._selection_start = None
                self.canvas.item.selection_rect = self.selection; self.canvas.item.update()
                self.status.setText(f"已框选 {self.selection[2]} × {self.selection[3]} 格。")
            return
        if self.tool in {"粘贴", "移动"}:
            self._paste_at(x, y, move=self.tool == "移动")

    def _cell_moved(self, x: int, y: int) -> None:
        if self.tool in {"画笔", "橡皮"}: self._paint_stroke_cell(x, y)

    def _cell_released(self, x: int, y: int) -> None:
        if self._stroke:
            changes = [(index, before, after) for index, (before, after) in self._stroke.items()]
            self._stroke = {}; self.undo_stack.push(BatchChangeCommand(self.context, changes, "笔画"))

    def _paint_stroke_cell(self, x: int, y: int) -> None:
        grid = self.context.project.grid; index = grid.index(x, y)
        after = None if self.tool == "橡皮" else self.selected_color; before = grid.cells[index]
        if before == after: return
        if index not in self._stroke: self._stroke[index] = (before, after)
        else: self._stroke[index] = (self._stroke[index][0], after)
        grid.cells[index] = after; self.canvas.item.invalidate_overview(); self.canvas.item.update()

    def _connected_indices(self, x: int, y: int) -> list[int]:
        grid = self.context.project.grid; source = grid.get(x, y); pending = [grid.index(x, y)]; seen = set(pending)
        while pending:
            index = pending.pop(); cx, cy = index % grid.width, index // grid.width
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nx, ny = cx + dx, cy + dy
                if 0 <= nx < grid.width and 0 <= ny < grid.height:
                    neighbor = grid.index(nx, ny)
                    if neighbor not in seen and grid.cells[neighbor] == source:
                        seen.add(neighbor); pending.append(neighbor)
        return sorted(seen)

    def _replace_connected(self, x: int, y: int) -> None:
        grid = self.context.project.grid; after = self.selected_color; indices = self._connected_indices(x, y)
        changes = [(index, grid.cells[index], after) for index in indices if grid.cells[index] != after]
        if changes: self.undo_stack.push(BatchChangeCommand(self.context, changes, "连通区换色"))

    def _replace_global(self, x: int, y: int) -> None:
        grid = self.context.project.grid; source = grid.get(x, y); after = self.selected_color
        changes = [(index, value, after) for index, value in enumerate(grid.cells) if value == source and value != after]
        if changes: self.undo_stack.push(BatchChangeCommand(self.context, changes, "全局换色"))

    @staticmethod
    def _line_points(start: tuple[int, int], end: tuple[int, int]) -> list[tuple[int, int]]:
        x0, y0 = start; x1, y1 = end; points = []
        dx, sx = abs(x1 - x0), 1 if x0 < x1 else -1; dy, sy = -abs(y1 - y0), 1 if y0 < y1 else -1; error = dx + dy
        while True:
            points.append((x0, y0))
            if (x0, y0) == (x1, y1): break
            twice = 2 * error
            if twice >= dy: error += dy; x0 += sx
            if twice <= dx: error += dx; y0 += sy
        return points

    def _draw_shape(self, start: tuple[int, int], end: tuple[int, int], shape: str) -> None:
        if shape == "直线": points = self._line_points(start, end)
        else:
            x0, x1 = sorted((start[0], end[0])); y0, y1 = sorted((start[1], end[1]))
            points = list(dict.fromkeys(
                [(x, y0) for x in range(x0, x1 + 1)] + [(x, y1) for x in range(x0, x1 + 1)]
                + [(x0, y) for y in range(y0, y1 + 1)] + [(x1, y) for y in range(y0, y1 + 1)]
            ))
        grid = self.context.project.grid; changes = []
        for x, y in points:
            index = grid.index(x, y); before = grid.cells[index]
            if before != self.selected_color: changes.append((index, before, self.selected_color))
        if changes: self.undo_stack.push(BatchChangeCommand(self.context, changes, shape))
        self.status.setText(f"已绘制{shape}，修改 {len(changes)} 格。")

    def _smart_cleanup(self) -> None:
        before = self.context.project.grid; after, replaced = remove_small_components(before, maximum_size=2)
        if not replaced:
            QMessageBox.information(self, "智能检查", "没有发现 1～2 颗的孤立颜色区域。")
            return
        answer = QMessageBox.question(self, "预览清理", f"将替换 {replaced} 颗孤立豆。此操作可撤销，是否应用？")
        if answer == QMessageBox.StandardButton.Yes:
            changes = [(index, old, new) for index, (old, new) in enumerate(zip(before.cells, after.cells)) if old != new]
            self.undo_stack.push(BatchChangeCommand(self.context, changes, "智能清理孤立区域"))

    def _smart_rare_colors(self) -> None:
        before = self.context.project.grid; after, replaced, colors = remap_rare_colors(before, self.context.palette, maximum_usage=2)
        if not replaced:
            QMessageBox.information(self, "智能检查", "没有发现只使用 1～2 颗的可合并色号。")
            return
        answer = QMessageBox.question(self, "预览少量色合并", f"将合并 {len(colors)} 个少量色号，共替换 {replaced} 颗豆。操作可撤销，是否应用？")
        if answer == QMessageBox.StandardButton.Yes:
            changes = [(index, old, new) for index, (old, new) in enumerate(zip(before.cells, after.cells)) if old != new]
            self.undo_stack.push(BatchChangeCommand(self.context, changes, "合并少量使用色"))

    def _smart_inventory(self) -> None:
        self.context.release_reservation_for_edit()
        before = self.context.project.grid
        after, replaced, unresolved = repair_inventory_shortage(before, self.context.palette, self.context.inventory)
        if not replaced and not unresolved:
            QMessageBox.information(self, "库存检查", "当前图纸没有库存缺口。")
            return
        text = f"可替换 {replaced} 颗缺货豆"
        if unresolved: text += f"，仍有 {unresolved} 颗没有可用替代色"
        answer = QMessageBox.question(self, "预览库存替换", text + "。操作可撤销，是否应用？")
        if answer == QMessageBox.StandardButton.Yes and replaced:
            changes = [(index, old, new) for index, (old, new) in enumerate(zip(before.cells, after.cells)) if old != new]
            self.undo_stack.push(BatchChangeCommand(self.context, changes, "处理库存不足色"))

    def _copy_selection(self) -> None:
        if not self.selection:
            self.status.setText("请先使用框选工具选择区域。")
            return
        x0, y0, width, height = self.selection; grid = self.context.project.grid
        cells = [grid.get(x0 + x, y0 + y) for y in range(height) for x in range(width)]
        self.clipboard = (width, height, cells); self.status.setText(f"已复制 {width} × {height} 格。")

    def _activate_paste(self) -> None:
        if self.clipboard: self._set_tool("粘贴"); self.status.setText("点击粘贴区域的左上角。")
        else: self.status.setText("剪贴板为空，请先框选并复制。")

    def _activate_move(self) -> None:
        if self.selection:
            self._copy_selection(); self._set_tool("移动"); self.status.setText("点击移动目标的左上角。")
        else: self.status.setText("请先框选需要移动的区域。")

    def _paste_at(self, x0: int, y0: int, *, move: bool) -> None:
        if not self.clipboard: return
        width, height, cells = self.clipboard; grid = self.context.project.grid
        final: dict[int, str | None] = {}
        if move and self.selection:
            sx, sy, sw, sh = self.selection
            for y in range(sh):
                for x in range(sw): final[grid.index(sx + x, sy + y)] = None
        for y in range(height):
            for x in range(width):
                tx, ty = x0 + x, y0 + y
                if 0 <= tx < grid.width and 0 <= ty < grid.height:
                    final[grid.index(tx, ty)] = cells[y * width + x]
        changes = [(index, grid.cells[index], value) for index, value in final.items() if grid.cells[index] != value]
        if changes: self.undo_stack.push(BatchChangeCommand(self.context, changes, "移动区域" if move else "粘贴区域"))
        self.selection = (x0, y0, min(width, grid.width - x0), min(height, grid.height - y0))
        self.canvas.item.selection_rect = self.selection; self.canvas.item.update(); self._set_tool("框选")

    def _flip_selection(self) -> None:
        if not self.selection:
            self.status.setText("请先框选需要翻转的区域。")
            return
        x0, y0, width, height = self.selection; grid = self.context.project.grid; changes = []
        for y in range(height):
            before = [grid.get(x0 + x, y0 + y) for x in range(width)]
            for x, value in enumerate(reversed(before)):
                index = grid.index(x0 + x, y0 + y)
                if grid.cells[index] != value: changes.append((index, grid.cells[index], value))
        if changes: self.undo_stack.push(BatchChangeCommand(self.context, changes, "水平翻转"))

    def _color_selected(self, item: QListWidgetItem) -> None:
        self.selected_color = item.data(Qt.ItemDataRole.UserRole); self._set_tool("画笔")

    def _fit(self) -> None: self.canvas.fit_pattern()
    def _show_codes(self, checked: bool) -> None: self.canvas.item.show_codes = checked; self.canvas.item.update()

    def _rotate_source(self) -> None:
        self.rotation = (self.rotation + 90) % 360
        self.status.setText(f"图片将旋转 {self.rotation}° 后生成。")
        self._reference_settings_changed()

    def _temperature_changed(self, value: int) -> None:
        if value == 0:
            label = "中性"
        elif value > 0:
            label = f"暖 +{value}%"
        else:
            label = f"冷 {value}%"
        self.temperature_label.setText(label)

    def _crop_image(self) -> None:
        if not self.source_path: return
        dialog = CropDialog(self.source_path, self.crop_rect, self)
        if dialog.exec():
            value = dialog.crop_rect()
            self.crop_rect = None if value == (0.0, 0.0, 1.0, 1.0) else value
            if self.crop_rect:
                left, top, right, bottom = self.crop_rect
                self.status.setText(f"已裁剪：保留宽度 {(right-left)*100:.0f}%、高度 {(bottom-top)*100:.0f}%。")
            else:
                self.status.setText("已恢复完整图片。")
            self._reference_settings_changed()

    def _profile_from_controls(self, target: str = "干净") -> GenerationProfile:
        return GenerationProfile(
            image_type=self.image_type.currentText(), target=target, max_colors=self.max_colors.value(),
            inventory_policy=self.inventory_policy.currentText(),
            dither_strength=self.dither.value() / 100 if target == "还原" else 0.0,
            brightness=self.adjustments["brightness"].value() / 100,
            contrast=self.adjustments["contrast"].value() / 100,
            saturation=self.adjustments["saturation"].value() / 100,
            color_temperature=self.temperature.value() / 100,
            rotation=self.rotation, mirror_horizontal=self.mirror.isChecked(),
            remove_background=self.remove_background.isChecked(), crop_rect=self.crop_rect,
        )

    def _toggle_reference(self, visible: bool) -> None:
        self.canvas.set_reference_visible(visible)
        if visible: self._update_reference(self._profile_from_controls())

    def _reference_settings_changed(self, *args) -> None:  # noqa: ANN002
        self._reference_key = None
        if hasattr(self, "reference_button") and self.reference_button.isChecked():
            self._update_reference(self._profile_from_controls())

    def _reference_opacity_changed(self, value: int) -> None:
        self.canvas.item.reference_opacity = value / 100; self.canvas.item.update()

    def _update_reference(self, profile: GenerationProfile) -> None:
        path = self.source_path or self.context.project.source_image
        if not path or not Path(path).is_file():
            self.canvas.set_reference(None); return
        key = (path, self.context.project.grid.width, self.context.project.grid.height,
               profile.rotation, profile.mirror_horizontal, profile.crop_rect,
               profile.brightness, profile.contrast, profile.saturation, profile.color_temperature,
               profile.remove_background)
        if key == self._reference_key: return
        try:
            image = prepare_reference(path, self.context.project.grid.width, self.context.project.grid.height, profile)
            self.canvas.set_reference(QImage(ImageQt(image)), self.reference_opacity.value() / 100)
            self.canvas.set_reference_visible(self.reference_button.isChecked()); self._reference_key = key
        except Exception as exc:
            self.status.setText(f"参考图加载失败：{exc}")
