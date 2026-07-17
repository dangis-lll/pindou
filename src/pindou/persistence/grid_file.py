from __future__ import annotations

import csv
import json
from pathlib import Path

from pindou.core.models import Palette, PatternGrid


def _resolve_cell(value: object, palette: Palette) -> str | None:
    text = str(value or "").strip()
    if not text or text.lower() in {"none", "null", "-", "空"}: return None
    by_id = palette.by_id()
    if text in by_id: return text
    matches = [color.id for color in palette.colors if color.code.upper() == text.upper()]
    if len(matches) == 1: return matches[0]
    raise ValueError(f"当前色板中找不到色号：{text}")


def load_grid(path: str | Path, palette: Palette) -> PatternGrid:
    source = Path(path)
    if source.suffix.lower() == ".json":
        raw = json.loads(source.read_text(encoding="utf-8-sig"))
        width, height = int(raw["width"]), int(raw["height"])
        raw_cells = raw["cells"]
        if raw_cells and isinstance(raw_cells[0], list): raw_cells = [value for row in raw_cells for value in row]
        cells = [_resolve_cell(value, palette) for value in raw_cells]
        return PatternGrid(width, height, cells)
    if source.suffix.lower() == ".csv":
        with source.open("r", encoding="utf-8-sig", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        if not rows: raise ValueError("CSV 图纸为空")
        width = max(len(row) for row in rows)
        cells = [_resolve_cell(row[x] if x < len(row) else "", palette) for row in rows for x in range(width)]
        return PatternGrid(width, len(rows), cells)
    raise ValueError("只支持 JSON 或 CSV 图纸")


def save_grid(grid: PatternGrid, palette: Palette, path: str | Path) -> Path:
    destination = Path(path); lookup = palette.by_id()
    codes = [lookup[value].code if value in lookup else "" for value in grid.cells]
    if destination.suffix.lower() == ".csv":
        with destination.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            for y in range(grid.height): writer.writerow(codes[y * grid.width:(y + 1) * grid.width])
    else:
        if destination.suffix.lower() != ".json": destination = destination.with_suffix(".json")
        rows = [codes[y * grid.width:(y + 1) * grid.width] for y in range(grid.height)]
        destination.write_text(json.dumps({
            "brand": palette.brand, "width": grid.width, "height": grid.height, "cells": rows,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    return destination
