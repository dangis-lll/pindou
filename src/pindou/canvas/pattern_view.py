from __future__ import annotations

import numpy as np

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QGraphicsObject, QGraphicsScene, QGraphicsView, QStyleOptionGraphicsItem

from pindou.core.models import BoardSpec, Palette, PatternGrid


class PatternItem(QGraphicsObject):
    cell_clicked = Signal(int, int)
    cell_moved = Signal(int, int)
    cell_released = Signal(int, int)

    def __init__(self) -> None:
        super().__init__()
        self.grid = PatternGrid.empty(29, 29)
        self.palette = Palette("MARD", [])
        self.board = BoardSpec()
        self.cell_size = 18.0
        self.highlight_color: str | None = None
        self.dim_others = False
        self.show_codes = False
        self.completed_cells: set[int] = set()
        self.selection_rect: tuple[int, int, int, int] | None = None
        self.guide_cell: int | None = None
        self.guide_cells: set[int] = set()
        self.hide_others = False
        self.flash_highlight = False
        self.reference_image: QImage | None = None
        self.reference_opacity = 0.35
        self.reference_visible = False
        self.show_grid = True
        self.show_board_boundaries = True
        self.show_position_guides = True
        self.highlight_outline = True
        self._drawing = False
        self._last_cell: tuple[int, int] | None = None
        self._overview_cache: QImage | None = None
        self._overview_key: tuple | None = None

    def boundingRect(self) -> QRectF:
        return QRectF(0, 0, self.grid.width * self.cell_size, self.grid.height * self.cell_size)

    def set_content(self, grid: PatternGrid, palette: Palette, board: BoardSpec) -> None:
        self.prepareGeometryChange()
        self.grid, self.palette, self.board = grid, palette, board
        self.invalidate_overview()
        self.update()

    def invalidate_overview(self) -> None:
        self._overview_cache = None; self._overview_key = None

    def _overview_image(self) -> QImage:
        key = (self.highlight_color, self.dim_others, self.hide_others, self.flash_highlight)
        if self._overview_cache is not None and self._overview_key == key:
            return self._overview_cache
        lookup = self.palette.by_id(); count = len(self.grid.cells)
        rgba = np.empty((count, 4), dtype=np.uint8); rgba[:] = (236, 237, 232, 255)
        color_ids = [color.id for color in self.palette.colors]
        color_index = {color_id: index for index, color_id in enumerate(color_ids)}
        indices = np.fromiter((color_index.get(value, -1) for value in self.grid.cells), dtype=np.int32, count=count)
        valid = indices >= 0
        if np.any(valid):
            rgba[valid, :3] = self.palette.rgb_values[indices[valid]]
            if self.highlight_color:
                highlighted = np.fromiter((value == self.highlight_color for value in self.grid.cells), dtype=bool, count=count)
                others = valid & ~highlighted
                if self.hide_others: rgba[others] = (236, 237, 232, 255)
                elif self.dim_others: rgba[others, 3] = 48
                if self.flash_highlight: rgba[highlighted, :3] = np.minimum(255, rgba[highlighted, :3].astype(np.uint16) + 70).astype(np.uint8)
        shaped = np.ascontiguousarray(rgba.reshape((self.grid.height, self.grid.width, 4)))
        self._overview_cache = QImage(
            shaped.data, self.grid.width, self.grid.height, shaped.strides[0], QImage.Format.Format_RGBA8888,
        ).copy()
        self._overview_key = key; return self._overview_cache

    def paint(self, painter: QPainter, option, widget=None) -> None:  # noqa: ANN001
        lookup = self.palette.by_id()
        exposed = option.exposedRect
        start_x = max(0, int(exposed.left() // self.cell_size))
        end_x = min(self.grid.width, int(exposed.right() // self.cell_size) + 1)
        start_y = max(0, int(exposed.top() // self.cell_size))
        end_y = min(self.grid.height, int(exposed.bottom() // self.cell_size) + 1)
        overview = QStyleOptionGraphicsItem.levelOfDetailFromTransform(painter.worldTransform()) * self.cell_size < 3.0
        painter.setPen(Qt.PenStyle.NoPen)
        if overview:
            painter.drawImage(self.boundingRect(), self._overview_image())
        else:
            for y in range(start_y, end_y):
                for x in range(start_x, end_x):
                    color_id = self.grid.get(x, y)
                    if color_id is None:
                        fill = QColor("#ECEDE8")
                    else:
                        source = QColor(lookup[color_id].display_hex) if color_id in lookup else QColor("#777777")
                        if self.dim_others and self.highlight_color and color_id != self.highlight_color:
                            source.setAlpha(48)
                        if self.hide_others and self.highlight_color and color_id != self.highlight_color:
                            source = QColor("#ECEDE8")
                        fill = source
                    rect = QRectF(x * self.cell_size, y * self.cell_size, self.cell_size, self.cell_size)
                    painter.fillRect(rect.adjusted(0.6, 0.6, -0.6, -0.6), fill)
                    if self.highlight_outline and self.highlight_color and color_id == self.highlight_color:
                        painter.setPen(QPen(QColor("#FFFFFF"), 1.7))
                        painter.drawRect(rect.adjusted(1.5, 1.5, -1.5, -1.5))
                        painter.setPen(Qt.PenStyle.NoPen)
                    index = y * self.grid.width + x
                    if index in self.completed_cells:
                        painter.setPen(QPen(QColor("#1F6F5C"), max(1.5, self.cell_size * 0.12)))
                        inset = self.cell_size * 0.32
                        painter.drawLine(rect.left() + inset, rect.center().y(), rect.center().x() - 1, rect.bottom() - inset)
                        painter.drawLine(rect.center().x() - 1, rect.bottom() - inset, rect.right() - inset, rect.top() + inset)
                        painter.setPen(Qt.PenStyle.NoPen)
                    if index == self.guide_cell or index in self.guide_cells:
                        painter.setPen(QPen(QColor("#D59B2A"), 2.4))
                        painter.drawRect(rect.adjusted(2, 2, -2, -2)); painter.setPen(Qt.PenStyle.NoPen)
                    if self.flash_highlight and self.highlight_color and color_id == self.highlight_color:
                        painter.fillRect(rect.adjusted(2, 2, -2, -2), QColor(255, 255, 255, 100))
                    if self.show_codes and self.cell_size >= 26 and color_id in lookup:
                        painter.setPen(QColor("#202624"))
                        font = painter.font()
                        font.setPixelSize(max(7, int(self.cell_size * 0.28)))
                        painter.setFont(font)
                        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, lookup[color_id].code)
                        painter.setPen(Qt.PenStyle.NoPen)

        if self.reference_visible and self.reference_image and not self.reference_image.isNull():
            painter.save(); painter.setOpacity(self.reference_opacity)
            painter.drawImage(self.boundingRect(), self.reference_image)
            painter.restore()

        if self.show_grid and not overview:
            painter.setPen(QPen(QColor("#CDD1CC"), 0.7))
            for x in range(start_x, end_x + 1):
                painter.drawLine(x * self.cell_size, start_y * self.cell_size, x * self.cell_size, end_y * self.cell_size)
            for y in range(start_y, end_y + 1):
                painter.drawLine(start_x * self.cell_size, y * self.cell_size, end_x * self.cell_size, y * self.cell_size)

        if self.show_position_guides:
            painter.setPen(QPen(QColor("#D59B2A"), 1.35))
            for x in range(10, self.grid.width, 10):
                painter.drawLine(x * self.cell_size, 0, x * self.cell_size, self.grid.height * self.cell_size)
            for y in range(10, self.grid.height, 10):
                painter.drawLine(0, y * self.cell_size, self.grid.width * self.cell_size, y * self.cell_size)

        if self.show_board_boundaries:
            painter.setPen(QPen(QColor("#26866D"), 2.1))
            for x in range(self.board.columns, self.grid.width, self.board.columns):
                painter.drawLine(x * self.cell_size, 0, x * self.cell_size, self.grid.height * self.cell_size)
            for y in range(self.board.rows, self.grid.height, self.board.rows):
                painter.drawLine(0, y * self.cell_size, self.grid.width * self.cell_size, y * self.cell_size)
        if self.selection_rect:
            x, y, width, height = self.selection_rect
            painter.setPen(QPen(QColor("#1F6F5C"), 2, Qt.PenStyle.DashLine))
            painter.drawRect(QRectF(x * self.cell_size, y * self.cell_size, width * self.cell_size, height * self.cell_size).adjusted(1, 1, -1, -1))

    def mousePressEvent(self, event) -> None:  # noqa: ANN001
        x = int(event.pos().x() // self.cell_size)
        y = int(event.pos().y() // self.cell_size)
        if 0 <= x < self.grid.width and 0 <= y < self.grid.height:
            self._drawing = True; self._last_cell = (x, y)
            self.cell_clicked.emit(x, y)
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: ANN001
        if self._drawing:
            x = int(event.pos().x() // self.cell_size); y = int(event.pos().y() // self.cell_size)
            if 0 <= x < self.grid.width and 0 <= y < self.grid.height and self._last_cell != (x, y):
                self._last_cell = (x, y); self.cell_moved.emit(x, y)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: ANN001
        if self._drawing and self._last_cell:
            self.cell_released.emit(*self._last_cell)
        self._drawing = False; self._last_cell = None; event.accept()


class PatternView(QGraphicsView):
    cell_clicked = Signal(int, int)
    cell_moved = Signal(int, int)
    cell_released = Signal(int, int)
    view_changed = Signal(QRectF)

    def __init__(self, parent=None) -> None:  # noqa: ANN001
        super().__init__(parent)
        scene = QGraphicsScene(self)
        self.setScene(scene)
        self.item = PatternItem()
        scene.addItem(self.item)
        self.item.cell_clicked.connect(self.cell_clicked)
        self.item.cell_moved.connect(self.cell_moved)
        self.item.cell_released.connect(self.cell_released)
        self.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setBackgroundBrush(QColor("#DDE0DB"))
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.horizontalScrollBar().valueChanged.connect(self._emit_view_changed)
        self.verticalScrollBar().valueChanged.connect(self._emit_view_changed)

    def set_content(self, grid: PatternGrid, palette: Palette, board: BoardSpec) -> None:
        self.item.set_content(grid, palette, board)
        self.scene().setSceneRect(self.item.boundingRect().adjusted(-32, -32, 32, 32))

    def set_highlight(self, color_id: str | None, dim_others: bool = True) -> None:
        self.item.highlight_color = color_id
        self.item.dim_others = dim_others
        self.item.update()

    def set_completed_cells(self, cells: set[int]) -> None:
        self.item.completed_cells = set(cells); self.item.update()

    def set_guide_cell(self, index: int | None) -> None:
        self.item.guide_cell = index; self.item.guide_cells.clear(); self.item.update()

    def set_guide_cells(self, indices: set[int]) -> None:
        self.item.guide_cell = None; self.item.guide_cells = set(indices); self.item.update()

    def set_reference(self, image: QImage | None, opacity: float = 0.35) -> None:
        self.item.reference_image = QImage(image) if image is not None else None
        self.item.reference_opacity = max(0.0, min(1.0, opacity)); self.item.update()

    def set_reference_visible(self, visible: bool) -> None:
        self.item.reference_visible = visible; self.item.update()

    def set_grid_visible(self, visible: bool) -> None:
        self.item.show_grid = visible; self.item.update()

    def set_board_boundaries_visible(self, visible: bool) -> None:
        self.item.show_board_boundaries = visible; self.item.update()

    def set_position_guides_visible(self, visible: bool) -> None:
        self.item.show_position_guides = visible; self.item.update()

    def fit_pattern(self) -> None:
        self.fitInView(self.item.boundingRect().adjusted(-12, -12, 12, 12), Qt.AspectRatioMode.KeepAspectRatio)
        self._emit_view_changed()

    def reset_zoom(self) -> None:
        self.resetTransform()
        self._emit_view_changed()

    def set_editing(self, enabled: bool) -> None:
        self.setDragMode(QGraphicsView.DragMode.NoDrag if enabled else QGraphicsView.DragMode.ScrollHandDrag)

    def wheelEvent(self, event) -> None:  # noqa: ANN001
        factor = 1.16 if event.angleDelta().y() > 0 else 1 / 1.16
        current = self.transform().m11()
        if 0.12 <= current * factor <= 12:
            self.scale(factor, factor)
            self._emit_view_changed()

    def resizeEvent(self, event) -> None:  # noqa: ANN001
        super().resizeEvent(event); self._emit_view_changed()

    def visible_scene_rect(self) -> QRectF:
        return self.mapToScene(self.viewport().rect()).boundingRect()

    def _emit_view_changed(self, *args) -> None:  # noqa: ANN002
        self.view_changed.emit(self.visible_scene_rect())
