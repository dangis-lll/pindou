from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile

from pindou.core.models import BoardSpec, Palette, PaletteColor, PatternGrid, PatternProject
from pindou.persistence.project_file import load_project, save_project


def test_project_zip_round_trip(tmp_path) -> None:
    grid = PatternGrid(2, 2, ["MARD:01", None, "MARD:02", "MARD:01"])
    project = PatternProject("圆形杯垫", BoardSpec(columns=2, rows=2), "MARD", grid)
    project.capture_palette(Palette("MARD", [PaletteColor("MARD", "01", "白", "#FFFFFF")], "测试快照"))
    project.build.color_order = ["MARD:01", "MARD:02"]
    project.build.completed_colors.add("MARD:01")
    project.build.completed_cells.update({0, 3})
    project.edit_history_summary = ["笔画", "智能清理孤立区域"]
    project.inventory_profile = "随身盒"; project.inventory_reservation = {"MARD:01": 2}
    path = save_project(project, tmp_path / "sample")
    with ZipFile(path) as archive:
        assert {"project.json", "palette.json", "thumbnail.png"}.issubset(archive.namelist())
        assert archive.read("thumbnail.png").startswith(b"\x89PNG")
    restored = load_project(path)
    assert path.suffix == ".pindou"
    assert restored.name == "圆形杯垫"
    assert restored.grid.counts()["MARD:01"] == 2
    assert restored.build.completed_colors == {"MARD:01"}
    assert restored.build.completed_cells == {0, 3}
    assert restored.edit_history_summary == ["笔画", "智能清理孤立区域"]
    assert restored.inventory_profile == "随身盒"
    assert restored.inventory_reservation == {"MARD:01": 2}
    assert restored.palette_colors[0]["display_hex"] == "#FFFFFF"


def test_embedded_source_is_recovered_when_original_is_missing(tmp_path) -> None:
    source = tmp_path / "source.png"; source.write_bytes(b"not-a-real-image-but-preserved")
    project = PatternProject("来源恢复", BoardSpec(columns=1, rows=1), "MARD", PatternGrid.empty(1, 1), source_image=str(source))
    archive = save_project(project, tmp_path / "source-project.pindou")
    source.unlink()
    restored = load_project(archive)
    assert restored.source_image is not None
    assert Path(restored.source_image).read_bytes() == b"not-a-real-image-but-preserved"
