from __future__ import annotations

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainter, QPolygonF
from PySide6.QtWidgets import QComboBox


class StyledComboBox(QComboBox):
    """Combo box with a consistent, centered arrow in every Qt style."""

    def paintEvent(self, event) -> None:  # noqa: ANN001, N802
        super().paintEvent(event)
        center_x = self.width() - 15; center_y = self.height() / 2
        color = self.palette().buttonText().color()
        if not self.isEnabled(): color.setAlpha(100)
        painter = QPainter(self); painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(color)
        painter.drawPolygon(QPolygonF([
            QPointF(center_x - 4.5, center_y - 2),
            QPointF(center_x + 4.5, center_y - 2),
            QPointF(center_x, center_y + 3),
        ]))
