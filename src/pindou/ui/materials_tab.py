from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QFormLayout, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QFileDialog, QInputDialog, QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from pindou.core.inventory_io import load_inventory_csv, save_inventory_csv
from pindou.core.models import BoardSpec, InventoryItem, Palette, PatternGrid
from pindou.palettes import BRANDS, get_palette_sets, palette_diagnostics
from pindou.palettes.editing import add_palette_color, migrate_inventory_color, remove_palette_color, replace_palette_color
from pindou.palettes.io import load_palette, save_palette, validate_palette
from .context import AppContext
from .controls import StyledComboBox as QComboBox
from .palette_color_dialog import PaletteColorDialog


class MaterialsTab(QWidget):
    def __init__(self, context: AppContext) -> None:
        super().__init__()
        self.context = context
        self._loading = False
        root = QHBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(20)

        navigation = QFrame(objectName="rail")
        navigation.setFixedWidth(210)
        nav_layout = QVBoxLayout(navigation)
        eyebrow = QLabel("材料中心", objectName="eyebrow")
        title = QLabel("先让软件知道\n你手里有什么", objectName="sectionTitle")
        nav_layout.addWidget(eyebrow)
        nav_layout.addWidget(title)
        nav_layout.addSpacing(18)
        for text in ("色号与库存", "底板组合", "色板导入"):
            button = QPushButton(text)
            button.setProperty("navigation", True)
            if text == "色号与库存":
                button.setProperty("active", True)
            nav_layout.addWidget(button)
        nav_layout.addStretch()
        nav_layout.addWidget(QLabel("数据保存在本机\n修改后自动写入", objectName="muted"))
        root.addWidget(navigation)

        center = QFrame(objectName="workspace")
        center_layout = QVBoxLayout(center)
        header = QHBoxLayout()
        titles = QVBoxLayout()
        titles.addWidget(QLabel("色号与库存", objectName="pageTitle"))
        titles.addWidget(QLabel("库存会参与省豆与严格库存生成", objectName="muted"))
        header.addLayout(titles)
        header.addStretch()
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索色号或颜色名")
        self.search.setMaximumWidth(260)
        self.search.textChanged.connect(self._filter)
        header.addWidget(self.search)
        center_layout.addLayout(header)
        palette_actions = QHBoxLayout()
        add_color = QPushButton("新增颜色", objectName="secondaryButton"); add_color.clicked.connect(self._add_color); palette_actions.addWidget(add_color)
        edit_color = QPushButton("编辑颜色", objectName="secondaryButton"); edit_color.clicked.connect(self._edit_color); palette_actions.addWidget(edit_color)
        delete_color = QPushButton("删除颜色", objectName="secondaryButton"); delete_color.clicked.connect(self._delete_color); palette_actions.addWidget(delete_color)
        bulk = QPushButton("批量设置库存", objectName="secondaryButton"); bulk.clicked.connect(self._bulk_quantity); palette_actions.addWidget(bulk)
        palette_actions.addStretch(); center_layout.addLayout(palette_actions)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(("色块", "色号", "名称", "现有", "预留", "每包", "备注"))
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        for column in (0, 1, 3, 4, 5):
            self.table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemChanged.connect(self._inventory_edited)
        self.table.itemDoubleClicked.connect(lambda item: self._edit_color())
        center_layout.addWidget(self.table)
        root.addWidget(center, 1)

        details = QFrame(objectName="panel")
        details.setFixedWidth(270)
        form = QFormLayout(details)
        form.setContentsMargins(18, 20, 18, 20)
        form.setSpacing(12)
        form.addRow(QLabel("当前配置", objectName="sectionLabel"))
        profile_row = QHBoxLayout()
        self.inventory_profile = QComboBox(); self.inventory_profile.addItems(self.context.repository.list_inventory_profiles())
        self.inventory_profile.currentTextChanged.connect(self._profile_changed); profile_row.addWidget(self.inventory_profile, 1)
        add_profile = QPushButton("新建"); add_profile.clicked.connect(self._new_profile); profile_row.addWidget(add_profile)
        form.addRow("库存方案", profile_row)
        self.brand = QComboBox()
        self.brand.addItems(BRANDS)
        self.brand.currentTextChanged.connect(self._brand_changed)
        form.addRow("色号系列", self.brand)
        self.palette_set = QComboBox(); self.palette_set.currentTextChanged.connect(self._palette_set_changed)
        form.addRow("颜色套装", self.palette_set)
        self.palette_info = QLabel(objectName="helper"); self.palette_info.setWordWrap(True)
        form.addRow(self.palette_info)
        self.board_preset = QComboBox()
        self.board_preset.addItems(("29 × 29", "32 × 32", "50 × 50", "64 × 64", "自定义"))
        self.board_preset.currentTextChanged.connect(self._board_changed)
        form.addRow("单板规格", self.board_preset)
        self.board_name = QLineEdit(); self.board_name.setPlaceholderText("底板名称"); form.addRow("底板名称", self.board_name)
        self.columns = QSpinBox(); self.columns.setRange(5, 500); self.columns.setValue(29)
        self.rows = QSpinBox(); self.rows.setRange(5, 500); self.rows.setValue(29)
        self.bead_size = QComboBox(); self.bead_size.addItem("5.0 mm 标准豆", 5.0); self.bead_size.addItem("2.6 mm 迷你豆", 2.6)
        self.boards_x = QSpinBox(); self.boards_x.setRange(1, 10); self.boards_x.setValue(1)
        self.boards_y = QSpinBox(); self.boards_y.setRange(1, 10); self.boards_y.setValue(1)
        form.addRow("列数", self.columns); form.addRow("行数", self.rows)
        form.addRow("豆子尺寸", self.bead_size)
        form.addRow("横向拼板", self.boards_x); form.addRow("纵向拼板", self.boards_y)
        apply_button = QPushButton("应用到底板", objectName="primaryButton")
        apply_button.clicked.connect(self._apply_board)
        form.addRow(apply_button)
        form.addRow(QLabel("更改尺寸会建立一张同尺寸空白图纸。", objectName="helper"))
        form.addRow(QLabel("数据交换", objectName="sectionLabel"))
        import_palette = QPushButton("导入色板 JSON / CSV", objectName="secondaryButton")
        export_palette = QPushButton("导出当前色板", objectName="secondaryButton")
        import_inventory = QPushButton("导入库存 CSV", objectName="secondaryButton")
        export_inventory = QPushButton("导出库存 CSV", objectName="secondaryButton")
        import_palette.clicked.connect(self._import_palette); export_palette.clicked.connect(self._export_palette)
        import_inventory.clicked.connect(self._import_inventory); export_inventory.clicked.connect(self._export_inventory)
        form.addRow(import_palette); form.addRow(export_palette)
        form.addRow(import_inventory); form.addRow(export_inventory)
        root.addWidget(details)
        self.reload()

    def reload(self) -> None:
        self._loading = True
        if self.brand.findText(self.context.palette.brand) < 0:
            self.brand.addItem(self.context.palette.brand)
        self.brand.setCurrentText(self.context.palette.brand)
        self._reload_palette_sets()
        self.inventory_profile.blockSignals(True)
        self.inventory_profile.clear(); self.inventory_profile.addItems(self.context.repository.list_inventory_profiles())
        self.inventory_profile.setCurrentText(self.context.inventory.name); self.inventory_profile.blockSignals(False)
        board = self.context.project.board
        self.board_name.setText(board.name); self.columns.setValue(board.columns); self.rows.setValue(board.rows)
        self.boards_x.setValue(board.boards_x); self.boards_y.setValue(board.boards_y)
        bead_index = self.bead_size.findData(board.bead_mm)
        if bead_index >= 0: self.bead_size.setCurrentIndex(bead_index)
        preset = f"{board.columns} × {board.rows}" if board.columns == board.rows and board.columns in (29, 32, 50, 64) else "自定义"
        self.board_preset.setCurrentText(preset)
        errors, warnings = validate_palette(self.context.palette)
        built_in_issues = palette_diagnostics(self.context.palette.brand) if self.context.palette.brand in BRANDS else []
        verified = sum(color.verified for color in self.context.palette.colors)
        note = f"{self.context.palette.set_name}\n{len(self.context.palette.colors)} 色 · {verified} 个已验证"
        if errors or warnings or built_in_issues:
            note += f"\n{len(errors)} 错误 · {len(warnings) + len(built_in_issues)} 提示"
        self.palette_info.setText(note)
        self.table.setRowCount(len(self.context.palette.colors))
        for row, color in enumerate(self.context.palette.colors):
            item = self.context.inventory.items.get(color.id, InventoryItem(color.id))
            swatch = QTableWidgetItem()
            swatch.setBackground(__import__("PySide6.QtGui", fromlist=["QColor"]).QColor(color.display_hex))
            swatch.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            values = (swatch, QTableWidgetItem(color.code), QTableWidgetItem(color.name),
                      QTableWidgetItem(str(item.quantity)), QTableWidgetItem(str(item.reserved)),
                      QTableWidgetItem(str(item.pack_size)), QTableWidgetItem(item.note))
            for column, value in enumerate(values):
                value.setData(Qt.ItemDataRole.UserRole, color.id)
                if column in (1, 2):
                    value.setFlags(value.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(row, column, value)
        self._loading = False

    def _brand_changed(self, brand: str) -> None:
        if not self._loading:
            self.context.set_brand(brand)
            self.reload()

    def _reload_palette_sets(self) -> None:
        self.palette_set.blockSignals(True); self.palette_set.clear()
        if self.context.palette.brand in BRANDS:
            names = [item.name for item in get_palette_sets(self.context.palette.brand)]
            self.palette_set.addItems(names)
            current = self.context.palette.set_name
            exact = next((name for name in names if current == name), names[-1] if names else "")
            self.palette_set.setCurrentText(exact)
        else:
            self.palette_set.addItem(self.context.palette.set_name or "导入色板")
        self.palette_set.blockSignals(False)

    def _palette_set_changed(self, name: str) -> None:
        if name and not self._loading and self.context.palette.brand in BRANDS:
            self.context.set_palette_set(name); self.reload()

    def _profile_changed(self, name: str) -> None:
        if name and not self._loading:
            self.context.set_inventory_profile(name); self.reload()

    def _new_profile(self) -> None:
        name, accepted = QInputDialog.getText(self, "新建库存方案", "方案名称")
        if accepted and name.strip():
            self.context.create_inventory_profile(name.strip()); self.reload()

    def _filter(self, query: str) -> None:
        query = query.strip().lower()
        for row in range(self.table.rowCount()):
            text = f"{self.table.item(row, 1).text()} {self.table.item(row, 2).text()} {self.table.item(row, 6).text()}".lower()
            self.table.setRowHidden(row, query not in text)

    def _inventory_edited(self, changed: QTableWidgetItem) -> None:
        if self._loading or changed.column() not in (3, 4, 5, 6):
            return
        color_id = changed.data(Qt.ItemDataRole.UserRole)
        item = self.context.inventory.items.setdefault(color_id, InventoryItem(color_id))
        if changed.column() == 6:
            item.note = changed.text().strip()
            self.context.repository.save_inventory(self.context.inventory); self.context.materials_changed.emit(); return
        try:
            value = max(0, int(changed.text()))
        except ValueError:
            value = 0
        changed.setText(str(value))
        if changed.column() == 3: item.quantity = value
        elif changed.column() == 4: item.reserved = value
        else: item.pack_size = value
        self.context.repository.save_inventory(self.context.inventory)
        self.context.materials_changed.emit()

    def _bulk_quantity(self) -> None:
        rows = sorted({index.row() for index in self.table.selectionModel().selectedRows()})
        if not rows:
            QMessageBox.information(self, "批量设置库存", "请先在表格中选择一行或多行。")
            return
        value, accepted = QInputDialog.getInt(self, "批量设置库存", f"将 {len(rows)} 个色号的现有库存设为", 0, 0, 10_000_000)
        if not accepted: return
        self._loading = True
        for row in rows:
            color_id = self.table.item(row, 3).data(Qt.ItemDataRole.UserRole)
            self.context.inventory.items.setdefault(color_id, InventoryItem(color_id)).quantity = value
            self.table.item(row, 3).setText(str(value))
        self._loading = False
        self.context.repository.save_inventory(self.context.inventory); self.context.materials_changed.emit()

    def _selected_color_id(self) -> str | None:
        row = self.table.currentRow()
        return self.table.item(row, 1).data(Qt.ItemDataRole.UserRole) if row >= 0 and self.table.item(row, 1) else None

    def _add_color(self) -> None:
        dialog = PaletteColorDialog(self.context.palette.brand, parent=self)
        if not dialog.exec(): return
        try:
            palette = add_palette_color(self.context.palette, dialog.palette_color())
            self.context.set_palette(palette); self.reload()
        except Exception as exc:
            QMessageBox.warning(self, "无法新增颜色", str(exc))

    def _edit_color(self) -> None:
        color_id = self._selected_color_id()
        if not color_id:
            QMessageBox.information(self, "编辑颜色", "请先选择一个色号。") ; return
        old = self.context.palette.by_id().get(color_id)
        if old is None: return
        dialog = PaletteColorDialog(self.context.palette.brand, old, self)
        if not dialog.exec(): return
        try:
            new = dialog.palette_color(); palette = replace_palette_color(self.context.palette, old.id, new)
            migrate_inventory_color(self.context.inventory, old.id, new.id)
            self.context.repository.save_inventory(self.context.inventory)
            self.context.set_palette(palette); self.reload()
        except Exception as exc:
            QMessageBox.warning(self, "无法修改颜色", str(exc))

    def _delete_color(self) -> None:
        color_id = self._selected_color_id()
        if not color_id:
            QMessageBox.information(self, "删除颜色", "请先选择一个色号。") ; return
        color = self.context.palette.by_id().get(color_id)
        if color is None: return
        answer = QMessageBox.question(
            self, "删除颜色", f"确定从当前色板删除 {color.code}？\n图纸中使用的该颜色会自动匹配到最接近的保留颜色。",
        )
        if answer != QMessageBox.StandardButton.Yes: return
        try:
            self.context.set_palette(remove_palette_color(self.context.palette, color_id)); self.reload()
        except Exception as exc:
            QMessageBox.warning(self, "无法删除颜色", str(exc))

    def _board_changed(self, value: str) -> None:
        if value != "自定义":
            size = int(value.split()[0])
            self.columns.setValue(size); self.rows.setValue(size)

    def _apply_board(self) -> None:
        self.context.release_reservation_for_edit()
        board = BoardSpec(
            name=self.board_name.text().strip() or f"{self.columns.value()} × {self.rows.value()} 底板",
            columns=self.columns.value(), rows=self.rows.value(),
            bead_mm=float(self.bead_size.currentData()),
            boards_x=self.boards_x.value(), boards_y=self.boards_y.value(),
        )
        self.context.project.board = board
        self.context.project.grid = PatternGrid.empty(board.grid_width, board.grid_height)
        self.context.project.build.color_order = []
        self.context.project.build.completed_colors.clear(); self.context.project.build.completed_cells.clear()
        self.context.mark_structure_change(f"更改底板：{board.name} · {board.grid_width}×{board.grid_height}")
        self.context.project_changed.emit()

    def _import_palette(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入色板", "", "色板 (*.json *.csv)")
        if not path: return
        try:
            palette = load_palette(path)
            _, warnings = validate_palette(palette)
            self.context.set_palette(palette); self.reload()
            message = f"已导入 {palette.brand}，共 {len(palette.colors)} 色。"
            if warnings: message += f"\n另有 {len(warnings)} 条重复 HEX 提示。"
            QMessageBox.information(self, "色板已导入", message)
        except Exception as exc:
            QMessageBox.critical(self, "色板导入失败", str(exc))

    def _export_palette(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出当前色板", f"{self.context.palette.brand}-palette.json", "JSON (*.json);;CSV (*.csv)")
        if not path: return
        try:
            saved = save_palette(self.context.palette, path)
            QMessageBox.information(self, "导出完成", f"色板已保存到：\n{saved}")
        except Exception as exc:
            QMessageBox.critical(self, "色板导出失败", str(exc))

    def _import_inventory(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入库存", "", "CSV (*.csv)")
        if not path: return
        try:
            changed, warnings = load_inventory_csv(self.context.inventory, self.context.palette, path)
            self.context.repository.save_inventory(self.context.inventory)
            self.context.materials_changed.emit(); self.reload()
            text = f"已更新 {changed} 个库存记录。"
            if warnings: text += f"\n跳过 {len(warnings)} 行；第一条：{warnings[0]}"
            QMessageBox.information(self, "库存已导入", text)
        except Exception as exc:
            QMessageBox.critical(self, "库存导入失败", str(exc))

    def _export_inventory(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出库存", f"{self.context.inventory.name}-{self.context.palette.brand}.csv", "CSV (*.csv)")
        if not path: return
        try:
            saved = save_inventory_csv(self.context.inventory, self.context.palette, path)
            QMessageBox.information(self, "导出完成", f"库存已保存到：\n{saved}")
        except Exception as exc:
            QMessageBox.critical(self, "库存导出失败", str(exc))
