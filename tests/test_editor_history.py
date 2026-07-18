from __future__ import annotations

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QSize, QStandardPaths, Qt
from PySide6.QtWidgets import QApplication
from PySide6.QtWidgets import QGraphicsView
from PIL import Image

from pindou.core.models import PatternGrid
from pindou.core.generator import GenerationMetrics, GenerationResult
from pindou.core.models import GenerationProfile
from pindou.ui.context import AppContext
from pindou.ui.editor_tab import BatchChangeCommand, EditorTab
from pindou.ui.main_window import MainWindow


def test_structure_change_preserves_summary_but_resets_undo(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(); editor = EditorTab(context)
    editor.undo_stack.push(BatchChangeCommand(context, [(0, None, "MARD:A1")], "修改豆色"))
    context.mark_structure_change("更改底板：测试")
    assert editor.undo_stack.count() == 0
    assert context.project.edit_history_summary[-2:] == ["修改豆色", "更改底板：测试"]
    editor.close(); app.processEvents()


def test_export_operation_runs_in_background(tmp_path) -> None:
    QStandardPaths.setTestModeEnabled(True)
    app = QApplication.instance() or QApplication([]); window = MainWindow()
    destination = tmp_path / "background.txt"
    window._run_export(lambda: (destination.write_text("done", encoding="utf-8"), destination)[1])
    assert window._export_workers
    deadline = time.monotonic() + 3
    while window._export_workers and time.monotonic() < deadline:
        app.processEvents(); time.sleep(0.01)
    assert not window._export_workers
    assert destination.read_text(encoding="utf-8") == "done"
    assert "已导出" in window.statusBar().currentMessage()
    window.close(); app.processEvents()


def test_tab_bar_has_right_aligned_export_and_theme_buttons() -> None:
    QStandardPaths.setTestModeEnabled(True)
    app = QApplication.instance() or QApplication([]); window = MainWindow()
    assert window.tabs.cornerWidget(Qt.Corner.TopRightCorner) is window.tab_actions
    assert window.export_button.text() == "导出"
    assert window.dark_button.text() == "深色视图"
    assert window.windowFlags() & Qt.WindowType.FramelessWindowHint
    assert [window.minimize_button.kind, window.maximize_button.kind, window.close_button.kind] == ["minimize", "maximize", "close"]
    assert window.export_button.size() == window.dark_button.size() == QSize(92, 36)
    assert window.minimize_button.size() == window.maximize_button.size() == window.close_button.size() == QSize(36, 36)
    assert [action.text() for action in window.export_menu.actions()] == [
        "预览 PNG…", "坐标图纸模板 PNG…", "坐标图纸模板 PDF…", "可编辑图纸 JSON…",
    ]
    assert not hasattr(window, "autosave_path")
    assert not hasattr(window, "current_path")
    corner_edges = window._resize_edges(window.mapToGlobal(QPoint(0, 0)))
    assert corner_edges & Qt.Edge.LeftEdge and corner_edges & Qt.Edge.TopEdge
    window.close(); app.processEvents()


def test_generation_result_is_discarded_after_palette_changes(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(); editor = EditorTab(context)
    editor._generation_signature = editor._current_generation_signature()
    result = GenerationResult(
        PatternGrid.empty(context.project.grid.width, context.project.grid.height),
        GenerationMetrics(0, 0, 0, 0.0), GenerationProfile(),
    )
    context.set_brand("COCO"); editor._result_ready(result)
    assert editor.results == {}
    assert editor._generation_stale is True
    editor.close(); app.processEvents()


def test_generation_result_list_contains_real_thumbnail(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(); editor = EditorTab(context)
    editor._generation_signature = editor._current_generation_signature(); color_id = context.palette.colors[0].id
    grid = PatternGrid(context.project.grid.width, context.project.grid.height, [color_id] * len(context.project.grid.cells))
    editor._result_ready(GenerationResult(
        grid, GenerationMetrics(len(grid.cells), 1, 0, 0.0), GenerationProfile(),
    ))
    assert editor.result_list.count() == 1
    item = editor.result_list.item(0)
    assert not item.icon().pixmap(58, 58).isNull()
    assert "ΔE" in item.text()
    editor.close(); app.processEvents()


def test_generate_button_produces_restore_result(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    source = tmp_path / "source.png"; Image.new("RGB", (4, 4), "#CC3344").save(source)
    context = AppContext(); editor = EditorTab(context)
    assert editor.generate_button.text() == "生成图纸"
    editor.source_path = str(source); editor.pattern_width.setValue(4); editor.pattern_height.setValue(4)
    editor._generate_pattern()
    deadline = time.monotonic() + 8
    while editor._workers and time.monotonic() < deadline:
        app.processEvents(); time.sleep(0.01)
    assert set(editor.results) == {"还原"}
    assert editor.result_list.count() == 1
    assert editor.generate_button.isEnabled()
    editor.close(); app.processEvents()


def test_changing_generation_size_does_not_clear_current_pattern(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(); editor = EditorTab(context)
    original = context.project.grid
    editor.pattern_width.setValue(40); editor.pattern_height.setValue(60); editor.bead_size.setCurrentIndex(1)
    context.project_changed.emit()
    assert context.project.grid is original
    assert (context.project.grid.width, context.project.grid.height) == (29, 29)
    assert editor._target_dimensions() == (40, 60)
    assert editor.bead_size.currentData() == 2.6
    assert not hasattr(editor, "grid_width")
    assert not hasattr(editor, "apply_board_size")
    editor.close(); app.processEvents()


def test_replaced_grid_updates_the_single_size_control(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(); editor = EditorTab(context)
    context.project.grid = PatternGrid.empty(12, 18)
    context.project.board.columns = 12; context.project.board.rows = 18
    context.project_changed.emit()
    assert editor._target_dimensions() == (12, 18)
    editor.close(); app.processEvents()


def test_locked_source_ratio_updates_both_pattern_dimensions(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    source = tmp_path / "portrait.png"; Image.new("RGB", (90, 160), "#CC3344").save(source)
    context = AppContext(); editor = EditorTab(context)
    editor.source_path = str(source); editor.lock_source_ratio.setEnabled(True)
    editor.pattern_width.setValue(45)
    assert (editor.pattern_width.value(), editor.pattern_height.value()) == (45, 80)
    editor.pattern_height.setValue(160)
    assert (editor.pattern_width.value(), editor.pattern_height.value()) == (90, 160)

    editor.lock_source_ratio.setChecked(False)
    editor.pattern_width.setValue(30)
    assert (editor.pattern_width.value(), editor.pattern_height.value()) == (30, 160)
    editor.close(); app.processEvents()


def test_locked_source_ratio_stays_within_dimension_limits(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    source = tmp_path / "portrait.png"; Image.new("RGB", (9, 16), "#CC3344").save(source)
    context = AppContext(); editor = EditorTab(context)
    editor.source_path = str(source); editor.lock_source_ratio.setEnabled(True)
    editor.pattern_width.setValue(500)
    assert editor.pattern_height.value() == 500
    assert abs(editor.pattern_width.value() / editor.pattern_height.value() - 9 / 16) < 0.01
    editor.close(); app.processEvents()


def test_adopting_result_applies_draft_size_and_bead_size(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(); editor = EditorTab(context)
    editor.pattern_width.setValue(12); editor.pattern_height.setValue(20); editor.bead_size.setCurrentIndex(1)
    color_id = context.palette.colors[0].id; grid = PatternGrid(12, 20, [color_id] * 240)
    result = GenerationResult(grid, GenerationMetrics(240, 1, 0, 0.0), editor._profile_from_controls())
    editor.results["还原"] = result
    editor.result_list.addItem("还原")
    candidate = editor.result_list.item(0); candidate.setData(Qt.ItemDataRole.UserRole, "还原")
    editor.result_list.setCurrentItem(candidate); editor._adopt_result()
    assert (context.project.grid.width, context.project.grid.height) == (12, 20)
    assert context.project.board.bead_mm == 2.6
    assert "还原" in editor.results
    assert editor._work_mode == "result"
    assert not editor.palette_list.isEnabled()
    assert editor.canvas.dragMode() == QGraphicsView.DragMode.ScrollHandDrag
    editor.close(); app.processEvents()


def test_result_can_be_panned_and_reopened_from_memory(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(); editor = EditorTab(context)
    color_id = context.palette.colors[0].id
    result = GenerationResult(
        PatternGrid(3, 2, [color_id] * 6),
        GenerationMetrics(6, 1, 0, 0.0), editor._profile_from_controls(),
    )
    editor.results[result.target] = result
    editor._show_result(result)
    assert editor.canvas.dragMode() == QGraphicsView.DragMode.ScrollHandDrag
    assert editor.canvas.item.grid is result.grid
    editor._cell_clicked(4, 5); editor._cell_moved(6, 8); editor._cell_released(6, 8)
    assert editor.canvas.item.grid is result.grid

    editor._show_current_project()
    assert editor._active_result_target is None
    editor._show_result(result)
    assert editor._active_result_target == result.target
    editor.close(); app.processEvents()


def test_free_mode_has_explicit_left_button_canvas_pan_tool(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(); editor = EditorTab(context)
    editor._set_work_mode("free"); editor._set_tool("拖动画布")
    assert editor.canvas.dragMode() == QGraphicsView.DragMode.ScrollHandDrag
    assert not editor.canvas._editing
    assert editor.tool_buttons["拖动画布"].isChecked()
    editor._set_tool("画笔")
    assert editor.canvas.dragMode() == QGraphicsView.DragMode.NoDrag
    assert editor.canvas._editing
    editor.close(); app.processEvents()


def test_result_mode_never_paints_committed_pattern(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(); editor = EditorTab(context)
    color_id = context.palette.colors[0].id
    result = GenerationResult(
        PatternGrid(3, 2, [color_id] * 6),
        GenerationMetrics(6, 1, 0, 0.0), editor._profile_from_controls(),
    )
    editor.results[result.target] = result
    editor._show_result(result)
    editor._set_tool("橡皮")
    assert editor._active_result_target == result.target
    assert editor.tool == "画笔"

    editor._active_result_target = None; before = context.project.grid.cells.copy()
    editor._cell_clicked(0, 0); editor._cell_moved(1, 0); editor._cell_released(1, 0)
    assert context.project.grid.cells == before
    editor._set_work_mode("free")
    assert editor.palette_list.isEnabled()
    editor.close(); app.processEvents()


def test_box_selection_uses_press_drag_release(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(); editor = EditorTab(context)
    editor._set_work_mode("free"); editor._set_tool("框选")
    editor._cell_clicked(5, 5); editor._cell_moved(2, 3); editor._cell_released(2, 3)
    assert editor.selection == (2, 3, 4, 3)
    assert editor._selection_start is None
    assert editor.canvas.item.selection_rect == editor.selection
    editor.close(); app.processEvents()


def test_line_and_rectangle_drag_with_live_preview(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(); editor = EditorTab(context)
    color_id = editor.selected_color

    editor._set_tool("直线"); editor._cell_clicked(1, 1); editor._cell_moved(4, 1)
    assert len(editor.canvas.item.preview_cells) == 4
    assert context.project.grid.get(1, 1) is None
    editor._cell_released(4, 1)
    assert editor.canvas.item.preview_cells == set()
    assert all(context.project.grid.get(x, 1) == color_id for x in range(1, 5))

    editor._set_tool("矩形"); editor._cell_clicked(2, 3); editor._cell_moved(4, 5)
    assert len(editor.canvas.item.preview_cells) == 8
    editor._cell_released(4, 5)
    assert editor.tool_buttons["矩形"].isChecked()
    assert all(context.project.grid.get(x, y) == color_id for x, y in editor._shape_points((2, 3), (4, 5), "矩形"))
    editor.close(); app.processEvents()


def test_selection_actions_expose_their_prerequisites(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(); editor = EditorTab(context)
    assert not editor.delete_selection_button.isEnabled(); assert not editor.flip_button.isEnabled()
    editor._set_tool("框选"); editor._cell_clicked(0, 0); editor._cell_moved(2, 2); editor._cell_released(2, 2)
    assert editor.delete_selection_button.isEnabled(); assert editor.flip_button.isEnabled()
    editor.close(); app.processEvents()


def test_selection_can_be_cleared_and_switching_tools_removes_outline(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(); editor = EditorTab(context)
    editor._set_tool("框选"); editor._cell_clicked(0, 0); editor._cell_moved(2, 2); editor._cell_released(2, 2)
    editor._clear_selection()
    assert editor.selection is None
    assert editor.canvas.item.selection_rect is None

    editor._cell_clicked(1, 1); editor._cell_released(1, 1)
    assert editor.selection is not None
    editor._set_tool("画笔")
    assert editor.selection is None
    assert editor.canvas.item.selection_rect is None
    editor.close(); app.processEvents()


def test_selection_drag_previews_and_moves_content_in_real_time(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(); editor = EditorTab(context)
    color = context.palette.colors[0].id
    context.project.grid.set(1, 1, color); context.project.grid.set(2, 1, color)
    editor._set_tool("框选"); editor._cell_clicked(1, 1); editor._cell_moved(2, 1); editor._cell_released(2, 1)

    editor._cell_clicked(1, 1); editor._cell_moved(4, 3)
    assert context.project.grid.get(1, 1) == color
    assert context.project.grid.get(4, 3) is None
    assert editor.canvas.item._display_color(1, 1) is None
    assert editor.canvas.item._display_color(4, 3) == color
    editor._cell_released(4, 3)
    assert editor.selection == (4, 3, 2, 1)
    assert context.project.grid.get(1, 1) is None
    assert context.project.grid.get(4, 3) == color
    assert context.project.grid.get(5, 3) == color

    assert editor.canvas.item.move_preview_source is None
    editor.canvas.outside_clicked.emit()
    assert editor.selection is None
    editor.close(); app.processEvents()


def test_view_toggles_have_immediate_state_and_reference_explains_missing_image(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(); editor = EditorTab(context)
    before = editor.canvas.transform().m11()
    editor._show_codes(True)
    assert editor.canvas.item.show_codes is True
    assert editor.canvas.transform().m11() >= before

    editor.canvas.set_board_boundaries_visible(False)
    assert editor.canvas.item.show_board_boundaries is False
    editor.reference_button.setChecked(True)
    assert not editor.reference_button.isChecked()
    assert not editor.reference_opacity.isEnabled()
    assert "先选择图片" in editor.status.text()
    editor.close(); app.processEvents()
