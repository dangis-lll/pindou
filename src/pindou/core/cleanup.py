from __future__ import annotations

from collections import Counter, deque

import numpy as np

from .color_space import delta_e_ciede2000, srgb_to_lab
from .models import Palette, PatternGrid


def remap_grid_palette(grid: PatternGrid, source: Palette, target: Palette) -> PatternGrid:
    """Map every used source color to its closest target color using CIEDE2000."""
    if not target.colors:
        raise ValueError("目标色板为空")
    source_lookup = source.by_id(); target_lookup = target.by_id()
    target_lab = srgb_to_lab(np.asarray([color.rgb for color in target.colors]))
    exact_hex = {color.display_hex.upper(): color.id for color in target.colors}
    replacements: dict[str, str] = {}
    for color_id in grid.counts():
        if color_id in target_lookup:
            replacements[color_id] = color_id; continue
        color = source_lookup.get(color_id)
        if color is None: continue
        exact = exact_hex.get(color.display_hex.upper())
        if exact:
            replacements[color_id] = exact; continue
        source_lab = srgb_to_lab(np.asarray([color.rgb]))[0]
        distances = delta_e_ciede2000(source_lab[None, :], target_lab)
        replacements[color_id] = target.colors[int(np.argmin(distances))].id
    return PatternGrid(grid.width, grid.height, [replacements.get(value, value) for value in grid.cells])


def remove_small_components(grid: PatternGrid, maximum_size: int = 2) -> tuple[PatternGrid, int]:
    """Replace tiny 8-connected color islands with their dominant boundary color."""
    if maximum_size < 1: return grid.copy(), 0
    result = grid.copy(); visited: set[int] = set(); replaced = 0
    for start in range(len(grid.cells)):
        color = grid.cells[start]
        if color is None or start in visited: continue
        component: list[int] = []; queue = deque([start]); visited.add(start)
        while queue:
            index = queue.popleft(); component.append(index); x, y = index % grid.width, index // grid.width
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    nx, ny = x + dx, y + dy
                    if not (dx or dy) or not (0 <= nx < grid.width and 0 <= ny < grid.height): continue
                    neighbor = ny * grid.width + nx
                    if neighbor not in visited and grid.cells[neighbor] == color:
                        visited.add(neighbor); queue.append(neighbor)
        if len(component) > maximum_size: continue
        boundary: Counter[str] = Counter()
        component_set = set(component)
        for index in component:
            x, y = index % grid.width, index // grid.width
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < grid.width and 0 <= ny < grid.height:
                    neighbor = ny * grid.width + nx; value = grid.cells[neighbor]
                    if neighbor not in component_set and value is not None: boundary[value] += 1
        if boundary:
            replacement = boundary.most_common(1)[0][0]
            for index in component: result.cells[index] = replacement
            replaced += len(component)
    return result, replaced


def remove_dominant_border_region(grid: PatternGrid) -> tuple[PatternGrid, int]:
    """Clear the most common border color only where it connects to an edge."""
    border: list[str] = []
    for x in range(grid.width):
        for y in (0, grid.height - 1):
            value = grid.get(x, y)
            if value is not None: border.append(value)
    for y in range(1, grid.height - 1):
        for x in (0, grid.width - 1):
            value = grid.get(x, y)
            if value is not None: border.append(value)
    if not border: return grid.copy(), 0
    background = Counter(border).most_common(1)[0][0]
    result = grid.copy(); pending: deque[int] = deque(); visited: set[int] = set()
    for x in range(grid.width):
        for y in (0, grid.height - 1):
            index = grid.index(x, y)
            if grid.cells[index] == background and index not in visited: visited.add(index); pending.append(index)
    for y in range(grid.height):
        for x in (0, grid.width - 1):
            index = grid.index(x, y)
            if grid.cells[index] == background and index not in visited: visited.add(index); pending.append(index)
    while pending:
        index = pending.popleft(); x, y = index % grid.width, index // grid.width
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < grid.width and 0 <= ny < grid.height:
                neighbor = grid.index(nx, ny)
                if neighbor not in visited and grid.cells[neighbor] == background:
                    visited.add(neighbor); pending.append(neighbor)
    for index in visited: result.cells[index] = None
    return result, len(visited)


def remap_rare_colors(grid: PatternGrid, palette: Palette, maximum_usage: int = 2) -> tuple[PatternGrid, int, list[str]]:
    counts = grid.counts(); rare = {color_id for color_id, count in counts.items() if count <= maximum_usage}
    if not rare: return grid.copy(), 0, []
    lookup = palette.by_id(); targets = [color_id for color_id in counts if color_id not in rare and color_id in lookup]
    if not targets: targets = [color.id for color in palette.colors if color.id not in rare]
    if not targets: return grid.copy(), 0, sorted(rare)
    target_lab = srgb_to_lab(np.asarray([lookup[color_id].rgb for color_id in targets]))
    replacements: dict[str, str] = {}
    for color_id in rare:
        if color_id not in lookup: continue
        source_lab = srgb_to_lab(np.asarray([lookup[color_id].rgb]))[0]
        distances = delta_e_ciede2000(source_lab[None, :], target_lab)
        replacements[color_id] = targets[int(np.argmin(distances))]
    result = PatternGrid(grid.width, grid.height, [replacements.get(value, value) for value in grid.cells])
    changed = sum(value in replacements for value in grid.cells)
    return result, changed, sorted(replacements)
