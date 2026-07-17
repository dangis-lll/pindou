from __future__ import annotations

from pindou.core.build import toggle_completed_region
from pindou.core.models import PatternGrid


def test_toggle_completed_region_only_changes_current_color() -> None:
    grid = PatternGrid(3, 2, ["X:A", "X:B", "X:A", "X:A", None, "X:B"])
    completed: set[int] = set()
    changed = toggle_completed_region(grid, "X:A", completed, (0, 0), (1, 1))
    assert changed == {0, 3}
    assert completed == {0, 3}
    toggle_completed_region(grid, "X:A", completed, (0, 0), (1, 1))
    assert completed == set()
