from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from pindou.core.models import Palette, PatternGrid


class MiniMapWidget(QWidget):
    navigate = Signal(QPointF)

    def __init__(self, parent=None) -> None:  # noqa: ANN001
        super().__init__(parent); self.grid = PatternGrid.empty(1, 1); self.palette = Palette("", [])
        self.visible_rect = QRectF(); self.setFixedHeight(150); self.setMinimumWidth(180)

    def set_content(self, grid: PatternGrid, palette: Palette) -> None:
        self.grid, self.palette = grid, palette; self.update()

    def set_visible_rect(self, rect: QRectF) -> None:
        self.visible_rect = rect; self.update()

    def _map_rect(self) -> QRectF:
        area = QRectF(self.rect()).adjusted(8, 8, -8, -8)
        ratio = min(area.width() / self.grid.width, area.height() / self.grid.height)
        mapped = QRectF(0, 0, self.grid.width * ratio, self.grid.height * ratio); mapped.moveCenter(area.center())
        return mapped

    def paintEvent(self, event) -> None:  # noqa: ANN001
        painter = QPainter(self); painter.fillRect(self.rect(), QColor("#E4E7E2")); target = self._map_rect()
        lookup = self.palette.by_id(); sx, sy = target.width() / self.grid.width, target.height() / self.grid.height
        painter.setPen(Qt.PenStyle.NoPen)
        for index, color_id in enumerate(self.grid.cells):
            if color_id is None: continue
            color = QColor(lookup[color_id].display_hex) if color_id in lookup else QColor("#777777")
            x, y = index % self.grid.width, index // self.grid.width
            painter.fillRect(QRectF(target.left() + x * sx, target.top() + y * sy, max(1, sx), max(1, sy)), color)
        if not self.visible_rect.isNull():
            view = QRectF(
                target.left() + self.visible_rect.left() / self.grid.width * target.width(),
                target.top() + self.visible_rect.top() / self.grid.height * target.height(),
                self.visible_rect.width() / self.grid.width * target.width(),
                self.visible_rect.height() / self.grid.height * target.height(),
            ).intersected(target)
            painter.setPen(QPen(QColor("#1F6F5C"), 2)); painter.setBrush(QColor(45, 132, 109, 35)); painter.drawRect(view)
        painter.setPen(QPen(QColor("#AEB5AF"), 1)); painter.setBrush(Qt.BrushStyle.NoBrush); painter.drawRect(target)

    def mousePressEvent(self, event) -> None:  # noqa: ANN001
        target = self._map_rect()
        if target.contains(event.position()):
            x = (event.position().x() - target.left()) / target.width() * self.grid.width
            y = (event.position().y() - target.top()) / target.height() * self.grid.height
            self.navigate.emit(QPointF(x * 18.0, y * 18.0))
