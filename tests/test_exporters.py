from __future__ import annotations

from PIL import Image
from PySide6.QtWidgets import QApplication

from pindou.core.models import BoardSpec, PatternGrid, PatternProject
from pindou.exporters import export_pattern_pdf, export_pattern_png
from pindou.exporters.pattern_export import coordinate_marks
from pindou.palettes import get_palette


def sample_project() -> tuple[PatternProject, object]:
    palette = get_palette("MARD")
    first, second = palette.colors[:2]
    grid = PatternGrid(2, 2, [first.id, first.id, second.id, None])
    project = PatternProject("测试图纸", BoardSpec(columns=2, rows=2), "MARD", grid)
    return project, palette


def test_coordinate_marks_use_global_ten_cell_boundaries() -> None:
    assert coordinate_marks(0, 31) == [0, 10, 20, 30]
    assert coordinate_marks(29, 58) == [30, 40, 50]


def test_png_and_pdf_export(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    project, palette = sample_project()
    png = export_pattern_png(project, palette, tmp_path / "pattern", show_codes=True, cell_pixels=30)
    pdf = export_pattern_pdf(project, palette, tmp_path / "pattern")
    with Image.open(png) as image:
        assert image.width > 60 and image.height > 60
    assert pdf.read_bytes().startswith(b"%PDF")
    assert app is not None
