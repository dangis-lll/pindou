from __future__ import annotations

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QAbstractScrollArea, QAbstractSpinBox, QComboBox, QSlider, QWidget


class WheelScrollFilter(QObject):
    """Prevent form controls from consuming wheel events.

    When a control lives inside a scrolling page, the same wheel gesture moves
    that page instead. Controls outside a scrolling page simply ignore it.
    """

    _blocked_controls = (QAbstractSpinBox, QComboBox, QSlider)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() != QEvent.Type.Wheel or not isinstance(watched, self._blocked_controls):
            return super().eventFilter(watched, event)

        parent = watched.parentWidget() if isinstance(watched, QWidget) else None
        while parent is not None and not isinstance(parent, QAbstractScrollArea):
            parent = parent.parentWidget()
        if isinstance(parent, QAbstractScrollArea):
            bar = parent.verticalScrollBar()
            pixel_delta = event.pixelDelta().y()
            angle_delta = event.angleDelta().y()
            if pixel_delta:
                bar.setValue(bar.value() - pixel_delta)
            elif angle_delta:
                bar.setValue(bar.value() - round(angle_delta / 120) * bar.singleStep() * 3)
        event.accept()
        return True
