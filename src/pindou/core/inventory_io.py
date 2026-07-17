from __future__ import annotations

import csv
from pathlib import Path

from .models import Inventory, InventoryItem, Palette

FIELDS = ("brand", "code", "name", "display_hex", "quantity", "reserved", "pack_size", "note")


def save_inventory_csv(inventory: Inventory, palette: Palette, path: str | Path) -> Path:
    destination = Path(path)
    with destination.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        for color in palette.colors:
            item = inventory.items.get(color.id, InventoryItem(color.id))
            writer.writerow({
                "brand": color.brand, "code": color.code, "name": color.name,
                "display_hex": color.display_hex, "quantity": item.quantity,
                "reserved": item.reserved, "pack_size": item.pack_size, "note": item.note,
            })
    return destination


def load_inventory_csv(inventory: Inventory, palette: Palette, path: str | Path) -> tuple[int, list[str]]:
    lookup = {(color.brand.upper(), color.code.upper()): color.id for color in palette.colors}
    changed = 0
    warnings: list[str] = []
    with Path(path).open("r", encoding="utf-8-sig", newline="") as stream:
        for line, row in enumerate(csv.DictReader(stream), 2):
            brand = str(row.get("brand") or palette.brand).strip()
            code = str(row.get("code") or "").strip()
            color_id = lookup.get((brand.upper(), code.upper()))
            if not color_id:
                warnings.append(f"第 {line} 行找不到色号 {brand}:{code}")
                continue
            try:
                quantity = max(0, int(row.get("quantity") or 0))
                reserved = max(0, int(row.get("reserved") or 0))
                pack_size = max(1, int(row.get("pack_size") or 1000))
            except ValueError:
                warnings.append(f"第 {line} 行数量字段不是整数")
                continue
            inventory.items[color_id] = InventoryItem(
                color_id, quantity, reserved, pack_size, str(row.get("note") or "")
            )
            changed += 1
    return changed, warnings

