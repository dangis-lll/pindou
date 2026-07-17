from __future__ import annotations

import csv
import json
import re
from dataclasses import asdict
from pathlib import Path

from pindou.core.models import Palette, PaletteColor

_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_FIELDS = ("brand", "code", "name", "display_hex", "series", "source", "version", "verified")


def validate_palette(palette: Palette) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    seen: set[str] = set()
    seen_hex: dict[str, str] = {}
    if not palette.brand.strip():
        errors.append("色板品牌不能为空")
    if not palette.colors:
        errors.append("色板至少需要一种颜色")
    for index, color in enumerate(palette.colors, 1):
        if not color.code.strip():
            errors.append(f"第 {index} 行缺少色号")
        if not _HEX.fullmatch(color.display_hex):
            errors.append(f"{color.code or f'第 {index} 行'} 的 HEX 无效：{color.display_hex}")
        if color.id in seen:
            errors.append(f"重复色号：{color.id}")
        seen.add(color.id)
        normalized = color.display_hex.upper()
        if normalized in seen_hex:
            warnings.append(f"{color.code} 与 {seen_hex[normalized]} 使用相同 HEX {normalized}")
        else:
            seen_hex[normalized] = color.code
    return errors, warnings


def load_palette(path: str | Path) -> Palette:
    source = Path(path)
    if source.suffix.lower() == ".json":
        raw = json.loads(source.read_text(encoding="utf-8-sig"))
        if isinstance(raw, list):
            if not raw:
                raise ValueError("JSON 色板为空")
            brand = str(raw[0].get("brand", source.stem))
            rows = raw
            set_name = source.stem
        else:
            brand = str(raw.get("brand", source.stem))
            rows = raw.get("colors", [])
            set_name = str(raw.get("set_name", source.stem))
    elif source.suffix.lower() == ".csv":
        with source.open("r", encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        if not rows:
            raise ValueError("CSV 色板为空")
        brand = str(rows[0].get("brand") or source.stem)
        set_name = source.stem
    else:
        raise ValueError("只支持 JSON 或 CSV 色板")
    colors = []
    for row in rows:
        verified = row.get("verified", False)
        colors.append(PaletteColor(
            brand=str(row.get("brand") or brand).strip(), code=str(row.get("code", "")).strip(),
            name=str(row.get("name") or row.get("code", "")).strip(),
            display_hex=str(row.get("display_hex", "")).strip().upper(),
            series=str(row.get("series", "自定义")), source=str(row.get("source", source)),
            version=str(row.get("version", "1")),
            verified=verified is True or str(verified).lower() in {"1", "true", "yes", "是"},
        ))
    palette = Palette(brand=brand, colors=colors, set_name=set_name)
    errors, _ = validate_palette(palette)
    if errors:
        raise ValueError("；".join(errors[:8]))
    return palette


def save_palette(palette: Palette, path: str | Path) -> Path:
    destination = Path(path)
    rows = [asdict(color) for color in palette.colors]
    if destination.suffix.lower() == ".csv":
        with destination.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=_FIELDS)
            writer.writeheader(); writer.writerows(rows)
    else:
        if destination.suffix.lower() != ".json":
            destination = destination.with_suffix(".json")
        destination.write_text(json.dumps({
            "brand": palette.brand, "set_name": palette.set_name, "colors": rows,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    return destination

