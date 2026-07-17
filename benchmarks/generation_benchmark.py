from __future__ import annotations

import argparse
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image

from pindou.core.generator import generate_pattern
from pindou.core.models import GenerationProfile, Inventory, InventoryItem
from pindou.palettes import get_palette


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", nargs="+", type=int, default=(100, 300, 500))
    parser.add_argument("--mode", choices=("clean", "strict"), default="clean")
    args = parser.parse_args()
    source = Path(tempfile.gettempdir()) / "pindou-generation-benchmark.png"
    pixels = np.random.default_rng(7).integers(0, 256, (512, 512, 3), dtype=np.uint8)
    Image.fromarray(pixels).save(source)
    palette = get_palette("MARD")
    inventory = None
    if args.mode == "strict":
        inventory = Inventory("基准", {color.id: InventoryItem(color.id, quantity=20_000) for color in palette.colors})
        profile = GenerationProfile(image_type="照片", target="还原", max_colors=24, inventory_policy="严格不超库存")
    else:
        profile = GenerationProfile(image_type="照片", target="干净", max_colors=24)
    for size in args.sizes:
        started = time.perf_counter()
        result = generate_pattern(source, size, size, palette, profile, inventory)
        elapsed = time.perf_counter() - started
        print(
            f"{size}x{size}: {elapsed:.3f}s, "
            f"colors={result.metrics.colors_used}, isolated={result.metrics.isolated_cells}"
        )


if __name__ == "__main__":
    main()
