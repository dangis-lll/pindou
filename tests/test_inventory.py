from __future__ import annotations

from pindou.core.inventory import deduct_project, release_project, repair_inventory_shortage, reserve_project
from pindou.core.models import BoardSpec, Inventory, InventoryItem, Palette, PaletteColor, PatternGrid, PatternProject


def sample() -> tuple[PatternProject, Inventory]:
    project = PatternProject("测试", BoardSpec(columns=2, rows=1), "X", PatternGrid(2, 1, ["X:A", "X:A"]))
    inventory = Inventory("工作室", {"X:A": InventoryItem("X:A", quantity=7)})
    return project, inventory


def test_reserve_release_and_deduct() -> None:
    project, inventory = sample()
    reserve_project(project, inventory)
    assert inventory.items["X:A"].reserved == 2
    assert inventory.available("X:A") == 5
    release_project(project, inventory)
    assert inventory.items["X:A"].reserved == 0
    reserve_project(project, inventory); deduct_project(project, inventory)
    assert inventory.items["X:A"].quantity == 5
    assert inventory.items["X:A"].reserved == 0
    assert project.inventory_deducted is True


def test_reservation_rejects_shortage() -> None:
    project, inventory = sample(); inventory.items["X:A"].quantity = 1
    try: reserve_project(project, inventory)
    except ValueError as error: assert "缺 1 颗" in str(error)
    else: raise AssertionError("short inventory was reserved")


def test_shortage_repair_uses_only_remaining_capacity() -> None:
    red = PaletteColor("X", "R", "红", "#FF0000"); orange = PaletteColor("X", "O", "橙", "#F08020")
    palette = Palette("X", [red, orange]); grid = PatternGrid(3, 1, [red.id] * 3)
    inventory = Inventory("盒子", {
        red.id: InventoryItem(red.id, quantity=1), orange.id: InventoryItem(orange.id, quantity=2),
    })
    result, replaced, unresolved = repair_inventory_shortage(grid, palette, inventory)
    assert replaced == 2 and unresolved == 0
    assert result.counts() == {red.id: 1, orange.id: 2}
