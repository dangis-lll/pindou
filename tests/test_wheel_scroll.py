from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QScrollArea, QSpinBox, QVBoxLayout, QWidget

from pindou.ui.wheel_scroll import WheelScrollFilter
from pindou.ui.controls import StyledComboBox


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


def test_styled_combo_popup_matches_control_and_has_no_horizontal_scroll() -> None:
    app = QApplication.instance() or QApplication([])
    combo = StyledComboBox(); combo.addItems(("MARD", "MARD-221", "COCO", "MANMAN", "PANPAN", "MiXiaoWo"))
    combo.resize(260, 42); combo.show(); app.processEvents(); combo.showPopup(); app.processEvents()
    assert combo.view().window().width() == combo.width()
    assert combo.view().horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert not combo.view().verticalScrollBar().isVisible()
    combo.hidePopup(); combo.close(); app.processEvents()


def test_styled_combo_only_scrolls_after_maximum_visible_rows() -> None:
    app = QApplication.instance() or QApplication([])
    combo = StyledComboBox(); combo.addItems(tuple(str(index) for index in range(20)))
    combo.resize(260, 42); combo.show(); app.processEvents(); combo.showPopup(); app.processEvents()
    assert combo.maxVisibleItems() == 8
    assert combo.view().verticalScrollBar().isVisible()
    combo.hidePopup(); combo.close(); app.processEvents()
