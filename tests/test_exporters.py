from __future__ import annotations

from PIL import Image
from PySide6.QtWidgets import QApplication

from pindou.core.models import BoardSpec, PatternGrid, PatternProject
from pindou.exporters import export_pattern_pdf, export_pattern_png
from pindou.exporters.pattern_export import _pdf_code_font_size, coordinate_marks, usage_rows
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


def test_pdf_code_font_is_available_even_for_small_cells() -> None:
    assert _pdf_code_font_size(8.0, "A01") > 0


def test_png_and_pdf_export(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    project, palette = sample_project()
    png = export_pattern_png(project, palette, tmp_path / "pattern", show_codes=True, cell_pixels=30)
    pdf = export_pattern_pdf(project, palette, tmp_path / "pattern")
    with Image.open(png) as image:
        assert image.width >= 400
        assert image.height > image.width / 2
        assert image.info["dpi"][0] >= 299
    assert pdf.read_bytes().startswith(b"%PDF")
    assert app is not None


def test_usage_rows_report_each_used_color_in_palette_order() -> None:
    project, palette = sample_project()
    first, second = palette.colors[:2]

    assert usage_rows(project, palette) == [
        (first.code, first.display_hex, 2),
        (second.code, second.display_hex, 1),
    ]
