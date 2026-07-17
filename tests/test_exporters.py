from __future__ import annotations

import csv

from PIL import Image
from PySide6.QtWidgets import QApplication

from pindou.core.models import BoardSpec, Inventory, InventoryItem, PatternGrid, PatternProject
from pindou.exporters import export_pattern_pdf, export_pattern_png, export_usage_csv, export_usage_xlsx
from pindou.palettes import get_palette


def sample_project() -> tuple[PatternProject, object, Inventory]:
    palette = get_palette("MARD")
    first, second = palette.colors[:2]
    grid = PatternGrid(2, 2, [first.id, first.id, second.id, None])
    project = PatternProject("测试图纸", BoardSpec(columns=2, rows=2), "MARD", grid)
    inventory = Inventory("工作室", {
        first.id: InventoryItem(first.id, quantity=1),
        second.id: InventoryItem(second.id, quantity=20),
    })
    return project, palette, inventory


def test_png_and_pdf_export(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    project, palette, _ = sample_project()
    png = export_pattern_png(project, palette, tmp_path / "pattern", show_codes=True, cell_pixels=30)
    pdf = export_pattern_pdf(project, palette, tmp_path / "pattern")
    with Image.open(png) as image:
        assert image.width > 60 and image.height > 60
    assert pdf.read_bytes().startswith(b"%PDF")
    assert app is not None


def test_usage_exports_include_shortage(tmp_path) -> None:
    project, palette, inventory = sample_project()
    csv_path = export_usage_csv(project, palette, inventory, tmp_path / "usage.csv")
    xlsx_path = export_usage_xlsx(project, palette, inventory, tmp_path / "usage.xlsx")
    with csv_path.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert rows[0]["used"] == "2"
    assert rows[0]["missing"] == "1"
    assert rows[0]["packs_to_buy"] == "1"
    assert rows[0]["purchase_quantity"] == "1000"
    assert xlsx_path.stat().st_size > 1000


def test_usage_export_counts_project_owned_reservation_as_available() -> None:
    project, palette, inventory = sample_project(); first = palette.colors[0]
    inventory.items[first.id].quantity = 2; inventory.items[first.id].reserved = 2
    project.inventory_profile = inventory.name; project.inventory_reservation = {first.id: 2}
    from pindou.exporters.usage_export import usage_rows
    row = next(item for item in usage_rows(project, palette, inventory) if item["code"] == first.code)
    assert row["available"] == 2
    assert row["missing"] == 0
