from __future__ import annotations

import numpy as np

from .color_space import delta_e_ciede2000, srgb_to_lab
from .models import Inventory, InventoryItem, Palette, PatternGrid, PatternProject


def reserve_project(project: PatternProject, inventory: Inventory) -> None:
    if project.inventory_deducted: raise ValueError("该项目已经扣减过库存")
    if project.inventory_reservation:
        if project.inventory_profile == inventory.name: return
        raise ValueError(f"项目已在库存方案“{project.inventory_profile}”中预留")
    counts = project.grid.counts()
    shortage = {color: amount - inventory.available(color) for color, amount in counts.items() if amount > inventory.available(color)}
    if shortage:
        total = sum(shortage.values()); raise ValueError(f"库存不足，仍缺 {total} 颗，无法完整预留")
    for color_id, amount in counts.items():
        item = inventory.items.setdefault(color_id, InventoryItem(color_id))
        item.reserved += amount
    project.inventory_profile = inventory.name; project.inventory_reservation = counts.copy(); project.touch()


def release_project(project: PatternProject, inventory: Inventory) -> None:
    if not project.inventory_reservation: return
    if project.inventory_profile != inventory.name:
        raise ValueError(f"请切换到库存方案“{project.inventory_profile}”后再释放")
    for color_id, amount in project.inventory_reservation.items():
        item = inventory.items.get(color_id)
        if item: item.reserved = max(0, item.reserved - amount)
    project.inventory_reservation.clear(); project.inventory_profile = ""; project.touch()


def deduct_project(project: PatternProject, inventory: Inventory) -> None:
    if project.inventory_deducted: raise ValueError("该项目已经扣减过库存")
    counts = project.inventory_reservation or project.grid.counts()
    if project.inventory_reservation and project.inventory_profile != inventory.name:
        raise ValueError(f"请切换到库存方案“{project.inventory_profile}”后再扣减")
    shortage = {color: amount - inventory.items.get(color, InventoryItem(color)).quantity for color, amount in counts.items() if amount > inventory.items.get(color, InventoryItem(color)).quantity}
    if shortage: raise ValueError(f"实际库存不足，仍缺 {sum(shortage.values())} 颗")
    for color_id, amount in counts.items():
        item = inventory.items.setdefault(color_id, InventoryItem(color_id))
        item.quantity -= amount
        if project.inventory_reservation: item.reserved = max(0, item.reserved - amount)
    project.inventory_reservation.clear(); project.inventory_profile = inventory.name
    project.inventory_deducted = True; project.touch()


def repair_inventory_shortage(
    grid: PatternGrid, palette: Palette, inventory: Inventory,
) -> tuple[PatternGrid, int, int]:
    """Greedily remap excess cells to perceptually nearest colors with free stock."""
    counts = grid.counts(); lookup = palette.by_id(); result = grid.copy()
    capacity = {
        color.id: max(0, inventory.available(color.id) - counts.get(color.id, 0))
        for color in palette.colors
    }
    shortages = {
        color_id: max(0, amount - inventory.available(color_id))
        for color_id, amount in counts.items()
    }
    replaced = 0; unresolved = 0
    lab = {color.id: srgb_to_lab(np.asarray([color.rgb]))[0] for color in palette.colors}
    for source_id, needed in shortages.items():
        if needed <= 0 or source_id not in lab: continue
        indices = [index for index, value in enumerate(result.cells) if value == source_id][-needed:]
        for index in indices:
            candidates = [color_id for color_id, amount in capacity.items() if amount > 0 and color_id in lab]
            if not candidates:
                unresolved += 1; continue
            candidate_lab = np.asarray([lab[color_id] for color_id in candidates])
            distances = delta_e_ciede2000(lab[source_id][None, :], candidate_lab)
            target = candidates[int(np.argmin(distances))]
            result.cells[index] = target; capacity[target] -= 1; replaced += 1
    return result, replaced, unresolved
