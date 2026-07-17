from __future__ import annotations

import csv
import math
from pathlib import Path

from pindou.core.models import Inventory, Palette, PatternProject


def usage_rows(project: PatternProject, palette: Palette, inventory: Inventory) -> list[dict[str, object]]:
    counts = project.grid.counts(); lookup = palette.by_id(); rows = []
    for color_id, used in sorted(counts.items(), key=lambda item: (-item[1], item[0])):
        color = lookup.get(color_id); available = inventory.available(color_id)
        if project.inventory_profile == inventory.name:
            available += project.inventory_reservation.get(color_id, 0)
        missing = max(0, used - available)
        item = inventory.items.get(color_id); pack_size = max(1, item.pack_size if item else 1000)
        packs_to_buy = math.ceil(missing / pack_size) if missing else 0
        rows.append({
            "brand": color.brand if color else color_id.split(":", 1)[0],
            "code": color.code if color else color_id,
            "name": color.name if color else "", "display_hex": color.display_hex if color else "",
            "used": used, "available": available, "missing": missing,
            "pack_size": pack_size, "packs_to_buy": packs_to_buy,
            "purchase_quantity": packs_to_buy * pack_size,
        })
    return rows


def export_usage_csv(project: PatternProject, palette: Palette, inventory: Inventory, path: str | Path) -> Path:
    destination = Path(path)
    if destination.suffix.lower() != ".csv": destination = destination.with_suffix(".csv")
    rows = usage_rows(project, palette, inventory)
    with destination.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=(
            "brand", "code", "name", "display_hex", "used", "available", "missing",
            "pack_size", "packs_to_buy", "purchase_quantity",
        ))
        writer.writeheader(); writer.writerows(rows)
    return destination


def export_usage_xlsx(project: PatternProject, palette: Palette, inventory: Inventory, path: str | Path) -> Path:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
    except ImportError as exc:
        raise RuntimeError("当前 Python 环境未安装 openpyxl，无法导出 XLSX") from exc
    destination = Path(path)
    if destination.suffix.lower() != ".xlsx": destination = destination.with_suffix(".xlsx")
    workbook = Workbook(); sheet = workbook.active; sheet.title = "用量与采购"
    headers = ("品牌", "色号", "名称", "颜色", "使用量", "可用库存", "缺货", "每包", "采购包数", "采购颗数")
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF"); cell.fill = PatternFill("solid", fgColor="2D846D"); cell.alignment = Alignment(horizontal="center")
    for row in usage_rows(project, palette, inventory):
        sheet.append((
            row["brand"], row["code"], row["name"], row["display_hex"], row["used"], row["available"], row["missing"],
            row["pack_size"], row["packs_to_buy"], row["purchase_quantity"],
        ))
        color_cell = sheet.cell(sheet.max_row, 4)
        color_cell.fill = PatternFill("solid", fgColor=str(row["display_hex"]).lstrip("#") or "FFFFFF")
    sheet.freeze_panes = "A2"; sheet.auto_filter.ref = sheet.dimensions
    for column, width in zip("ABCDEFGHIJ", (14, 14, 18, 14, 12, 12, 12, 10, 12, 12)):
        sheet.column_dimensions[column].width = width
    workbook.save(destination); return destination
