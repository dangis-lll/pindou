from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from pindou.canvas.pattern_view import PatternItem
from pindou.canvas.thumbnail import grid_image
from pindou.core.models import BoardSpec, Palette, PaletteColor, PatternGrid


def test_overview_cache_matches_grid_and_highlight_state() -> None:
    app = QApplication.instance() or QApplication([])
    red = PaletteColor("X", "R", "红", "#FF0000"); blue = PaletteColor("X", "B", "蓝", "#0000FF")
    item = PatternItem(); item.set_content(PatternGrid(2, 1, [red.id, blue.id]), Palette("X", [red, blue]), BoardSpec(columns=2, rows=1))
    image = item._overview_image()
    assert image.pixelColor(0, 0).getRgb() == (255, 0, 0, 255)
    assert image.pixelColor(1, 0).getRgb() == (0, 0, 255, 255)
    item.highlight_color = red.id; item.dim_others = True
    dimmed = item._overview_image()
    assert dimmed.pixelColor(1, 0).alpha() == 48
    item.set_content(PatternGrid(2, 1, [blue.id, red.id]), item.palette, item.board)
    assert item._overview_image().pixelColor(0, 0).blue() == 255
    app.processEvents()


def test_grid_thumbnail_uses_one_pixel_per_bead() -> None:
    red = PaletteColor("X", "R", "红", "#FF0000")
    image = grid_image(PatternGrid(2, 1, [red.id, None]), Palette("X", [red]))
    assert (image.width(), image.height()) == (2, 1)
    assert image.pixelColor(0, 0).red() == 255
    assert image.pixelColor(1, 0).getRgb() == (236, 237, 232, 255)
