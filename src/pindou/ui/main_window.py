from __future__ import annotations

from copy import deepcopy

from PySide6.QtCore import QEvent, QPoint, QThreadPool, Qt
from PySide6.QtGui import QAction, QColor, QCloseEvent, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QApplication, QFileDialog, QFrame, QHBoxLayout, QMainWindow, QMenu, QMessageBox, QTabBar,
    QTabWidget, QToolButton, QWidget,
)

from pindou.exporters import export_pattern_pdf, export_pattern_png
from pindou.persistence import save_grid
from .build_tab import BuildTab
from .context import AppContext
from .editor_tab import EditorTab
from .theme import DARK_STYLE, STYLE
from .workers import FunctionWorker


class WindowTabBar(QTabBar):
    """Tab bar that doubles as the draggable area of a frameless window."""

    def __init__(self, window: "MainWindow") -> None:
        super().__init__(window); self._window = window; self._press_position: QPoint | None = None

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_position = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._press_position is not None and event.buttons() & Qt.MouseButton.LeftButton:
            if (event.position().toPoint() - self._press_position).manhattanLength() >= QApplication.startDragDistance():
                self._press_position = None
                handle = self._window.windowHandle()
                if handle is not None: handle.startSystemMove()
                event.accept(); return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._press_position = None; super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._window._toggle_maximized(); event.accept(); return
        super().mouseDoubleClickEvent(event)


class WindowControlButton(QToolButton):
    """Crisp, style-independent window glyph with a consistent hit target."""

    def __init__(self, kind: str, tooltip: str, *, close: bool = False) -> None:
        super().__init__(); self.kind = kind; self.is_close = close
        self.setToolTip(tooltip); self.setFixedSize(36, 36); self.setProperty("windowControl", True)
        if close: self.setProperty("closeControl", True)

    def set_kind(self, kind: str) -> None:
        self.kind = kind; self.update()

    def paintEvent(self, event) -> None:  # noqa: ANN001, N802
        super().paintEvent(event)
        painter = QPainter(self); painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        color = QColor("#FFFFFF") if self.is_close and self.underMouse() else (
            QColor("#B42318") if self.is_close else self.palette().buttonText().color()
        )
        painter.setPen(QPen(color, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap, Qt.PenJoinStyle.MiterJoin))
        cx, cy = self.width() / 2, self.height() / 2
        if self.kind == "minimize":
            painter.drawLine(round(cx - 6), round(cy + 3), round(cx + 6), round(cy + 3))
        elif self.kind == "maximize":
            painter.drawRect(round(cx - 6), round(cy - 6), 12, 12)
        elif self.kind == "restore":
            painter.drawRect(round(cx - 4), round(cy - 6), 10, 10)
            painter.drawLine(round(cx - 6), round(cy - 3), round(cx - 6), round(cy + 6))
            painter.drawLine(round(cx - 6), round(cy + 6), round(cx + 4), round(cy + 6))
        else:
            painter.drawLine(round(cx - 5), round(cy - 5), round(cx + 5), round(cy + 5))
            painter.drawLine(round(cx + 5), round(cy - 5), round(cx - 5), round(cy + 5))
        painter.end()


class TopBarTabWidget(QTabWidget):
    """Paint the otherwise-uncontrolled gap between the tab bar and corner controls."""

    def __init__(self) -> None:
        super().__init__(objectName="mainTabs")
        self._top_bar_color = QColor("#DDE7E2")

    def set_dark_top_bar(self, dark: bool) -> None:
        self._top_bar_color = QColor("#18211D") if dark else QColor("#DDE7E2")
        self.update()

    def paintEvent(self, event) -> None:  # noqa: ANN001, N802
        super().paintEvent(event)
        tab_bar = self.tabBar().geometry(); corner = self.cornerWidget(Qt.Corner.TopRightCorner)
        right = corner.geometry().left() if corner is not None else self.width()
        left = tab_bar.right() + 1; height = max(tab_bar.height(), corner.height() if corner else 0)
        if right > left and height > 0:
            painter = QPainter(self); painter.fillRect(left, 0, right - left, height, self._top_bar_color)
            painter.end()


class WindowBorderOverlay(QWidget):
    """Mouse-transparent one-pixel outline above all QMainWindow children."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent); self._color = QColor("#94A39B")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def set_dark(self, dark: bool) -> None:
        self._color = QColor("#596A61") if dark else QColor("#94A39B"); self.update()

    def paintEvent(self, event) -> None:  # noqa: ANN001, N802
        painter = QPainter(self); width, height = self.width(), self.height()
        painter.fillRect(0, 0, width, 1, self._color); painter.fillRect(0, height - 1, width, 1, self._color)
        painter.fillRect(0, 0, 1, height, self._color); painter.fillRect(width - 1, 0, 1, height, self._color)
        painter.end()


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self._title_press_position: QPoint | None = None
        self.context = AppContext()
        self.thread_pool = QThreadPool.globalInstance(); self._export_workers: list[FunctionWorker] = []
        self.setWindowTitle("豆绘")
        self.resize(1460, 900); self.setMinimumSize(1080, 680)
        self.tabs = TopBarTabWidget(); self.tabs.setDocumentMode(True); self.tabs.setTabBar(WindowTabBar(self))
        self.tabs.addTab(EditorTab(self.context), "01  图纸生成与编辑")
        self.tabs.addTab(BuildTab(self.context), "02  制作模式")
        self._create_tab_actions(); self.setCentralWidget(self.tabs)
        QApplication.instance().installEventFilter(self)
        self.statusBar().showMessage("当前内容仅保存在内存中 · 请按需导出 PNG、PDF 或 JSON", 6000)
        self.border_overlay = WindowBorderOverlay(self); self.border_overlay.setGeometry(self.rect()); self.border_overlay.raise_()

    def _create_tab_actions(self) -> None:
        self.export_menu = QMenu(self)
        preview_png = QAction("预览 PNG…", self); preview_png.triggered.connect(lambda: self._export_png(False))
        pattern_png = QAction("坐标图纸模板 PNG…", self); pattern_png.triggered.connect(lambda: self._export_png(True))
        pattern_pdf = QAction("坐标图纸模板 PDF…", self); pattern_pdf.triggered.connect(self._export_pdf)
        grid_json = QAction("可编辑图纸 JSON…", self); grid_json.triggered.connect(self._export_grid)
        self.export_menu.addActions((preview_png, pattern_png, pattern_pdf, grid_json))

        self.export_button = QToolButton(); self.export_button.setText("导出")
        self.export_button.setToolTip("导出 PNG、PDF 或可编辑 JSON")
        self.export_button.setFixedSize(92, 36); self.export_button.setProperty("tabAction", True)
        self.export_button.setProperty("primaryTabAction", True); self.export_button.setMenu(self.export_menu)
        self.export_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)

        self.dark_button = QToolButton(); self.dark_button.setText("深色视图")
        self.dark_button.setToolTip("切换深色界面"); self.dark_button.setCheckable(True)
        self.dark_button.setFixedSize(92, 36); self.dark_button.setProperty("tabAction", True); self.dark_button.toggled.connect(self._toggle_theme)

        divider = QFrame(); divider.setProperty("windowDivider", True); divider.setFrameShape(QFrame.Shape.VLine)
        divider.setFixedSize(1, 22)
        self.minimize_button = WindowControlButton("minimize", "最小化")
        self.maximize_button = WindowControlButton("maximize", "最大化")
        self.close_button = WindowControlButton("close", "关闭", close=True)
        self.minimize_button.clicked.connect(self.showMinimized)
        self.maximize_button.clicked.connect(self._toggle_maximized)
        self.close_button.clicked.connect(self.close)

        self.tab_actions = QWidget(objectName="tabActions")
        actions_layout = QHBoxLayout(self.tab_actions); actions_layout.setContentsMargins(8, 4, 8, 4); actions_layout.setSpacing(6)
        actions_layout.addWidget(self.export_button); actions_layout.addWidget(self.dark_button); actions_layout.addWidget(divider)
        actions_layout.addWidget(self.minimize_button); actions_layout.addWidget(self.maximize_button); actions_layout.addWidget(self.close_button)
        self.tabs.setCornerWidget(self.tab_actions, Qt.Corner.TopRightCorner)

    def _toggle_maximized(self) -> None:
        if self.isMaximized(): self.showNormal()
        else: self.showMaximized()
        self._sync_maximize_button()

    def _sync_maximize_button(self) -> None:
        maximized = self.isMaximized()
        self.maximize_button.set_kind("restore" if maximized else "maximize")
        self.maximize_button.setToolTip("还原" if maximized else "最大化")

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and hasattr(self, "maximize_button"):
            self._sync_maximize_button()

    def resizeEvent(self, event) -> None:  # noqa: ANN001, N802
        super().resizeEvent(event)
        if hasattr(self, "border_overlay"):
            self.border_overlay.setGeometry(self.rect()); self.border_overlay.raise_()

    def eventFilter(self, watched, event: QEvent) -> bool:  # noqa: ANN001, N802
        belongs_to_window = isinstance(watched, QWidget) and watched.window() is self
        event_type = event.type()
        if belongs_to_window and event_type == QEvent.Type.MouseButtonDblClick:
            mouse_event = event
            if mouse_event.button() == Qt.MouseButton.LeftButton and self._is_draggable_top_surface(watched, mouse_event.globalPosition().toPoint()):
                self._title_press_position = None; self._toggle_maximized(); return True
        if belongs_to_window and event_type == QEvent.Type.MouseButtonPress:
            mouse_event = event
            if mouse_event.button() == Qt.MouseButton.LeftButton:
                global_position = mouse_event.globalPosition().toPoint()
                edges = self._resize_edges(mouse_event.globalPosition().toPoint())
                handle = self.windowHandle()
                if not self.isMaximized() and edges and handle is not None and handle.startSystemResize(edges): return True
                if self._is_draggable_top_surface(watched, global_position): self._title_press_position = global_position
        elif belongs_to_window and event_type == QEvent.Type.MouseMove and self._title_press_position is not None:
            mouse_event = event
            if mouse_event.buttons() & Qt.MouseButton.LeftButton:
                global_position = mouse_event.globalPosition().toPoint()
                if (global_position - self._title_press_position).manhattanLength() >= QApplication.startDragDistance():
                    self._title_press_position = None; handle = self.windowHandle()
                    if handle is not None: handle.startSystemMove()
                    return True
            else: self._title_press_position = None
        elif event_type == QEvent.Type.MouseButtonRelease:
            self._title_press_position = None
        return super().eventFilter(watched, event)

    def _resize_edges(self, global_position: QPoint) -> Qt.Edges:
        position = self.mapFromGlobal(global_position); margin = 6; edges = Qt.Edges()
        if position.x() <= margin: edges |= Qt.Edge.LeftEdge
        elif position.x() >= self.width() - margin - 1: edges |= Qt.Edge.RightEdge
        if position.y() <= margin: edges |= Qt.Edge.TopEdge
        elif position.y() >= self.height() - margin - 1: edges |= Qt.Edge.BottomEdge
        return edges

    def _is_draggable_top_surface(self, watched, global_position: QPoint) -> bool:  # noqa: ANN001
        if isinstance(watched, (QAbstractButton, QTabBar)): return False
        position = self.tabs.mapFromGlobal(global_position)
        top_height = max(self.tabs.tabBar().height(), self.tab_actions.height())
        return 0 <= position.x() < self.tabs.width() and 0 <= position.y() < top_height

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        QApplication.instance().removeEventFilter(self); super().closeEvent(event)

    def _export_png(self, show_codes: bool) -> None:
        suffix = "图纸" if show_codes else "预览"
        path, _ = QFileDialog.getSaveFileName(self, f"导出{suffix}", f"{self.context.project.name}-{suffix}.png", "PNG (*.png)")
        if path:
            project, palette = deepcopy((self.context.project, self.context.palette))
            self._run_export(lambda: export_pattern_png(project, palette, path, show_codes=show_codes))

    def _export_pdf(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出坐标图纸模板 PDF", f"{self.context.project.name}-图纸模板.pdf", "PDF (*.pdf)")
        if path:
            project, palette = deepcopy((self.context.project, self.context.palette))
            self._run_export(lambda: export_pattern_pdf(project, palette, path))

    def _run_export(self, operation) -> None:  # noqa: ANN001
        worker = FunctionWorker(operation)
        worker.signals.result.connect(lambda destination: self.statusBar().showMessage(f"已导出：{destination}", 5000))
        worker.signals.error.connect(self._export_failed)
        worker.signals.finished.connect(self._export_finished)
        self._export_workers.append(worker); self.statusBar().showMessage("正在后台导出…")
        self.thread_pool.start(worker)

    def _export_failed(self, detail: str) -> None:
        message = detail.strip().splitlines()[-1] if detail.strip() else "未知错误"
        QMessageBox.critical(self, "导出失败", message)

    def _export_finished(self, worker: FunctionWorker) -> None:
        if worker in self._export_workers: self._export_workers.remove(worker)

    def _export_grid(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出可编辑图纸 JSON", f"{self.context.project.name}.json", "JSON (*.json)")
        if path:
            grid, palette = deepcopy((self.context.project.grid, self.context.palette))
            self._run_export(lambda: save_grid(grid, palette, path))

    def _toggle_theme(self, dark: bool) -> None:
        self.tabs.set_dark_top_bar(dark)
        self.border_overlay.set_dark(dark)
        QApplication.instance().setStyleSheet(DARK_STYLE if dark else STYLE)
