from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageOps

from .color_space import delta_e_ciede2000, srgb_to_lab, srgb_to_oklab
from .dithering import error_diffusion
from .models import GenerationProfile, Palette, PatternGrid


@dataclass(slots=True)
class GenerationMetrics:
    total_beads: int
    colors_used: int
    isolated_cells: int
    mean_distance: float


@dataclass(slots=True)
class GenerationResult:
    grid: PatternGrid
    metrics: GenerationMetrics
    profile: GenerationProfile

    @property
    def target(self) -> str:
        """Stable identifier used by the editor's in-memory result list."""
        return "还原"


def remove_edge_background(image: Image.Image, tolerance: float = 28.0) -> Image.Image:
    """Remove background-like pixels connected to the image boundary."""
    rgba = np.asarray(image.convert("RGBA"), dtype=np.uint8).copy()
    rgb = rgba[..., :3].astype(np.float64)
    border = np.concatenate((rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]), axis=0)
    reference = np.median(border, axis=0)
    candidate = np.linalg.norm(rgb - reference, axis=2) <= tolerance
    connected = np.zeros(candidate.shape, dtype=bool)
    height, width = candidate.shape
    pending: deque[tuple[int, int]] = deque()

    def enqueue(x: int, y: int) -> None:
        if candidate[y, x] and not connected[y, x]:
            connected[y, x] = True
            pending.append((x, y))

    for x in range(width):
        enqueue(x, 0)
        enqueue(x, height - 1)
    for y in range(height):
        enqueue(0, y)
        enqueue(width - 1, y)
    while pending:
        x, y = pending.popleft()
        if x > 0:
            enqueue(x - 1, y)
        if x + 1 < width:
            enqueue(x + 1, y)
        if y > 0:
            enqueue(x, y - 1)
        if y + 1 < height:
            enqueue(x, y + 1)
    rgba[..., 3][connected] = 0
    return Image.fromarray(rgba, "RGBA")


def _nearest_candidates(points: np.ndarray, references: np.ndarray, count: int) -> np.ndarray:
    """Return Euclidean nearest-reference indices without a SciPy dependency."""
    count = min(max(1, count), len(references))
    result = np.empty((len(points), count), dtype=np.intp)
    reference_norms = np.sum(references * references, axis=1)
    # Keep the temporary distance matrix small for large imported images.
    for start in range(0, len(points), 4096):
        batch = points[start : start + 4096]
        distances = (
            np.sum(batch * batch, axis=1, keepdims=True)
            + reference_norms[None, :]
            - 2.0 * batch @ references.T
        )
        if count == len(references):
            result[start : start + len(batch)] = np.argsort(distances, axis=1)[:, :count]
        else:
            result[start : start + len(batch)] = np.argpartition(distances, count - 1, axis=1)[:, :count]
    return result


def adjust_color_temperature(image: Image.Image, amount: float) -> Image.Image:
    """Apply a small deterministic warm/cool white-balance shift in [-1, 1]."""
    amount = max(-1.0, min(1.0, float(amount)))
    if abs(amount) < 1e-6:
        return image
    rgba = np.asarray(image.convert("RGBA"), dtype=np.float32).copy()
    # Warmth adds red and removes blue; cooling performs the inverse. Green is
    # nudged slightly to avoid an artificial magenta cast at stronger settings.
    rgba[..., 0] *= 1.0 + amount * 0.18
    rgba[..., 1] *= 1.0 + amount * 0.025
    rgba[..., 2] *= 1.0 - amount * 0.18
    return Image.fromarray(np.clip(rgba, 0, 255).astype(np.uint8), "RGBA")


def prepare_image(
    image: Image.Image, width: int, height: int, profile: GenerationProfile, *, filtered: bool = True,
) -> Image.Image:
    image = ImageOps.exif_transpose(image).convert("RGBA")
    if profile.crop_rect:
        left, top, right, bottom = (float(value) for value in profile.crop_rect)
        left, top = max(0.0, min(0.99, left)), max(0.0, min(0.99, top))
        right, bottom = max(left + 0.01, min(1.0, right)), max(top + 0.01, min(1.0, bottom))
        x0, y0 = round(left * image.width), round(top * image.height)
        x1, y1 = max(round(right * image.width), x0 + 1), max(round(bottom * image.height), y0 + 1)
        image = image.crop((x0, y0, x1, y1))
    if profile.rotation % 360:
        image = image.rotate(-profile.rotation, expand=True)
    if profile.mirror_horizontal:
        image = ImageOps.mirror(image)
    image = ImageEnhance.Brightness(image).enhance(profile.brightness)
    image = ImageEnhance.Contrast(image).enhance(profile.contrast)
    image = ImageEnhance.Color(image).enhance(profile.saturation)
    image = adjust_color_temperature(image, profile.color_temperature)
    if profile.remove_background:
        image = remove_edge_background(image, profile.background_tolerance)
    if filtered and profile.image_type in {"照片", "真人", "自动"}:
        image = image.filter(__import__("PIL.ImageFilter", fromlist=["ImageFilter"]).GaussianBlur(0.45))
        resample = Image.Resampling.BOX
    elif profile.image_type == "原生像素画":
        resample = Image.Resampling.NEAREST
    else:
        resample = Image.Resampling.BOX
    if profile.fit_mode == "完整显示（空白补边）":
        contained = ImageOps.contain(image, (width, height), method=resample)
        result = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        result.alpha_composite(contained, ((width - contained.width) // 2, (height - contained.height) // 2))
        return result
    return ImageOps.fit(image, (width, height), method=resample, centering=(0.5, 0.5))


def _sample_cells(image: Image.Image, width: int, height: int, profile: GenerationProfile) -> np.ndarray:
    return np.asarray(prepare_image(image, width, height, profile), dtype=np.uint8)


def prepare_reference(path: str | Path, width: int, height: int, profile: GenerationProfile) -> Image.Image:
    with Image.open(path) as image:
        return prepare_image(image, width, height, profile, filtered=False).copy()


def _nearest_grid(pixels: np.ndarray, palette: Palette) -> tuple[PatternGrid, np.ndarray]:
    colors = palette.colors
    if not colors:
        raise ValueError("色板为空")
    palette_rgb = palette.rgb_values
    palette_ok = palette.oklab_values
    pixel_ok = srgb_to_oklab(pixels[..., :3])
    flat_pixels = pixel_ok.reshape(-1, 3)
    alpha = pixels[..., 3].reshape(-1)
    candidate_count = min(5, len(colors))
    candidates = _nearest_candidates(flat_pixels, palette_ok, candidate_count)
    pixel_lab = srgb_to_lab(pixels[..., :3]).reshape(-1, 3)
    candidate_delta = delta_e_ciede2000(pixel_lab[:, None, :], palette.lab_values[candidates])
    best = np.argmin(candidate_delta, axis=1)
    indices = candidates[np.arange(len(candidates)), best]
    distances = candidate_delta[np.arange(len(candidates)), best]
    cells = [None if alpha[i] < 32 else colors[int(index)].id for i, index in enumerate(indices)]
    return PatternGrid(pixels.shape[1], pixels.shape[0], cells), distances[alpha >= 32]


def _grid_mean_distance(pixels: np.ndarray, grid: PatternGrid, palette: Palette) -> float:
    lookup = palette.by_id(); opaque = pixels[..., 3].reshape(-1) >= 32
    valid = opaque & np.asarray([value in lookup for value in grid.cells], dtype=bool)
    if not np.any(valid): return 0.0
    pixel_lab = srgb_to_lab(pixels[..., :3]).reshape(-1, 3)[valid]
    color_lab = srgb_to_lab(np.asarray([lookup[grid.cells[index]].rgb for index in np.flatnonzero(valid)]))
    return float(np.mean(delta_e_ciede2000(pixel_lab, color_lab)))


def isolated_count(grid: PatternGrid) -> int:
    count = 0
    for y in range(grid.height):
        for x in range(grid.width):
            value = grid.get(x, y)
            if value is None:
                continue
            same = 0
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < grid.width and 0 <= ny < grid.height and grid.get(nx, ny) == value:
                    same += 1
            count += same == 0
    return count


def generate_pattern(
    image_path: str | Path,
    width: int,
    height: int,
    palette: Palette,
    profile: GenerationProfile,
) -> GenerationResult:
    with Image.open(image_path) as image:
        pixels = _sample_cells(image, width, height, profile)
    use_dither = profile.dither_strength > 0 and profile.image_type in {"自动", "照片", "真人"}
    if use_dither:
        method = "atkinson" if profile.image_type == "真人" else "floyd-steinberg"
        grid, distances = error_diffusion(pixels, palette, method=method, strength=profile.dither_strength)
    else:
        grid, distances = _nearest_grid(pixels, palette)
    # Transparent pixels represent intentional empty cells, including padding
    # from the complete-image fit mode. Cleanup must not grow colors into them.
    opaque = pixels[..., 3].reshape(-1) >= 32
    for index in np.flatnonzero(~opaque):
        grid.cells[int(index)] = None

    counts = grid.counts()
    return GenerationResult(
        grid=grid,
        metrics=GenerationMetrics(
            total_beads=sum(counts.values()), colors_used=len(counts),
            isolated_cells=isolated_count(grid), mean_distance=_grid_mean_distance(pixels, grid, palette),
        ),
        profile=profile,
    )
