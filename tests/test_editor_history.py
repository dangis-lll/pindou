from __future__ import annotations

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QApplication, QFileDialog

from pindou.core.models import BoardSpec, PatternGrid, PatternProject
from pindou.core.generator import GenerationMetrics, GenerationResult
from pindou.core.models import GenerationProfile
from pindou.palettes import get_palette_set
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
    context.set_palette(get_palette_set("MARD", "24 色")); editor._result_ready(result)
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
