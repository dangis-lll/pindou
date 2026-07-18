from __future__ import annotations

from math import gcd
from pathlib import Path

from PIL import Image, ImageOps
from PIL.ImageQt import ImageQt
from PySide6.QtCore import QSize, QThreadPool, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QKeySequence, QPixmap, QShortcut, QUndoCommand, QUndoStack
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


class BatchChangeCommand(QUndoCommand):
    def __init__(self, context: AppContext, changes: list[tuple[int, str | None, str | None]], label: str) -> None:
        super().__init__(label); self.context = context; self.changes = changes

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
        self._active_result_target: str | None = None
        self._selection_move: tuple[int, int, int, int, int, int, list[str | None]] | None = None
        self._selection_move_target: tuple[int, int] | None = None
        self._work_mode = "free"
        self._workers: list[FunctionWorker] = []
        self._shape_start: tuple[int, int] | None = None
        self._stroke: dict[int, tuple[str | None, str | None]] = {}
        self.selection: tuple[int, int, int, int] | None = None
        self._selection_start: tuple[int, int] | None = None
        self.crop_rect: tuple[float, float, float, float] | None = None
        self._project_marker: int | None = None
        self._reference_key: tuple | None = None
        self._history_prefix: list[str] = []
        self._generation_signature: tuple | None = None
        self._generation_stale = False
        self._loading_controls = False
        self._syncing_pattern_ratio = False
        self._loaded_project_settings: tuple | None = None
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

        left.addSpacing(8); left.addWidget(QLabel("图纸尺寸（格）", objectName="fieldLabel"))
        pattern_size_row = QHBoxLayout()
        self.pattern_width = QSpinBox(); self.pattern_width.setRange(1, 500); self.pattern_width.setValue(29)
        self.pattern_height = QSpinBox(); self.pattern_height.setRange(1, 500); self.pattern_height.setValue(29)
        pattern_size_row.addWidget(QLabel("宽", objectName="fieldLabel")); pattern_size_row.addWidget(self.pattern_width, 1)
        pattern_size_row.addWidget(QLabel("高", objectName="fieldLabel")); pattern_size_row.addWidget(self.pattern_height, 1); left.addLayout(pattern_size_row)
        self.pattern_width.valueChanged.connect(self._pattern_width_changed)
        self.pattern_height.valueChanged.connect(self._pattern_height_changed)
        self.bead_size = QComboBox(); self.bead_size.addItem("5.0 mm 标准豆", 5.0); self.bead_size.addItem("2.6 mm 迷你豆", 2.6)
        self.bead_size.currentIndexChanged.connect(self._bead_size_changed); left.addWidget(self.bead_size)
        self.physical_size = QLabel(objectName="helper"); left.addWidget(self.physical_size)
        self.lock_source_ratio = QCheckBox("锁定原图比例"); self.lock_source_ratio.setChecked(True); self.lock_source_ratio.setEnabled(False)
        self.lock_source_ratio.setToolTip("开启后，修改宽或高会自动调整另一项")
        self.lock_source_ratio.toggled.connect(self._ratio_lock_changed); left.addWidget(self.lock_source_ratio)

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
        self.generate_button = QPushButton("生成图纸", objectName="primaryButton")
        self.generate_button.clicked.connect(self._generate_pattern); left.addWidget(self.generate_button)
        self.status = QLabel("选择图片后，按当前设置生成还原图纸。", objectName="helper"); self.status.setWordWrap(True); left.addWidget(self.status)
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
        self.result_mode = QPushButton("预览生成结果", objectName="modeButton"); self.result_mode.setCheckable(True)
        self.free_mode.setToolTip("浏览或编辑当前图纸"); self.result_mode.setToolTip("预览内存中的生成结果，不修改当前图纸")
        self.mode_group.addButton(self.free_mode); self.mode_group.addButton(self.result_mode)
        self.free_mode.clicked.connect(lambda: self._set_work_mode("free"))
        self.result_mode.clicked.connect(lambda: self._set_work_mode("result"))
        mode_bar.addWidget(self.free_mode); mode_bar.addWidget(self.result_mode); mode_bar.addStretch(); canvas_layout.addLayout(mode_bar)
        self.mode_hint = QLabel("可使用画笔直接编辑当前图纸", objectName="helper"); self.mode_hint.setWordWrap(True)
        self.mode_hint.setContentsMargins(14, 0, 14, 4); canvas_layout.addWidget(self.mode_hint)
        self.tool_shelf = QFrame(objectName="toolShelf"); toolbar = FlowLayout(self.tool_shelf, margin=8, spacing=6)
        self.edit_controls: list[QWidget] = []
        self.tool_descriptions = {
            "拖动画布": "按住鼠标左键拖动浏览放大后的画板",
            "画笔": "按住并拖动绘制当前颜色", "橡皮": "按住并拖动清除格子", "填充": "填充相连的同色区域",
            "吸管": "点击格子拾取颜色，随后自动切回画笔", "直线": "按住拖动实时预览，松开绘制直线", "矩形": "按住拖动实时预览，松开绘制矩形边框",
            "框选": "拖动空白处选择区域；拖住已有选区可直接移动", "全局换色": "替换图纸中全部相同颜色",
        }
        self.tool_buttons: dict[str, QToolButton] = {}
        for name in ("拖动画布", "画笔", "橡皮", "填充", "吸管", "直线", "矩形", "框选", "全局换色"):
            button = QToolButton(); button.setText("选择区域" if name == "框选" else name); button.setCheckable(True); button.setChecked(name == "画笔")
            button.setProperty("editorTool", True)
            button.setToolTip(self.tool_descriptions[name]); self.tool_buttons[name] = button
            button.clicked.connect(lambda checked=False, n=name: self._set_tool(n))
            toolbar.addWidget(button); self.edit_controls.append(button)
        selection_actions = (
            ("水平翻转", self._flip_selection, "水平翻转当前框选区域"),
            ("删除选区", self._delete_selection, "清空选区中的豆（Delete）"),
        )
        for name, callback, tip in selection_actions:
            button = QToolButton(); button.setText(name); button.clicked.connect(callback); button.setToolTip(tip); toolbar.addWidget(button); self.edit_controls.append(button)
            setattr(self, {"水平翻转": "flip_button", "删除选区": "delete_selection_button"}[name], button)
        self.undo_button = QToolButton(); self.undo_button.setText("撤销"); self.undo_button.setToolTip("撤销上一次图纸编辑"); self.undo_button.clicked.connect(self.undo_stack.undo); toolbar.addWidget(self.undo_button); self.edit_controls.append(self.undo_button)
        self.redo_button = QToolButton(); self.redo_button.setText("重做"); self.redo_button.setToolTip("恢复刚撤销的图纸编辑"); self.redo_button.clicked.connect(self.undo_stack.redo); toolbar.addWidget(self.redo_button); self.edit_controls.append(self.redo_button)
        self.undo_stack.canUndoChanged.connect(self._sync_edit_action_states); self.undo_stack.canRedoChanged.connect(self._sync_edit_action_states)
        fit = QToolButton(); fit.setText("适应窗口"); fit.setToolTip("缩放图纸以完整显示在画布中"); fit.clicked.connect(self._fit); toolbar.addWidget(fit)
        self.codes_button = QToolButton(); self.codes_button.setText("格内色号"); self.codes_button.setToolTip("在有豆的格子中显示该颜色的色号")
        self.codes_button.setCheckable(True); self.codes_button.toggled.connect(self._show_codes); toolbar.addWidget(self.codes_button)
        view_toggles = (("网格线", "set_grid_visible", "显示或隐藏单格网格"), ("图纸边界", "set_board_boundaries_visible", "显示或隐藏图纸外框"), ("坐标轴", "set_position_guides_visible", "显示或隐藏十格线与 X/Y 坐标"))
        for label, method, tip in view_toggles:
            button = QToolButton(); button.setText(label); button.setCheckable(True); button.setChecked(True)
            button.setToolTip(tip)
            button.toggled.connect(lambda checked, name=method: getattr(self.canvas, name)(checked)); toolbar.addWidget(button)
        self.reference_button = QToolButton(); self.reference_button.setText("叠加参考图"); self.reference_button.setToolTip("在图纸上叠加导入的原图，便于对照修改"); self.reference_button.setCheckable(True)
        self.reference_button.toggled.connect(self._toggle_reference); toolbar.addWidget(self.reference_button)
        self.opacity_controls = QWidget(objectName="opacityControls")
        opacity_layout = QHBoxLayout(self.opacity_controls); opacity_layout.setContentsMargins(0, 0, 0, 0); opacity_layout.setSpacing(7)
        opacity_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        opacity_layout.addWidget(QLabel("参考图透明度", objectName="helper"))
        self.reference_opacity = QSlider(Qt.Orientation.Horizontal); self.reference_opacity.setRange(5, 90); self.reference_opacity.setValue(35)
        self.reference_opacity.setFixedSize(110, 28)
        self.reference_opacity.setToolTip("参考图透明度"); self.reference_opacity.setEnabled(False)
        self.reference_opacity.valueChanged.connect(self._reference_opacity_changed); opacity_layout.addWidget(self.reference_opacity)
        self.reference_opacity_label = QLabel("35%", objectName="helper"); self.reference_opacity_label.setFixedWidth(32); opacity_layout.addWidget(self.reference_opacity_label)
        self.opacity_controls.setFixedHeight(max(38, self.reference_button.sizeHint().height())); toolbar.addWidget(self.opacity_controls)
        canvas_layout.addWidget(self.tool_shelf)
        self.tool_help = QLabel("当前工具：画笔 · 按住并拖动绘制当前颜色", objectName="toolHelp"); self.tool_help.setWordWrap(True)
        canvas_layout.addWidget(self.tool_help)
        self.canvas = PatternView(); self.canvas.cell_clicked.connect(self._cell_clicked); canvas_layout.addWidget(self.canvas, 1)
        self.canvas.set_editing(True); self.canvas.cell_moved.connect(self._cell_moved); self.canvas.cell_released.connect(self._cell_released)
        self.canvas.outside_clicked.connect(self._clear_selection)
        for key, callback in (
            (QKeySequence(Qt.Key.Key_Delete), self._delete_selection),
            (QKeySequence(Qt.Key.Key_Escape), self._clear_selection),
        ):
            shortcut = QShortcut(key, self.canvas, activated=callback)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        root.addWidget(canvas_frame, 1)

        inspector = QFrame(objectName="panel"); inspector.setFixedWidth(285)
        right = QVBoxLayout(inspector); right.setContentsMargins(16, 18, 16, 18)
        right.addWidget(QLabel("生成结果", objectName="sectionLabel"))
        self.result_list = QListWidget(); self.result_list.setMaximumHeight(210); self.result_list.setIconSize(QSize(58, 58)); self.result_list.setSpacing(3)
        self.result_list.itemClicked.connect(self._preview_result); right.addWidget(self.result_list)
        result_actions = QHBoxLayout()
        self.use_result = QPushButton("采用生成结果", objectName="secondaryButton"); self.use_result.clicked.connect(self._adopt_result)
        self.show_project = QPushButton("当前图纸", objectName="secondaryButton"); self.show_project.clicked.connect(self._show_current_project)
        result_actions.addWidget(self.use_result); result_actions.addWidget(self.show_project); right.addLayout(result_actions)
        self.placement_hint = QLabel("选择结果后可在画布中预览", objectName="helper"); right.addWidget(self.placement_hint)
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
        self.selection = None; self._selection_start = None
        if hasattr(self, "canvas"):
            self.canvas.item.selection_rect = None; self.canvas.set_preview_cells([]); self.canvas.item.update()
        self._sync_edit_action_states()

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
        self.selection = None; self._selection_start = None
        self.canvas.item.selection_rect = None; self.canvas.item.update()
        self._sync_edit_action_states()
        if label == "色板已切换":
            self.results.clear(); self.result_list.clear()
            self._active_result_target = None
            self.status.setText("色彩系统已切换，当前图纸已匹配到新色号；请重新生成图纸。")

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
                self.results.clear(); self.result_list.clear()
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
            self.crop_button.setEnabled(bool(self.source_path))
            if not self.source_path and self.reference_button.isChecked():
                self.reference_button.setChecked(False)
            self.reference_opacity.setEnabled(bool(self.source_path) and self.reference_button.isChecked())
            self.lock_source_ratio.setEnabled(bool(self.source_path))
            self._reference_key = None
        board = self.context.project.board
        project_settings = (
            id(self.context.project), self.context.project.grid.width,
            self.context.project.grid.height, board.bead_mm,
        )
        if project_settings != self._loaded_project_settings:
            self._loaded_project_settings = project_settings
            self.pattern_width.setValue(self.context.project.grid.width)
            self.pattern_height.setValue(self.context.project.grid.height)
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
            self.reference_button.setEnabled(True); self.lock_source_ratio.setEnabled(True)
            self.lock_source_ratio.setChecked(True)
            self._reference_key = None; self._update_source_ratio(); self._sync_pattern_from_width()
            self._invalidate_results("已选择新图片，并按原图比例调整图案尺寸；可直接生成图纸。")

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

    def _draft_board(self) -> BoardSpec:
        width, height = self._target_dimensions()
        bead_mm = float(self.bead_size.currentData() or self.context.project.board.bead_mm)
        return BoardSpec(f"{width} × {height} 格图纸", width, height, bead_mm, 1, 1)

    def _bead_size_changed(self, *args) -> None:  # noqa: ANN002
        self._update_physical_size()
        if not self._loading_controls:
            self.status.setText("豆子尺寸已更新，成品尺寸估算已同步。")

    def _pattern_settings_changed(self, *args) -> None:  # noqa: ANN002
        self._reference_key = None; self._update_physical_size()
        if self._loading_controls: return
        self._invalidate_results("图纸尺寸已改变，已有结果仍可点击查看；重新生成后会替换它。")
        if self.reference_button.isChecked() and self._active_result_target is None:
            self._update_reference(self._profile_from_controls())

    def _pattern_width_changed(self, value: int) -> None:
        if self._syncing_pattern_ratio or self._loading_controls: return
        if self.lock_source_ratio.isChecked(): self._sync_locked_pattern_size("width", value)
        self._pattern_settings_changed()

    def _pattern_height_changed(self, value: int) -> None:
        if self._syncing_pattern_ratio or self._loading_controls: return
        if self.lock_source_ratio.isChecked(): self._sync_locked_pattern_size("height", value)
        self._pattern_settings_changed()

    def _ratio_lock_changed(self, checked: bool) -> None:
        if self._loading_controls: return
        if checked and self._sync_pattern_from_width():
            self._pattern_settings_changed()
            self.status.setText("已锁定原图比例；修改宽或高会自动调整另一项。")
        elif not checked:
            self.status.setText("已解锁图案比例，宽度和高度可以独立修改。")

    def _update_physical_size(self) -> None:
        width, height = self._target_dimensions(); bead_mm = float(self.bead_size.currentData() or 5.0)
        self.physical_size.setText(f"成品约 {width * bead_mm / 10:.1f} × {height * bead_mm / 10:.1f} cm")

    def _source_dimensions(self) -> tuple[int, int] | None:
        if not self.source_path or not Path(self.source_path).is_file(): return None
        try:
            with Image.open(self.source_path) as source:
                width, height = ImageOps.exif_transpose(source).size
            if self.crop_rect:
                left, top, right, bottom = self.crop_rect
                width = max(1, round(width * (right - left)))
                height = max(1, round(height * (bottom - top)))
            return (height, width) if self.rotation % 180 else (width, height)
        except Exception:
            return None

    def _update_source_ratio(self) -> None:
        dimensions = self._source_dimensions()
        if not dimensions:
            self.source_ratio.setText("导入图片后显示原图比例"); return
        width, height = dimensions
        divisor = gcd(width, height)
        self.source_ratio.setText(f"当前图像 {width} × {height}，比例 {width // divisor}:{height // divisor}")

    def _sync_pattern_from_width(self) -> bool:
        return self._sync_locked_pattern_size("width", self.pattern_width.value())

    def _sync_locked_pattern_size(self, changed: str, value: int) -> bool:
        dimensions = self._source_dimensions()
        if not dimensions: return False
        source_width, source_height = dimensions
        if changed == "width":
            width = value; height = round(width * source_height / source_width)
            height = max(self.pattern_height.minimum(), min(self.pattern_height.maximum(), height))
            if height in (self.pattern_height.minimum(), self.pattern_height.maximum()):
                width = round(height * source_width / source_height)
                width = max(self.pattern_width.minimum(), min(self.pattern_width.maximum(), width))
        else:
            height = value; width = round(height * source_width / source_height)
            width = max(self.pattern_width.minimum(), min(self.pattern_width.maximum(), width))
            if width in (self.pattern_width.minimum(), self.pattern_width.maximum()):
                height = round(width * source_height / source_width)
                height = max(self.pattern_height.minimum(), min(self.pattern_height.maximum(), height))
        self._syncing_pattern_ratio = True
        try:
            self.pattern_width.setValue(width); self.pattern_height.setValue(height)
        finally:
            self._syncing_pattern_ratio = False
        return True

    def _invalidate_results(self, message: str) -> None:
        self.status.setText(message)

    def _import_pattern(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入已有图纸", "", "图纸 (*.json *.csv)")
        if not path: return
        try:
            grid = load_grid(path, self.context.palette)
            self.context.project.grid = grid
            self.context.project.board.columns = grid.width; self.context.project.board.rows = grid.height
            self.context.project.board.boards_x = 1; self.context.project.board.boards_y = 1
            self.context.project.build.color_order = list(grid.counts())
            self._record_checkpoint("导入已有图纸"); self.context.project_changed.emit()
            self.status.setText(f"已导入 {grid.width} × {grid.height} 图纸。")
        except Exception as exc:
            QMessageBox.critical(self, "图纸导入失败", str(exc))

    def _generate_pattern(self) -> None:
        if not self.source_path:
            QMessageBox.information(self, "需要图片", "请先选择一张 JPG、PNG 或 WebP 图片。")
            return
        self.results.clear(); self.result_list.clear()
        self._active_result_target = None; self.generate_button.setEnabled(False)
        self._work_mode = "result"; self._sync_work_mode_controls()
        self._generation_signature = self._current_generation_signature(); self._generation_stale = False
        self.status.setText("正在后台生成还原图纸…")
        width, height = self._target_dimensions()
        profile = self._profile_from_controls()
        worker = FunctionWorker(generate_pattern, self.source_path, width, height, self.context.palette, profile)
        worker.signals.result.connect(self._result_ready)
        worker.signals.error.connect(self._generation_error)
        worker.signals.finished.connect(self._worker_done)
        self._workers.append(worker); self.thread_pool.start(worker)

    def _result_ready(self, result: GenerationResult) -> None:
        if self._generation_signature != self._current_generation_signature() or (
            result.grid.width, result.grid.height
        ) != self._target_dimensions():
            self._generation_stale = True; self.status.setText("生成期间图纸尺寸或色彩系统已改变，本批结果已丢弃。") ; return
        self.results[result.target] = result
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
                self.status.setText("设置已改变，请按新设置重新生成图纸。")
            else:
                self.status.setText("还原图纸已生成，可预览后采用。" if self.results else "图纸生成失败，请检查提示。")

    def _current_generation_signature(self) -> tuple:
        return (
            id(self.context.project), self.source_path, *self._target_dimensions(),
            tuple(color.id for color in self.context.palette.colors), repr(self._profile_from_controls()),
        )

    def _preview_result(self, item: QListWidgetItem) -> None:
        target = item.data(Qt.ItemDataRole.UserRole)
        result = self.results.get(target)
        if result: self._show_result(result)

    def _show_result(self, result: GenerationResult) -> None:
        self._work_mode = "result"
        self._active_result_target = result.target
        self._sync_work_mode_controls()
        self._render_active_result()
        self.status.setText("正在预览生成结果。左键拖动画布可浏览，采用前不会修改当前图纸。")

    def _render_active_result(self) -> None:
        target = self._active_result_target
        if target not in self.results: return
        result = self.results[target]
        board = BoardSpec(f"{result.grid.width} × {result.grid.height} 格图纸", result.grid.width, result.grid.height,
                          float(self.bead_size.currentData() or 5.0), 1, 1)
        self.canvas.set_content(result.grid, self.context.palette, board)
        self.placement_hint.setText(f"图纸 {result.grid.width} × {result.grid.height} 格")
        self._reference_key = None
        if self.reference_button.isChecked(): self._update_reference(result.profile)

    def _show_current_project(self) -> None:
        self._set_work_mode("free")
        self.status.setText("已返回当前图纸。内存中的生成结果仍可从列表再次打开。")

    def _set_work_mode(self, mode: str) -> None:
        self._work_mode = mode
        self._selection_move = None; self._selection_move_target = None
        self.canvas.set_preview_cells([])
        if self.selection:
            self._clear_selection(announce=False)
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
                self._render_active_result()
                self.status.setText("预览生成结果模式：左键拖动画布可浏览，采用前不会修改当前图纸。")
            else:
                self._active_result_target = None
                self.canvas.set_content(self.context.project.grid, self.context.palette, self.context.project.board)
                self.status.setText("当前没有生成结果：可用鼠标左键拖动画布浏览，或先生成图纸。")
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
        self.use_result.setEnabled(active_result)
        self.mode_hint.setText(
            ("左键拖动画布浏览；切换画笔等工具后可编辑" if self.tool == "拖动画布" else "可使用画笔等工具直接编辑当前图纸")
            if free else ("左键拖动画布浏览生成结果，采用前不改当前图纸" if active_result else "左键拖动画布浏览放大的图纸")
        )
        if hasattr(self, "canvas"):
            editing = free and self.tool != "拖动画布"
            self.canvas.set_editing(editing)
            cursor = Qt.CursorShape.CrossCursor if free and self.tool != "拖动画布" else Qt.CursorShape.OpenHandCursor
            self.canvas.viewport().setCursor(cursor)
        self._sync_edit_action_states()

    def _sync_edit_action_states(self, *args) -> None:  # noqa: ANN002
        if not hasattr(self, "flip_button"): return
        free = self._work_mode == "free"
        has_selection = self.selection is not None
        self.flip_button.setEnabled(free and has_selection)
        self.delete_selection_button.setEnabled(free and has_selection)
        self.undo_button.setEnabled(free and self.undo_stack.canUndo())
        self.redo_button.setEnabled(free and self.undo_stack.canRedo())

    def _adopt_result(self) -> None:
        item = self.result_list.currentItem()
        if not item: return
        target = item.data(Qt.ItemDataRole.UserRole); result = self.results[target]
        self.context.project.board = BoardSpec(
            f"{result.grid.width} × {result.grid.height} 格图纸", result.grid.width, result.grid.height,
            float(self.bead_size.currentData() or 5.0), 1, 1,
        )
        self.context.project.grid = result.grid.copy()
        self.context.project.profile = result.profile
        self.context.project.source_image = self.source_path
        self.context.project.build.color_order = list(self.context.project.grid.counts())
        self.context.project.build.completed_colors.clear(); self.context.project.build.completed_cells.clear()
        self._active_result_target = None
        self._record_checkpoint("采用生成图纸"); self.context.project_changed.emit()
        self._work_mode = "result"; self._sync_work_mode_controls()
        self.status.setText("方案已采用。现在可用鼠标左键拖动画布浏览；切换到“自由制作”后可继续编辑。")

    def _set_tool(self, name: str) -> None:
        if self._work_mode != "free":
            self.status.setText("当前是预览生成结果模式。请先采用结果，再切换到“自由制作”进行绘制。")
            return
        if name != "框选" and self.selection:
            self._clear_selection(announce=False)
        self.tool = name
        self._shape_start = None; self._selection_start = None; self._selection_move = None; self._selection_move_target = None
        self.canvas.set_preview_cells([]); self.canvas.clear_move_preview()
        panning = name == "拖动画布"
        self.canvas.set_editing(not panning)
        self.canvas.viewport().setCursor(Qt.CursorShape.OpenHandCursor if panning else Qt.CursorShape.CrossCursor)
        for tool_name, button in self.tool_buttons.items(): button.setChecked(tool_name == name)
        description = self.tool_descriptions.get(name, "在画布中完成当前操作")
        display_name = "选择区域" if name == "框选" else name
        self.tool_help.setText(f"当前工具：{display_name} · {description}")
        self.status.setText(description)

    def _cell_clicked(self, x: int, y: int) -> None:
        if self._work_mode == "result":
            self.status.setText("预览生成结果模式不会修改图纸；左键拖动用于浏览画布。")
            return
        if self.tool == "吸管":
            value = self.context.project.grid.get(x, y)
            if value:
                self.selected_color = value; self._reload_palette(); self._set_tool("画笔")
                self.status.setText("已拾取该格颜色，并切回画笔。")
            else:
                self.status.setText("该格为空，请点击有颜色的格子。")
            return
        if self.tool in {"画笔", "橡皮"}:
            self._stroke = {}; self._paint_stroke_cell(x, y); return
        if self.tool == "填充":
            self._replace_connected(x, y); return
        if self.tool == "全局换色":
            self._replace_global(x, y); return
        if self.tool in {"直线", "矩形"}:
            self._shape_start = (x, y); self.canvas.set_preview_cells([(x, y)])
            self.status.setText(f"正在绘制{self.tool}：拖动确定大小，松开完成。")
            return
        if self.tool == "框选":
            if self.selection:
                x0, y0, width, height = self.selection
                if x0 <= x < x0 + width and y0 <= y < y0 + height:
                    grid = self.context.project.grid
                    cells = [grid.get(x0 + dx, y0 + dy) for dy in range(height) for dx in range(width)]
                    self._selection_move = (x, y, x0, y0, width, height, cells)
                    self._selection_move_target = (x0, y0)
                    self.canvas.set_move_preview((x0, y0, width, height), (x0, y0), cells)
                    self.canvas.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
                    self.status.setText("正在移动选区，拖到目标位置后松开。")
                    return
            self._selection_start = (x, y); self.selection = (x, y, 1, 1)
            self.canvas.item.selection_rect = self.selection; self.canvas.item.update()
            self.status.setText("拖动到选择区域的另一角，松开鼠标完成。")
            return
    def _cell_moved(self, x: int, y: int) -> None:
        if self._work_mode == "result": return
        if self.tool == "框选" and self._selection_move is not None:
            press_x, press_y, origin_x, origin_y, width, height, _ = self._selection_move
            grid = self.context.project.grid
            target_x = max(0, min(grid.width - width, origin_x + x - press_x))
            target_y = max(0, min(grid.height - height, origin_y + y - press_y))
            self._selection_move_target = (target_x, target_y)
            self.canvas.set_move_preview((origin_x, origin_y, width, height), (target_x, target_y), self._selection_move[-1])
            self.canvas.item.selection_rect = (target_x, target_y, width, height); self.canvas.item.update()
            self.status.setText(f"移动预览：X {target_x} / Y {target_y}，松开完成。")
            return
        if self.tool == "框选" and self._selection_start is not None:
            start_x, start_y = self._selection_start
            left, right = sorted((start_x, x)); top, bottom = sorted((start_y, y))
            self.selection = (left, top, right - left + 1, bottom - top + 1)
            self.canvas.item.selection_rect = self.selection; self.canvas.item.update()
            self.status.setText(f"正在选择 {self.selection[2]} × {self.selection[3]} 格，松开完成。")
            return
        if self.tool in {"直线", "矩形"} and self._shape_start is not None:
            points = self._shape_points(self._shape_start, (x, y), self.tool)
            self.canvas.set_preview_cells(points)
            self.status.setText(f"正在绘制{self.tool}，预览 {len(points)} 格，松开完成。")
            return
        if self.tool in {"画笔", "橡皮"}: self._paint_stroke_cell(x, y)

    def _cell_released(self, x: int, y: int) -> None:
        if self._work_mode == "result":
            self._stroke = {}
            return
        if self.tool in {"直线", "矩形"} and self._shape_start is not None:
            start = self._shape_start; self._shape_start = None; self.canvas.set_preview_cells([])
            self._draw_shape(start, (x, y), self.tool); return
        if self.tool == "框选" and self._selection_move is not None:
            _, _, origin_x, origin_y, width, height, cells = self._selection_move
            target = self._selection_move_target or (origin_x, origin_y)
            self._selection_move = None; self._selection_move_target = None
            self.canvas.clear_move_preview()
            self.canvas.viewport().setCursor(Qt.CursorShape.CrossCursor)
            self._move_selection(origin_x, origin_y, width, height, cells, *target)
            return
        if self.tool == "框选" and self._selection_start is not None:
            self._selection_start = None
            if self.selection:
                self.status.setText(f"已选择 {self.selection[2]} × {self.selection[3]} 格；可直接拖动、翻转或删除。")
            self._sync_edit_action_states()
            return
        if self._stroke:
            changes = [(index, before, after) for index, (before, after) in self._stroke.items()]
            self._stroke = {}; self.undo_stack.push(BatchChangeCommand(self.context, changes, "笔画"))
            self.status.setText(f"笔画完成，修改 {len(changes)} 格。")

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
        if changes:
            self.undo_stack.push(BatchChangeCommand(self.context, changes, "填充"))
            self.status.setText(f"填充完成，修改 {len(changes)} 格。")
        else: self.status.setText("点击区域已经是当前颜色，没有修改。")

    def _replace_global(self, x: int, y: int) -> None:
        grid = self.context.project.grid; source = grid.get(x, y); after = self.selected_color
        changes = [(index, value, after) for index, value in enumerate(grid.cells) if value == source and value != after]
        if changes:
            self.undo_stack.push(BatchChangeCommand(self.context, changes, "全局换色"))
            self.status.setText(f"全局换色完成，修改 {len(changes)} 格。")
        else: self.status.setText("图纸中没有需要替换的格子。")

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

    def _shape_points(self, start: tuple[int, int], end: tuple[int, int], shape: str) -> list[tuple[int, int]]:
        if shape == "直线": return self._line_points(start, end)
        x0, x1 = sorted((start[0], end[0])); y0, y1 = sorted((start[1], end[1]))
        return list(dict.fromkeys(
            [(x, y0) for x in range(x0, x1 + 1)] + [(x, y1) for x in range(x0, x1 + 1)]
            + [(x0, y) for y in range(y0, y1 + 1)] + [(x1, y) for y in range(y0, y1 + 1)]
        ))

    def _draw_shape(self, start: tuple[int, int], end: tuple[int, int], shape: str) -> None:
        points = self._shape_points(start, end, shape)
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

    def _clear_selection(self, *, announce: bool = True) -> None:
        self.selection = None; self._selection_start = None; self._selection_move = None; self._selection_move_target = None
        self.canvas.item.selection_rect = None; self.canvas.clear_move_preview(); self.canvas.item.update()
        self.canvas.viewport().setCursor(Qt.CursorShape.CrossCursor)
        self._sync_edit_action_states()
        if announce:
            self.status.setText("已取消选择，可重新拖动选择区域。")

    def _move_selection(
        self, source_x: int, source_y: int, width: int, height: int,
        cells: list[str | None], target_x: int, target_y: int,
    ) -> None:
        grid = self.context.project.grid; final: dict[int, str | None] = {}
        for dy in range(height):
            for dx in range(width):
                final[grid.index(source_x + dx, source_y + dy)] = None
        for dy in range(height):
            for dx in range(width):
                final[grid.index(target_x + dx, target_y + dy)] = cells[dy * width + dx]
        changes = [(index, grid.cells[index], value) for index, value in final.items() if grid.cells[index] != value]
        if changes:
            self.undo_stack.push(BatchChangeCommand(self.context, changes, "移动选区"))
        self.selection = (target_x, target_y, width, height)
        self.canvas.item.selection_rect = self.selection; self.canvas.item.update()
        self.status.setText(
            f"选区已移动到 X {target_x} / Y {target_y}。可继续拖动。"
            if changes else "选区位置未改变。"
        )
        self._sync_edit_action_states()

    def _delete_selection(self) -> None:
        if not self.selection:
            self.status.setText("请先拖动选择需要删除的区域。")
            return
        x0, y0, width, height = self.selection; grid = self.context.project.grid
        changes = []
        for dy in range(height):
            for dx in range(width):
                index = grid.index(x0 + dx, y0 + dy)
                if grid.cells[index] is not None:
                    changes.append((index, grid.cells[index], None))
        if changes:
            self.undo_stack.push(BatchChangeCommand(self.context, changes, "删除选区"))
            self.status.setText(f"已清空选区中的 {len(changes)} 颗豆，可按 Ctrl+Z 撤销。")
        else:
            self.status.setText("选区内没有豆，无需删除。")

    def _flip_selection(self) -> None:
        if not self.selection:
            self.status.setText("请先选择需要翻转的区域。")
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
    def _show_codes(self, checked: bool) -> None:
        self.canvas.item.show_codes = checked; self.canvas.item.update()
        if checked:
            self.canvas.ensure_minimum_cell_pixels()
        self.status.setText("已在有豆的格子中显示色号。" if checked else "已隐藏格内色号。")

    def _rotate_source(self) -> None:
        self.rotation = (self.rotation + 90) % 360
        self._update_source_ratio()
        if self.lock_source_ratio.isChecked(): self._sync_pattern_from_width()
        self._reference_settings_changed()
        suffix = "，图案尺寸已按旋转后的比例联动" if self.lock_source_ratio.isChecked() else ""
        self.status.setText(f"图片将旋转 {self.rotation}° 后生成{suffix}。")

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
                message = f"已裁剪：保留宽度 {(right-left)*100:.0f}%、高度 {(bottom-top)*100:.0f}%"
            else:
                message = "已恢复完整图片"
            self._update_source_ratio()
            if self.lock_source_ratio.isChecked(): self._sync_pattern_from_width()
            self._reference_settings_changed()
            suffix = "，图案尺寸已按新比例联动" if self.lock_source_ratio.isChecked() else ""
            self.status.setText(f"{message}{suffix}。")

    def _profile_from_controls(self) -> GenerationProfile:
        return GenerationProfile(
            image_type=self.image_type.currentText(), fit_mode=self.fit_mode.currentText(),
            dither_strength=self.dither.value() / 100,
            brightness=self.adjustments["brightness"].value() / 100,
            contrast=self.adjustments["contrast"].value() / 100,
            saturation=self.adjustments["saturation"].value() / 100,
            color_temperature=self.temperature.value() / 100,
            rotation=self.rotation, mirror_horizontal=self.mirror.isChecked(),
            remove_background=self.remove_background.isChecked(), crop_rect=self.crop_rect,
        )

    def _toggle_reference(self, visible: bool) -> None:
        path = self.source_path or self.context.project.source_image
        if visible and (not path or not Path(path).is_file()):
            self.reference_button.blockSignals(True); self.reference_button.setChecked(False); self.reference_button.blockSignals(False)
            self.reference_opacity.setEnabled(False)
            self.status.setText("请先选择图片，再叠加参考图。")
            return
        self.canvas.set_reference_visible(visible)
        self.reference_opacity.setEnabled(visible)
        if visible:
            result = self.results.get(self._active_result_target or "")
            self._update_reference(result.profile if result else self._profile_from_controls())
            self.status.setText("已叠加参考图；拖动透明度可调整原图与豆图的对照强弱。")
        else:
            self.status.setText("已隐藏参考图。")

    def _reference_settings_changed(self, *args) -> None:  # noqa: ANN002
        self._reference_key = None
        if self._loading_controls: return
        self._invalidate_results("图片处理参数已改变，请重新生成图纸。")
        if hasattr(self, "reference_button") and self.reference_button.isChecked():
            result = self.results.get(self._active_result_target or "")
            self._update_reference(result.profile if result else self._profile_from_controls())

    def _reference_opacity_changed(self, value: int) -> None:
        self.reference_opacity_label.setText(f"{value}%")
        self.canvas.item.reference_opacity = value / 100; self.canvas.item.update()
        if self.reference_button.isChecked():
            self.status.setText(f"参考图透明度：{value}%")

    def _update_reference(self, profile: GenerationProfile) -> None:
        path = self.source_path or self.context.project.source_image
        if not path or not Path(path).is_file():
            self.canvas.set_reference(None); return
        result = self.results.get(self._active_result_target or "")
        if result:
            pattern_width, pattern_height = result.grid.width, result.grid.height
        else:
            pattern_width, pattern_height = self.context.project.grid.width, self.context.project.grid.height
        key = (path, pattern_width, pattern_height,
               profile.rotation, profile.mirror_horizontal, profile.crop_rect,
               profile.fit_mode,
               profile.brightness, profile.contrast, profile.saturation, profile.color_temperature,
               profile.remove_background)
        if key == self._reference_key: return
        try:
            image = prepare_reference(path, pattern_width, pattern_height, profile)
            self.canvas.set_reference(QImage(ImageQt(image)), self.reference_opacity.value() / 100)
            self.canvas.set_reference_visible(self.reference_button.isChecked()); self._reference_key = key
        except Exception as exc:
            self.status.setText(f"参考图加载失败：{exc}")
