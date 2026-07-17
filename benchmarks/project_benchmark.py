from __future__ import annotations

import argparse
import tempfile
import time
from pathlib import Path

import numpy as np

from pindou.core.models import BoardSpec, PatternGrid, PatternProject
from pindou.palettes import get_palette_set
from pindou.persistence import load_project, save_project


def main() -> None:
    parser = argparse.ArgumentParser(); parser.add_argument("--size", type=int, default=500); args = parser.parse_args()
    palette = get_palette_set("MARD", "24 色"); ids = np.asarray([color.id for color in palette.colors], dtype=object)
    cells = ids[np.random.default_rng(9).integers(0, len(ids), args.size * args.size)].tolist()
    project = PatternProject(
        "大图基准", BoardSpec(columns=50, rows=50, boards_x=max(1, args.size // 50), boards_y=max(1, args.size // 50)),
        palette.brand, PatternGrid(args.size, args.size, cells),
    )
    project.capture_palette(palette); project.build.color_order = list(project.grid.counts())
    destination = Path(tempfile.gettempdir()) / f"pindou-project-{args.size}.pindou"
    started = time.perf_counter(); save_project(project, destination); save_elapsed = time.perf_counter() - started
    started = time.perf_counter(); restored = load_project(destination); load_elapsed = time.perf_counter() - started
    assert restored.grid.cells == project.grid.cells
    print(
        f"{args.size}x{args.size}: save={save_elapsed:.3f}s, load={load_elapsed:.3f}s, "
        f"archive={destination.stat().st_size / 1024 / 1024:.2f}MiB"
    )


if __name__ == "__main__":
    main()
