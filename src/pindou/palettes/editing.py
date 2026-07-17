from __future__ import annotations

from pindou.core.models import Inventory, InventoryItem, Palette, PaletteColor

from .io import validate_palette


def _validated(palette: Palette) -> Palette:
    errors, _ = validate_palette(palette)
    if errors: raise ValueError("；".join(errors[:8]))
    return palette


def add_palette_color(palette: Palette, color: PaletteColor) -> Palette:
    if color.brand != palette.brand: raise ValueError("新增颜色品牌必须与当前色板一致")
    return _validated(Palette(palette.brand, palette.colors + [color], f"{palette.set_name} · 已编辑"))


def replace_palette_color(palette: Palette, old_id: str, color: PaletteColor) -> Palette:
    if color.brand != palette.brand: raise ValueError("颜色品牌必须与当前色板一致")
    index = next((index for index, item in enumerate(palette.colors) if item.id == old_id), -1)
    if index < 0: raise KeyError(old_id)
    colors = list(palette.colors); colors[index] = color
    return _validated(Palette(palette.brand, colors, f"{palette.set_name} · 已编辑"))


def remove_palette_color(palette: Palette, color_id: str) -> Palette:
    colors = [color for color in palette.colors if color.id != color_id]
    if len(colors) == len(palette.colors): raise KeyError(color_id)
    return _validated(Palette(palette.brand, colors, f"{palette.set_name} · 已编辑"))


def migrate_inventory_color(inventory: Inventory, old_id: str, new_id: str) -> None:
    if old_id == new_id or old_id not in inventory.items: return
    old = inventory.items.pop(old_id); target = inventory.items.get(new_id)
    if target is None:
        old.color_id = new_id; inventory.items[new_id] = old; return
    target.quantity += old.quantity; target.reserved += old.reserved
    target.pack_size = old.pack_size or target.pack_size
    if old.note and old.note not in target.note:
        target.note = "；".join(part for part in (target.note, old.note) if part)
