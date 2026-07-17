from __future__ import annotations

import argparse
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PySide6.QtWidgets import QApplication

from pindou.canvas import PatternView
from pindou.core.models import BoardSpec, PatternGrid
from pindou.palettes import get_palette_set


def main() -> None:
    parser = argparse.ArgumentParser(); parser.add_argument("--size", type=int, default=500); args = parser.parse_args()
    app = QApplication.instance() or QApplication([])
    palette = get_palette_set("MARD", "24 色")
    rng = np.random.default_rng(8); ids = np.asarray([color.id for color in palette.colors], dtype=object)
    cells = ids[rng.integers(0, len(ids), args.size * args.size)].tolist()
    grid = PatternGrid(args.size, args.size, cells)
    view = PatternView(); view.resize(900, 760); view.set_content(grid, palette, BoardSpec(columns=50, rows=50, boards_x=10, boards_y=10))
    view.fit_pattern(); started = time.perf_counter(); view.show(); app.processEvents(); cold = time.perf_counter() - started
    started = time.perf_counter(); image = view.grab(); app.processEvents(); warm = time.perf_counter() - started
    print(f"{args.size}x{args.size}: cold={cold:.3f}s, warm={warm:.3f}s, output={image.width()}x{image.height()}")
    view.close()


if __name__ == "__main__":
    main()
