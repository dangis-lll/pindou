from __future__ import annotations

import json
from functools import lru_cache
from importlib.resources import files

from pindou.core.models import Palette, PaletteColor, PaletteSet

BRANDS = ("MARD", "COCO", "MANMAN", "PANPAN", "MiXiaoWo")
SOURCE_COMMIT = "2efee730f73dd4eb472ebde443a022d11f98bc21"
SOURCE_URL = f"https://github.com/Zippland/perler-beads/blob/{SOURCE_COMMIT}/src/app/colorSystemMapping.json"
_SOURCE_KEYS = {
    "MARD": "MARD", "COCO": "COCO", "MANMAN": "漫漫",
    "PANPAN": "盼盼", "MiXiaoWo": "咪小窝",
}


@lru_cache(maxsize=1)
def _mapping() -> dict[str, dict[str, str]]:
    resource = files("pindou.palettes").joinpath("color_system_mapping.json")
    return json.loads(resource.read_text(encoding="utf-8"))


def get_palette(brand: str) -> Palette:
    if brand not in BRANDS:
        raise KeyError(f"未知色板品牌：{brand}")
    source_key = _SOURCE_KEYS[brand]
    colors: list[PaletteColor] = []
    seen_codes: set[str] = set()
    for display_hex, mapping in _mapping().items():
        code = str(mapping.get(source_key, "")).strip()
        if not code or code == "-" or code in seen_codes:
            continue
        seen_codes.add(code)
        colors.append(PaletteColor(
            brand=brand, code=code, name=code, display_hex=display_hex.upper(),
            series="291 色跨品牌启动表", source=SOURCE_URL,
            version=SOURCE_COMMIT[:12], verified=False,
        ))
    return Palette(brand=brand, colors=colors, set_name=f"完整启动表 · {len(colors)} 色")


def get_palette_sets(brand: str) -> list[PaletteSet]:
    """Return deterministic built-in whitelists in the source table order.

    These are quantity presets for the unverified startup table, not claims that
    every manufacturer's retail kit contains exactly the same codes.
    """
    palette = get_palette(brand)
    sizes = [size for size in (24, 48, 72, 96, 120, 144, 221) if size < len(palette.colors)]
    result = [PaletteSet(brand, f"{size} 色", tuple(color.code for color in palette.colors[:size])) for size in sizes]
    result.append(PaletteSet(brand, f"全部 {len(palette.colors)} 色", tuple(color.code for color in palette.colors)))
    return result


def get_palette_set(brand: str, name: str) -> Palette:
    for palette_set in get_palette_sets(brand):
        if palette_set.name == name:
            return palette_set.apply(get_palette(brand))
    raise KeyError(f"未知色板套装：{brand} / {name}")


def palette_diagnostics(brand: str) -> list[str]:
    source_key = _SOURCE_KEYS[brand]
    seen: dict[str, str] = {}
    issues: list[str] = []
    for display_hex, mapping in _mapping().items():
        code = str(mapping.get(source_key, "")).strip()
        if not code or code == "-":
            continue
        if code in seen:
            issues.append(f"重复色号 {code}：{seen[code]} / {display_hex}；当前使用前者")
        else:
            seen[code] = display_hex
    return issues
