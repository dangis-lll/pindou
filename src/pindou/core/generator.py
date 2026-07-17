from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageOps
from scipy import ndimage
from scipy.spatial import cKDTree

from .cleanup import remove_dominant_border_region, remove_small_components
from .color_space import delta_e_ciede2000, srgb_to_lab, srgb_to_oklab
from .dithering import error_diffusion
from .models import GenerationProfile, Inventory, Palette, PatternGrid
from .quantization import reduce_palette_colors


@dataclass(slots=True)
class GenerationMetrics:
    total_beads: int
    colors_used: int
    missing_beads: int
    isolated_cells: int
    mean_distance: float


@dataclass(slots=True)
class GenerationResult:
    target: str
    grid: PatternGrid
    metrics: GenerationMetrics
    profile: GenerationProfile


def remove_edge_background(image: Image.Image, tolerance: float = 28.0) -> Image.Image:
    """Remove background-like pixels connected to the image boundary."""
    rgba = np.asarray(image.convert("RGBA"), dtype=np.uint8).copy()
    rgb = rgba[..., :3].astype(np.float64)
    border = np.concatenate((rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]), axis=0)
    reference = np.median(border, axis=0)
    candidate = np.linalg.norm(rgb - reference, axis=2) <= tolerance
    labels, _ = ndimage.label(candidate, structure=np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]]))
    edge_labels = np.unique(np.concatenate((labels[0], labels[-1], labels[:, 0], labels[:, -1])))
    edge_labels = edge_labels[edge_labels != 0]
    rgba[..., 3][np.isin(labels, edge_labels)] = 0
    return Image.fromarray(rgba, "RGBA")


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
    if profile.rotation % 360:
        image = image.rotate(-profile.rotation, expand=True)
    if profile.mirror_horizontal:
        image = ImageOps.mirror(image)
    if profile.crop_rect:
        left, top, right, bottom = (float(value) for value in profile.crop_rect)
        left, top = max(0.0, min(0.99, left)), max(0.0, min(0.99, top))
        right, bottom = max(left + 0.01, min(1.0, right)), max(top + 0.01, min(1.0, bottom))
        x0, y0 = round(left * image.width), round(top * image.height)
        x1, y1 = max(round(right * image.width), x0 + 1), max(round(bottom * image.height), y0 + 1)
        image = image.crop((x0, y0, x1, y1))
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


def _allowed_colors(
    palette: Palette, profile: GenerationProfile, inventory: Inventory | None
) -> list:
    colors = palette.colors
    if inventory and profile.inventory_policy in {"仅用有库存色", "严格不超库存"}:
        colors = [color for color in colors if inventory.available(color.id) > 0]
    if not colors:
        raise ValueError("当前库存策略下没有可用颜色")
    return colors


def _strict_color_candidates(
    pixels: np.ndarray, palette: Palette, colors: list,
    profile: GenerationProfile, inventory: Inventory,
) -> list:
    maximum = max(1, min(profile.max_colors, len(colors)))
    if len(colors) <= maximum: return colors
    opaque = pixels[..., 3].reshape(-1) >= 32; required = int(np.count_nonzero(opaque))
    by_capacity = sorted(colors, key=lambda color: (-inventory.available(color.id), color.id))
    if sum(inventory.available(color.id) for color in by_capacity[:maximum]) < required:
        raise ValueError(f"最大 {maximum} 色的库存容量不足以容纳 {required} 颗豆，请增加颜色数或补充库存")

    candidate_ok = srgb_to_oklab(np.asarray([color.rgb for color in colors]))
    pixel_ok = srgb_to_oklab(pixels[..., :3]).reshape(-1, 3)
    nearest = cKDTree(candidate_ok).query(pixel_ok, k=1)[1]
    preview_cells = [None if not opaque[index] else colors[int(value)].id for index, value in enumerate(nearest)]
    candidate_palette = Palette(palette.brand, list(colors), palette.set_name)
    reduced = reduce_palette_colors(
        PatternGrid(pixels.shape[1], pixels.shape[0], preview_cells), candidate_palette, maximum,
        inventory=inventory, shortage_cost=1_000_000.0, rare_color_cost=0.0,
    )
    lookup = candidate_palette.by_id(); selected = [lookup[color_id] for color_id in reduced.selected_colors]
    selected_ids = {color.id for color in selected}
    capacity = sum(inventory.available(color.id) for color in selected)
    for color in by_capacity:
        if capacity >= required: break
        if color.id in selected_ids: continue
        if len(selected) < maximum:
            selected.append(color); selected_ids.add(color.id); capacity += inventory.available(color.id); continue
        weakest = min(selected, key=lambda item: (inventory.available(item.id), item.id))
        if inventory.available(color.id) > inventory.available(weakest.id):
            selected.remove(weakest); selected_ids.remove(weakest.id); capacity -= inventory.available(weakest.id)
            selected.append(color); selected_ids.add(color.id); capacity += inventory.available(color.id)
    if capacity < required:
        raise ValueError("严格库存限色无法找到可行组合，请增加最大颜色数")
    return selected


def _nearest_grid(
    pixels: np.ndarray, palette: Palette, profile: GenerationProfile,
    inventory: Inventory | None,
) -> tuple[PatternGrid, np.ndarray]:
    colors = _allowed_colors(palette, profile, inventory)
    if profile.inventory_policy == "严格不超库存" and inventory is not None:
        colors = _strict_color_candidates(pixels, palette, colors, profile, inventory)
    palette_rgb = palette.rgb_values if colors is palette.colors else np.array([color.rgb for color in colors], dtype=np.uint8)
    palette_ok = palette.oklab_values if colors is palette.colors else srgb_to_oklab(palette_rgb)
    pixel_ok = srgb_to_oklab(pixels[..., :3])
    flat_pixels = pixel_ok.reshape(-1, 3)
    alpha = pixels[..., 3].reshape(-1)
    tree = cKDTree(palette_ok)
    if profile.inventory_policy != "严格不超库存" or inventory is None:
        candidate_count = min(5, len(colors))
        _, candidates = tree.query(flat_pixels, k=candidate_count)
        if candidate_count == 1: candidates = candidates[:, None]
        pixel_lab = srgb_to_lab(pixels[..., :3]).reshape(-1, 3)
        palette_lab = palette.lab_values if colors is palette.colors else srgb_to_lab(palette_rgb)
        candidate_delta = delta_e_ciede2000(pixel_lab[:, None, :], palette_lab[candidates])
        best = np.argmin(candidate_delta, axis=1)
        indices = candidates[np.arange(len(candidates)), best]
        distances = candidate_delta[np.arange(len(candidates)), best]
        cells = [None if alpha[i] < 32 else colors[int(index)].id for i, index in enumerate(indices)]
        return PatternGrid(pixels.shape[1], pixels.shape[0], cells), distances[alpha >= 32]

    opaque_count = int(np.count_nonzero(alpha >= 32))
    remaining = np.array([inventory.available(color.id) for color in colors], dtype=np.int64)
    if opaque_count > int(remaining.sum()):
        raise ValueError(f"严格库存模式需要 {opaque_count} 颗，但当前可用库存只有 {int(remaining.sum())} 颗")
    candidate_count = min(12, len(colors))
    candidate_distances, candidate_indices = tree.query(flat_pixels, k=candidate_count)
    if candidate_count == 1:
        candidate_distances = candidate_distances[:, None]
        candidate_indices = candidate_indices[:, None]
    cells: list[str | None] = []
    selected_distances: list[float] = []
    for position, sample in enumerate(flat_pixels):
        if alpha[position] < 32:
            cells.append(None); continue
        chosen = -1; chosen_distance = 0.0
        for distance, index in zip(candidate_distances[position], candidate_indices[position]):
            index = int(index)
            if remaining[index] > 0:
                chosen, chosen_distance = index, float(distance); break
        if chosen < 0:
            available_indices = np.flatnonzero(remaining > 0)
            local_distances = np.linalg.norm(palette_ok[available_indices] - sample, axis=1)
            local = int(np.argmin(local_distances))
            chosen = int(available_indices[local]); chosen_distance = float(local_distances[local])
        remaining[chosen] -= 1
        cells.append(colors[chosen].id); selected_distances.append(chosen_distance)
    return PatternGrid(pixels.shape[1], pixels.shape[0], cells), np.asarray(selected_distances)


def _cleanup(grid: PatternGrid, passes: int = 1) -> PatternGrid:
    result = grid.copy()
    for _ in range(passes):
        source = result.cells.copy()
        for y in range(grid.height):
            for x in range(grid.width):
                index = y * grid.width + x
                current = source[index]
                neighbors: list[str] = []
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        nx, ny = x + dx, y + dy
                        if (dx or dy) and 0 <= nx < grid.width and 0 <= ny < grid.height:
                            value = source[ny * grid.width + nx]
                            if value is not None:
                                neighbors.append(value)
                if not neighbors:
                    continue
                majority = max(set(neighbors), key=neighbors.count)
                if current != majority and neighbors.count(majority) >= 5:
                    result.cells[index] = majority
    return result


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
    inventory: Inventory | None = None,
) -> GenerationResult:
    with Image.open(image_path) as image:
        pixels = _sample_cells(image, width, height, profile)
    use_dither = (
        profile.target == "还原" and profile.dither_strength > 0
        and profile.image_type in {"自动", "照片", "真人"}
        and profile.inventory_policy not in {"仅用有库存色", "严格不超库存"}
    )
    if use_dither:
        method = "atkinson" if profile.image_type == "真人" else "floyd-steinberg"
        grid, distances = error_diffusion(pixels, palette, method=method, strength=profile.dither_strength)
    else:
        grid, distances = _nearest_grid(pixels, palette, profile, inventory)
    # Unconstrained cleanup can increase a color's count. Strict assignment is
    # already optimized per cell, so keep it intact to preserve the hard limit.
    if profile.inventory_policy != "严格不超库存":
        if profile.target == "干净":
            grid = _cleanup(grid, passes=1)
            grid, _ = remove_small_components(grid, maximum_size=2)
            reduction = reduce_palette_colors(
                grid, palette, profile.max_colors,
                inventory=inventory if profile.inventory_policy != "忽略库存" else None,
                activation_cost=0.18, shortage_cost=8.0,
            )
            grid = reduction.grid
        elif profile.target == "省豆":
            grid, _ = remove_dominant_border_region(grid)
            grid = _cleanup(grid, passes=2)
            grid, _ = remove_small_components(grid, maximum_size=3)
            reduction = reduce_palette_colors(
                grid, palette, max(2, profile.max_colors),
                inventory=inventory if profile.inventory_policy != "忽略库存" else None,
                activation_cost=0.65, shortage_cost=12.0, rare_color_cost=5.0,
            )
            grid = reduction.grid
        else:
            grid = reduce_palette_colors(
                grid, palette, max(2, profile.max_colors),
                inventory=inventory if profile.inventory_policy != "忽略库存" else None,
            ).grid

    # Transparent pixels represent intentional empty cells, including padding
    # from the complete-image fit mode. Cleanup must not grow colors into them.
    opaque = pixels[..., 3].reshape(-1) >= 32
    for index in np.flatnonzero(~opaque):
        grid.cells[int(index)] = None

    counts = grid.counts()
    missing = 0
    if inventory and profile.inventory_policy == "允许缺货并生成采购清单":
        missing = sum(max(0, amount - inventory.available(color)) for color, amount in counts.items())
    if inventory and profile.inventory_policy == "严格不超库存":
        short = {color: amount - inventory.available(color) for color, amount in counts.items() if amount > inventory.available(color)}
        if short:
            raise ValueError("严格库存模式下库存不足，请降低尺寸或补充库存")
    return GenerationResult(
        target=profile.target,
        grid=grid,
        metrics=GenerationMetrics(
            total_beads=sum(counts.values()), colors_used=len(counts), missing_beads=missing,
            isolated_cells=isolated_count(grid), mean_distance=_grid_mean_distance(pixels, grid, palette),
        ),
        profile=profile,
    )


def adjusted_preview(path: str | Path, brightness: float, contrast: float, saturation: float) -> Image.Image:
    image = ImageOps.exif_transpose(Image.open(path)).convert("RGBA")
    image = ImageEnhance.Brightness(image).enhance(brightness)
    image = ImageEnhance.Contrast(image).enhance(contrast)
    return ImageEnhance.Color(image).enhance(saturation)
