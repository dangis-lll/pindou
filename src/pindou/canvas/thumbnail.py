from __future__ import annotations

import numpy as np
from PySide6.QtGui import QImage

from pindou.core.models import Palette, PatternGrid


def grid_image(grid: PatternGrid, palette: Palette) -> QImage:
    """Render one image pixel per bead; suitable for previews and thumbnails."""
    count = len(grid.cells); rgba = np.empty((count, 4), dtype=np.uint8); rgba[:] = (236, 237, 232, 255)
    index_by_id = {color.id: index for index, color in enumerate(palette.colors)}
    indices = np.fromiter((index_by_id.get(value, -1) for value in grid.cells), dtype=np.int32, count=count)
    valid = indices >= 0
    if np.any(valid): rgba[valid, :3] = palette.rgb_values[indices[valid]]
    shaped = np.ascontiguousarray(rgba.reshape((grid.height, grid.width, 4)))
    return QImage(shaped.data, grid.width, grid.height, shaped.strides[0], QImage.Format.Format_RGBA8888).copy()
