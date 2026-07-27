from __future__ import annotations

import json
from functools import lru_cache
from importlib.resources import files

from pindou.core.models import Palette, PaletteColor

BRANDS = ("MARD", "MARD-221", "COCO", "MANMAN", "PANPAN", "MiXiaoWo")
SOURCE_COMMIT = "2efee730f73dd4eb472ebde443a022d11f98bc21"
SOURCE_URL = f"https://github.com/Zippland/perler-beads/blob/{SOURCE_COMMIT}/src/app/colorSystemMapping.json"
_SOURCE_KEYS = {
    "MARD": "MARD", "MARD-221": "MARD", "COCO": "COCO", "MANMAN": "漫漫",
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
        if brand == "MARD-221" and code[0].upper() > "M":
            continue
        seen_codes.add(code)
        colors.append(PaletteColor(
            brand=brand, code=code, name=code, display_hex=display_hex.upper(),
            series="291 色跨品牌启动表", source=SOURCE_URL,
            version=SOURCE_COMMIT[:12], verified=False,
        ))
    set_name = "截至 M 系列" if brand == "MARD-221" else "完整启动表"
    return Palette(brand=brand, colors=colors, set_name=f"{set_name} · {len(colors)} 色")
