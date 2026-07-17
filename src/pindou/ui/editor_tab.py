from __future__ import annotations

from math import gcd
from pathlib import Path

from PIL import Image, ImageOps
from PIL.ImageQt import ImageQt
from PySide6.QtCore import QSize, QThreadPool, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPixmap, QUndoCommand, QUndoStack
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QSlider, QSpinBox, QToolButton,
    QVBoxLayout, QWidget,
)

from pindou.canvas import PatternView, grid_image
from pindou.core.cleanup import remap_rare_colors, remove_small_components
from pindou.core.generator import GenerationResult, generate_pattern, prepare_reference
from pindou.core.models import BoardSpec, GenerationProfile
from pindou.palettes import BRANDS
from pindou.persistence import load_grid
from .context import AppContext
from .controls import StyledComboBox as QComboBox
from .crop_dialog import CropDialog
from .flow_layout import FlowLayout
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
        self.result_offsets: dict[str, tuple[int, int]] = {}
        self._active_result_target: str | None = None
        self._placement_drag: tuple[int, int, int, int] | None = None
        self._work_mode = "free"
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
        self._loading_controls = False
        self._loaded_board_signature: tuple | None = None
        self.undo_stack = QUndoStack(self)
        self.undo_stack.indexChanged.connect(self._sync_edit_history)
        self.thread_pool = QThreadPool.globalInstance()

        root = QHBoxLayout(self); root.setContentsMargins(20, 20, 20, 20); root.setSpacing(14)
        controls = QFrame(objectName="panel"); controls.setFixedWidth(300)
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
        left.addSpacing(12); left.addWidget(QLabel("色彩系统", objectName="fieldLabel"))
        self.brand = QComboBox(); self.brand.addItems(BRANDS); left.addWidget(self.brand)
        self.brand.currentTextChanged.connect(self._brand_changed)
        self.palette_info = QLabel(objectName="helper"); self.palette_info.setWordWrap(True); left.addWidget(self.palette_info)

        left.addSpacing(8); left.addWidget(QLabel("底板画布（格）", objectName="fieldLabel"))
        size_row = QHBoxLayout()
        self.grid_width = QSpinBox(); self.grid_width.setRange(5, 500); self.grid_width.setPrefix("宽 ")
        self.grid_height = QSpinBox(); self.grid_height.setRange(5, 500); self.grid_height.setPrefix("高 ")
        size_row.addWidget(self.grid_width); size_row.addWidget(self.grid_height); left.addLayout(size_row)
        self.grid_width.valueChanged.connect(self._board_settings_changed)
        self.grid_height.valueChanged.connect(self._board_settings_changed)
        self.bead_size = QComboBox(); self.bead_size.addItem("5.0 mm 标准豆", 5.0); self.bead_size.addItem("2.6 mm 迷你豆", 2.6)
        self.bead_size.currentIndexChanged.connect(self._board_settings_changed); left.addWidget(self.bead_size)
        self.physical_size = QLabel(objectName="helper"); left.addWidget(self.physical_size)
        self.apply_board_size = QPushButton("应用底板尺寸", objectName="secondaryButton")
        self.apply_board_size.clicked.connect(self._apply_board_dimensions); left.addWidget(self.apply_board_size)

        left.addSpacing(8); left.addWidget(QLabel("图案分辨率（格）", objectName="fieldLabel"))
        pattern_size_row = QHBoxLayout()
        self.pattern_width = QSpinBox(); self.pattern_width.setRange(1, 500); self.pattern_width.setPrefix("宽 "); self.pattern_width.setValue(29)
        self.pattern_height = QSpinBox(); self.pattern_height.setRange(1, 500); self.pattern_height.setPrefix("高 "); self.pattern_height.setValue(29)
        pattern_size_row.addWidget(self.pattern_width); pattern_size_row.addWidget(self.pattern_height); left.addLayout(pattern_size_row)
        self.pattern_width.valueChanged.connect(self._pattern_settings_changed)
        self.pattern_height.valueChanged.connect(self._pattern_settings_changed)
        self.match_source_ratio = QPushButton("按原图比例调整图案", objectName="secondaryButton"); self.match_source_ratio.setEnabled(False)
        self.match_source_ratio.clicked.connect(self._match_source_aspect); left.addWidget(self.match_source_ratio)

        left.addSpacing(8); left.addWidget(QLabel("图片适配", objectName="fieldLabel"))
        self.fit_mode = QComboBox(); self.fit_mode.addItems(("裁剪铺满", "完整显示（空白补边）")); left.addWidget(self.fit_mode)
        self.fit_mode.currentTextChanged.connect(self._reference_settings_changed)
        self.source_ratio = QLabel("导入图片后显示原图比例", objectName="helper"); left.addWidget(self.source_ratio)
        left.addWidget(QLabel("图片类型", objectName="fieldLabel"))
        self.image_type = QComboBox(); self.image_type.addItems(("自动", "卡通/动漫", "照片", "真人", "Logo/线稿", "原生像素画")); left.addWidget(self.image_type)
        self.image_type.currentTextChanged.connect(self._reference_settings_changed)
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
        left.addStretch()
        controls_scroll = QScrollArea(); controls_scroll.setWidgetResizable(True)
        controls_scroll.setFrameShape(QFrame.Shape.NoFrame)
        controls_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        controls_scroll.setFixedWidth(320); controls_scroll.setWidget(controls); root.addWidget(controls_scroll)

        canvas_frame = QFrame(objectName="workspace"); canvas_layout = QVBoxLayout(canvas_frame); canvas_layout.setContentsMargins(0, 0, 0, 0)
        mode_bar = QHBoxLayout(); mode_bar.setContentsMargins(12, 10, 12, 2)
        mode_bar.addWidget(QLabel("画布模式", objectName="fieldLabel"))
        self.mode_group = QButtonGroup(self); self.mode_group.setExclusive(True)
        self.free_mode = QPushButton("自由制作", objectName="modeButton"); self.free_mode.setCheckable(True); self.free_mode.setChecked(True)
        self.result_mode = QPushButton("调整生成结果", objectName="modeButton"); self.result_mode.setCheckable(True)
        self.free_mode.setToolTip("直接编辑当前图纸"); self.result_mode.setToolTip("只移动内存中的候选图案，不画豆")
        self.mode_group.addButton(self.free_mode); self.mode_group.addButton(self.result_mode)
        self.free_mode.clicked.connect(lambda: self._set_work_mode("free"))
        self.result_mode.clicked.connect(lambda: self._set_work_mode("result"))
        mode_bar.addWidget(self.free_mode); mode_bar.addWidget(self.result_mode); mode_bar.addStretch(); canvas_layout.addLayout(mode_bar)
        self.mode_hint = QLabel("可使用画笔直接编辑当前图纸", objectName="helper"); self.mode_hint.setWordWrap(True)
        self.mode_hint.setContentsMargins(14, 0, 14, 4); canvas_layout.addWidget(self.mode_hint)
        self.tool_shelf = QFrame(objectName="toolShelf"); toolbar = FlowLayout(self.tool_shelf, margin=8, spacing=6)
        self.edit_controls: list[QWidget] = []
        tool_tips = {
            "画笔": "按住并拖动绘制当前颜色", "橡皮": "按住并拖动清除格子", "填充": "填充相连的同色区域",
            "吸管": "从图纸拾取一个颜色", "直线": "依次点击起点和终点绘制直线", "矩形": "依次点击两个对角绘制矩形边框",
            "框选": "按住鼠标拖动选择一个矩形区域", "连通换色": "替换点击位置相连的同色区域", "全局换色": "替换图纸中全部相同颜色",
        }
        for name in ("画笔", "橡皮", "填充", "吸管", "直线", "矩形", "框选", "连通换色", "全局换色"):
            button = QToolButton(); button.setText(name); button.setCheckable(True); button.setChecked(name == "画笔")
            button.setToolTip(tool_tips[name])
            button.clicked.connect(lambda checked=False, n=name: self._set_tool(n))
            toolbar.addWidget(button); self.edit_controls.append(button)
        selection_actions = (
            ("复制", self._copy_selection, "复制当前框选区域"),
            ("粘贴", self._activate_paste, "将已复制内容粘贴到下一次点击的位置"),
            ("移动", self._activate_move, "把当前框选区域移动到下一次点击的位置"),
            ("水平翻转", self._flip_selection, "水平翻转当前框选区域"),
        )
        for name, callback, tip in selection_actions:
            button = QToolButton(); button.setText(name); button.clicked.connect(callback); button.setToolTip(tip); toolbar.addWidget(button); self.edit_controls.append(button)
        undo = QToolButton(); undo.setText("撤销"); undo.setToolTip("撤销上一次图纸编辑"); undo.clicked.connect(self.undo_stack.undo); toolbar.addWidget(undo); self.edit_controls.append(undo)
        redo = QToolButton(); redo.setText("重做"); redo.setToolTip("恢复刚撤销的图纸编辑"); redo.clicked.connect(self.undo_stack.redo); toolbar.addWidget(redo); self.edit_controls.append(redo)
        fit = QToolButton(); fit.setText("适应窗口"); fit.setToolTip("缩放图纸以完整显示在画布中"); fit.clicked.connect(self._fit); toolbar.addWidget(fit)
        codes = QToolButton(); codes.setText("显示色号"); codes.setCheckable(True); codes.toggled.connect(self._show_codes); toolbar.addWidget(codes)
        for label, method in (("网格", "set_grid_visible"), ("板界", "set_board_boundaries_visible"), ("十格线", "set_position_guides_visible")):
            button = QToolButton(); button.setText(label); button.setCheckable(True); button.setChecked(True)
            button.toggled.connect(lambda checked, name=method: getattr(self.canvas, name)(checked)); toolbar.addWidget(button)
        self.reference_button = QToolButton(); self.reference_button.setText("参考图"); self.reference_button.setCheckable(True); self.reference_button.setEnabled(False)
        self.reference_button.toggled.connect(self._toggle_reference); toolbar.addWidget(self.reference_button)
        self.reference_opacity = QSlider(Qt.Orientation.Horizontal); self.reference_opacity.setRange(5, 90); self.reference_opacity.setValue(35); self.reference_opacity.setFixedWidth(90)
        self.reference_opacity.setToolTip("参考图透明度"); self.reference_opacity.valueChanged.connect(self._reference_opacity_changed); toolbar.addWidget(self.reference_opacity)
        canvas_layout.addWidget(self.tool_shelf)
        self.canvas = PatternView(); self.canvas.cell_clicked.connect(self._cell_clicked); canvas_layout.addWidget(self.canvas, 1)
        self.canvas.set_editing(True); self.canvas.cell_moved.connect(self._cell_moved); self.canvas.cell_released.connect(self._cell_released)
        root.addWidget(canvas_frame, 1)

        inspector = QFrame(objectName="panel"); inspector.setFixedWidth(285)
        right = QVBoxLayout(inspector); right.setContentsMargins(16, 18, 16, 18)
        right.addWidget(QLabel("方案比较", objectName="sectionLabel"))
        self.result_list = QListWidget(); self.result_list.setMaximumHeight(210); self.result_list.setIconSize(QSize(58, 58)); self.result_list.setSpacing(3)
        self.result_list.itemClicked.connect(self._preview_result); right.addWidget(self.result_list)
        result_actions = QHBoxLayout()
        self.use_result = QPushButton("采用选中方案", objectName="secondaryButton"); self.use_result.clicked.connect(self._adopt_result)
        self.show_project = QPushButton("当前图纸", objectName="secondaryButton"); self.show_project.clicked.connect(self._show_current_project)
        result_actions.addWidget(self.use_result); result_actions.addWidget(self.show_project); right.addLayout(result_actions)
        right.addWidget(QLabel("图案位置", objectName="fieldLabel"))
        position_row = QHBoxLayout()
        self.position_x = QSpinBox(); self.position_x.setRange(-500, 500); self.position_x.setPrefix("X ")
        self.position_y = QSpinBox(); self.position_y.setRange(-500, 500); self.position_y.setPrefix("Y ")
        self.position_x.valueChanged.connect(self._position_controls_changed)
        self.position_y.valueChanged.connect(self._position_controls_changed)
        position_row.addWidget(self.position_x); position_row.addWidget(self.position_y); right.addLayout(position_row)
        alignment_row = QHBoxLayout()
        center_result = QPushButton("居中", objectName="secondaryButton"); center_result.clicked.connect(self._center_active_result)
        top_left_result = QPushButton("左上", objectName="secondaryButton"); top_left_result.clicked.connect(self._top_left_active_result)
        alignment_row.addWidget(center_result); alignment_row.addWidget(top_left_result); right.addLayout(alignment_row)
        self.placement_hint = QLabel("选择方案后可在画布中拖动", objectName="helper"); right.addWidget(self.placement_hint)
        right.addSpacing(12); right.addWidget(QLabel("颜色", objectName="sectionLabel"))
        self.palette_filter = QComboBox(); self.palette_filter.addItems(("全部颜色", "已使用")); self.palette_filter.currentTextChanged.connect(self._reload_palette); right.addWidget(self.palette_filter)
        self.palette_list = QListWidget(); self.palette_list.setViewMode(QListWidget.ViewMode.IconMode); self.palette_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.palette_list.setIconSize(__import__("PySide6.QtCore", fromlist=["QSize"]).QSize(28, 28)); self.palette_list.itemClicked.connect(self._color_selected); right.addWidget(self.palette_list, 1)
        cleanup = QPushButton("清理 1～2 颗孤立区域", objectName="secondaryButton"); cleanup.clicked.connect(self._smart_cleanup); right.addWidget(cleanup); self.edit_controls.append(cleanup)
        rare = QPushButton("合并少量使用色", objectName="secondaryButton"); rare.clicked.connect(self._smart_rare_colors); right.addWidget(rare); self.edit_controls.append(rare)
        self.stats = QLabel("0 颗 · 0 色", objectName="metric"); right.addWidget(self.stats)
        self.history_stats = QLabel("暂无编辑记录", objectName="helper"); self.history_stats.setWordWrap(True); right.addWidget(self.history_stats)
        root.addWidget(inspector)

        context.project_changed.connect(self.reload)
        context.project_structure_changed.connect(self._structure_changed)
        self.edit_controls.append(self.palette_list)
        self._reload_palette(); self.reload(); self._sync_work_mode_controls()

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
        if label == "色板已切换":
            self.results.clear(); self.result_offsets.clear(); self.result_list.clear()
            self._active_result_target = None
            self.status.setText("色彩系统已切换，当前图纸已匹配到新色号；请重新生成候选方案。")

    def _reload_palette(self) -> None:
        selected = self.selected_color
        self.palette_list.clear()
        counts = self.context.project.grid.counts(); mode = self.palette_filter.currentText() if hasattr(self, "palette_filter") else "全部颜色"
        for color in self.context.palette.colors:
            used = counts.get(color.id, 0)
            if mode == "已使用" and not used: continue
            pixmap = QPixmap(28, 28); pixmap.fill(QColor(color.display_hex))
            label = f"{color.code}\n{used}" if used else color.code
            item = QListWidgetItem(__import__("PySide6.QtGui", fromlist=["QIcon"]).QIcon(pixmap), label)
            item.setData(Qt.ItemDataRole.UserRole, color.id); item.setToolTip(f"{color.code} · {color.name}\n已用 {used}")
            self.palette_list.addItem(item)
            if color.id == selected: self.palette_list.setCurrentItem(item)
        if self.palette_list.count() and not self.palette_list.currentItem():
            self.palette_list.setCurrentRow(0); self.selected_color = self.palette_list.item(0).data(Qt.ItemDataRole.UserRole)

    def reload(self) -> None:
        self._loading_controls = True
        if self._project_marker != id(self.context.project):
            if self._project_marker is not None:
                self.results.clear(); self.result_offsets.clear(); self.result_list.clear()
                self._active_result_target = None
                self._work_mode = "free"
            self._project_marker = id(self.context.project)
            self._load_project_history()
            source = self.context.project.source_image
            self.source_path = source if source and Path(source).is_file() else None
            profile = self.context.project.profile
            self.crop_rect = tuple(profile.crop_rect) if profile.crop_rect else None
            self.rotation = profile.rotation
            self.image_type.setCurrentText(profile.image_type)
            self.fit_mode.setCurrentText(profile.fit_mode)
            self.dither.setValue(round(profile.dither_strength * 100))
            self.mirror.setChecked(profile.mirror_horizontal)
            self.remove_background.setChecked(profile.remove_background)
            for key in ("brightness", "contrast", "saturation"):
                self.adjustments[key].setValue(round(getattr(profile, key) * 100))
            self.temperature.setValue(round(profile.color_temperature * 100))
            self.source_label.setText(Path(source).name if self.source_path else "尚未选择图片")
            self.crop_button.setEnabled(bool(self.source_path)); self.reference_button.setEnabled(bool(self.source_path))
            self.match_source_ratio.setEnabled(bool(self.source_path))
            self.pattern_width.setValue(self.context.project.grid.width)
            self.pattern_height.setValue(self.context.project.grid.height)
            self._reference_key = None
        board = self.context.project.board
        board_signature = (id(self.context.project), board.grid_width, board.grid_height, board.bead_mm)
        if board_signature != self._loaded_board_signature:
            self._loaded_board_signature = board_signature
            self.grid_width.setValue(board.grid_width); self.grid_height.setValue(board.grid_height)
            bead_index = self.bead_size.findData(board.bead_mm)
            if bead_index >= 0: self.bead_size.setCurrentIndex(bead_index)
        self._sync_palette_controls(); self._update_source_ratio(); self._update_physical_size()
        self._loading_controls = False
        if self._active_result_target in self.results:
            self._render_active_result()
        else:
            self.canvas.set_content(self.context.project.grid, self.context.palette, self.context.project.board)
        counts = self.context.project.grid.counts()
        self.stats.setText(f"{sum(counts.values()):,} 颗  ·  {len(counts)} 色")
        history = self.context.project.edit_history_summary
        self.history_stats.setText(f"编辑记录 {len(history)} 条 · 最近：{history[-1]}" if history else "暂无编辑记录")
        self._reload_palette()
        if self.reference_button.isChecked(): self._update_reference(self.context.project.profile)
        self._sync_work_mode_controls()

    def _choose_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择图片", "", "图片 (*.png *.jpg *.jpeg *.webp)")
        if path:
            self.source_path = path; self.crop_rect = None
            self.source_label.setText(Path(path).name); self.crop_button.setEnabled(True)
            self.reference_button.setEnabled(True); self.match_source_ratio.setEnabled(True)
            self._reference_key = None; self._update_source_ratio()
            self._invalidate_results("已选择新图片，请生成候选方案。")

    def _sync_palette_controls(self) -> None:
        self.brand.blockSignals(True)
        if self.brand.findText(self.context.palette.brand) < 0: self.brand.addItem(self.context.palette.brand)
        self.brand.setCurrentText(self.context.palette.brand); self.brand.blockSignals(False)
        self._update_palette_info()

    def _brand_changed(self, brand: str) -> None:
        if not self._loading_controls and brand and brand != self.context.palette.brand:
            self.context.set_brand(brand)

    def _update_palette_info(self, *args) -> None:  # noqa: ANN002
        available = len(self.context.palette.colors)
        self.palette_info.setText(
            f"候选色范围：{self.context.palette.brand} 全部 {available} 色。"
            "生成时根据图片内容自动选用。"
        )

    def _target_dimensions(self) -> tuple[int, int]:
        return self.pattern_width.value(), self.pattern_height.value()

    def _board_dimensions(self) -> tuple[int, int]:
        return self.grid_width.value(), self.grid_height.value()

    def _draft_board(self) -> BoardSpec:
        width, height = self._board_dimensions()
        bead_mm = float(self.bead_size.currentData() or self.context.project.board.bead_mm)
        return BoardSpec(f"{width} × {height} 格图纸", width, height, bead_mm, 1, 1)

    def _board_settings_changed(self, *args) -> None:  # noqa: ANN002
        self._update_physical_size(); self._reference_key = None
        if self._loading_controls: return
        if self._active_result_target in self.results: self._render_active_result()
        self.status.setText("底板画布预览已更新；点击“应用底板尺寸”才会调整当前图纸。")

    def _pattern_settings_changed(self, *args) -> None:  # noqa: ANN002
        self._reference_key = None
        if self._loading_controls: return
        self._invalidate_results("图案分辨率已改变，已有候选仍可点击查看；重新生成后会替换候选列表。")
        if self.reference_button.isChecked() and self._active_result_target is None:
            self._update_reference(self._profile_from_controls())

    def _apply_board_dimensions(self) -> None:
        width, height = self._board_dimensions(); project = self.context.project
        if (width, height, float(self.bead_size.currentData())) == (
            project.grid.width, project.grid.height, project.board.bead_mm,
        ):
            self.status.setText("当前图纸已经使用这个底板尺寸。")
            return
        self.context.release_reservation_for_edit()
        project.grid = project.grid.resized_from_top_left(width, height)
        project.board = self._draft_board()
        project.build.color_order = list(project.grid.counts())
        project.build.completed_colors.clear(); project.build.completed_cells.clear()
        self.context.mark_structure_change(f"调整底板画布：{width} × {height}")
        self.context.project_changed.emit()
        self.status.setText("底板尺寸已应用：以左上角为原点，右侧和底部已裁剪或补空格。")

    def _update_physical_size(self) -> None:
        width, height = self._board_dimensions(); bead_mm = float(self.bead_size.currentData() or 5.0)
        self.physical_size.setText(f"成品约 {width * bead_mm / 10:.1f} × {height * bead_mm / 10:.1f} cm")

    def _source_dimensions(self) -> tuple[int, int] | None:
        if not self.source_path or not Path(self.source_path).is_file(): return None
        try:
            with Image.open(self.source_path) as source:
                width, height = ImageOps.exif_transpose(source).size
            return (height, width) if self.rotation % 180 else (width, height)
        except Exception:
            return None

    def _update_source_ratio(self) -> None:
        dimensions = self._source_dimensions()
        if not dimensions:
            self.source_ratio.setText("导入图片后显示原图比例"); return
        width, height = dimensions
        divisor = gcd(width, height)
        self.source_ratio.setText(f"原图 {width} × {height}，比例 {width // divisor}:{height // divisor}")

    def _match_source_aspect(self) -> None:
        dimensions = self._source_dimensions()
        if not dimensions: return
        source_width, source_height = dimensions
        target_height = round(self.pattern_width.value() * source_height / source_width)
        self.pattern_height.setValue(max(self.pattern_height.minimum(), min(self.pattern_height.maximum(), target_height)))
        self.status.setText("已按原图比例调整图案高度，可继续修改图案分辨率。")

    def _invalidate_results(self, message: str) -> None:
        self.status.setText(message)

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
        self.results.clear(); self.result_offsets.clear(); self.result_list.clear()
        self._active_result_target = None; self.generate_button.setEnabled(False)
        self._work_mode = "result"; self._sync_work_mode_controls()
        self._generation_signature = self._current_generation_signature(); self._generation_stale = False
        self.status.setText("正在后台生成三个方案…")
        width, height = self._target_dimensions()
        for target in ("还原", "干净", "省豆"):
            profile = self._profile_from_controls(target)
            worker = FunctionWorker(
                generate_pattern, self.source_path, width, height, self.context.palette, profile, None,
            )
            worker.signals.result.connect(self._result_ready)
            worker.signals.error.connect(self._generation_error)
            worker.signals.finished.connect(lambda w=worker: self._worker_done(w))
            self._workers.append(worker); self.thread_pool.start(worker)

    def _result_ready(self, result: GenerationResult) -> None:
        if self._generation_signature != self._current_generation_signature() or (
            result.grid.width, result.grid.height
        ) != self._target_dimensions():
            self._generation_stale = True; self.status.setText("生成期间图案分辨率或色彩系统已改变，本批结果已丢弃。") ; return
        self.results[result.target] = result
        board_width, board_height = self._board_dimensions()
        self.result_offsets[result.target] = ((board_width - result.grid.width) // 2, (board_height - result.grid.height) // 2)
        metric = result.metrics
        preview = QPixmap.fromImage(grid_image(result.grid, self.context.palette)).scaled(
            58, 58, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation,
        )
        item = QListWidgetItem(QIcon(preview),
            f"{result.target}  {metric.total_beads:,}颗 · {metric.colors_used}色\n"
            f"孤点{metric.isolated_cells} · 平均色差 ΔE {metric.mean_distance:.1f}")
        item.setSizeHint(QSize(0, 64))
        item.setToolTip("总豆数 / 用色数 / 孤立豆 / 平均感知色差")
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
        return (
            id(self.context.project), self.source_path, *self._target_dimensions(),
            tuple(color.id for color in self.context.palette.colors), repr(self._profile_from_controls("干净")),
        )

    def _preview_result(self, item: QListWidgetItem) -> None:
        target = item.data(Qt.ItemDataRole.UserRole)
        result = self.results.get(target)
        if result: self._show_result(result)

    def _show_result(self, result: GenerationResult) -> None:
        self._work_mode = "result"
        self._active_result_target = result.target
        self._sync_work_mode_controls(); self._sync_position_controls()
        self._render_active_result()
        self.status.setText("正在调整生成结果。画布拖动只改变图案位置，不会画豆或清除当前图纸。")

    def _render_active_result(self) -> None:
        target = self._active_result_target
        if target not in self.results: return
        result = self.results[target]; width, height = self._board_dimensions()
        offset_x, offset_y = self.result_offsets.get(target, (0, 0))
        composed = result.grid.placed_on(width, height, offset_x, offset_y)
        self.canvas.set_content(composed, self.context.palette, self._draft_board())
        self.placement_hint.setText(
            f"图案 {result.grid.width} × {result.grid.height}，位置 X {offset_x} / Y {offset_y}"
        )
        self._reference_key = None
        if self.reference_button.isChecked(): self._update_reference(result.profile)

    def _sync_position_controls(self) -> None:
        target = self._active_result_target
        offset_x, offset_y = self.result_offsets.get(target or "", (0, 0))
        self.position_x.blockSignals(True); self.position_y.blockSignals(True)
        self.position_x.setValue(offset_x); self.position_y.setValue(offset_y)
        self.position_x.blockSignals(False); self.position_y.blockSignals(False)

    def _position_controls_changed(self, *args) -> None:  # noqa: ANN002
        target = self._active_result_target
        if self._loading_controls or target not in self.results: return
        self.result_offsets[target] = (self.position_x.value(), self.position_y.value())
        self._render_active_result()

    def _center_active_result(self) -> None:
        target = self._active_result_target
        if target not in self.results: return
        result = self.results[target]; width, height = self._board_dimensions()
        self.result_offsets[target] = ((width - result.grid.width) // 2, (height - result.grid.height) // 2)
        self._sync_position_controls(); self._render_active_result()

    def _top_left_active_result(self) -> None:
        target = self._active_result_target
        if target not in self.results: return
        self.result_offsets[target] = (0, 0)
        self._sync_position_controls(); self._render_active_result()

    def _show_current_project(self) -> None:
        self._set_work_mode("free")
        self.status.setText("已返回当前图纸。内存中的候选方案仍可从列表再次打开。")

    def _set_work_mode(self, mode: str) -> None:
        self._work_mode = mode
        self._placement_drag = None
        if mode == "free":
            self._active_result_target = None
            self.canvas.set_content(self.context.project.grid, self.context.palette, self.context.project.board)
            self.placement_hint.setText("当前图纸，可使用画笔等工具编辑")
            self.status.setText("自由制作模式：画布点击和拖动会直接修改当前图纸。")
        else:
            item = self.result_list.currentItem()
            target = item.data(Qt.ItemDataRole.UserRole) if item else None
            if target in self.results:
                self._active_result_target = target
                self._sync_position_controls(); self._render_active_result()
                self.status.setText("调整生成结果模式：画布只能移动候选图案，采用前不会修改当前图纸。")
            else:
                self._active_result_target = None
                self.canvas.set_content(self.context.project.grid, self.context.palette, self.context.project.board)
                self.status.setText("调整生成结果模式：请先生成或选择一个候选方案。")
        self._reference_key = None
        self._sync_work_mode_controls()
        if self.reference_button.isChecked():
            result = self.results.get(self._active_result_target or "")
            self._update_reference(result.profile if result else self.context.project.profile)

    def _sync_work_mode_controls(self) -> None:
        if not hasattr(self, "free_mode"): return
        free = self._work_mode == "free"
        self.free_mode.blockSignals(True); self.result_mode.blockSignals(True)
        self.free_mode.setChecked(free); self.result_mode.setChecked(not free)
        self.free_mode.blockSignals(False); self.result_mode.blockSignals(False)
        for control in self.edit_controls: control.setEnabled(free)
        active_result = not free and self._active_result_target in self.results
        for control in (self.use_result, self.position_x, self.position_y): control.setEnabled(active_result)
        self.mode_hint.setText(
            "可使用画笔直接编辑当前图纸" if free else "仅移动候选，采用前不改当前图纸"
        )
        if hasattr(self, "canvas"):
            cursor = Qt.CursorShape.CrossCursor if free else Qt.CursorShape.OpenHandCursor
            self.canvas.viewport().setCursor(cursor)

    def _adopt_result(self) -> None:
        item = self.result_list.currentItem()
        if not item: return
        target = item.data(Qt.ItemDataRole.UserRole); result = self.results[target]
        width, height = self._board_dimensions()
        offset_x, offset_y = self.result_offsets.get(target, (0, 0))
        self.context.release_reservation_for_edit()
        self.context.project.board = self._draft_board()
        self.context.project.grid = result.grid.placed_on(width, height, offset_x, offset_y)
        self.context.project.profile = result.profile
        self.context.project.source_image = self.source_path
        self.context.project.build.color_order = list(self.context.project.grid.counts())
        self.context.project.build.completed_colors.clear(); self.context.project.build.completed_cells.clear()
        self._active_result_target = None; self._placement_drag = None
        self._record_checkpoint(f"采用生成方案：{result.target}"); self.context.project_changed.emit()
        self._work_mode = "result"; self._sync_work_mode_controls()
        self.status.setText("方案已采用。当前仍是调整生成结果模式；切换到“自由制作”后才可画豆。")

    def _set_tool(self, name: str) -> None:
        if self._work_mode != "free":
            self.status.setText("当前是调整生成结果模式。请先采用方案，再切换到“自由制作”进行绘制。")
            return
        self.tool = name
        self._shape_start = None
        self.canvas.viewport().setCursor(Qt.CursorShape.CrossCursor)
        for button in self.findChildren(QToolButton):
            if button.text() in ("画笔", "橡皮", "填充", "吸管", "直线", "矩形", "框选", "连通换色", "全局换色"):
                button.setChecked(button.text() == name)

    def _cell_clicked(self, x: int, y: int) -> None:
        if self._work_mode == "result" and self._active_result_target not in self.results:
            self.status.setText("调整生成结果模式不会修改当前图纸。请选择候选方案，或切换到“自由制作”。")
            return
        target = self._active_result_target
        if target in self.results:
            offset_x, offset_y = self.result_offsets.get(target, (0, 0))
            self._placement_drag = (x, y, offset_x, offset_y)
            return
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
            self._selection_start = (x, y); self.selection = (x, y, 1, 1)
            self.canvas.item.selection_rect = self.selection; self.canvas.item.update()
            self.status.setText("拖动到框选区域的另一角，松开鼠标完成。")
            return
        if self.tool in {"粘贴", "移动"}:
            self._paste_at(x, y, move=self.tool == "移动")

    def _cell_moved(self, x: int, y: int) -> None:
        if self._work_mode == "result" and self._active_result_target not in self.results:
            return
        target = self._active_result_target
        if target in self.results and self._placement_drag is not None:
            start_x, start_y, offset_x, offset_y = self._placement_drag
            self.result_offsets[target] = (offset_x + x - start_x, offset_y + y - start_y)
            self._sync_position_controls(); self._render_active_result()
            return
        if self.tool == "框选" and self._selection_start is not None:
            start_x, start_y = self._selection_start
            left, right = sorted((start_x, x)); top, bottom = sorted((start_y, y))
            self.selection = (left, top, right - left + 1, bottom - top + 1)
            self.canvas.item.selection_rect = self.selection; self.canvas.item.update()
            return
        if self.tool in {"画笔", "橡皮"}: self._paint_stroke_cell(x, y)

    def _cell_released(self, x: int, y: int) -> None:
        if self._work_mode == "result" and self._active_result_target not in self.results:
            self._stroke = {}; self._placement_drag = None
            return
        if self.tool == "框选" and self._selection_start is not None:
            self._selection_start = None
            if self.selection:
                self.status.setText(f"已框选 {self.selection[2]} × {self.selection[3]} 格，可复制、移动或翻转。")
            return
        if self._placement_drag is not None:
            self._placement_drag = None
            offset_x, offset_y = self.result_offsets.get(self._active_result_target or "", (0, 0))
            self.status.setText(f"候选图案位置：X {offset_x} / Y {offset_y}。采用后只保留与底板重合的部分。")
            return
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
        self._update_source_ratio()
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
            image_type=self.image_type.currentText(), target=target, max_colors=len(self.context.palette.colors),
            inventory_policy="忽略库存", fit_mode=self.fit_mode.currentText(),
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
        if visible:
            result = self.results.get(self._active_result_target or "")
            self._update_reference(result.profile if result else self._profile_from_controls())

    def _reference_settings_changed(self, *args) -> None:  # noqa: ANN002
        self._reference_key = None
        if self._loading_controls: return
        self._invalidate_results("图片处理参数已改变，请重新生成候选方案。")
        if hasattr(self, "reference_button") and self.reference_button.isChecked():
            result = self.results.get(self._active_result_target or "")
            self._update_reference(result.profile if result else self._profile_from_controls())

    def _reference_opacity_changed(self, value: int) -> None:
        self.canvas.item.reference_opacity = value / 100; self.canvas.item.update()

    def _update_reference(self, profile: GenerationProfile) -> None:
        path = self.source_path or self.context.project.source_image
        if not path or not Path(path).is_file():
            self.canvas.set_reference(None); return
        result = self.results.get(self._active_result_target or "")
        if result:
            pattern_width, pattern_height = result.grid.width, result.grid.height
            canvas_width, canvas_height = self._board_dimensions()
            offset_x, offset_y = self.result_offsets.get(result.target, (0, 0))
        else:
            pattern_width, pattern_height = self.context.project.grid.width, self.context.project.grid.height
            canvas_width, canvas_height = pattern_width, pattern_height
            offset_x, offset_y = 0, 0
        key = (path, pattern_width, pattern_height, canvas_width, canvas_height, offset_x, offset_y,
               profile.rotation, profile.mirror_horizontal, profile.crop_rect,
               profile.fit_mode,
               profile.brightness, profile.contrast, profile.saturation, profile.color_temperature,
               profile.remove_background)
        if key == self._reference_key: return
        try:
            image = prepare_reference(path, pattern_width, pattern_height, profile)
            if result and (pattern_width, pattern_height, offset_x, offset_y) != (canvas_width, canvas_height, 0, 0):
                placed = Image.new("RGBA", (canvas_width, canvas_height), (0, 0, 0, 0))
                source_x = max(0, -offset_x); source_y = max(0, -offset_y)
                source_right = min(pattern_width, canvas_width - offset_x)
                source_bottom = min(pattern_height, canvas_height - offset_y)
                if source_x < source_right and source_y < source_bottom:
                    fragment = image.crop((source_x, source_y, source_right, source_bottom))
                    placed.alpha_composite(fragment, (source_x + offset_x, source_y + offset_y))
                image = placed
            self.canvas.set_reference(QImage(ImageQt(image)), self.reference_opacity.value() / 100)
            self.canvas.set_reference_visible(self.reference_button.isChecked()); self._reference_key = key
        except Exception as exc:
            self.status.setText(f"参考图加载失败：{exc}")
