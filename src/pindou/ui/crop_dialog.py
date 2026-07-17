from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QPushButton,
    QSpinBox, QVBoxLayout, QWidget,
)


class CropPreview(QWidget):
    def __init__(self, image_path: str) -> None:
        super().__init__(); self.pixmap = QPixmap(image_path); self.crop = (0.0, 0.0, 1.0, 1.0)
        self.setMinimumSize(620, 420)

    def set_crop(self, crop: tuple[float, float, float, float]) -> None:
        self.crop = crop; self.update()

    def paintEvent(self, event) -> None:  # noqa: ANN001
        painter = QPainter(self); painter.fillRect(self.rect(), QColor("#202522"))
        if self.pixmap.isNull(): return
        target = QRectF(self.rect()).adjusted(18, 18, -18, -18)
        scaled = self.pixmap.size(); scaled.scale(target.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)
        image_rect = QRectF(0, 0, scaled.width(), scaled.height()); image_rect.moveCenter(target.center())
        painter.drawPixmap(image_rect.toRect(), self.pixmap)
        left, top, right, bottom = self.crop
        crop_rect = QRectF(
            image_rect.left() + left * image_rect.width(), image_rect.top() + top * image_rect.height(),
            (right - left) * image_rect.width(), (bottom - top) * image_rect.height(),
        )
        shade = QColor(12, 16, 14, 150)
        painter.fillRect(QRectF(image_rect.left(), image_rect.top(), image_rect.width(), crop_rect.top() - image_rect.top()), shade)
        painter.fillRect(QRectF(image_rect.left(), crop_rect.bottom(), image_rect.width(), image_rect.bottom() - crop_rect.bottom()), shade)
        painter.fillRect(QRectF(image_rect.left(), crop_rect.top(), crop_rect.left() - image_rect.left(), crop_rect.height()), shade)
        painter.fillRect(QRectF(crop_rect.right(), crop_rect.top(), image_rect.right() - crop_rect.right(), crop_rect.height()), shade)
        painter.setPen(QPen(QColor("#66B197"), 2)); painter.drawRect(crop_rect)
        painter.setPen(QPen(QColor(255, 255, 255, 130), 1, Qt.PenStyle.DashLine))
        for ratio in (1 / 3, 2 / 3):
            painter.drawLine(crop_rect.left() + crop_rect.width() * ratio, crop_rect.top(), crop_rect.left() + crop_rect.width() * ratio, crop_rect.bottom())
            painter.drawLine(crop_rect.left(), crop_rect.top() + crop_rect.height() * ratio, crop_rect.right(), crop_rect.top() + crop_rect.height() * ratio)


class CropDialog(QDialog):
    def __init__(self, image_path: str, crop: tuple[float, float, float, float] | None = None, parent=None) -> None:  # noqa: ANN001
        super().__init__(parent); self.setWindowTitle("裁剪图片"); self.resize(860, 560)
        root = QVBoxLayout(self); content = QHBoxLayout(); self.preview = CropPreview(image_path); content.addWidget(self.preview, 1)
        form = QFormLayout(); form.addRow(QLabel("裁剪边距", objectName="sectionLabel"))
        self.spins: dict[str, QSpinBox] = {}
        initial = crop or (0.0, 0.0, 1.0, 1.0)
        values = {"左侧": initial[0] * 100, "顶部": initial[1] * 100, "右侧": (1 - initial[2]) * 100, "底部": (1 - initial[3]) * 100}
        for label, value in values.items():
            spin = QSpinBox(); spin.setRange(0, 90); spin.setSuffix(" %"); spin.setValue(round(value)); spin.valueChanged.connect(self._changed)
            self.spins[label] = spin; form.addRow(label, spin)
        reset = QPushButton("恢复完整图片"); reset.clicked.connect(self._reset); form.addRow(reset)
        form.addRow(QLabel("绿色框内的区域会参与图纸生成。\n裁剪后会按生成页选择的图片适配方式处理。", objectName="helper"))
        content.addLayout(form); root.addLayout(content, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject); root.addWidget(buttons)
        self._changed()

    def _changed(self) -> None:
        left, right = self.spins["左侧"].value(), self.spins["右侧"].value()
        top, bottom = self.spins["顶部"].value(), self.spins["底部"].value()
        if left + right > 95:
            sender = self.sender(); other = self.spins["右侧"] if sender is self.spins["左侧"] else self.spins["左侧"]
            other.blockSignals(True); other.setValue(95 - (left if sender is self.spins["左侧"] else right)); other.blockSignals(False)
        if top + bottom > 95:
            sender = self.sender(); other = self.spins["底部"] if sender is self.spins["顶部"] else self.spins["顶部"]
            other.blockSignals(True); other.setValue(95 - (top if sender is self.spins["顶部"] else bottom)); other.blockSignals(False)
        self.preview.set_crop(self.crop_rect())

    def _reset(self) -> None:
        for spin in self.spins.values(): spin.setValue(0)

    def crop_rect(self) -> tuple[float, float, float, float]:
        return (
            self.spins["左侧"].value() / 100, self.spins["顶部"].value() / 100,
            1 - self.spins["右侧"].value() / 100, 1 - self.spins["底部"].value() / 100,
        )

