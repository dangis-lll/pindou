from __future__ import annotations

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QStandardPaths, Qt
from PySide6.QtWidgets import QApplication, QFileDialog

from pindou.core.models import BoardSpec, PatternGrid, PatternProject
from pindou.core.generator import GenerationMetrics, GenerationResult
from pindou.core.models import GenerationProfile
from pindou.palettes import get_palette
from pindou.persistence.repository import AppRepository
from pindou.persistence.project_file import load_project
from pindou.ui.context import AppContext
from pindou.ui.editor_tab import CellChangeCommand, EditorTab
from pindou.ui.main_window import MainWindow


def test_switching_project_clears_dangerous_undo_commands(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(AppRepository(tmp_path / "app.sqlite3"))
    first = PatternProject("一", BoardSpec(columns=1, rows=1), "MARD", PatternGrid.empty(1, 1))
    context.set_project(first); editor = EditorTab(context)
    editor.undo_stack.push(CellChangeCommand(context, 0, 0, "MARD:A1"))
    assert editor.undo_stack.count() == 1
    assert first.edit_history_summary[-1] == "修改豆色"

    second = PatternProject("二", BoardSpec(columns=1, rows=1), "MARD", PatternGrid.empty(1, 1))
    context.set_project(second)
    assert editor.undo_stack.count() == 0
    editor.undo_stack.undo()
    assert second.grid.cells == [None]
    editor.close(); app.processEvents()


def test_structure_change_preserves_summary_but_resets_undo(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(AppRepository(tmp_path / "app.sqlite3")); editor = EditorTab(context)
    editor.undo_stack.push(CellChangeCommand(context, 0, 0, "MARD:A1"))
    context.mark_structure_change("更改底板：测试")
    assert editor.undo_stack.count() == 0
    assert context.project.edit_history_summary[-2:] == ["修改豆色", "更改底板：测试"]
    editor.close(); app.processEvents()


def test_save_as_writes_new_filename_into_project(monkeypatch, tmp_path) -> None:
    QStandardPaths.setTestModeEnabled(True)
    app = QApplication.instance() or QApplication([])
    destination = tmp_path / "新名字.pindou"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *args, **kwargs: (str(destination), "拼豆项目 (*.pindou)")))
    window = MainWindow(); window.context.project.name = "旧名字"
    assert window._save_as() is True
    assert load_project(destination).name == "新名字"
    window.close(); app.processEvents()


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


def test_generation_result_is_discarded_after_palette_changes(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(AppRepository(tmp_path / "app.sqlite3")); editor = EditorTab(context)
    editor._generation_signature = editor._current_generation_signature()
    result = GenerationResult(
        "干净", PatternGrid.empty(context.project.grid.width, context.project.grid.height),
        GenerationMetrics(0, 0, 0, 0, 0.0), GenerationProfile(target="干净"),
    )
    context.set_palette(get_palette("COCO")); editor._result_ready(result)
    assert editor.results == {}
    assert editor._generation_stale is True
    editor.close(); app.processEvents()


def test_generation_result_list_contains_real_thumbnail(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(AppRepository(tmp_path / "app.sqlite3")); editor = EditorTab(context)
    editor._generation_signature = editor._current_generation_signature(); color_id = context.palette.colors[0].id
    grid = PatternGrid(context.project.grid.width, context.project.grid.height, [color_id] * len(context.project.grid.cells))
    editor._result_ready(GenerationResult(
        "还原", grid, GenerationMetrics(len(grid.cells), 1, 0, 0, 0.0), GenerationProfile(target="还原"),
    ))
    assert editor.result_list.count() == 1
    item = editor.result_list.item(0)
    assert not item.icon().pixmap(58, 58).isNull()
    assert "ΔE" in item.text()
    editor.close(); app.processEvents()


def test_draft_size_does_not_clear_current_pattern(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(AppRepository(tmp_path / "app.sqlite3")); editor = EditorTab(context)
    original = context.project.grid
    editor.grid_width.setValue(40); editor.grid_height.setValue(60)
    context.project_changed.emit()
    assert context.project.grid is original
    assert (context.project.grid.width, context.project.grid.height) == (29, 29)
    assert editor._board_dimensions() == (40, 60)
    assert editor._target_dimensions() == (29, 29)
    editor.close(); app.processEvents()


def test_adopting_result_applies_draft_size_and_bead_size(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(AppRepository(tmp_path / "app.sqlite3")); editor = EditorTab(context)
    editor.grid_width.setValue(12); editor.grid_height.setValue(20); editor.bead_size.setCurrentIndex(1)
    color_id = context.palette.colors[0].id; grid = PatternGrid(12, 20, [color_id] * 240)
    result = GenerationResult("干净", grid, GenerationMetrics(240, 1, 0, 0, 0.0), editor._profile_from_controls())
    editor.results["干净"] = result
    editor.result_list.addItem("干净")
    candidate = editor.result_list.item(0); candidate.setData(Qt.ItemDataRole.UserRole, "干净")
    editor.result_list.setCurrentItem(candidate); editor._adopt_result()
    assert (context.project.grid.width, context.project.grid.height) == (12, 20)
    assert context.project.board.bead_mm == 2.6
    assert "干净" in editor.results
    assert editor._work_mode == "result"
    assert not editor.palette_list.isEnabled()
    editor.close(); app.processEvents()


def test_candidate_can_be_dragged_and_reopened_from_memory(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(AppRepository(tmp_path / "app.sqlite3")); editor = EditorTab(context)
    color_id = context.palette.colors[0].id
    result = GenerationResult(
        "干净", PatternGrid(3, 2, [color_id] * 6),
        GenerationMetrics(6, 1, 0, 0, 0.0), editor._profile_from_controls(),
    )
    editor.results[result.target] = result; editor.result_offsets[result.target] = (1, 2)
    editor._show_result(result)
    editor._cell_clicked(4, 5); editor._cell_moved(6, 8); editor._cell_released(6, 8)
    assert editor.result_offsets[result.target] == (3, 5)

    editor._show_current_project()
    assert editor._active_result_target is None
    editor._show_result(result)
    assert editor._active_result_target == result.target
    assert editor.result_offsets[result.target] == (3, 5)
    editor.close(); app.processEvents()


def test_apply_board_size_crops_and_pads_from_top_left(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(AppRepository(tmp_path / "app.sqlite3")); editor = EditorTab(context)
    context.project.grid.set(0, 0, context.palette.colors[0].id)
    editor.grid_width.setValue(10); editor.grid_height.setValue(12)
    editor._apply_board_dimensions()
    assert (context.project.grid.width, context.project.grid.height) == (10, 12)
    assert context.project.grid.get(0, 0) == context.palette.colors[0].id
    assert context.project.grid.get(9, 11) is None
    editor.close(); app.processEvents()


def test_result_mode_never_paints_committed_pattern(tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    context = AppContext(AppRepository(tmp_path / "app.sqlite3")); editor = EditorTab(context)
    color_id = context.palette.colors[0].id
    result = GenerationResult(
        "干净", PatternGrid(3, 2, [color_id] * 6),
        GenerationMetrics(6, 1, 0, 0, 0.0), editor._profile_from_controls(),
    )
    editor.results[result.target] = result; editor.result_offsets[result.target] = (1, 1)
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
    context = AppContext(AppRepository(tmp_path / "app.sqlite3")); editor = EditorTab(context)
    editor._set_work_mode("free"); editor._set_tool("框选")
    editor._cell_clicked(5, 5); editor._cell_moved(2, 3); editor._cell_released(2, 3)
    assert editor.selection == (2, 3, 4, 3)
    assert editor._selection_start is None
    assert editor.canvas.item.selection_rect == editor.selection
    editor.close(); app.processEvents()
