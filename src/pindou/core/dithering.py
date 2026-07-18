from __future__ import annotations

import numpy as np

from .color_space import srgb_to_oklab
from .models import Palette, PatternGrid


def error_diffusion(
    pixels: np.ndarray, palette: Palette, *, method: str = "floyd-steinberg", strength: float = 1.0,
) -> tuple[PatternGrid, np.ndarray]:
    """Serpentine error diffusion with palette selection in OKLab."""
    if not 0 <= strength <= 1:
        raise ValueError("抖动强度必须在 0～1 之间")
    colors = palette.colors
    if not colors:
        raise ValueError("色板为空")
    palette_rgb = palette.rgb_values.astype(np.float64, copy=False)
    palette_oklab = palette.oklab_values
    work = pixels[..., :3].astype(np.float64).copy()
    alpha = pixels[..., 3]
    height, width = alpha.shape
    cells: list[str | None] = [None] * (width * height)
    distances: list[float] = []
    if method == "atkinson":
        base = ((1, 0, 1 / 8), (2, 0, 1 / 8), (-1, 1, 1 / 8), (0, 1, 1 / 8), (1, 1, 1 / 8), (0, 2, 1 / 8))
    else:
        base = ((1, 0, 7 / 16), (-1, 1, 3 / 16), (0, 1, 5 / 16), (1, 1, 1 / 16))
    for y in range(height):
        reverse = bool(y % 2)
        x_values = range(width - 1, -1, -1) if reverse else range(width)
        for x in x_values:
            if alpha[y, x] < 32:
                continue
            current = np.clip(work[y, x], 0, 255)
            current_oklab = srgb_to_oklab(current[None, :])[0]
            squared_distances = np.sum((palette_oklab - current_oklab) ** 2, axis=1)
            chosen = int(np.argmin(squared_distances)); selected = palette_rgb[chosen]
            cells[y * width + x] = colors[chosen].id
            distances.append(float(np.sqrt(squared_distances[chosen])))
            error = (current - selected) * strength
            for dx, dy, weight in base:
                dx = -dx if reverse else dx
                nx, ny = x + dx, y + dy
                if 0 <= nx < width and 0 <= ny < height and alpha[ny, nx] >= 32:
                    work[ny, nx] += error * weight
    return PatternGrid(width, height, cells), np.asarray(distances)
