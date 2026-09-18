"""
Schema Editor — entry point for the Kernstruktur-Editor (C-03.1) and the
Raumschema-Editor (C-03.2).

Usage:
    python main.py

Dependencies (pip install):
    PyQt6
    ruamel.yaml
"""
from __future__ import annotations

import sys

from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtCore    import QTimer
from PyQt6.QtGui     import QFont, QUndoStack

from model.schema.schema_editor_model import SchemaEditorModel
from model.SaveLoadManager      import SaveLoadManager, ValidationBlockedError, stem_from_path
from view.app_window             import AppWindow
from controller.app_controller  import AppController


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("Schema Editor")
    app.setFont(QFont("Arial", 11))

    model = SchemaEditorModel()
    undo  = QUndoStack()

    # ── Coordinator — lifecycle + I/O (C-04-gated register save/load) ─
    app.coordinator = SaveLoadManager(model)

    # ── View + Controller ────────────────────────────────────────────
    view = AppWindow()
    app.controller = AppController(model, view, undo)

    _wire_file_actions(view, app.coordinator, undo)

    view.showMaximized()
    QTimer.singleShot(100, lambda: view.kernstruktur_pane.canvas.zoom_to_fit())
    sys.exit(app.exec())


def _wire_file_actions(view: AppWindow,
                       coordinator: SaveLoadManager,
                       undo: QUndoStack) -> None:
    """New / Open / Save / Save As for the schema project (register pair +
    layout store). Save runs C-04 first (R-03.5) and shows its findings
    instead of writing anything when it fails. Findings are always shown on
    the Kernstruktur pane's properties panel — the one view that's always
    present, regardless of which Space tab happens to be active."""

    current_stem: list[str | None] = [None]   # mutable cell for closure

    def _do_new() -> None:
        if not undo.isClean():
            choice = view.ask_save_before_close()
            if choice == "save" and not _do_save():
                return
            if choice == "cancel":
                return
        coordinator.clear_all()
        undo.clear()
        current_stem[0] = None
        view.setWindowTitle("Schema Editor – New Project")
        view.set_status("New project created.")
        view.kernstruktur_pane.properties.set_findings([])

    def _do_open() -> None:
        path = view.get_open_path()
        if not path:
            return
        stem = stem_from_path(path)
        try:
            report = coordinator.load(stem)
            undo.clear()
            current_stem[0] = stem
            view.setWindowTitle(f"Schema Editor – {stem}")
            view.set_status(f"Opened: {stem}")
            view.kernstruktur_pane.properties.set_findings(report.findings)
            QTimer.singleShot(50, lambda: view.kernstruktur_pane.canvas.zoom_to_fit())
        except ValidationBlockedError as exc:
            _show_findings_error(view, "Open Blocked", stem, exc.report.findings)
        except Exception as exc:
            QMessageBox.critical(view, "Open Error", str(exc))

    def _do_save() -> bool:
        if current_stem[0]:
            return _write(current_stem[0])
        return _do_save_as()

    def _do_save_as() -> bool:
        path = view.get_save_path()
        if not path:
            return False
        return _write(stem_from_path(path))

    def _write(stem: str) -> bool:
        try:
            report = coordinator.save(stem)
            undo.setClean()
            current_stem[0] = stem
            view.setWindowTitle(f"Schema Editor – {stem}")
            view.set_status(f"Saved: {stem}")
            view.kernstruktur_pane.properties.set_findings(report.findings)
            return True
        except ValidationBlockedError as exc:
            _show_findings_error(view, "Save Blocked", stem, exc.report.findings)
            return False
        except Exception as exc:
            QMessageBox.critical(view, "Save Error", str(exc))
            return False

    view.act_new.triggered.connect(_do_new)
    view.act_open.triggered.connect(_do_open)
    view.act_save.triggered.connect(_do_save)
    view.act_save_as.triggered.connect(_do_save_as)


def _show_findings_error(view: AppWindow, title: str, stem: str, findings) -> None:
    view.kernstruktur_pane.properties.set_findings(findings)
    errors = [f for f in findings if f.severity == "F"]
    lines = "\n".join(f"[{f.code}] {f.message}" for f in errors[:10])
    QMessageBox.critical(
        view, title,
        f"C-04 rejected '{stem}':\n\n{lines}"
        + ("\n…" if len(errors) > 10 else ""),
    )


if __name__ == "__main__":
    main()
