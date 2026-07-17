from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QApplication

from pindou.core.models import BoardSpec, PatternGrid, PatternProject
from pindou.exporters import export_pattern_pdf, export_pattern_png
from pindou.palettes import get_palette_set


def main() -> None:
    app = QApplication.instance() or QApplication([])
    palette = get_palette_set("MARD", "24 色"); width, height = 58, 29
    ids = [color.id for color in palette.colors]
    cells = [ids[((x // 4) + (y // 4) * 3) % len(ids)] if (x + y) % 7 else None for y in range(height) for x in range(width)]
    project = PatternProject(
        "双板导出验收", BoardSpec(name="29 双联板", columns=29, rows=29, boards_x=2, boards_y=1),
        palette.brand, PatternGrid(width, height, cells),
    )
    project.capture_palette(palette)
    output = Path("tmp/pdfs"); output.mkdir(parents=True, exist_ok=True)
    print(export_pattern_png(project, palette, output / "pattern-sample.png", show_codes=True, cell_pixels=24))
    print(export_pattern_pdf(project, palette, output / "pattern-sample.pdf"))
    app.processEvents()


if __name__ == "__main__":
    main()
