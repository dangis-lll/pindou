from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .color_space import delta_e_ciede2000, srgb_to_lab
from .models import Inventory, Palette, PatternGrid


@dataclass(frozen=True, slots=True)
class PaletteReduction:
    grid: PatternGrid
    selected_colors: tuple[str, ...]
    changed_cells: int


def reduce_palette_colors(
    grid: PatternGrid,
    palette: Palette,
    maximum: int,
    *,
    inventory: Inventory | None = None,
    activation_cost: float = 0.0,
    shortage_cost: float = 8.0,
    rare_color_cost: float = 2.0,
) -> PaletteReduction:
    """Greedy weighted facility-location quantization in CIE Lab space.

    Demand points are colors currently present in the grid; facilities are all
    real colors in the selected bead palette. The objective combines perceptual
    error, opening another color, low-use colors, and inventory shortage.
    """
    maximum = max(1, int(maximum))
    counts = grid.counts()
    if not counts:
        return PaletteReduction(grid.copy(), (), 0)
    lookup = palette.by_id()
    demand_ids = [color_id for color_id in counts if color_id in lookup]
    if not demand_ids:
        return PaletteReduction(grid.copy(), (), 0)
    candidates = palette.colors
    if not candidates:
        raise ValueError("色板为空")
    if len(demand_ids) <= maximum and inventory is None and activation_cost <= 0:
        return PaletteReduction(grid.copy(), tuple(demand_ids), 0)

    weights = np.asarray([counts[color_id] for color_id in demand_ids], dtype=np.float64)
    demand_lab = srgb_to_lab(np.asarray([lookup[color_id].rgb for color_id in demand_ids]))
    candidate_lab = palette.lab_values
    distances = delta_e_ciede2000(demand_lab[:, None, :], candidate_lab[None, :, :])
    total = float(weights.sum())
    opening_penalty = max(0.0, activation_cost) * total
    availability = np.asarray([
        inventory.available(color.id) if inventory is not None else total
        for color in candidates
    ], dtype=np.float64)

    def evaluate(selected: list[int]) -> tuple[float, np.ndarray]:
        local = distances[:, selected]
        assignment = np.argmin(local, axis=1)
        minimum = local[np.arange(len(demand_ids)), assignment]
        cost = float(np.dot(weights, minimum)) + opening_penalty * len(selected)
        demand_by_color = np.bincount(assignment, weights=weights, minlength=len(selected))
        if inventory is not None:
            selected_available = availability[np.asarray(selected)]
            cost += float(np.maximum(0.0, demand_by_color - selected_available).sum()) * shortage_cost
        # Discourage opening a color for only a handful of beads.
        cost += float(np.maximum(0.0, 3.0 - demand_by_color).sum()) * rare_color_cost
        return cost, assignment

    best_first = min(range(len(candidates)), key=lambda index: evaluate([index])[0])
    selected = [best_first]
    current_cost, assignment = evaluate(selected)
    while len(selected) < min(maximum, len(candidates)):
        best_candidate: int | None = None; best_cost = current_cost; best_assignment = assignment
        for candidate in range(len(candidates)):
            if candidate in selected: continue
            candidate_cost, candidate_assignment = evaluate(selected + [candidate])
            if candidate_cost < best_cost - 1e-9:
                best_candidate, best_cost, best_assignment = candidate, candidate_cost, candidate_assignment
        if best_candidate is None: break
        selected.append(best_candidate); current_cost, assignment = best_cost, best_assignment

    replacements = {
        demand_id: candidates[selected[int(assignment[index])]].id
        for index, demand_id in enumerate(demand_ids)
    }
    cells = [replacements.get(value, value) for value in grid.cells]
    changed = sum(before != after for before, after in zip(grid.cells, cells))
    return PaletteReduction(
        PatternGrid(grid.width, grid.height, cells),
        tuple(candidates[index].id for index in selected),
        changed,
    )
