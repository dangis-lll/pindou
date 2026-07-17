from __future__ import annotations

import json
import hashlib
import tempfile
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image, ImageDraw

from pindou.core.models import PatternProject


def _thumbnail_png(project: PatternProject, maximum: int = 320) -> bytes:
    grid = project.grid
    cell = max(1, min(10, maximum // max(grid.width, grid.height)))
    image = Image.new("RGB", (grid.width * cell, grid.height * cell), "#ECEDE8")
    draw = ImageDraw.Draw(image)
    lookup = {f"{item['brand']}:{item['code']}": item.get("display_hex", "#777777") for item in project.palette_colors}
    for index, color_id in enumerate(grid.cells):
        if color_id is None: continue
        x, y = index % grid.width, index // grid.width
        draw.rectangle((x * cell, y * cell, (x + 1) * cell - 1, (y + 1) * cell - 1), fill=lookup.get(color_id, "#777777"))
    output = BytesIO(); image.save(output, "PNG", optimize=True); return output.getvalue()


def save_project(project: PatternProject, path: str | Path) -> Path:
    destination = Path(path)
    if destination.suffix.lower() != ".pindou":
        destination = destination.with_suffix(".pindou")
    project.touch()
    with ZipFile(destination, "w", ZIP_DEFLATED) as archive:
        archive.writestr("project.json", json.dumps(project.to_dict(), ensure_ascii=False, indent=2))
        archive.writestr("palette.json", json.dumps({
            "brand": project.palette_brand, "set_name": project.palette_set_name,
            "colors": project.palette_colors,
        }, ensure_ascii=False, indent=2))
        archive.writestr("thumbnail.png", _thumbnail_png(project))
        if project.source_image:
            source = Path(project.source_image)
            if source.is_file():
                archive.write(source, f"source{source.suffix.lower()}")
    return destination


def load_project(path: str | Path) -> PatternProject:
    source_path = Path(path)
    with ZipFile(source_path, "r") as archive:
        value = json.loads(archive.read("project.json").decode("utf-8"))
        project = PatternProject.from_dict(value)
        current_source = Path(project.source_image) if project.source_image else None
        if not current_source or not current_source.is_file():
            embedded = next((name for name in archive.namelist() if name.startswith("source.")), None)
            if embedded:
                signature = hashlib.sha1(str(source_path.resolve()).encode("utf-8")).hexdigest()[:16]
                cache = Path(tempfile.gettempdir()) / "pindou-source-cache"
                cache.mkdir(parents=True, exist_ok=True)
                extracted = cache / f"{signature}{Path(embedded).suffix.lower()}"
                data = archive.read(embedded)
                if not extracted.is_file() or extracted.stat().st_size != len(data): extracted.write_bytes(data)
                project.source_image = str(extracted)
    return project
