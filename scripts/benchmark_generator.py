from __future__ import annotations

import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image

from pindou.core.generator import generate_pattern
from pindou.core.models import GenerationProfile
from pindou.palettes import get_palette


def main() -> None:
    rng = np.random.default_rng(17)
    source = Path(tempfile.gettempdir()) / "pindou_benchmark_source.png"
    Image.fromarray(rng.integers(0, 256, (600, 600, 3), dtype=np.uint8)).save(source)
    palette = get_palette("MARD")
    try:
        for size in (300, 500):
            started = time.perf_counter()
            result = generate_pattern(
                source, size, size, palette,
                GenerationProfile(image_type="照片", target="还原", max_colors=48),
            )
            elapsed = time.perf_counter() - started
            print(f"{size}x{size}: {elapsed:.3f}s, {len(result.grid.cells)} cells, {result.metrics.colors_used} colors")
    finally:
        source.unlink(missing_ok=True)


if __name__ == "__main__":
    main()

