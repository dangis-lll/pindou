from __future__ import annotations

import json

from pindou.core.inventory_io import load_inventory_csv, save_inventory_csv
from pindou.core.models import Inventory, InventoryItem, Palette, PaletteColor
from pindou.palettes import BRANDS, get_palette, get_palette_set, get_palette_sets, palette_diagnostics
from pindou.palettes.io import load_palette, save_palette, validate_palette
from pindou.palettes.editing import add_palette_color, migrate_inventory_color, remove_palette_color, replace_palette_color


def test_full_builtin_palettes_are_available() -> None:
    counts = {brand: len(get_palette(brand).colors) for brand in BRANDS}
    assert counts["MARD"] == 291
    assert counts["COCO"] == 291
    assert counts["PANPAN"] == 291
    assert counts["MiXiaoWo"] == 291
    assert counts["MANMAN"] >= 289
    assert palette_diagnostics("MANMAN")
    for brand in BRANDS:
        errors, _ = validate_palette(get_palette(brand))
        assert errors == []


def test_builtin_palette_quantity_sets_are_real_subsets() -> None:
    sets = get_palette_sets("MARD")
    assert len(sets) == 1
    assert sets[0].name == "全部 291 色"
    assert len(sets[0].color_codes) == 291
    palette = get_palette_set("MARD", "全部 291 色")
    assert len(palette.colors) == 291
    assert palette.set_name == "全部 291 色"


def test_palette_json_and_csv_round_trip(tmp_path) -> None:
    palette = Palette("TEST", [PaletteColor("TEST", "A1", "蓝色", "#336699", verified=True)])
    json_path = save_palette(palette, tmp_path / "palette.json")
    csv_path = save_palette(palette, tmp_path / "palette.csv")
    assert load_palette(json_path).colors[0].verified is True
    assert load_palette(csv_path).colors[0].display_hex == "#336699"


def test_palette_rejects_duplicate_codes(tmp_path) -> None:
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"brand": "X", "colors": [
        {"brand": "X", "code": "1", "display_hex": "#FFFFFF"},
        {"brand": "X", "code": "1", "display_hex": "#000000"},
    ]}), encoding="utf-8")
    try:
        load_palette(path)
    except ValueError as error:
        assert "重复色号" in str(error)
    else:
        raise AssertionError("duplicate palette code was accepted")


def test_inventory_csv_round_trip(tmp_path) -> None:
    palette = Palette("TEST", [PaletteColor("TEST", "A1", "蓝色", "#336699")])
    inventory = Inventory("工作室", {"TEST:A1": InventoryItem("TEST:A1", 731, 12, 500, "补货")})
    path = save_inventory_csv(inventory, palette, tmp_path / "inventory.csv")
    restored = Inventory("工作室")
    changed, warnings = load_inventory_csv(restored, palette, path)
    assert changed == 1 and warnings == []
    assert restored.items["TEST:A1"].available == 719


def test_palette_add_replace_remove_and_inventory_migration() -> None:
    original = Palette("TEST", [PaletteColor("TEST", "A", "红", "#FF0000")])
    added = add_palette_color(original, PaletteColor("TEST", "B", "蓝", "#0000FF"))
    assert [color.code for color in added.colors] == ["A", "B"]
    replaced = replace_palette_color(added, "TEST:A", PaletteColor("TEST", "A2", "深红", "#EE0000"))
    inventory = Inventory("盒子", {"TEST:A": InventoryItem("TEST:A", 80, 3, 500, "旧备注")})
    migrate_inventory_color(inventory, "TEST:A", "TEST:A2")
    assert inventory.items["TEST:A2"].quantity == 80
    assert "TEST:A" not in inventory.items
    removed = remove_palette_color(replaced, "TEST:B")
    assert [color.code for color in removed.colors] == ["A2"]


def test_palette_edit_rejects_duplicate_code() -> None:
    palette = Palette("TEST", [PaletteColor("TEST", "A", "A", "#000000"), PaletteColor("TEST", "B", "B", "#FFFFFF")])
    try:
        replace_palette_color(palette, "TEST:B", PaletteColor("TEST", "A", "重复", "#777777"))
    except ValueError as error:
        assert "重复色号" in str(error)
    else:
        raise AssertionError("duplicate edited code was accepted")
