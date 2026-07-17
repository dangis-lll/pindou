from __future__ import annotations

import re

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout,
)

from pindou.core.models import PaletteColor


class PaletteColorDialog(QDialog):
    def __init__(self, brand: str, color: PaletteColor | None = None, parent=None) -> None:  # noqa: ANN001
        super().__init__(parent); self.brand = brand; self.setWindowTitle("编辑颜色" if color else "新增颜色"); self.setMinimumWidth(430)
        root = QVBoxLayout(self); form = QFormLayout(); root.addLayout(form)
        form.addRow("品牌", QLabel(brand))
        self.code = QLineEdit(color.code if color else ""); self.code.setPlaceholderText("例如 A1")
        self.name = QLineEdit(color.name if color else ""); self.name.setPlaceholderText("颜色名称")
        self.hex = QLineEdit(color.display_hex if color else "#FFFFFF"); self.hex.setMaxLength(7)
        swatch_row = QHBoxLayout(); swatch_row.addWidget(self.hex, 1)
        choose = QPushButton("选择颜色"); choose.clicked.connect(self._choose_color); swatch_row.addWidget(choose)
        self.series = QLineEdit(color.series if color else "自定义")
        self.source = QLineEdit(color.source if color else "用户编辑")
        self.version = QLineEdit(color.version if color else "1")
        self.verified = QCheckBox("已用实体色卡核验"); self.verified.setChecked(color.verified if color else False)
        form.addRow("色号", self.code); form.addRow("名称", self.name); form.addRow("显示颜色", swatch_row)
        form.addRow("系列", self.series); form.addRow("来源", self.source); form.addRow("版本", self.version); form.addRow(self.verified)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._accept_validated); buttons.rejected.connect(self.reject); root.addWidget(buttons)

    def _choose_color(self) -> None:
        selected = QColorDialog.getColor(QColor(self.hex.text()), self, "选择显示颜色")
        if selected.isValid(): self.hex.setText(selected.name().upper())

    def _accept_validated(self) -> None:
        code = self.code.text().strip(); value = self.hex.text().strip().upper()
        if not code:
            QMessageBox.warning(self, "无法保存", "色号不能为空。") ; return
        if not re.fullmatch(r"#[0-9A-F]{6}", value):
            QMessageBox.warning(self, "无法保存", "显示颜色必须是 #RRGGBB 格式。") ; return
        self.hex.setText(value); self.accept()

    def palette_color(self) -> PaletteColor:
        return PaletteColor(
            self.brand, self.code.text().strip(), self.name.text().strip() or self.code.text().strip(),
            self.hex.text().strip().upper(), self.series.text().strip() or "自定义",
            self.source.text().strip() or "用户编辑", self.version.text().strip() or "1", self.verified.isChecked(),
        )
