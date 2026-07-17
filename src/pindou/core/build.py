from __future__ import annotations

from .models import PatternGrid


def toggle_completed_region(
    grid: PatternGrid, color_id: str, completed_cells: set[int],
    start: tuple[int, int], end: tuple[int, int],
) -> set[int]:
    """Toggle all cells of one color inside an inclusive rectangular region."""
    x0, x1 = sorted((start[0], end[0])); y0, y1 = sorted((start[1], end[1]))
    targets = {
        grid.index(x, y)
        for y in range(max(0, y0), min(grid.height - 1, y1) + 1)
        for x in range(max(0, x0), min(grid.width - 1, x1) + 1)
        if grid.get(x, y) == color_id
    }
    if targets and targets.issubset(completed_cells):
        completed_cells.difference_update(targets)
    else:
        completed_cells.update(targets)
    return targets
