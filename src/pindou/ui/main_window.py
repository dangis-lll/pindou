from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QStandardPaths, QThreadPool, QTimer, Qt
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence
from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow, QMessageBox, QTabWidget

from pindou.exporters import export_pattern_pdf, export_pattern_png, export_usage_csv, export_usage_xlsx
from pindou.persistence import AppRepository, load_project, save_grid, save_project
from .build_tab import BuildTab
from .context import AppContext
from .editor_tab import EditorTab
from .materials_tab import MaterialsTab
from .theme import DARK_STYLE, STYLE
from .workers import FunctionWorker


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        data = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))
        self.context = AppContext(AppRepository(data / "pindou.sqlite3"))
        self.autosave_path = data / "autosave.pindou"
        self.current_path: str | None = None
        self.thread_pool = QThreadPool.globalInstance(); self._export_workers: list[FunctionWorker] = []
        self.setWindowTitle("拼豆工作台")
        self.resize(1460, 900); self.setMinimumSize(1080, 680)
        tabs = QTabWidget(); tabs.setDocumentMode(True)
        tabs.addTab(MaterialsTab(self.context), "01  材料与底板")
        tabs.addTab(EditorTab(self.context), "02  生成与编辑")
        tabs.addTab(BuildTab(self.context), "03  制作模式")
        self.setCentralWidget(tabs); self._create_actions()
        self._autosave_timer = QTimer(self); self._autosave_timer.setSingleShot(True); self._autosave_timer.setInterval(1600)
        self._autosave_timer.timeout.connect(self._autosave)
        self.context.project_changed.connect(self._schedule_autosave)
        self.statusBar().showMessage("本地模式 · 数据仅保存在这台电脑", 5000)

    def _create_actions(self) -> None:
        file_menu = self.menuBar().addMenu("文件")
        new = QAction("新建", self); new.setShortcut(QKeySequence.StandardKey.New); new.triggered.connect(self._new)
        open_action = QAction("打开…", self); open_action.setShortcut(QKeySequence.StandardKey.Open); open_action.triggered.connect(self._open)
        save = QAction("保存", self); save.setShortcut(QKeySequence.StandardKey.Save); save.triggered.connect(self._save)
        save_as = QAction("另存为…", self); save_as.setShortcut(QKeySequence.StandardKey.SaveAs); save_as.triggered.connect(self._save_as)
        file_menu.addActions((new, open_action, save, save_as))
        recent_menu = file_menu.addMenu("最近项目")
        recent_paths = [path for path in self.context.repository.list_recent() if Path(path).is_file()]
        if recent_paths:
            for path in recent_paths:
                action = QAction(Path(path).name, self); action.setToolTip(path)
                action.triggered.connect(lambda checked=False, p=path: self._open_path(p)); recent_menu.addAction(action)
        else:
            empty = QAction("暂无最近项目", self); empty.setEnabled(False); recent_menu.addAction(empty)
        restore = QAction("恢复自动保存副本", self); restore.setEnabled(self.autosave_path.is_file()); restore.triggered.connect(lambda: self._open_path(str(self.autosave_path), autosave=True))
        file_menu.addAction(restore); file_menu.addSeparator()
        export_menu = file_menu.addMenu("导出")
        preview_png = QAction("预览 PNG…", self); preview_png.triggered.connect(lambda: self._export_png(False))
        pattern_png = QAction("带色号图纸 PNG…", self); pattern_png.triggered.connect(lambda: self._export_png(True))
        pattern_pdf = QAction("分底板图纸 PDF…", self); pattern_pdf.triggered.connect(self._export_pdf)
        usage_csv = QAction("用量与采购 CSV…", self); usage_csv.triggered.connect(self._export_csv)
        usage_xlsx = QAction("用量与采购 XLSX…", self); usage_xlsx.triggered.connect(self._export_xlsx)
        grid_json = QAction("可编辑图纸 JSON…", self); grid_json.triggered.connect(lambda: self._export_grid("json"))
        grid_csv = QAction("可编辑图纸 CSV…", self); grid_csv.triggered.connect(lambda: self._export_grid("csv"))
        export_menu.addActions((preview_png, pattern_png, pattern_pdf, usage_csv, usage_xlsx, grid_json, grid_csv))
        view_menu = self.menuBar().addMenu("视图")
        dark = QAction("深色主题", self); dark.setCheckable(True); dark.toggled.connect(self._toggle_theme)
        view_menu.addAction(dark)

    def _new(self) -> None:
        board = self.context.project.board
        from pindou.core.models import PatternGrid, PatternProject
        project = PatternProject("未命名图纸", board, self.context.palette.brand, PatternGrid.empty(board.grid_width, board.grid_height))
        project.capture_palette(self.context.palette); project.inventory_profile = self.context.inventory.name
        self.context.set_project(project)
        self.current_path = None; self.setWindowTitle("拼豆工作台")

    def _open(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "打开拼豆项目", "", "拼豆项目 (*.pindou)")
        if not path: return
        self._open_path(path)

    def _open_path(self, path: str, autosave: bool = False) -> None:
        try:
            project = load_project(path); self.context.set_project(project)
            self.current_path = None if autosave else path
            if not autosave: self.context.repository.add_recent(path)
            suffix = "（自动恢复）" if autosave else ""
            self.setWindowTitle(f"{project.name}{suffix} — 拼豆工作台")
        except Exception as exc:
            QMessageBox.critical(self, "无法打开", str(exc))

    def _save(self) -> bool:
        if not self.current_path: return self._save_as()
        try:
            save_project(self.context.project, self.current_path); self.statusBar().showMessage("项目已保存", 3000); return True
        except Exception as exc:
            QMessageBox.critical(self, "保存失败", str(exc)); return False

    def _save_as(self) -> bool:
        path, _ = QFileDialog.getSaveFileName(self, "保存拼豆项目", f"{self.context.project.name}.pindou", "拼豆项目 (*.pindou)")
        if not path: return False
        destination = Path(path)
        if destination.suffix.lower() != ".pindou": destination = destination.with_suffix(".pindou")
        previous_name = self.context.project.name; self.context.project.name = destination.stem
        try:
            self.current_path = str(save_project(self.context.project, destination))
        except Exception as exc:
            self.context.project.name = previous_name
            QMessageBox.critical(self, "保存失败", str(exc)); return False
        self.context.repository.add_recent(self.current_path)
        self.setWindowTitle(f"{self.context.project.name} — 拼豆工作台"); return True

    def closeEvent(self, event: QCloseEvent) -> None:
        self._autosave()
        event.accept()

    def _schedule_autosave(self) -> None:
        self._autosave_timer.start()

    def _autosave(self) -> None:
        try:
            save_project(self.context.project, self.autosave_path)
            self.statusBar().showMessage("已自动保存恢复副本", 1800)
        except Exception as exc:
            self.statusBar().showMessage(f"自动保存失败：{exc}", 4000)

    def _export_png(self, show_codes: bool) -> None:
        suffix = "图纸" if show_codes else "预览"
        path, _ = QFileDialog.getSaveFileName(self, f"导出{suffix}", f"{self.context.project.name}-{suffix}.png", "PNG (*.png)")
        if path: self._run_export(lambda: export_pattern_png(self.context.project, self.context.palette, path, show_codes=show_codes))

    def _export_pdf(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出分底板 PDF", f"{self.context.project.name}-分底板.pdf", "PDF (*.pdf)")
        if path: self._run_export(lambda: export_pattern_pdf(self.context.project, self.context.palette, path))

    def _export_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出用量 CSV", f"{self.context.project.name}-用量.csv", "CSV (*.csv)")
        if path: self._run_export(lambda: export_usage_csv(self.context.project, self.context.palette, self.context.inventory, path))

    def _export_xlsx(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出用量 XLSX", f"{self.context.project.name}-用量.xlsx", "XLSX (*.xlsx)")
        if path: self._run_export(lambda: export_usage_xlsx(self.context.project, self.context.palette, self.context.inventory, path))

    def _run_export(self, operation) -> None:  # noqa: ANN001
        worker = FunctionWorker(operation)
        worker.signals.result.connect(lambda destination: self.statusBar().showMessage(f"已导出：{destination}", 5000))
        worker.signals.error.connect(self._export_failed)
        worker.signals.finished.connect(lambda w=worker: self._export_finished(w))
        self._export_workers.append(worker); self.statusBar().showMessage("正在后台导出…")
        self.thread_pool.start(worker)

    def _export_failed(self, detail: str) -> None:
        message = detail.strip().splitlines()[-1] if detail.strip() else "未知错误"
        QMessageBox.critical(self, "导出失败", message)

    def _export_finished(self, worker: FunctionWorker) -> None:
        if worker in self._export_workers: self._export_workers.remove(worker)

    def _export_grid(self, extension: str) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出可编辑图纸", f"{self.context.project.name}.{extension}", f"{extension.upper()} (*.{extension})")
        if path: self._run_export(lambda: save_grid(self.context.project.grid, self.context.palette, path))

    def _toggle_theme(self, dark: bool) -> None:
        QApplication.instance().setStyleSheet(DARK_STYLE if dark else STYLE)
