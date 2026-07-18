from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QPainter, QPolygonF
from PySide6.QtWidgets import QComboBox


class StyledComboBox(QComboBox):
    """Combo box with a consistent, centered arrow in every Qt style."""

    def __init__(self, parent=None) -> None:  # noqa: ANN001
        super().__init__(parent)
        self.setMaxVisibleItems(8)
        self.view().setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view().setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.view().setTextElideMode(Qt.TextElideMode.ElideRight)

    def showPopup(self) -> None:  # noqa: N802
        super().showPopup()
        popup = self.view().window(); width = self.width()
        row_height = max(self.fontMetrics().height() + 14, self.view().sizeHintForRow(0))
        visible_rows = max(1, min(self.count(), self.maxVisibleItems()))
        # The Windows combo popup reserves space above and below the item view
        # for its scroll helpers.  Give the view an explicit content height so
        # short lists are never clipped or given a pointless scroll bar.
        view_height = row_height * visible_rows + 2
        popup_margin = 16
        height = view_height + popup_margin
        self.view().setFixedHeight(view_height)
        origin = self.mapToGlobal(QPoint(0, self.height() + 2))
        available = self.screen().availableGeometry()
        height = min(height, available.height())
        if origin.y() + height > available.bottom():
            origin.setY(self.mapToGlobal(QPoint(0, 0)).y() - height - 2)
        origin.setX(max(available.left(), min(origin.x(), available.right() - width + 1)))
        popup.setFixedSize(width, height)
        popup.move(origin)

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
        painter.end()
