from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QScrollArea, QSpinBox, QVBoxLayout, QWidget

from pindou.ui.wheel_scroll import WheelScrollFilter


def test_wheel_over_spinbox_scrolls_page_without_changing_value() -> None:
    app = QApplication.instance() or QApplication([])
    page = QWidget(); layout = QVBoxLayout(page)
    spin = QSpinBox(); spin.setRange(0, 100); spin.setValue(50); layout.addWidget(spin)
    page.setMinimumHeight(1000)
    scroll = QScrollArea(); scroll.resize(300, 200); scroll.setWidget(page); scroll.show(); app.processEvents()
    scroll.verticalScrollBar().setValue(300)
    before_scroll = scroll.verticalScrollBar().value()
    event = QWheelEvent(
        QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, 120),
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.ScrollUpdate, False,
    )

    assert WheelScrollFilter().eventFilter(spin, event) is True
    assert spin.value() == 50
    assert scroll.verticalScrollBar().value() < before_scroll
    scroll.close(); app.processEvents()
