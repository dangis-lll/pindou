from __future__ import annotations

from pindou.core.models import BoardSpec, GenerationProfile, Palette, PaletteColor, PaletteSet, PatternGrid, PatternProject


def test_grid_counts_and_round_trip() -> None:
    grid = PatternGrid.empty(3, 2)
    grid.set(0, 0, "MARD:01")
    grid.set(2, 1, "MARD:01")
    grid.set(1, 0, "MARD:02")
    assert grid.counts() == {"MARD:01": 2, "MARD:02": 1}

    project = PatternProject(
        "测试", BoardSpec(columns=3, rows=2), "MARD", grid,
        profile=GenerationProfile(crop_rect=(0.1, 0.2, 0.9, 0.8), fit_mode="完整显示（空白补边）"),
    )
    restored = PatternProject.from_dict(project.to_dict())
    assert restored.grid.cells == grid.cells
    assert restored.board.grid_width == 3
    assert restored.profile.crop_rect == (0.1, 0.2, 0.9, 0.8)
    assert restored.profile.fit_mode == "完整显示（空白补边）"
    assert isinstance(restored.profile.crop_rect, tuple)


def test_grid_rejects_wrong_cell_count() -> None:
    try:
        PatternGrid(2, 2, [None])
    except ValueError as error:
        assert "尺寸" in str(error)
    else:
        raise AssertionError("invalid grid was accepted")


def test_grid_can_be_placed_with_clipping_and_padding() -> None:
    grid = PatternGrid(3, 2, ["A", "B", "C", "D", "E", "F"])
    placed = grid.placed_on(4, 3, 2, 1)
    assert placed.cells == [
        None, None, None, None,
        None, None, "A", "B",
        None, None, "D", "E",
    ]

    shifted = grid.placed_on(2, 2, -1, 0)
    assert shifted.cells == ["B", "C", "E", "F"]


def test_grid_resize_uses_top_left_as_origin() -> None:
    grid = PatternGrid(2, 2, ["A", "B", "C", "D"])
    assert grid.resized_from_top_left(1, 3).cells == ["A", "C", None]


def test_palette_set_is_an_explicit_color_whitelist() -> None:
    palette = Palette("X", [
        PaletteColor("X", "A", "A", "#000000"),
        PaletteColor("X", "B", "B", "#FFFFFF"),
    ])
    selected = PaletteSet("X", "单色", ("B",)).apply(palette)
    assert selected.set_name == "单色"
    assert [color.code for color in selected.colors] == ["B"]


def test_build_normalization_drops_invalid_progress_and_repairs_order() -> None:
    project = PatternProject("制作", BoardSpec(columns=2, rows=1), "X", PatternGrid(2, 1, ["X:A", "X:B"]))
    project.build.color_order = ["X:B", "X:B", "X:OLD"]
    project.build.completed_cells = {0, 99}
    project.build.completed_colors = {"X:B", "X:OLD"}
    project.build.current_index = 20
    project.normalize_build()
    assert project.build.color_order == ["X:B", "X:A"]
    assert project.build.completed_cells == {0}
    assert project.build.completed_colors == {"X:A"}
    assert project.build.current_index == 1
