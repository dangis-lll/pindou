from __future__ import annotations

import sys
from pathlib import Path

# Running this file directly does not give it a package context, so make the
# ``src`` directory importable before using absolute package imports.  Module
# and installed-script launches already have the correct import path.
if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from pindou.ui.main_window import MainWindow
from pindou.ui.theme import STYLE
from pindou.ui.wheel_scroll import WheelScrollFilter


def create_app(argv: list[str] | None = None) -> QApplication:
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("拼豆工作台")
    app.setOrganizationName("Pindou")
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    app.setStyleSheet(STYLE)
    wheel_scroll_filter = WheelScrollFilter(app)
    app.installEventFilter(wheel_scroll_filter)
    return app


def main() -> int:
    app = create_app()
    window = MainWindow(); window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

